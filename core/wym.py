"""WYM 指令生成器的数据与生成逻辑（从原 HTML 完整迁移）。

数据表由 tools/_wym_extract.js 从原页面直接导出，生成规则按原页面
（build / pval / extraCmds / nbtBuildStr）逐条等价实现，便于对拍验证。
"""
import json
import os
import re

_DIR = os.path.dirname(os.path.abspath(__file__))
_data = None


def data() -> dict:
    global _data
    if _data is None:
        with open(os.path.join(_DIR, "wym_data.json"), encoding="utf-8") as f:
            _data = json.load(f)
    return _data


def cmds(ver: str) -> list:
    return data()["JE_CMDS"] if ver == "je" else data()["CMDS"]


def lists() -> dict:
    return data()["LISTS"]


def items() -> list:
    return data()["ITEMS"]


_item_map = None


def item_map() -> dict:
    global _item_map
    if _item_map is None:
        _item_map = {it["id"]: it for it in items()}
    return _item_map


def find_item(item_id: str) -> dict:
    """找不到就当成自定义 ID（原页面同样用 X 类兜底）。"""
    it = item_map().get(item_id)
    if it:
        return it
    short = str(item_id or "").replace("minecraft:", "")
    return {"id": item_id or "", "nm": short or item_id or "", "cat": "X"}


def find_cmd(ver: str, cid: str):
    for c in cmds(ver):
        if c["id"] == cid:
            return c
    pool = cmds(ver)
    return pool[0] if pool else None


def cats() -> list:
    return data()["CATS"]


def cat_name(cat: str) -> str:
    return data()["catName"].get(cat) or "指令"


def cat_color(cat: str) -> str:
    return data()["CATCOLOR"].get(cat) or data()["CATCOLOR"]["X"]


def sel_base() -> list:
    return data()["SELBASE"]


def nbt_defs(ver: str) -> dict:
    return data()["NBT_JE"] if ver == "je" else data()["NBT_BE"]


def nbt_tabs(ver: str) -> list:
    tabs = data()["NBT_TABS"]
    return tabs if ver == "je" else [t for t in tabs if t[0] == "item"]


def nbt_list(ver: str, tab: str) -> list:
    return nbt_defs(ver).get(tab) or []


def nbt_all(ver: str) -> list:
    out = []
    d = nbt_defs(ver)
    for tab in ("item", "entity", "block"):
        out.extend(d.get(tab) or [])
    return out


# ---------------------------------------------------------------- 参数取值
def _str(v) -> str:
    return "" if v is None else str(v)


def visible(p: dict, V: dict, ver: str) -> bool:
    if p.get("beOnly") and ver == "je":
        return False
    if p.get("jeOnly") and ver == "be":
        return False
    si = p.get("showIf")
    if si and _str(V.get(si["k"], "")).strip() not in [_str(x) for x in si["v"]]:
        return False
    sn = p.get("showIfNot")
    if sn and _str(V.get(sn["k"], "")).strip() in [_str(x) for x in sn["v"]]:
        return False
    return True


def value_of(p: dict, V: dict, ADV: dict, ver: str) -> str:
    if not visible(p, V, ver):
        return ""
    if p["t"] == "sel":
        adv = ADV.get(p["k"]) or {}
        if _str(adv.get("raw")).strip():
            return _str(adv.get("raw")).strip()
        base = V.get(p["k"])
        if base is None or base == "":
            if p.get("opt"):
                return ""
            base = "@s"
        parts = []
        if base == "@e" and _str(adv.get("type")).strip():
            parts.append("type=" + _str(adv.get("type")).strip())
        if _str(adv.get("r")).strip():
            parts.append("r=" + _str(adv.get("r")).strip())
        if _str(adv.get("m")).strip():
            parts.append("m=" + _str(adv.get("m")).strip())
        if _str(adv.get("name")).strip():
            parts.append('name="' + _str(adv.get("name")).strip() + '"')
        if _str(adv.get("tag")).strip():
            parts.append("tag=" + _str(adv.get("tag")).strip())
        if _str(adv.get("c")).strip():
            parts.append("c=" + _str(adv.get("c")).strip())
        return _str(base) + ("[" + ",".join(parts) + "]" if parts else "")
    return _str(V.get(p["k"], "")).strip()


