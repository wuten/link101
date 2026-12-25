#!/usr/bin/env python3
"""《链路101》第 4 章：视距、刃峰绕射、植被衰减与多径衰落。

用法：
    python3 obstacle.py horizon --h1 1.5 --h2 100          无线电视距与地球凸起
    python3 obstacle.py knife -f 840 --d1 200 --d2 300 --h1 1.5 --h2 30 --hob 20
                                                           单个障碍物（楼、山脊）的绕射损耗
    python3 obstacle.py foliage -f 2400 -d 50              穿过树林的附加损耗（经验模型）
    python3 obstacle.py fade [--seconds 10] [--speed 10] [-f 2400]
                                                           模拟瑞利衰落，统计深衰落出现的比例
    python3 obstacle.py jplot                              画出刃峰绕射损耗 J(ν) 曲线

约定：f 单位 MHz；h1/h2/hob 为离地高度（m）；d1/d2 为障碍物到两端的水平距离（m）。

MIT License
"""
import argparse
import math

import numpy as np

C = 299_792_458.0
K_EARTH_R = 4 / 3 * 6371e3  # 等效地球半径（标准大气，k = 4/3）


def horizon_km(h_m):
    """单端无线电视距（km），h 为天线离地高度（m）。约等于 4.12·√h。"""
    return math.sqrt(2 * K_EARTH_R * h_m) / 1e3


def bulge_m(d_km, frac=0.5):
    """路径上某点的地球凸起高度（m），frac=0.5 为中点。"""
    d = d_km * 1e3
    d1, d2 = d * frac, d * (1 - frac)
    return d1 * d2 / (2 * K_EARTH_R)


def knife_nu(f_mhz, d1, d2, h_clear):
    """菲涅尔-基尔霍夫绕射参数 ν。h_clear 为障碍物顶端高出视线的高度（m），低于视线为负。"""
    lam = C / (f_mhz * 1e6)
    return h_clear * math.sqrt(2 * (d1 + d2) / (lam * d1 * d2))


def knife_loss_db(nu):
    """单刃峰绕射损耗近似（ITU-R P.526），ν ≤ −0.78 时取 0。"""
    nu = np.asarray(nu, dtype=float)
    out = 6.9 + 20 * np.log10(np.sqrt((nu - 0.1) ** 2 + 1) + nu - 0.1)
    return np.where(nu > -0.78, out, 0.0)


def foliage_db(f_mhz, d_m):
    """Weissberger 经验模型：穿过 d 米茂密树冠的附加损耗（dB）。

    适用于 230 MHz～95 GHz、树叶茂密、路径穿过树冠的情况；误差较大，仅作量级估计。
    """
    f = f_mhz / 1e3
    if d_m <= 0:
        return 0.0
    if d_m <= 14:
        return 0.45 * f ** 0.284 * d_m
    return 1.33 * f ** 0.284 * min(d_m, 400) ** 0.588


def cmd_horizon(a):
    d1, d2 = horizon_km(a.h1), horizon_km(a.h2)
    print(f"地面天线 {a.h1:g} m 的视距 {d1:.1f} km；无人机 {a.h2:g} m 的视距 {d2:.1f} km")
    print(f"两者之间的最大视距约 {d1 + d2:.1f} km（标准大气 k=4/3）")
    for d in (5, 10, 20, 30, 50):
        print(f"  {d:>3} km 路径中点的地球凸起 {bulge_m(d):5.1f} m")


def cmd_knife(a):
    d = a.d1 + a.d2
    los = a.h1 + (a.h2 - a.h1) * a.d1 / d
    h = a.hob - los
    print(f"障碍物处视线高度 {los:.1f} m，障碍物顶端高出视线 {h:+.1f} m")
    for f in a.f:
        nu = knife_nu(f, a.d1, a.d2, h)
        lam = C / (f * 1e6)
        r1 = math.sqrt(lam * a.d1 * a.d2 / d)
        print(f"  {f:>6g} MHz：第一菲涅尔区半径 {r1:5.1f} m，ν = {nu:+.2f}，绕射损耗 {float(knife_loss_db(nu)):5.1f} dB")


def cmd_foliage(a):
    for f in a.f:
        print(f"  {f:>6g} MHz 穿过 {a.d:g} m 树冠：约 {foliage_db(f, a.d):.1f} dB")


