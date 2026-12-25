#!/usr/bin/env python3
"""《链路101》第 5 章：天线方向图、头顶盲区、极化失配与驻波比。

用法：
    python3 antenna.py pattern                 画出偶极子与高增益共线全向天线的俯仰方向图
    python3 antenna.py overhead [-f 840] [--alt 120] [--hg 1.5] [--dmax 3000]
        无人机在固定高度从地面站头顶飞过，比较两种地面天线的接收功率
    python3 antenna.py pol 0 30 45 60 90       线极化夹角对应的极化失配损耗
    python3 antenna.py vswr 1.2 1.5 2 3 5      驻波比对应的反射系数、回波损耗与失配损耗
    python3 antenna.py s1p file.s1p [--band 840.5 845]
        读取 NanoVNA 导出的 Touchstone 文件，画驻波比与回波损耗曲线

天线模型：竖直放置的半波偶极子；“共线天线”为 N 个半波偶极子同相竖直排列
（间距 0.75λ），方向性由数值积分归一化得到，用于说明原理，不代表某款产品。

MIT License
"""
import argparse
import math

import numpy as np

C = 299_792_458.0


# ---------------------------------------------------------------- 方向图

def dipole_field(theta):
    """半波偶极子的场方向图，theta 为与天线轴线的夹角（rad）。"""
    s = np.sin(theta)
    with np.errstate(divide="ignore", invalid="ignore"):
        e = np.cos(np.pi / 2 * np.cos(theta)) / s
    return np.where(np.abs(s) < 1e-9, 0.0, e)


def collinear_field(theta, n=4, spacing=0.75):
    """n 元同相共线阵（竖直）的场方向图，spacing 为单元间距（波长）。"""
    psi = 2 * np.pi * spacing * np.cos(theta)
    af = np.abs(np.sum([np.exp(1j * k * psi) for k in range(n)], axis=0)) / n
    return dipole_field(theta) * af


def directivity_dbi(field_fn, **kw):
    """对旋转对称的方向图做数值积分，求最大方向性（dBi）。"""
    th = np.linspace(1e-6, np.pi - 1e-6, 20001)
    p = field_fn(th, **kw) ** 2
    integral = np.trapezoid(p * np.sin(th), th) * 2 * np.pi
    return 10 * math.log10(4 * np.pi * p.max() / integral)


def gain_at_elev_dbi(field_fn, elev_rad, **kw):
    """仰角（相对水平面）方向上的增益（dBi）。竖直天线：theta = 90° − 仰角。"""
    d = directivity_dbi(field_fn, **kw)
    th = np.pi / 2 - np.asarray(elev_rad)
    e = np.abs(field_fn(th, **kw))
    th0 = np.linspace(1e-6, np.pi - 1e-6, 20001)
    emax = np.abs(field_fn(th0, **kw)).max()
    with np.errstate(divide="ignore"):
        return d + 20 * np.log10(np.maximum(e / emax, 1e-6))


def beamwidth_deg(field_fn, **kw):
    """俯仰面半功率波束宽度（度）。"""
    th = np.linspace(1e-6, np.pi - 1e-6, 200001)
    p = field_fn(th, **kw) ** 2
    p /= p.max()
    above = th[p >= 0.5]
    return math.degrees(above.max() - above.min())


def fspl_db(f_mhz, d_m):
    return 32.45 + 20 * np.log10(f_mhz) + 20 * np.log10(np.asarray(d_m) / 1e3)


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def cmd_pattern(a):
    plt = _plt()
    elev = np.linspace(-np.pi / 2, np.pi / 2, 721)
    fig = plt.figure(figsize=(9, 5), layout="constrained")
    ax = fig.add_subplot(111, projection="polar")
    for fn, kw, name in ((dipole_field, {}, "half-wave dipole"),
                         (collinear_field, {"n": a.n}, f"{a.n}-element collinear")):
        g = gain_at_elev_dbi(fn, elev, **kw)
        d = directivity_dbi(fn, **kw)
        bw = beamwidth_deg(fn, **kw)
        r = np.clip(g, -20, None) + 20
        ax.plot(elev, r, label=f"{name}: {d:.1f} dBi, beamwidth {bw:.0f}°")
        print(f"{name:<22} 方向性 {d:5.2f} dBi，俯仰面半功率波束宽度 {bw:5.1f}°")
    ax.set_thetamin(-90)
    ax.set_thetamax(90)
    ax.set_rlim(0, 32)
    ax.set_rticks([0, 10, 20, 30])
    ax.set_yticklabels(["-20", "-10", "0", "+10 dBi"], fontsize=8)
    ax.set_rlabel_position(-80)
    ax.set_title("elevation pattern (vertical antenna, 0° = horizon, 90° = overhead)")
    ax.legend(loc="center left", bbox_to_anchor=(1.0, 0.5), fontsize=9)
    out = a.output or "antenna_pattern.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_overhead(a):
    plt = _plt()
    x = np.linspace(10, a.dmax, 3000)
    dh = a.alt - a.hg
    r = np.hypot(x, dh)
    elev = np.arctan2(dh, x)
    g_air = gain_at_elev_dbi(dipole_field, -elev) + 0  # 机载竖直偶极子向下看
    pt = a.ptx - a.loss + 0  # 发射端（地面）功率减馈线
    fig, ax = plt.subplots(figsize=(10, 5), layout="constrained")
    for fn, kw, name in ((dipole_field, {}, "ground: dipole"),
                         (collinear_field, {"n": a.n}, f"ground: {a.n}-element collinear")):
        g_gnd = gain_at_elev_dbi(fn, elev, **kw)
        pr = pt + g_gnd - fspl_db(a.f, r) + g_air - a.loss
        ax.plot(x, pr, label=name)
        for xx in (200, 500, 1000, a.dmax):
            i = np.argmin(np.abs(x - xx))
            print(f"{name:<28} 水平 {xx:>5.0f} m（仰角 {math.degrees(elev[i]):4.1f}°）："
                  f"地面天线 {g_gnd[i]:+5.1f} dBi，接收 {pr[i]:6.1f} dBm")
    ax.axhline(a.sens, color="r", ls=":", lw=0.8)
    ax.text(x[-1], a.sens + 1, f"sensitivity {a.sens:g} dBm", color="r", ha="right")
    ax.set_xlabel("horizontal distance from ground station (m)")
    ax.set_ylabel("received power at drone (dBm)")
    ax.set_title(f"{a.f:g} MHz uplink, drone at {a.alt:g} m, ground antenna at {a.hg:g} m")
    ax.grid(alpha=0.3)
    ax.legend()
    out = a.output or "overhead.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_pol(a):
    for deg in a.angles:
        c = abs(math.cos(math.radians(deg)))
        loss = float("inf") if c < 1e-9 else -20 * math.log10(c)
        s = "理论上无穷大（实际约 20～30 dB）" if math.isinf(loss) else f"{loss:.2f} dB"
        print(f"夹角 {deg:>4g}°：极化失配损耗 {s}")


