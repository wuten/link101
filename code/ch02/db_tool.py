#!/usr/bin/env python3
"""《链路101》第 2 章：dB 速算卡生成器与 30 秒挑战。

用法：
    python3 db_tool.py card [-o db_card.pdf]   生成可打印的速算卡（A4，两页：正面/背面）
    python3 db_tool.py quiz [-n 10] [--seed S]  随机出题练习心算

MIT License
"""
import argparse
import math
import random
import sys
import time

# ---------------------------------------------------------------- 换算工具

PREFIX = [(1, "W"), (1e-3, "mW"), (1e-6, "μW"), (1e-9, "nW"), (1e-12, "pW"), (1e-15, "fW")]


def dbm_to_w(dbm):
    return 1e-3 * 10 ** (dbm / 10)


def w_to_dbm(w):
    return 10 * math.log10(w / 1e-3)


def fmt_w(w):
    """把瓦特写成带合适前缀的字符串，如 0.5 W -> '500 mW'。"""
    for scale, unit in PREFIX:
        if w >= scale * 0.9999:
            v = w / scale
            return f"{v:.3g} {unit}"
    return f"{w / 1e-15:.3g} fW"


def add_dbm(*vals):
    return w_to_dbm(sum(dbm_to_w(v) for v in vals))


# ---------------------------------------------------------------- 速算卡

RULES = [
    "R2.1  +3 dB ≈ ×2，+10 dB = ×10",
    "R2.2  拆成 10 和 3：7 dB ≈ ×5，13 dB ≈ ×20",
    "      1 dB ≈ ×1.25，2 dB ≈ ×1.6",
    "R2.3  0 dBm = 1 mW，30 dBm = 1 W；每 −30 dB ×1/1000",
    "R2.4  相等相加 +3 dB；相差 ≥10 dB 时 +0.4 dB 可忽略",
    "R2.5  电压/场强用 20 lg：电压翻倍 +6 dB",
    "R2.6  dBi = dBd + 2.15",
]

RATIO_ROWS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 20, 30, 40, 50, 60]

RULER = [
    (27, "启航-1 地面遥控发射（原方案，27 dBm）"),
    (20, "启航-1 机载遥控发射（20 dBm）"),
    (0, ""),
    (-30, ""),
    (-60, "近距离收到的遥控信号"),
    (-90, "图传低码率灵敏度"),
    (-110, "启航-1 遥控灵敏度"),
    (-130, "地面收到的卫星导航信号"),
]


def _setup_font(plt):
    """尽量选一个能显示中文的字体。"""
    from matplotlib import font_manager
    wanted = ["Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "WenQuanYi Micro Hei",
              "Microsoft YaHei", "SimHei", "PingFang SC", "Heiti SC"]
    have = {f.name for f in font_manager.fontManager.ttflist}
    for name in wanted:
        if name in have:
            plt.rcParams["font.sans-serif"] = [name, "DejaVu Sans"]
            break
    else:
        print("提示：未找到中文字体，卡片上的中文可能显示为方框。"
              "可安装 Noto Sans CJK 后重试。", file=sys.stderr)
    plt.rcParams["axes.unicode_minus"] = False


def make_card(path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.patches import Rectangle

    _setup_font(plt)
    a4 = (8.27, 11.69)
    # 卡片尺寸 171.2 × 108 mm（银行卡的 2 倍），明信片大小
    cw, ch = 171.2 / 25.4, 108 / 25.4
    x0, y0 = (a4[0] - cw) / 2, a4[1] - ch - 1.0

    def frame(fig, title):
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, a4[0])
        ax.set_ylim(0, a4[1])
        ax.axis("off")
        ax.add_patch(Rectangle((x0, y0), cw, ch, fill=False, ls="--", lw=0.8))
        ax.text(x0, y0 - 0.25, "沿虚线裁下 · 《链路101》第 2 章 · CC BY-NC-ND 4.0",
                fontsize=7, color="0.4", va="top")
        ax.text(x0 + 0.15, y0 + ch - 0.2, title, fontsize=12, weight="bold", va="top")
        return ax

    with PdfPages(path) as pdf:
        # 正面：倍数表 + 法则
        fig = plt.figure(figsize=a4)
        ax = frame(fig, "dB 速算卡")
        tx, ty = x0 + 0.2, y0 + ch - 0.6
        ax.text(tx, ty, "dB     功率倍数", fontsize=8.5, weight="bold", va="top", family="monospace")
        for i, d in enumerate(RATIO_ROWS):
            r = 10 ** (d / 10)
            s = f"{r:.3g}" if r < 1000 else f"{r:,.0f}"
            ax.text(tx, ty - 0.2 * (i + 1), f"{d:>3}   ×{s}", fontsize=8, va="top", family="monospace")
        rx = x0 + 2.0
        for i, rule in enumerate(RULES):
            ax.text(rx, ty - 0.33 * i, rule, fontsize=8.5, va="top")
        ax.text(rx, y0 + 0.3, "负的 dB 取倒数：−3 dB ≈ ×1/2，−10 dB = ×1/10", fontsize=8, color="0.3")
        pdf.savefig(fig)
        plt.close(fig)

        # 背面：功率尺
        fig = plt.figure(figsize=a4)
        ax = frame(fig, "功率尺：dBm ↔ 瓦特")
        top, bot = y0 + ch - 0.6, y0 + 0.35
        lo, hi = -130, 30
        y = lambda d: bot + (d - lo) / (hi - lo) * (top - bot)
        lx = x0 + 1.3
        ax.plot([lx, lx], [bot, top], color="k", lw=1)
        for d in range(lo, hi + 1, 10):
            major = d % 30 == 0 or d == -130
            ax.plot([lx - (0.12 if major else 0.06), lx], [y(d)] * 2, color="k", lw=0.8)
            if major:
                ax.text(lx - 0.18, y(d), f"{d:d} dBm" if d <= 0 else f"+{d} dBm", fontsize=8, ha="right", va="center")
                ax.text(lx + 0.12, y(d), fmt_w(dbm_to_w(d)), fontsize=8, va="center")
        for d, note in RULER:
            if note:
                ax.annotate(note, (lx + 0.95, y(d)), (lx + 1.7, y(d)), fontsize=7.5, va="center",
                            arrowprops=dict(arrowstyle="-", lw=0.5, color="0.5"))
        ax.text(x0 + cw - 0.2, bot, "每往下 30 dB，功率 ×1/1000", fontsize=8, ha="right", color="0.3")
        pdf.savefig(fig)
        plt.close(fig)
    print(f"已生成 {path}（第 1 页正面，第 2 页背面）")