def rayleigh_series(n, fd, fs, rng):
    """用正弦叠加法（Clarke 模型）产生瑞利衰落包络，均方值归一化为 1。"""
    m = 32
    t = np.arange(n) / fs
    theta = rng.uniform(0, 2 * np.pi, m)
    phi = rng.uniform(0, 2 * np.pi, m)
    psi = rng.uniform(0, 2 * np.pi, m)
    alpha = (2 * np.pi * np.arange(1, m + 1) - np.pi + theta) / (4 * m)
    i = np.sum(np.cos(2 * np.pi * fd * np.cos(alpha)[:, None] * t + phi[:, None]), axis=0)
    q = np.sum(np.cos(2 * np.pi * fd * np.sin(alpha)[:, None] * t + psi[:, None]), axis=0)
    env = i + 1j * q
    return t, env / np.sqrt(np.mean(np.abs(env) ** 2))


def cmd_fade(a):
    lam = C / (a.f * 1e6)
    fd = a.speed / lam
    fs = max(2000.0, 40 * fd)
    rng = np.random.default_rng(a.seed)
    t, env = rayleigh_series(int(a.seconds * fs), fd, fs, rng)
    p_db = 20 * np.log10(np.abs(env))
    print(f"{a.f:g} MHz，相对速度 {a.speed:g} m/s，最大多普勒 {fd:.0f} Hz")
    print("低于平均功率的时间比例（仿真 / 瑞利理论）：")
    for x in (3, 10, 20, 30):
        sim = np.mean(p_db < -x)
        theory = 1 - math.exp(-10 ** (-x / 10))
        print(f"  低于 −{x:>2} dB：{sim * 100:6.2f}% / {theory * 100:6.2f}%")
    if a.plot:
        plt = _plt()
        show = t < min(a.seconds, 1.0)
        fig, ax = plt.subplots(figsize=(10, 4), layout="constrained")
        ax.plot(t[show] * 1e3, p_db[show], lw=0.8)
        for x in (10, 20):
            ax.axhline(-x, color="r", lw=0.6, ls=":")
            ax.text(t[show][-1] * 1e3, -x + 0.8, f"-{x} dB", color="r", ha="right", fontsize=9)
        ax.set_xlabel("time (ms)")
        ax.set_ylabel("power relative to mean (dB)")
        ax.set_ylim(-40, 10)
        ax.set_title(f"Rayleigh fading, {a.f:g} MHz, {a.speed:g} m/s (fd = {fd:.0f} Hz)")
        ax.grid(alpha=0.3)
        out = a.output or f"rayleigh_{a.f:g}MHz.png"
        fig.savefig(out, dpi=120)
        print("->", out)


def cmd_jplot(a):
    plt = _plt()
    nu = np.linspace(-3, 5, 400)
    fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")
    ax.plot(nu, knife_loss_db(nu), lw=1.4)
    for x, label, ty, ha in ((-0.85, "60% clearance  ", 27, "right"), (0, "  grazing: 6 dB", 27, "left")):
        ax.axvline(x, color="0.5", lw=0.6, ls=":")
        ax.text(x, ty, label, fontsize=9, color="0.3", ha=ha)
    ax.plot([0], [6.0], "o", ms=4, color="C3")
    ax.set_xlabel("diffraction parameter ν  (negative = obstacle below line of sight)")
    ax.set_ylabel("extra loss (dB)")
    ax.set_ylim(-1, 30)
    ax.grid(alpha=0.3)
    out = a.output or "knife_edge_J.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("horizon")
    p.add_argument("--h1", type=float, default=1.5)
    p.add_argument("--h2", type=float, default=100)
    p = sub.add_parser("knife")
    p.add_argument("-f", type=float, nargs="+", default=[840, 2400, 5800])
    p.add_argument("--d1", type=float, required=True)
    p.add_argument("--d2", type=float, required=True)
    p.add_argument("--h1", type=float, default=1.5)
    p.add_argument("--h2", type=float, required=True)
    p.add_argument("--hob", type=float, required=True, help="障碍物顶端离地高度 m")
    p = sub.add_parser("foliage")
    p.add_argument("-f", type=float, nargs="+", default=[840, 2400, 5800])
    p.add_argument("-d", type=float, required=True, help="穿过树冠的长度 m")
    p = sub.add_parser("fade")
    p.add_argument("-f", type=float, default=2400)
    p.add_argument("--speed", type=float, default=10, help="相对速度 m/s")
    p.add_argument("--seconds", type=float, default=10)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--plot", action="store_true")
    p.add_argument("-o", "--output")
    p = sub.add_parser("jplot")
    p.add_argument("-o", "--output")
    a = ap.parse_args()
    {"horizon": cmd_horizon, "knife": cmd_knife, "foliage": cmd_foliage,
     "fade": cmd_fade, "jplot": cmd_jplot}[a.cmd](a)


if __name__ == "__main__":
    main()
