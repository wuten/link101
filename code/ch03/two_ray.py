#!/usr/bin/env python3
"""《链路101》第 3 章：自由空间损耗、菲涅尔区与两径模型。

用法：
    python3 two_ray.py curve   [-f 840] [--h1 1.5] [--h2 100] [--gamma -1] [--dmax 20]
        画出路径损耗随距离的变化：自由空间 vs 两径模型（可叠加多个地面天线高度）
    python3 two_ray.py map     [-f 840] [--h1 1.5] [--gamma -1] [--dmax 10] [--hmax 300]
        画出“高度-距离”平面上两径模型相对自由空间的增减（dB），看清干涉花瓣
    python3 two_ray.py point   -f 840 -d 5 --h1 1.5 --h2 100
        打印单点的自由空间损耗、两径损耗、断点距离、菲涅尔区半径

约定：f 单位 MHz，距离 km，高度 m。gamma 为地面反射系数，
平静水面掠射时接近 -1；粗糙地面幅度更小，可取 -0.3～-0.7。

MIT License
"""
import argparse
import math

import numpy as np

C = 299_792_458.0


def fspl_db(f_mhz, d_km):
    """自由空间路径损耗（dB），各向同性天线之间。"""
    return 32.45 + 20 * np.log10(f_mhz) + 20 * np.log10(d_km)


def two_ray_db(f_mhz, d_km, h1, h2, gamma=-1.0):
    """平坦地面两径模型的路径损耗（dB）。

    直射波与地面反射波相加。为突出原理，忽略两条路径的天线增益差异，
    反射系数取常数。返回值可直接与 fspl_db 比较。
    """
    lam = C / (f_mhz * 1e6)
    d = np.asarray(d_km, dtype=float) * 1e3
    r_dir = np.sqrt(d ** 2 + (h2 - h1) ** 2)
    r_ref = np.sqrt(d ** 2 + (h2 + h1) ** 2)
    k = 2 * np.pi / lam
    field = np.exp(-1j * k * r_dir) / r_dir + gamma * np.exp(-1j * k * r_ref) / r_ref
    gain = (lam / (4 * np.pi)) ** 2 * np.abs(field) ** 2
    return -10 * np.log10(gain)


def breakpoint_km(f_mhz, h1, h2):
    """两径模型最后一个峰值所在距离 d_c = 4·h1·h2/λ（km）。"""
    lam = C / (f_mhz * 1e6)
    return 4 * h1 * h2 / lam / 1e3


def fresnel_r1_m(f_mhz, d_km, frac=0.5):
    """第一菲涅尔区半径（m），frac 为观察点在路径上的位置（0.5 为中点）。"""
    lam = C / (f_mhz * 1e6)
    d = d_km * 1e3
    d1, d2 = d * frac, d * (1 - frac)
    return math.sqrt(lam * d1 * d2 / d)


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def cmd_curve(a):
    plt = _plt()
    d = np.linspace(0.05, a.dmax, 4000)
    fig, ax = plt.subplots(figsize=(10, 5.5), layout="constrained")
    ax.plot(d, fspl_db(a.f, d), "k--", lw=1.2, label="free space")
    for h1 in a.h1:
        pl = two_ray_db(a.f, d, h1, a.h2, a.gamma)
        dc = breakpoint_km(a.f, h1, a.h2)
        line, = ax.plot(d, pl, lw=0.9, label=f"two-ray, h1={h1:g} m (d_c={dc:.1f} km)")
        if dc < a.dmax:
            ax.axvline(dc, color=line.get_color(), lw=0.6, ls=":")
    ax.invert_yaxis()
    ax.set_xlabel("distance (km)")
    ax.set_ylabel("path loss (dB)")
    ax.set_title(f"{a.f:g} MHz, drone at h2={a.h2:g} m, ground reflection gamma={a.gamma:g}")
    ax.grid(alpha=0.3)
    ax.legend(loc="lower left")
    out = a.output or f"two_ray_curve_{a.f:g}MHz.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_map(a):
    plt = _plt()
    d = np.linspace(0.05, a.dmax, 900)
    h = np.linspace(1, a.hmax, 600)
    D, H = np.meshgrid(d, h)
    delta = fspl_db(a.f, D) - two_ray_db(a.f, D, a.h1, H, a.gamma)  # 正值 = 比自由空间好
    fig, ax = plt.subplots(figsize=(10, 5.5), layout="constrained")
    im = ax.pcolormesh(D, H, delta, cmap="RdBu", vmin=-20, vmax=20, shading="auto")
    fig.colorbar(im, ax=ax, label="relative to free space (dB)")
    ax.set_xlabel("distance (km)")
    ax.set_ylabel("drone height h2 (m)")
    ax.set_title(f"{a.f:g} MHz, ground antenna h1={a.h1:g} m, gamma={a.gamma:g}")
    out = a.output or f"two_ray_map_{a.f:g}MHz_h1_{a.h1:g}m.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_point(a):
    fs = float(fspl_db(a.f, a.d))
    for h1 in a.h1:
        tr = float(two_ray_db(a.f, a.d, h1, a.h2, a.gamma))
        print(f"f={a.f:g} MHz  d={a.d:g} km  h1={h1:g} m  h2={a.h2:g} m  gamma={a.gamma:g}")
        print(f"  自由空间损耗     {fs:7.1f} dB")
        print(f"  两径模型损耗     {tr:7.1f} dB  （相对自由空间 {fs - tr:+.1f} dB）")
        print(f"  断点距离 d_c     {breakpoint_km(a.f, h1, a.h2):7.2f} km")
    print(f"  第一菲涅尔区中点半径 {fresnel_r1_m(a.f, a.d):.1f} m，60% 净空 {0.6 * fresnel_r1_m(a.f, a.d):.1f} m")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("curve", "map", "point"):
        p = sub.add_parser(name)
        p.add_argument("-f", type=float, default=840, help="频率 MHz")
        p.add_argument("--h2", type=float, default=100, help="无人机高度 m")
        p.add_argument("--gamma", type=float, default=-1.0, help="地面反射系数")
        p.add_argument("-o", "--output")
        if name == "map":
            p.add_argument("--h1", type=float, default=1.5, help="地面天线高度 m")
            p.add_argument("--hmax", type=float, default=300)
            p.add_argument("--dmax", type=float, default=10)
        else:
            p.add_argument("--h1", type=float, nargs="+", default=[1.5], help="地面天线高度 m，可给多个")
            p.add_argument("--dmax", type=float, default=20)
            p.add_argument("-d", type=float, default=5, help="距离 km（point 用）")
    a = ap.parse_args()
    {"curve": cmd_curve, "map": cmd_map, "point": cmd_point}[a.cmd](a)


if __name__ == "__main__":
    main()
