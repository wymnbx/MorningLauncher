"""把英文项目简介翻成中文：有道 → MyMemory → Google，带本地缓存与降级。

不依赖任何 API Key；任一后端不可达就换下一个，全失败时返回空串由界面显示原文。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

BACKENDS = ("auto", "youdao", "mymemory", "google", "off")
BACKEND_LABEL = {
    "auto": "自动（有道 → MyMemory → Google）",
    "youdao": "有道",
    "mymemory": "MyMemory",
    "google": "Google",
    "off": "关闭翻译",
}
CACHE_LIMIT = 3000
MAX_CHARS = 600

_CJK = re.compile(r"[\u4e00-\u9fff]")


class TranslateError(Exception):
    pass


def looks_chinese(text: str) -> bool:
    """已经基本是中文的就不必翻。"""
    if not text:
        return True
    cjk = len(_CJK.findall(text))
    return cjk >= max(2, len(text) * 0.2)


def _request(url: str, data=None, headers=None, timeout: float = 10.0) -> bytes:
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _youdao(text: str, timeout: float = 10.0) -> str:
    body = urllib.parse.urlencode({"q": text, "from": "en", "to": "zh-CHS"}).encode()
    raw = _request("https://aidemo.youdao.com/trans", body,
                   {"Content-Type": "application/x-www-form-urlencoded"}, timeout)
    data = json.loads(raw.decode("utf-8", "ignore"))
    trans = data.get("translation")
    if isinstance(trans, list) and trans and str(trans[0]).strip():
        return str(trans[0]).strip()
    raise TranslateError("有道没有返回译文")


def _mymemory(text: str, timeout: float = 10.0) -> str:
    q = urllib.parse.urlencode({"q": text, "langpair": "en|zh-CN",
                                "de": "mclauncher@example.com"})
    raw = _request("https://api.mymemory.translated.net/get?" + q, timeout=timeout)
    data = json.loads(raw.decode("utf-8", "ignore"))
    out = ((data.get("responseData") or {}).get("translatedText") or "").strip()
    if out and "QUERY LENGTH LIMIT" not in out.upper() and out.upper() != "PLEASE SELECT TWO DISTINCT LANGUAGES":
        return out
    raise TranslateError("MyMemory 没有返回译文")


def _google(text: str, timeout: float = 10.0) -> str:
    q = urllib.parse.urlencode({"client": "gtx", "sl": "en", "tl": "zh-CN",
                                "dt": "t", "q": text})
    raw = _request("https://translate.googleapis.com/translate_a/single?" + q,
                   timeout=timeout)
    data = json.loads(raw.decode("utf-8", "ignore"))
    segs = (data[0] or []) if isinstance(data, list) and data else []
    parts = [str(s[0]) for s in segs if isinstance(s, list) and s and s[0]]
    if parts:
        return "".join(parts).strip()
    raise TranslateError("Google 没有返回译文")


_FUNCS = {"youdao": _youdao, "mymemory": _mymemory, "google": _google}
_ORDER = {
    "auto": ("youdao", "mymemory", "google"),
    "youdao": ("youdao",),
    "mymemory": ("mymemory",),
    "google": ("google",),
}


def _key(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


class Translator:
    """带磁盘缓存的翻译器；线程安全。"""

    def __init__(self, cache_path: str = "", backend: str = "auto", log=None,
                 timeout: float = 10.0):
        self.cache_path = cache_path
        self.backend = backend if (backend in _ORDER or backend == "off") else "auto"
        self.log = log or (lambda *_: None)
        self.timeout = timeout
        self.cache: dict[str, str] = {}
        self.last_error = ""
        self._lock = threading.Lock()
        self._load()

    # -------------------------------------------------- 缓存
    def _load(self):
        if not self.cache_path or not os.path.isfile(self.cache_path):
            return
        try:
            with open(self.cache_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                self.cache = {k: v for k, v in data.items() if isinstance(v, str)}
        except (OSError, ValueError):
            self.cache = {}

    def _save(self):
        if not self.cache_path:
            return
        try:
            os.makedirs(os.path.dirname(self.cache_path) or ".", exist_ok=True)
            if len(self.cache) > CACHE_LIMIT:
                items = list(self.cache.items())[-CACHE_LIMIT:]
                self.cache = dict(items)
            with open(self.cache_path, "w", encoding="utf-8") as fh:
                json.dump(self.cache, fh, ensure_ascii=False)
        except OSError:
            pass

    # -------------------------------------------------- 翻译
    def translate(self, text: str) -> str:
        text = (text or "").strip()
        if not text or looks_chinese(text):
            return ""
        if self.backend == "off":
            return ""
        key = _key(text)
        with self._lock:
            hit = self.cache.get(key)
        if hit:
            return hit
        snippet = text[:MAX_CHARS]
        errs = []
        for name in _ORDER[self.backend]:
            fn = _FUNCS.get(name)
            if not fn:
                continue
            try:
                out = fn(snippet, self.timeout)
            except Exception as exc:  # 网络/解析/限流都算这个后端不可用
                errs.append(f"{name}: {exc}")
                continue
            if out:
                with self._lock:
                    self.cache[key] = out
                self._save()
                return out
            errs.append(f"{name}: 空结果")
        self.last_error = "；".join(errs)[:200]
        return ""

    def translate_many(self, texts: list[str], workers: int = 3) -> list[str]:
        """返回与输入等长的译文列表，翻不出来的位置是空串。"""
        results = [""] * len(texts)
        pending = []
        for i, text in enumerate(texts):
            text = (text or "").strip()
            if not text or looks_chinese(text) or self.backend == "off":
                continue
            with self._lock:
                hit = self.cache.get(_key(text))
            if hit:
                results[i] = hit
            else:
                pending.append(i)
        if not pending:
            return results

        def one(idx: int):
            results[idx] = self.translate(texts[idx])

        with ThreadPoolExecutor(max_workers=max(1, min(workers, 6))) as pool:
            list(pool.map(one, pending))
        self._save()
        return results
