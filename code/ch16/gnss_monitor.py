#!/usr/bin/env python3
"""《链路101》第 16 章：从 NMEA 语句读懂卫星导航链路。

GNSS 接收机通过串口输出 NMEA 语句：GSV 给出每颗卫星的仰角、方位角和载噪比（C/N0，dB-Hz），
GGA 给出定位状态和卫星数，GSA 给出精度因子（DOP）。

用法：
    python3 gnss_monitor.py live --port /dev/ttyUSB0 [--baud 9600] [--log nmea.txt]
        实时显示：可见卫星数、参与定位的卫星数、平均 C/N0、HDOP
    python3 gnss_monitor.py summary nmea.txt [--label 基线]
        汇总一段 NMEA 记录：各星座卫星数、C/N0 分布、DOP
    python3 gnss_monitor.py compare base.txt test.txt
        比较两段记录（如“图传关”与“图传开”），判断是整体抬高的噪声还是个别遮挡
    python3 gnss_monitor.py skyplot nmea.txt [-o sky.png]
        画天空图：每颗卫星的位置，颜色表示 C/N0
    python3 gnss_monitor.py bars a.txt b.txt [--labels 基线,测试]
        逐颗卫星比较几段记录的平均 C/N0
    python3 gnss_monitor.py demo
        生成三段合成 NMEA（基线 / 自干扰 / 南侧遮挡），用于练习（文件名带 synthetic）

MIT License
"""
import argparse
import math
import random
import statistics
from collections import defaultdict

TALKER = {"GP": "GPS", "GB": "BDS", "BD": "BDS", "GL": "GLONASS", "GA": "Galileo", "GQ": "QZSS"}


def checksum_ok(line):
    if not line.startswith("$") or "*" not in line:
        return False
    body, cs = line[1:].split("*", 1)
    c = 0
    for ch in body:
        c ^= ord(ch)
    try:
        return c == int(cs[:2], 16)
    except ValueError:
        return False


def with_checksum(body):
    c = 0
    for ch in body:
        c ^= ord(ch)
    return f"${body}*{c:02X}"


def parse(lines):
    """返回 epochs 列表：每个 epoch 为 {sats: {(sys, prn): (el, az, cn0)}, nsv_used, hdop, pdop}。"""
    epochs, cur = [], {"sats": {}, "used": None, "hdop": None, "pdop": None}
    for raw in lines:
        line = raw.strip()
        if not checksum_ok(line):
            continue
        f = line[1:].split("*")[0].split(",")
        tid, typ = f[0][:2], f[0][2:]
        if typ == "GGA":
            if cur["sats"] or cur["used"] is not None:
                epochs.append(cur)
            cur = {"sats": {}, "used": int(f[7] or 0), "hdop": float(f[8] or "nan"), "pdop": None}
        elif typ == "GSA" and len(f) >= 18:
            try:
                cur["pdop"] = float(f[15])
            except ValueError:
                pass
        elif typ == "GSV":
            sysname = TALKER.get(tid, tid)
            for k in range(4, len(f) - 3, 4):
                prn, el, az, cn = f[k:k + 4]
                if prn and cn:
                    cur["sats"][(sysname, int(prn))] = (int(el or 0), int(az or 0), int(cn))
    if cur["sats"]:
        epochs.append(cur)
    return epochs


def stats(epochs):
    cn = [v[2] for e in epochs for v in e["sats"].values()]
    per_sys = defaultdict(list)
    for e in epochs:
        for (s, _), v in e["sats"].items():
            per_sys[s].append(v[2])
    used = [e["used"] for e in epochs if e["used"] is not None]
    hdop = [e["hdop"] for e in epochs if e["hdop"] is not None and not math.isnan(e["hdop"])]
    return cn, per_sys, used, hdop


def cmd_summary(a):
    ep = parse(open(a.file, encoding="ascii", errors="ignore"))
    cn, per_sys, used, hdop = stats(ep)
    print(f"[{a.label or a.file}] {len(ep)} 个历元")
    if not cn:
        print("  没有 C/N0 数据")
        return
    print(f"  C/N0：平均 {statistics.mean(cn):.1f} dB-Hz，中位数 {statistics.median(cn):.0f}，"
          f"低于 30 dB-Hz 的占 {sum(c < 30 for c in cn) / len(cn) * 100:.0f}%")
    for s, v in sorted(per_sys.items()):
        print(f"    {s:<8} 平均 {statistics.mean(v):.1f} dB-Hz")
    if used:
        print(f"  参与定位的卫星数：平均 {statistics.mean(used):.1f}")
    if hdop:
        print(f"  HDOP：平均 {statistics.mean(hdop):.2f}")


