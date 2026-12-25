#!/usr/bin/env python3
"""全书交叉引用检查：R 编号、图、表、例是否都有定义；图片文件是否存在。
用法：python3 tools/check_refs.py [章号 ...]   （不给章号则检查全书）"""
import glob, os, re, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
files = sorted(glob.glob(os.path.join(ROOT, "part*", "ch*.md")) + glob.glob(os.path.join(ROOT, "appendix", "*.md"))
               + [os.path.join(ROOT, "qihang-1.md"), os.path.join(ROOT, "README.md")])
texts = {f: open(f, encoding="utf-8").read() for f in files}
rules = set(re.findall(r"^> \*\*(R\d+\.\d+) ", "\n".join(texts.values()), re.M))
defs = {"图": set(), "表": set(), "例": set()}
for t in texts.values():
    for k in defs:
        pat = {"图": r"^\s*\*图 (\d+-\d+)", "表": r"^\s*\*表 ([\dA-Z]+-\d+)", "例": r"^\*\*例 (\d+-\d+)"}[k]
        defs[k] |= set(re.findall(pat, t, re.M))
want = set(sys.argv[1:])
bad = 0
released = {m.lstrip("0") for m in re.findall(r"ch(\d+)\.md", " ".join(files))}
future = lambda x: x.split("-")[0].split(".")[0].lstrip("R").isdigit() and x.split("-")[0].split(".")[0].lstrip("R") not in released  # 尚未发布的章节不算错
for f, t in texts.items():
    m = re.search(r"ch(\d+)\.md$", f)
    if want and not (m and m.group(1).lstrip("0") in want):
        continue
    name = os.path.relpath(f, ROOT)
    for r in sorted(set(re.findall(r"R\d+\.\d+", t)) - rules):
        if future(r): continue
        print(f"{name}: 未定义的法则 {r}"); bad += 1
    for k in defs:
        for x in sorted(set(re.findall(k + r" ?([\dA-Z]+-\d+)", t)) - defs[k]):
            if future(x): continue
            print(f"{name}: 未定义的{k} {x}"); bad += 1
    for img in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", t):
        p = os.path.normpath(os.path.join(os.path.dirname(f), img))
        if not os.path.exists(p):
            print(f"{name}: 图片不存在 {img}"); bad += 1
    for path in re.findall(r"`(code/[^`\s]+)`", t):
        c = re.match(r"code/ch(\d+)/", path)
        if c and future(c.group(1).lstrip("0")): continue
        if not os.path.exists(os.path.join(ROOT, path)):
            print(f"{name}: 文件不存在 {path}"); bad += 1
print(f"法则 {len(rules)} 条；图 {len(defs['图'])}、表 {len(defs['表'])}、例 {len(defs['例'])}；问题 {bad} 处")
sys.exit(1 if bad else 0)