# ---------------------------------------------------------------- 生成指令
def build(cmd: dict, V: dict, ADV: dict, ver: str) -> str:
    toks = re.split(r"\s+", cmd["tpl"])
    out = []
    for tk in toks:
        if "{" in tk:
            holder = {"any": False}

            def rep(m):
                k = m.group(1)
                p = None
                for q in cmd["p"]:
                    if q["k"] != k or not visible(q, V, ver):
                        continue
                    p = q
                    break
                if p is None:
                    return ""
                val = value_of(p, V, ADV, ver)
                # 基岩版 give：数据值是独立 int 位，空着会把组件顶进这个坑里报“意外的 {”
                if (ver == "be" and cmd["id"] == "give" and k == "data"
                        and not val.strip() and _str(V.get("nbt")).strip()):
                    val = "0"
                if val != "":
                    holder["any"] = True
                return val

            s = re.sub(r"\{(\w+)\}", rep, tk)
            if not holder["any"]:
                continue
            out.append(s)
        else:
            out.append(tk)
    line = "/" + " ".join(out)
    return re.sub(r"\s+", " ", line).strip()


def extra_cmds(cmd: dict, V: dict, ADV: dict, ver: str, ens: list) -> list:
    """基岩版 give 带不了附魔，勾了就额外给 /enchant。"""
    if ver != "be" or cmd["id"] != "give" or not ens:
        return []
    raw = _str((ADV.get("t") or {}).get("raw")).strip()
    target = raw or _str(V.get("t")) or "@s"
    return ["/enchant %s %s %s" % (target, e.get("id"), e.get("lvl") or "1") for e in ens]


def limit(ver: str) -> int:
    return 256 if ver == "je" else 512


def simplified(cmdline: str) -> str:
    return cmdline.replace('"minecraft:', '"').replace("[minecraft:", "[").replace(',slot:"any"', "")


# ---------------------------------------------------------------- NBT
DAMAGEABLE_SUFFIX = re.compile(
    r"(_sword|_spear|_pickaxe|_axe|_shovel|_hoe|_helmet|_chestplate|_leggings|_boots"
    r"|_horse_armor|_nautilus_armor)$")
DAMAGEABLE_EXACT = {"shield", "bow", "crossbow", "trident", "mace", "elytra", "fishing_rod",
                    "flint_and_steel", "shears", "carrot_on_a_stick", "warped_fungus_on_a_stick",
                    "brush", "turtle_shell", "wolf_armor"}


def is_damageable(item_id: str) -> bool:
    s = _str(item_id).replace("minecraft:", "")
    return bool(DAMAGEABLE_SUFFIX.search(s)) or s in DAMAGEABLE_EXACT


def _quote(s: str) -> str:
    return '"' + s.replace('"', '\\"') + '"'


def _split_list(s: str) -> list:
    return [x.strip() for x in re.split(r"[,，]", s) if x.strip()]


