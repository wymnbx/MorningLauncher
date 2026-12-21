"""基岩版存档的 LevelDB 读写（纯 Python，不依赖第三方包）。

基岩把玩家数据放在 <world>/db 这个 LevelDB 里，键 ~local_player 的值就是玩家
的 NBT（小端 + varint 长度，没有根名字）。Java 版那套 level.dat 在这儿只有
世界规则，没有物品。

这里只做两件事：
1) 读：把 .ldb(SSTable) 和 .log(WAL) 里的键值对还原出来；
2) 写：把一条改动作为 WriteBatch 写进一个新的 .log 文件（编号 = 现有最大 + 1，
   一定 ≥ MANIFEST 的 log_number），让游戏下次启动时自己回放（LevelDB 的标准
   恢复流程）。不碰 MANIFEST / CURRENT，所以不会把库改坏；写坏了最多是这条
   改动不生效。seq 取全库（WAL + SSTable 内部键）最大值 + 1，否则新值会比
   旧值「更旧」，读的时候被旧值盖住，表现就是改了没反应。

写之前调用方要先备份 db 目录。
"""
from __future__ import annotations

import os
import struct
import zlib
from typing import Iterator

MAGIC = 0xdb4775248b80fb57


# ---------------------------------------------------------------- varint
def _varint(buf: bytes, pos: int) -> tuple[int, int]:
    shift = 0
    val = 0
    while True:
        if pos >= len(buf):
            raise ValueError("varint 越界")
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not b & 0x80:
            return val, pos
        shift += 7
        if shift > 63:
            raise ValueError("varint 太长")


def _put_varint(val: int) -> bytes:
    out = bytearray()
    while True:
        b = val & 0x7F
        val >>= 7
        if val:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


# ---------------------------------------------------------------- snappy
def snappy_decompress(src: bytes) -> bytes:
    pos = 0
    out_len, pos = _varint(src, pos)
    out = bytearray()
    n = len(src)
    while pos < n:
        tag = src[pos]
        pos += 1
        kind = tag & 3
        if kind == 0:                                  # 字面量
            ln = tag >> 2
            if ln < 60:
                length = ln + 1
            else:
                extra = ln - 59
                length = int.from_bytes(src[pos:pos + extra], "little") + 1
                pos += extra
            if pos + length > n:
                raise ValueError("snappy 字面量越界")
            out += src[pos:pos + length]
            pos += length
            continue
        if kind == 1:
            length = 4 + ((tag >> 2) & 0x7)
            offset = ((tag >> 5) << 8) | src[pos]
            pos += 1
        elif kind == 2:
            length = (tag >> 2) + 1
            offset = int.from_bytes(src[pos:pos + 2], "little")
            pos += 2
        else:
            length = (tag >> 2) + 1
            offset = int.from_bytes(src[pos:pos + 4], "little")
            pos += 4
        if offset <= 0 or offset > len(out):
            raise ValueError("snappy 偏移越界")
        start = len(out) - offset
        for i in range(length):
            out.append(out[start + i])
    if out_len != len(out):
        raise ValueError("snappy 长度不符")
    return bytes(out)


def _crc32c(data: bytes) -> int:
    """标准 crc32c 值（crc32c::Value 语义）。"""
    return _crc32c_raw(data) ^ 0xFFFFFFFF


def _crc32c_raw(data: bytes) -> int:
    """crc32c 的内部状态（不做首尾异或），给 Extend 用。"""
    crc = 0xFFFFFFFF
    table_c = _CRC_TABLE
    for b in data:
        crc = table_c[(crc ^ b) & 0xFF] ^ (crc >> 8)
    return crc


def record_crc(kind: int, body: bytes) -> int:
    """WAL 记录头的 crc：LevelDB 的算法是 crc32c(type 字节 + 记录内容)，不含长度。

    LevelDB 里 types_crc[type] = crc32c::Value(type)，再 Extend(payload)。这里
    用 crc32c(type + payload) 再掩码即可 —— 少算 type 或漏掉首尾异或都会被游戏
    判成 "checksum mismatch"，整份日志丢弃，改动自然不生效。
    """
    return _mask(_crc32c(bytes([kind]) + body))


def _build_crc_table() -> list[int]:
    table = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0x82F63B78 if c & 1 else c >> 1
        table.append(c)
    return table


_CRC_TABLE = _build_crc_table()


# ---------------------------------------------------------------- SSTable
def _block_entries(block: bytes) -> list[tuple[bytes, bytes]]:
    if len(block) < 5:
        return []
    num_restarts = int.from_bytes(block[-8:-4], "little")
    end = len(block) - 4 - 4 * num_restarts
    if end <= 0:
        return []
    pos = 0
    key = b""
    out: list[tuple[bytes, bytes]] = []
    while pos < end:
        shared, pos = _varint(block, pos)
        non_shared, pos = _varint(block, pos)
        vlen, pos = _varint(block, pos)
        if pos + non_shared + vlen > end:
            break
        key = key[:shared] + block[pos:pos + non_shared]
        pos += non_shared
        val = block[pos:pos + vlen]
        pos += vlen
        out.append((key, val))
    return out


