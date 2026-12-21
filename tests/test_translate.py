"""翻译模块测试：缓存、后端降级、中文跳过、失败不崩。"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from core import translate as T  # noqa: E402

PASS = FAIL = 0


def ok(name, cond, info=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name} ")
    else:
        FAIL += 1
        print(f"  FAIL {name} {info}")


def main():
    tmp = tempfile.mkdtemp(prefix="trans_")
    calls = {"youdao": 0, "mymemory": 0, "google": 0, "fail": 0}
    originals = dict(T._FUNCS)

    def fake_youdao(text, timeout=10.0):
        calls["youdao"] += 1
        return "【有道】" + text[:6]

    def bad_youdao(text, timeout=10.0):
        calls["fail"] += 1
        raise T.TranslateError("超时")

    def fake_mymemory(text, timeout=10.0):
        calls["mymemory"] += 1
        return "【MM】" + text[:6]

    try:
        cache = os.path.join(tmp, "cache.json")

        # 1) 基础翻译 + 中文跳过
        T._FUNCS.update({"youdao": fake_youdao, "mymemory": fake_mymemory})
        tr = T.Translator(cache, backend="auto")
        out = tr.translate("A performance mod for Minecraft")
        ok("英文被翻译", out == "【有道】A perf", out)
        ok("后端被调用", calls["youdao"] == 1, str(calls))
        ok("中文不翻译", tr.translate("这是一个中文简介") == "")
        ok("空串不翻译", tr.translate("") == "")

        # 2) 缓存生效：第二次不再请求
        before = calls["youdao"]
        again = tr.translate("A performance mod for Minecraft")
        ok("命中缓存", again == out and calls["youdao"] == before, str(calls))
        ok("缓存写盘", os.path.isfile(cache))
        data = json.load(open(cache, encoding="utf-8"))
        ok("缓存内容可复用", any(v == out for v in data.values()))

        # 3) 新实例读回缓存
        tr2 = T.Translator(cache, backend="auto")
        ok("重启后仍命中", tr2.translate("A performance mod for Minecraft") == out)

        # 4) 后端失败自动降级
        T._FUNCS["youdao"] = bad_youdao
        tr3 = T.Translator("", backend="auto")
        out3 = tr3.translate("Shader pack with bloom effect")
        ok("有道失败降级到 MyMemory", out3.startswith("【MM】"), out3)

        # 5) 全部失败：返回空串并记录原因
        T._FUNCS["mymemory"] = bad_youdao
        tr4 = T.Translator("", backend="auto")
        out4 = tr4.translate("Some description text")
        ok("全失败返回空", out4 == "", out4)
        ok("记录了失败原因", "youdao" in tr4.last_error and "mymemory" in tr4.last_error,
           tr4.last_error)

        # 6) 指定单一后端
        T._FUNCS.update({"youdao": fake_youdao, "mymemory": fake_mymemory})
        tr5 = T.Translator("", backend="mymemory")
        ok("指定后端", tr5.translate("Another description here").startswith("【MM】"))

        # 7) off 模式
        tr6 = T.Translator("", backend="off")
        ok("关闭模式不翻译", tr6.translate("Another description here") == "")

        # 8) 批量：保持顺序、跳过中文
        tr7 = T.Translator(os.path.join(tmp, "c2.json"), backend="auto")
        texts = ["First english text", "中文简介", "Second english text"]
        res = tr7.translate_many(texts)
        ok("批量长度一致", len(res) == 3, str(res))
        ok("批量保持顺序", res[0].startswith("【有道】") and res[2].startswith("【有道】"), str(res))
        ok("批量跳过中文", res[1] == "")

        # 9) 长文本截断
        tr8 = T.Translator("", backend="auto")
        long_text = "x" * 2000
        out8 = tr8.translate(long_text)
        ok("长文本不崩", isinstance(out8, str))

        # 10) 坏缓存文件
        broken = os.path.join(tmp, "broken.json")
        open(broken, "w").write("{not json")
        tr9 = T.Translator(broken, backend="auto")
        ok("坏缓存不影响启动", tr9.translate("Third english text").startswith("【有道】"))
    finally:
        T._FUNCS.clear()
        T._FUNCS.update(originals)
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{PASS}/{PASS + FAIL} 项通过")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