def cmd_compare(a):
    def mean_by_sat(path):
        ep = parse(open(path, encoding="ascii", errors="ignore"))
        acc = defaultdict(list)
        for e in ep:
            for k, v in e["sats"].items():
                acc[k].append(v)
        return {k: (v[0][0], v[0][1], statistics.mean(x[2] for x in v)) for k, v in acc.items()}

    b, t = mean_by_sat(a.base), mean_by_sat(a.test)
    common = sorted(set(b) & set(t))
    if not common:
        print("两段记录没有共同的卫星")
        return
    d = [t[k][2] - b[k][2] for k in common]
    print(f"共同卫星 {len(common)} 颗，C/N0 平均变化 {statistics.mean(d):+.1f} dB，"
          f"标准差 {statistics.pstdev(d):.1f} dB")
    lost = sorted(set(b) - set(t))
    if lost:
        print(f"测试记录中消失的卫星：{', '.join(f'{s}{p}' for s, p in lost)}")
    m, sd = statistics.mean(d), statistics.pstdev(d)
    if m < -3 and sd < 2.5:
        rise = -m
        i_over_n = 10 ** (rise / 10) - 1
        print(f"判断：几乎所有卫星同步下降约 {rise:.1f} dB，像是噪声底整体抬高（干扰或自干扰）。")
        print(f"      等效干扰功率约为热噪声的 {i_over_n:.1f} 倍（{10 * math.log10(i_over_n):.1f} dB）。")
    elif sd >= 2.5:
        worst = sorted(zip(d, common))[:5]
        print("判断：下降不均匀，像是部分方向被遮挡或受多径影响。下降最多的卫星：")
        for dd, (s, p) in worst:
            el, az, _ = b[(s, p)]
            print(f"      {s}{p}：{dd:+.1f} dB（仰角 {el}°，方位 {az}°）")
    else:
        print("判断：变化不明显。")