def _read_block(data: bytes, off: int, size: int) -> bytes:
    raw = data[off:off + size]
    if not raw:
        return b""
    kind = raw[-5]
    body = raw[:-5]
    if kind == 1:
        return snappy_decompress(body)
    return body


def read_sst(path: str) -> list[tuple[bytes, bytes]]:
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 48:
        return []
    foot = data[-48:]
    if struct.unpack("<Q", foot[-8:])[0] != MAGIC:
        return []
    pos = 0
    _mi_off, pos = _varint(foot, pos)       # metaindex（filter 之类，用不着）
    _mi_size, pos = _varint(foot, pos)
    idx_off, pos = _varint(foot, pos)
    idx_size, pos = _varint(foot, pos)
    index = _read_block(data, idx_off, idx_size)
    out: list[tuple[bytes, bytes]] = []
    for _key, handle in _block_entries(index):
        p = 0
        b_off, p = _varint(handle, p)
        b_size, p = _varint(handle, p)
        block = _read_block(data, b_off, b_size)
        out.extend(_block_entries(block))
    return out


# ---------------------------------------------------------------- WAL
def _log_records(data: bytes) -> Iterator[bytes]:
    pos = 0
    n = len(data)
    pending = bytearray()
    while pos + 7 <= n:
        _crc, length, kind = struct.unpack("<IHB", data[pos:pos + 7])
        pos += 7
        if length == 0 and kind == 0:       # 块尾填充
            pos = ((pos - 1) // 32768 + 1) * 32768
            continue
        chunk = data[pos:pos + length]
        pos += length
        if kind == 1:
            pending = bytearray(chunk)
            yield bytes(pending)
            pending = bytearray()
        elif kind == 2:
            pending = bytearray(chunk)
        elif kind == 3:
            pending += chunk
        elif kind == 4:
            pending += chunk
            yield bytes(pending)
            pending = bytearray()
        if pos >= n:
            break


def read_log(path: str) -> list[tuple[bytes, bytes]]:
    with open(path, "rb") as f:
        data = f.read()
    out: list[tuple[bytes, bytes]] = []
    for batch in _log_records(data):
        if len(batch) < 12:
            continue
        pos = 12                                       # seq(8) + count(4)
        count = struct.unpack("<I", batch[8:12])[0]
        for _ in range(count):
            if pos >= len(batch):
                break
            op = batch[pos]
            pos += 1
            klen, pos = _varint(batch, pos)
            key = batch[pos:pos + klen]
            pos += klen
            if op == 1:
                vlen, pos = _varint(batch, pos)
                val = batch[pos:pos + vlen]
                pos += vlen
                out.append((key, val))
            elif op == 0:
                out.append((key, b""))
    return out


def _num(name: str) -> int:
    try:
        return int(name.split(".")[0], 10)
    except (ValueError, IndexError):
        return -1


def records(db_dir: str, keep=None) -> dict[bytes, bytes]:
    """整个库的键值视图：先铺 .ldb，再按编号回放 .log（后写覆盖先写）。

    keep：可选的键过滤函数（只留需要的键，大库能省下不少内存和时间）。
    """
    ssts = sorted((f for f in os.listdir(db_dir) if f.endswith(".ldb")),
                  key=_num)
    logs = sorted((f for f in os.listdir(db_dir) if f.endswith(".log")),
                  key=_num)
    view: dict[bytes, bytes] = {}
    for name in ssts:
        for k, v in read_sst(os.path.join(db_dir, name)):
            if keep is None or keep(k):
                view[k] = v
    for name in logs:
        for k, v in read_log(os.path.join(db_dir, name)):
            if keep is not None and not keep(k):
                continue
            if v:
                view[k] = v
            else:
                view.pop(k, None)
    return view


def get(db_dir: str, key: bytes) -> bytes | None:
    return records(db_dir).get(key)


def append_put(db_dir: str, key: bytes, value: bytes) -> str:
    """把一条 put 写成**一个新的 WAL 文件**（编号 = 现有最大 + 1），返回文件路径。

    为什么不追加到旧 .log：游戏 compaction 过之后旧日志会被判过期整份删掉，
    或者尾部留着半截记录 —— LevelDB 恢复时读到坏点就停，追加在后面的内容
    直接作废。新文件编号一定 ≥ MANIFEST 里的 log_number，恢复时必定回放。
    """
    return append_batch(db_dir, [(key, value)])


def append_batch(db_dir: str, items: list[tuple[bytes, bytes]]) -> str:
    """把多条 put 写成同一个新 WAL 文件（一条 WriteBatch），返回文件路径。

    改一个区块的多个子区块放同一条 batch 里：要么全生效，要么全不生效。
    """
    num = _next_number(db_dir)
    name = "%06d.log" % num
    while os.path.exists(os.path.join(db_dir, name)):
        num += 1
        name = "%06d.log" % num
    path = os.path.join(db_dir, name)
    body = _batch_bytes(_next_seq(db_dir), items)
    chunks = _chunks(body, 32768 - 7)
    with open(path, "wb") as f:
        for i, chunk in enumerate(chunks):
            kind = 1 if len(chunks) == 1 else (2 if i == 0 else (4 if i == len(chunks) - 1 else 3))
            f.write(struct.pack("<IHB", record_crc(kind, chunk), len(chunk), kind) + chunk)
    return path


def _batch_bytes(seq: int, items: list[tuple[bytes, bytes]]) -> bytes:
    batch = bytearray()
    batch += struct.pack("<Q", seq)
    batch += struct.pack("<I", len(items))
    for key, value in items:
        batch += b"\x01"
        batch += _put_varint(len(key)) + key
        batch += _put_varint(len(value)) + value
    return bytes(batch)


def _chunks(body: bytes, limit: int) -> list[bytes]:
    if len(body) <= limit:
        return [body]
    return [body[i:i + limit] for i in range(0, len(body), limit)]


def _next_number(db_dir: str) -> int:
    """下一个可用文件号：文件名里的最大号与 MANIFEST 的 next_file_number 取大。"""
    top = 0
    for name in os.listdir(db_dir):
        top = max(top, _num(name))
    top = max(top, _manifest_numbers(db_dir)[1])
    return top + 1


def _manifest_numbers(db_dir: str) -> tuple[int, int]:
    """从 MANIFEST 里读 (log_number, next_file_number)，读不出就 (0, 0)。"""
    cur = os.path.join(db_dir, "CURRENT")
    try:
        with open(cur, "r", encoding="utf-8", errors="replace") as f:
            man = f.read().strip()
    except OSError:
        return 0, 0
    path = os.path.join(db_dir, man)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return 0, 0
    log_number = 0
    next_file = 0
    for body in _log_records(data):            # MANIFEST 就是一条条 VersionEdit
        pos = 0
        while pos < len(body):
            tag, pos = _varint(body, pos)
            if tag in (1, 5, 8):               # comparator / compact pointer / prev log
                klen, pos = _varint(body, pos)
                pos += klen
            elif tag in (2, 3, 9):
                val, pos = _varint(body, pos)
                if tag == 2:
                    log_number = max(log_number, val)
                elif tag == 3:
                    next_file = max(next_file, val)
            elif tag == 7:                     # new file：level, number, size, 小键, 大键
                _lvl, pos = _varint(body, pos)
                val, pos = _varint(body, pos)
                next_file = max(next_file, val + 1)
                _size, pos = _varint(body, pos)
                klen, pos = _varint(body, pos)
                pos += klen
                vlen, pos = _varint(body, pos)
                pos += vlen
            elif tag == 6:                     # deleted file：level, number
                _lvl, pos = _varint(body, pos)
                _val, pos = _varint(body, pos)
            else:
                break
    return log_number, next_file


def _mask(crc: int) -> int:
    return (((crc >> 15) | (crc << 17)) + 0xA282EAD8) & 0xFFFFFFFF


def _next_seq(db_dir: str) -> int:
    """全库最大 seq + 1：WAL 里的记录和 SSTable 里的内部键都要算进来。

    只扫 .log 是不够的 —— 记录可能被切成好几片（kind 2/3/4），漏掉分片就会
    算出偏小的 seq，新值反而比库里的旧值「更旧」，读的时候被旧值盖住，
    表现就是「改了不生效」。
    """
    top = 0
    for name in os.listdir(db_dir):
        path = os.path.join(db_dir, name)
        try:
            if name.endswith(".log"):
                with open(path, "rb") as f:
                    data = f.read()
                for body in _log_records(data):
                    if len(body) >= 12:
                        seq = struct.unpack("<Q", body[:8])[0]
                        cnt = struct.unpack("<I", body[8:12])[0]
                        top = max(top, seq + cnt)
            elif name.endswith(".ldb"):
                for key, _val in read_sst(path):
                    if len(key) >= 8:
                        top = max(top, struct.unpack("<Q", key[-8:])[0] >> 8)
        except (OSError, ValueError, struct.error):
            continue
    return top + 1 if top else 1


def backup(db_dir: str, dest: str) -> str:
    """整库复制一份，改玩家数据之前先调这个。"""
    import shutil
    shutil.copytree(db_dir, dest)
    return dest