def nbt_value(d: dict, e: dict) -> str:
    t = d.get("t")
    s = _str(e.get("v"))
    if t == "none":
        return "{}"
    if t == "bool":
        return "0b" if s == "0" else "1b"
    if t == "num":
        return "0" if s == "" else s
    if t == "txt":
        return _quote(s)
    if t == "list":
        return "[" + ",".join(_quote(x) for x in _split_list(s)) + "]"
    # 1.21.5+ / 26.x 只认扁平写法 {sharpness:5}
    if t == "ench":
        return "{" + _str(e.get("ench") or "sharpness") + ":" + _str(e.get("lvl") or "1") + "}"
    if t == "blocklist":
        return '{"blocks":[' + ",".join(_quote(x) for x in _split_list(s)) + "]}"
    if t == "opt":
        return '{"mode":"' + (s or _str(d.get("def")) or "lock_in_slot") + '"}'
    if t == "attrs":
        rows = e.get("attrs") or [{"t": "minecraft:attack_damage", "a": "10",
                                   "o": "add_value", "s": "mainhand"}]
        used = {}
        out = []
        for r in rows:
            ty = _str(r.get("t") or "minecraft:attack_damage")
            if ":" not in ty:
                ty = "minecraft:" + ty
            short = ty.replace("minecraft:", "")
            used[short] = used.get(short, 0) + 1
            aid = "minecraft:" + short + ("_%d" % used[short] if used[short] > 1 else "")
            amt = r.get("a")
            amt = "0" if amt in ("", None) else amt
            out.append('{type:"%s",id:"%s",amount:%s,operation:"%s",slot:"%s"}'
                       % (ty, aid, amt, _str(r.get("o") or "add_value"), _str(r.get("s") or "mainhand")))
        return "[" + ",".join(out) + "]"
    return s


_KEY_OK = re.compile(r"^[A-Za-z0-9_+.\-]+$")


def nbt_key(k: str) -> str:
    return k if _KEY_OK.match(k) else _quote(k)


def nbt_str(obj) -> str:
    if isinstance(obj, list):
        return "[" + ",".join(nbt_str(x) for x in obj) + "]"
    if isinstance(obj, dict):
        return "{" + ",".join(nbt_key(k) + ":" + nbt_str(v) for k, v in obj.items()) + "}"
    return _str(obj)


def nbt_build(state: dict, ver: str, mode: str, item_id: str) -> tuple[str, str]:
    """返回 (生成的 NBT 串, 提示)。state: {key: {on, v, ench, lvl, attrs}}"""
    all_defs = nbt_all(ver)
    warn = ""
    if mode == "comp":
        arr = []
        for d in all_defs:
            e = state.get(d["k"])
            if not e or not e.get("on"):
                continue
            if d["k"] == "minecraft:max_stack_size":
                try:
                    ms = int(_str(e.get("v")).strip() or "0")
                except ValueError:
                    ms = 0
                dmg = (is_damageable(item_id)
                       or bool((state.get("minecraft:damage") or {}).get("on"))
                       or bool((state.get("minecraft:unbreakable") or {}).get("on"))
                       or bool((state.get("minecraft:max_damage") or {}).get("on")))
                if ms > 1 and dmg:
                    warn = ("这件物品本身有耐久，“最大堆叠”系统不允许设成可叠的"
                            "（游戏会报 Item cannot be both damageable and stackable），已自动去掉这一项。")
                    continue
            arr.append(d["k"] + "=" + nbt_value(d, e))
        return ("[" + ",".join(arr) + "]" if arr else "", warn)
    root = {}
    for d in all_defs:
        e = state.get(d["k"])
        if not e or not e.get("on"):
            continue
        root[d["k"]] = nbt_value(d, e)
    return (nbt_str(root) if root else "", warn)


def new_nbt_entry(d: dict) -> dict:
    e = {"on": False, "v": _str(d.get("def")), "ench": "sharpness", "lvl": "1"}
    if d.get("t") == "attrs":
        e["attrs"] = [{"t": "minecraft:attack_damage", "a": "10",
                       "o": "add_value", "s": "mainhand"}]
    return e


# ---------------------------------------------------------------- 数据值
def dv_rule_for(item_id: str):
    n = _str(item_id).replace("minecraft:", "").lower()
    if not n:
        return None
    for r in data()["DV_RULES"]:
        names = r.get("n") or []
        if any(x in n for x in names) and r.get("list"):
            return r
    return None


def dv_list_for(item_id: str) -> list:
    rule = dv_rule_for(item_id)
    if rule:
        return rule["list"]
    return lists().get("dvAll") or []


def find_opt(name: str, val: str) -> tuple:
    for o in lists().get(name) or []:
        if _str(o[0]) == _str(val):
            return (o[0], o[1] if len(o) > 1 else o[0])
    return (val, val)
