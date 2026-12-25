#!/usr/bin/env python3
"""《链路101》第 13 章：链路质量 LQ 与平均余量的关系（衰落模型）。

LQ = 最近一段时间里成功收到的包所占的百分比。在衰落信道中，即使平均接收功率
高于灵敏度，也会有一部分包落进深衰落而丢失。本脚本计算 LQ 与“平均余量”的关系。

用法：
    python3 lq_model.py table [--k 0 6 10]
        列出不同莱斯因子 K（dB；K=-inf 即瑞利）下，LQ 为 99%、90%、70%、50% 时的平均余量
    python3 lq_model.py plot
        画出 LQ 随平均余量变化的曲线
    python3 lq_model.py failsafe --speed 15 --timeout 1.0
        失控保护触发前，无人机沿原方向飞出的距离

MIT License
"""
import argparse
import math

import numpy as np


def rician_power_samples(k_db, n, rng):
    """单位平均功率的莱斯衰落功率样本；k_db=None 表示瑞利。"""
    if k_db is None:
        k = 0.0
    else:
        k = 10 ** (k_db / 10)
    los = math.sqrt(k / (k + 1))
    sig = math.sqrt(1 / (2 * (k + 1)))
    h = los + sig * (rng.normal(size=n) + 1j * rng.normal(size=n))
    return np.abs(h) ** 2


def lq_curve(k_db, margins, n=200000, seed=1):
    p = rician_power_samples(k_db, n, np.random.default_rng(seed))
    p_db = 10 * np.log10(p)
    # 某一包能收到 ⇔ 瞬时功率高于灵敏度 ⇔ 平均余量 + 衰落(dB) > 0
    return np.array([np.mean(m + p_db > 0) for m in margins])


def margin_for_lq(k_db, target):
    m = np.linspace(-10, 40, 2001)
    lq = lq_curve(k_db, m)
    i = np.argmax(lq >= target)
    return m[i]


def label(k):
    return "Rayleigh (no LOS)" if k is None else f"Rician K = {k:g} dB"


def cmd_table(a):
    ks = [None] + a.k
    print(f"{'信道':<20}" + "".join(f"{'LQ ' + str(int(t * 100)) + '%':>10}" for t in a.targets))
    for k in ks:
        row = "".join(f"{margin_for_lq(k, t):>8.1f} dB" for t in a.targets)
        print(f"{('瑞利（无直射）' if k is None else f'莱斯 K={k:g} dB'):<18}{row}")
    print("表中数值为达到该 LQ 所需的平均余量（平均接收功率 − 灵敏度）。")


def cmd_plot(a):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    m = np.linspace(-6, 30, 361)
    fig, ax = plt.subplots(figsize=(9, 5), layout="constrained")
    for k in (None, 6, 10, 20):
        ax.plot(m, 100 * lq_curve(k, m), label=label(k))
    for y in (90, 50):
        ax.axhline(y, color="0.6", ls=":", lw=0.8)
    ax.set_xlabel("average margin = mean RSSI - sensitivity (dB)")
    ax.set_ylabel("link quality LQ (%)")
    ax.set_title("LQ stays near 100% until the margin is nearly gone, then collapses")
    ax.grid(alpha=0.3)
    ax.legend(loc="lower right")
    ax.set_ylim(0, 102)
    out = a.output or "lq_vs_margin.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_failsafe(a):
    d = a.speed * a.timeout
    print(f"速度 {a.speed:g} m/s，失控保护等待 {a.timeout:g} s：触发前沿原方向飞出约 {d:.0f} m")
    print(f"若保护动作是“保持最后舵量”，飞机将继续按最后指令飞行，直到电量耗尽或撞上障碍物。")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("table")
    p.add_argument("--k", type=float, nargs="+", default=[6, 10, 20])
    p.add_argument("--targets", type=float, nargs="+", default=[0.99, 0.9, 0.7, 0.5])
    p = sub.add_parser("plot")
    p.add_argument("-o", "--output")
    p = sub.add_parser("failsafe")
    p.add_argument("--speed", type=float, default=15)
    p.add_argument("--timeout", type=float, default=1.0)
    a = ap.parse_args()
    {"table": cmd_table, "plot": cmd_plot, "failsafe": cmd_failsafe}[a.cmd](a)


if __name__ == "__main__":
    main()