def vswr_table(v):
    g = (v - 1) / (v + 1)
    rl = -20 * math.log10(g) if g > 0 else float("inf")
    ml = -10 * math.log10(1 - g * g)
    return g, rl, ml


def cmd_vswr(a):
    print(f"{'驻波比':>6}{'|Γ|':>8}{'回波损耗':>10}{'失配损耗':>10}{'反射功率':>10}")
    for v in a.values:
        g, rl, ml = vswr_table(v)
        print(f"{v:>8.2f}{g:>8.3f}{rl:>9.1f} dB{ml:>8.2f} dB{g * g * 100:>8.1f} %")


def read_s1p(path):
    """读取 Touchstone .s1p（支持 RI / MA / DB 格式，频率单位 Hz/kHz/MHz/GHz）。"""
    unit, fmt = 1e9, "MA"
    scale = {"HZ": 1, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9}
    f, s = [], []
    for line in open(path):
        line = line.split("!")[0].strip()
        if not line:
            continue
        if line.startswith("#"):
            tok = line[1:].upper().split()
            for t in tok:
                if t in scale:
                    unit = scale[t]
                if t in ("RI", "MA", "DB"):
                    fmt = t
            continue
        v = [float(x) for x in line.split()[:3]]
        f.append(v[0] * unit)
        if fmt == "RI":
            s.append(complex(v[1], v[2]))
        elif fmt == "MA":
            s.append(v[1] * np.exp(1j * math.radians(v[2])))
        else:
            s.append(10 ** (v[1] / 20) * np.exp(1j * math.radians(v[2])))
    return np.array(f), np.array(s)


def cmd_s1p(a):
    plt = _plt()
    f, s = read_s1p(a.file)
    g = np.clip(np.abs(s), 1e-6, 0.999)
    vswr = (1 + g) / (1 - g)
    rl = -20 * np.log10(g)
    i = np.argmin(vswr)
    print(f"谐振点 {f[i] / 1e6:.1f} MHz，驻波比 {vswr[i]:.2f}，回波损耗 {rl[i]:.1f} dB")
    fig, ax = plt.subplots(2, 1, figsize=(9, 6), sharex=True, layout="constrained")
    ax[0].plot(f / 1e6, vswr)
    ax[0].set_ylim(1, 6)
    ax[0].set_ylabel("VSWR")
    ax[1].plot(f / 1e6, rl)
    ax[1].invert_yaxis()
    ax[1].set_ylabel("return loss (dB)")
    ax[1].set_xlabel("frequency (MHz)")
    if a.band:
        lo, hi = a.band
        m = (f >= lo * 1e6) & (f <= hi * 1e6)
        if m.any():
            print(f"{lo:g}–{hi:g} MHz 内最大驻波比 {vswr[m].max():.2f}，"
                  f"最大失配损耗 {-10 * math.log10(1 - g[m].max() ** 2):.2f} dB")
        for axx in ax:
            axx.axvspan(lo, hi, color="C2", alpha=0.15)
    for axx in ax:
        axx.grid(alpha=0.3)
    out = a.output or a.file.rsplit(".", 1)[0] + ".png"
    fig.savefig(out, dpi=120)
    print("->", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pattern")
    p.add_argument("-n", type=int, default=4)
    p.add_argument("-o", "--output")
    p = sub.add_parser("overhead")
    p.add_argument("-f", type=float, default=840)
    p.add_argument("--alt", type=float, default=120)
    p.add_argument("--hg", type=float, default=1.5)
    p.add_argument("--dmax", type=float, default=3000)
    p.add_argument("--ptx", type=float, default=27, help="地面发射功率 dBm")
    p.add_argument("--loss", type=float, default=1, help="每端馈线损耗 dB")
    p.add_argument("--sens", type=float, default=-110)
    p.add_argument("-n", type=int, default=4)
    p.add_argument("-o", "--output")
    p = sub.add_parser("pol")
    p.add_argument("angles", type=float, nargs="+")
    p = sub.add_parser("vswr")
    p.add_argument("values", type=float, nargs="+")
    p = sub.add_parser("s1p")
    p.add_argument("file")
    p.add_argument("--band", type=float, nargs=2)
    p.add_argument("-o", "--output")
    a = ap.parse_args()
    {"pattern": cmd_pattern, "overhead": cmd_overhead, "pol": cmd_pol,
     "vswr": cmd_vswr, "s1p": cmd_s1p}[a.cmd](a)


if __name__ == "__main__":
    main()
