#!/usr/bin/env python3
"""生成字符图专用字体（一般不用重跑；正文出现新的生僻字时才需要）。
用法：python3 tools/make_font.py sarasa-mono-sc-regular.ttf [额外 .md 文件 ...]
依赖：pip install fonttools brotli
处理：取书稿用到的字符做子集；把箭头、圆点等字形改为半宽，与书中字符图的排版约定一致。"""
import glob, os, sys
from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.boundsPen import BoundsPen

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HALF = "▲▼◀▶●←→↑⌒■▒⋮▁"
files = [f for f in glob.glob(ROOT + "/**/*.md", recursive=True) if "node_modules" not in f] + sys.argv[2:]
chars = set(map(chr, range(32, 127))) | {c for f in files for c in open(f, encoding="utf-8").read() if ord(c) > 126}
font = TTFont(sys.argv[1])
opt = subset.Options(); opt.layout_features = []; opt.flavor = "woff2"; opt.hinting = False
s = subset.Subsetter(opt); s.populate(text="".join(chars | set(HALF))); s.subset(font)
gs, cmap, glyf, hmtx = font.getGlyphSet(), font.getBestCmap(), font["glyf"], font["hmtx"]


def redraw(src, flip=False):
    b = BoundsPen(gs); gs[src].draw(b); x0, y0, x1, y1 = b.bounds
    k = min(1, 460 / (x1 - x0)); ky = 1 if src == cmap[ord("⌒")] else max(k, 0.6)
    cy = (y0 + y1) / 2; sy = -ky if flip else ky
    rec = DecomposingRecordingPen(gs); gs[src].draw(rec)
    pen = TTGlyphPen(None); rec.replay(TransformPen(pen, (k, 0, 0, sy, 250 - k * (x0 + x1) / 2, cy - sy * cy)))
    return pen.glyph()


new = {cmap[ord(c)]: redraw(cmap[ord(c)]) for c in HALF}
smile = redraw(cmap[ord("⌒")], flip=True)
order = font.getGlyphOrder() + ["smile.half"]; font.setGlyphOrder(order)
for n, g in {**new, "smile.half": smile}.items():
    glyf[n] = g; g.recalcBounds(glyf); hmtx[n] = (500, g.xMin)
if "vmtx" in font: del font["vmtx"], font["vhea"]
for t in font["cmap"].tables:
    if t.isUnicode(): t.cmap[ord("⌣")] = "smile.half"
font.flavor = "woff2"
out = os.path.join(ROOT, "public/fonts/link-mono.woff2"); font.save(out)
print(len(chars), "个字符,", os.path.getsize(out) // 1024, "KB")