def cmd_skyplot(a):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    ep = parse(open(a.file, encoding="ascii", errors="ignore"))
    acc = defaultdict(list)
    for e in ep:
        for k, v in e["sats"].items():
            acc[k].append(v)
    fig = plt.figure(figsize=(6.2, 6), layout="constrained")
    ax = fig.add_subplot(111, projection="polar")
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    marker = {"GPS": "o", "BDS": "s", "Galileo": "^", "GLONASS": "D"}
    sc = None
    for (s, p), v in acc.items():
        el, az = v[-1][0], v[-1][1]
        cn = statistics.mean(x[2] for x in v)
        sc = ax.scatter(math.radians(az), 90 - el, c=[cn], cmap="RdYlGn", vmin=20, vmax=50,
                        marker=marker.get(s, "o"), s=90, edgecolors="k", linewidths=0.4)
        ax.annotate(f"{s[0]}{p}", (math.radians(az), 90 - el), (5, 5), textcoords="offset points", fontsize=7)
    ax.set_rlim(0, 90)
    ax.set_rticks([0, 30, 60, 90])
    ax.set_yticklabels(["90°", "60°", "30°", "0°"], fontsize=7)
    ax.set_title(a.title or a.file, fontsize=10)
    if sc is not None:
        fig.colorbar(sc, ax=ax, shrink=0.7, label="C/N0 (dB-Hz)")
    out = a.output or a.file.rsplit(".", 1)[0] + "_sky.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_bars(a):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams["axes.unicode_minus"] = False
    data = []
    for f in a.files:
        acc = defaultdict(list)
        for e in parse(open(f, encoding="ascii", errors="ignore")):
            for k, v in e["sats"].items():
                acc[k].append(v[2])
        data.append({k: statistics.mean(v) for k, v in acc.items()})
    keys = sorted(set().union(*data), key=lambda k: (k[0], k[1]))
    x = np.arange(len(keys))
    w = 0.8 / len(data)
    fig, ax = plt.subplots(figsize=(11, 4), layout="constrained")
    labels = a.labels.split(",") if a.labels else a.files
    for i, d in enumerate(data):
        ax.bar(x + i * w, [d.get(k, 0) for k in keys], width=w, label=labels[i])
    ax.axhline(30, color="r", ls=":", lw=0.8)
    ax.set_xticks(x + w * (len(data) - 1) / 2)
    ax.set_xticklabels([f"{s[0]}{p}" for s, p in keys], fontsize=8)
    ax.set_ylabel("C/N0 (dB-Hz)")
    ax.set_ylim(15, 55)
    ax.grid(alpha=0.3, axis="y")
    ax.legend(ncol=len(data), loc="upper left")
    out = a.output or "cn0_bars.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def write_demo(path, scene, seed):
    rng = random.Random(seed)
    sats = [("GP", p, rng.randint(10, 85), rng.randint(0, 359)) for p in (2, 5, 12, 15, 18, 24, 25, 29)]
    sats += [("GB", p, rng.randint(10, 85), rng.randint(0, 359)) for p in (6, 9, 16, 19, 20, 22, 36, 39)]
    lines = []
    for n in range(60):
        vis = []
        for tid, prn, el, az in sats:
            cn = 30 + 18 * math.sin(math.radians(el)) ** 0.5 + rng.gauss(0, 1.2)
            if scene == "interference":
                cn -= 9 + rng.gauss(0, 0.5)
            if scene == "blocked" and 120 <= az <= 240 and el < 50:
                cn -= 12 + rng.gauss(0, 2)
            if cn >= 22:
                vis.append((tid, prn, el, az, int(round(cn))))
        used = sum(1 for v in vis if v[4] >= 30)
        hdop = 0.6 if used >= 12 else 0.9 if used >= 8 else 1.6 if used >= 5 else 3.5
        lines.append(with_checksum(f"GNGGA,1200{n:02d}.00,3954.000,N,11624.000,E,1,{used:02d},{hdop:.1f},50.0,M,-8.0,M,,"))
        for tid in ("GP", "GB"):
            group = [v for v in vis if v[0] == tid]
            chunks = [group[i:i + 4] for i in range(0, len(group), 4)] or [[]]
            for i, ch in enumerate(chunks):
                fields = [f"{tid}GSV", str(len(chunks)), str(i + 1), f"{len(group):02d}"]
                for _, prn, el, az, cn in ch:
                    fields += [f"{prn:02d}", f"{el:02d}", f"{az:03d}", f"{cn:02d}"]
                lines.append(with_checksum(",".join(fields)))
    open(path, "w").write("\n".join(lines) + "\n")
    print("->", path)


def cmd_demo(a):
    write_demo("demo_base_synthetic.txt", "base", 1)
    write_demo("demo_interference_synthetic.txt", "interference", 1)
    write_demo("demo_blocked_synthetic.txt", "blocked", 1)


def cmd_live(a):
    import serial
    ser = serial.Serial(a.port, a.baud, timeout=1)
    log = open(a.log, "a") if a.log else None
    buf = []
    while True:
        line = ser.readline().decode("ascii", errors="ignore").strip()
        if not line:
            continue
        if log:
            log.write(line + "\n")
        buf.append(line)
        if line[3:6] == "GGA" and len(buf) > 1:
            ep = parse(buf)
            buf = [line]
            if ep:
                e = ep[-1]
                cn = [v[2] for v in e["sats"].values()]
                if cn:
                    print(f"可见 {len(cn):2d} 颗，定位用 {e['used']} 颗，平均 C/N0 {statistics.mean(cn):4.1f} dB-Hz，"
                          f"HDOP {e['hdop']}", end="\r")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("live")
    p.add_argument("--port", required=True)
    p.add_argument("--baud", type=int, default=9600)
    p.add_argument("--log")
    p = sub.add_parser("summary")
    p.add_argument("file")
    p.add_argument("--label")
    p = sub.add_parser("compare")
    p.add_argument("base")
    p.add_argument("test")
    p = sub.add_parser("skyplot")
    p.add_argument("file")
    p.add_argument("--title")
    p.add_argument("-o", "--output")
    sub.add_parser("demo")
    p = sub.add_parser("bars")
    p.add_argument("files", nargs="+")
    p.add_argument("--labels")
    p.add_argument("-o", "--output")
    a = ap.parse_args()
    {"live": cmd_live, "summary": cmd_summary, "compare": cmd_compare, "skyplot": cmd_skyplot,
     "demo": cmd_demo, "bars": cmd_bars}[a.cmd](a)


if __name__ == "__main__":
    main()