# ---------------------------------------------------------------- 出题

def q_db_to_ratio(rng):
    d = rng.choice([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 16, 17, 20, 23, 26, 27, 30, 33, 40])
    if rng.random() < 0.3:
        d = -d
    return f"{d:+d} dB 是多少倍？", 10 ** (d / 10), "ratio", "倍"


def q_ratio_to_db(rng):
    r = rng.choice([2, 4, 5, 8, 10, 20, 50, 100, 200, 500, 1000, 0.5, 0.25, 0.1, 0.01])
    return f"功率变为原来的 {r:g} 倍，是多少 dB？", 10 * math.log10(r), "db", "dB"


def q_dbm_to_w(rng):
    d = rng.choice([-120, -110, -97, -90, -80, -60, -33, -30, -20, -10, 0, 7, 10, 13, 17, 20, 23, 27, 30, 33, 37])
    return f"{d} dBm 是多少功率？（答案写成 毫瓦 数值，如 0.001 或 500）", dbm_to_w(d) * 1e3, "ratio", "mW"


def q_w_to_dbm(rng):
    mw = rng.choice([1e-9, 1e-6, 1e-3, 0.01, 0.5, 1, 2, 5, 25, 50, 100, 200, 250, 500, 1000, 2000, 4000])
    return f"{fmt_w(mw * 1e-3)} 是多少 dBm？", w_to_dbm(mw * 1e-3), "db", "dBm"


def q_add(rng):
    a = rng.choice([-110, -100, -95, -90, -80])
    b = a - rng.choice([0, 0, 1, 3, 6, 10, 15])
    return f"{a} dBm 与 {b} dBm 两个功率相加，总功率约为多少 dBm？", add_dbm(a, b), "db", "dBm"


def q_chain(rng):
    p = rng.choice([20, 23, 27, 30])
    loss1 = rng.choice([1, 2, 3])
    g = rng.choice([2, 3, 6, 10])
    return (f"发射 {p} dBm，馈线损耗 {loss1} dB，天线增益 {g} dBi，EIRP 是多少 dBm？",
            p - loss1 + g, "db", "dBm")


GENERATORS = [q_db_to_ratio, q_ratio_to_db, q_dbm_to_w, q_w_to_dbm, q_add, q_chain]


def check(answer, truth, kind):
    """dB 类答案误差 ≤1 dB 算对；倍数/功率类相对误差 ≤25% 算对。"""
    if kind == "db":
        return abs(answer - truth) <= 1.0
    return truth != 0 and abs(answer - truth) / abs(truth) <= 0.25


def quiz(n, seed, limit=30):
    rng = random.Random(seed)
    score = 0
    for i in range(1, n + 1):
        text, truth, kind, unit = rng.choice(GENERATORS)(rng)
        print(f"\n[{i}/{n}] {text}")
        t0 = time.monotonic()
        try:
            raw = input("> ").strip()
        except EOFError:
            print()
            break
        used = time.monotonic() - t0
        try:
            ans = float(raw)
            ok = check(ans, truth, kind)
        except ValueError:
            ok = False
        if used > limit:
            ok = False
            print(f"超时（{used:.0f} 秒）。", end=" ")
        score += ok
        print(("✓ 正确。" if ok else "✗ 不对。") + f" 参考答案 {truth:.3g} {unit}")
    print(f"\n得分 {score}/{n}。" + ("全对，继续保持！" if score == n else "多练几轮，目标是连续三次全对。"))
    return score


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("card", help="生成速算卡 PDF")
    c.add_argument("-o", "--output", default="db_card.pdf")
    q = sub.add_parser("quiz", help="30 秒心算挑战")
    q.add_argument("-n", type=int, default=10)
    q.add_argument("--seed", type=int, default=None)
    q.add_argument("--limit", type=float, default=30, help="每题时限（秒）")
    args = ap.parse_args()
    if args.cmd == "card":
        make_card(args.output)
    else:
        quiz(args.n, args.seed, args.limit)


if __name__ == "__main__":
    main()
