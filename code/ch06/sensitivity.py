#!/usr/bin/env python3
"""《链路101》第 6 章：热噪声、噪声系数与接收灵敏度。

用法：
    python3 sensitivity.py calc --bw 100e3 --nf 4 --snr 10
        计算噪声底与灵敏度：S = −174 + 10lgB + NF + SNR
    python3 sensitivity.py lora [--nf 6] [--bw 125e3 250e3 500e3]
        LoRa 各扩频因子的理论灵敏度
    python3 sensitivity.py cascade 2.5:-2.5 6:0
    python3 sensitivity.py cascade 1.5:20 1.8:-1.8 6:0
        级联噪声系数（Friis）。每级写成 “噪声系数dB:增益dB”，无源损耗 L 写成 “L:-L”
    python3 sensitivity.py cn0 --power -130 --nf 2
        由接收功率与噪声系数估算载噪比 C/N0（dB-Hz）
    python3 sensitivity.py per measure.csv [--target 10]
        分析灵敏度实测数据（CSV 列：atten_db,sent,received），
        求丢包率达到目标值（%）时的衰减量
    python3 sensitivity.py floorplot
        画出“噪声底随带宽变化”以及几种典型接收机灵敏度的位置

MIT License
"""
import argparse
import csv
import math

KT_DBM_HZ = -174.0  # 290 K 时的热噪声功率谱密度

# Semtech SX127x 数据手册给出的各扩频因子解调所需最低信噪比（dB）
LORA_SNR = {7: -7.5, 8: -10.0, 9: -12.5, 10: -15.0, 11: -17.5, 12: -20.0}


def noise_floor_dbm(bw_hz, nf_db):
    return KT_DBM_HZ + 10 * math.log10(bw_hz) + nf_db


def sensitivity_dbm(bw_hz, nf_db, snr_db):
    return noise_floor_dbm(bw_hz, nf_db) + snr_db


def cascade_nf_db(stages):
    """stages: [(nf_db, gain_db), ...]，按信号流向排列。"""
    f_tot, g_tot = 0.0, 1.0
    for i, (nf, g) in enumerate(stages):
        f = 10 ** (nf / 10)
        f_tot = f if i == 0 else f_tot + (f - 1) / g_tot
        g_tot *= 10 ** (g / 10)
    return 10 * math.log10(f_tot), 10 * math.log10(g_tot)


def cmd_calc(a):
    n = noise_floor_dbm(a.bw, a.nf)
    print(f"带宽 {a.bw:g} Hz → 10lgB = {10 * math.log10(a.bw):.1f} dB")
    print(f"噪声底 = −174 + {10 * math.log10(a.bw):.1f} + {a.nf:g} = {n:.1f} dBm")
    for s in a.snr:
        print(f"所需信噪比 {s:+g} dB → 灵敏度 {n + s:.1f} dBm")


def cmd_lora(a):
    print(f"噪声系数 {a.nf:g} dB")
    head = "SF  所需SNR" + "".join(f"{'BW ' + format(b / 1e3, 'g') + 'k':>12}" for b in a.bw)
    print(head)
    for sf, snr in LORA_SNR.items():
        row = f"{sf:>2}  {snr:>6.1f}"
        for b in a.bw:
            row += f"{sensitivity_dbm(b, a.nf, snr):>10.1f} dBm"[-12:]
        print(row)


def cmd_cascade(a):
    stages = []
    for s in a.stages:
        nf, g = s.split(":")
        stages.append((float(nf), float(g)))
    nf, g = cascade_nf_db(stages)
    print("级：" + " → ".join(f"[NF {n:g} dB, G {gg:+g} dB]" for n, gg in stages))
    print(f"总噪声系数 {nf:.2f} dB，总增益 {g:+.1f} dB")


def cmd_cn0(a):
    n0 = KT_DBM_HZ + a.nf
    print(f"N0 = −174 + {a.nf:g} = {n0:.1f} dBm/Hz")
    print(f"C/N0 = {a.power:g} − ({n0:.1f}) = {a.power - n0:.1f} dB-Hz")
    if a.bw:
        snr = a.power - noise_floor_dbm(a.bw, a.nf)
        print(f"在 {a.bw:g} Hz 带宽内的信噪比 {snr:+.1f} dB")


def cmd_per(a):
    rows = []
    for r in csv.DictReader(open(a.csv)):
        sent, rec = int(r["sent"]), int(r["received"])
        rows.append((float(r["atten_db"]), 100.0 * (sent - rec) / sent))
    rows.sort()
    print(f"{'衰减 dB':>8}{'丢包率 %':>10}")
    for at, per in rows:
        print(f"{at:>8.1f}{per:>10.1f}")
    for (a0, p0), (a1, p1) in zip(rows, rows[1:]):
        if p0 < a.target <= p1:
            x = a0 + (a.target - p0) / (p1 - p0) * (a1 - a0)
            print(f"丢包率 {a.target:g}% 对应衰减约 {x:.1f} dB")
            if a.ptx is not None:
                print(f"灵敏度 ≈ 发射功率 {a.ptx:g} dBm − 衰减 {x:.1f} dB − 线缆损耗 {a.cable:g} dB"
                      f" = {a.ptx - x - a.cable:.1f} dBm")
            return
    print(f"数据中没有跨过 {a.target:g}% 的区间，请扩大衰减范围。")


def cmd_floorplot(a):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams["axes.unicode_minus"] = False
    bw = np.logspace(3, 8, 200)
    fig, ax = plt.subplots(figsize=(9, 5.5), layout="constrained")
    for nf, ls in ((0, ":"), (6, "-")):
        ax.semilogx(bw, KT_DBM_HZ + 10 * np.log10(bw) + nf, "k", ls=ls, lw=1,
                    label=f"noise floor, NF = {nf} dB")
    pts = [
        (125e3, sensitivity_dbm(125e3, 6, -20), "LoRa SF12 / 125 kHz"),
        (125e3, sensitivity_dbm(125e3, 6, -7.5), "LoRa SF7 / 125 kHz"),
        (100e3, sensitivity_dbm(100e3, 4, 10), "Qihang-1 RC (100 kHz, SNR 10 dB)"),
        (2e6, -130.0, "GNSS signal (about -130 dBm, 2 MHz)"),
        (10e6, sensitivity_dbm(10e6, 6, 8), "Qihang-1 video, low rate"),
        (10e6, sensitivity_dbm(10e6, 6, 23), "Qihang-1 video, high rate"),
    ]
    for b, s, name in pts:
        ax.plot(b, s, "o", ms=6)
        ax.annotate(name, (b, s), (8, -3), textcoords="offset points", fontsize=8.5)
    ax.set_xlabel("receiver bandwidth (Hz)")
    ax.set_ylabel("power (dBm)")
    ax.set_ylim(-145, -60)
    ax.set_xlim(1e3, 1e8)
    ax.grid(alpha=0.3, which="both")
    ax.legend(loc="upper left")
    ax.set_title("Noise floor vs bandwidth: points below the line rely on spreading gain")
    out = a.output or "noise_floor.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("calc")
    p.add_argument("--bw", type=float, required=True, help="带宽 Hz")
    p.add_argument("--nf", type=float, required=True, help="噪声系数 dB")
    p.add_argument("--snr", type=float, nargs="+", required=True, help="所需信噪比 dB，可多个")
    p = sub.add_parser("lora")
    p.add_argument("--nf", type=float, default=6)
    p.add_argument("--bw", type=float, nargs="+", default=[125e3, 250e3, 500e3])
    p = sub.add_parser("cascade")
    p.add_argument("stages", nargs="+")
    p = sub.add_parser("cn0")
    p.add_argument("--power", type=float, required=True)
    p.add_argument("--nf", type=float, default=2)
    p.add_argument("--bw", type=float)
    p = sub.add_parser("per")
    p.add_argument("csv")
    p.add_argument("--target", type=float, default=10)
    p.add_argument("--ptx", type=float, help="发射功率 dBm（可选，用于换算灵敏度）")
    p.add_argument("--cable", type=float, default=0, help="线缆与转接头总损耗 dB")
    p = sub.add_parser("floorplot")
    p.add_argument("-o", "--output")
    a = ap.parse_args()
    {"calc": cmd_calc, "lora": cmd_lora, "cascade": cmd_cascade, "cn0": cmd_cn0,
     "per": cmd_per, "floorplot": cmd_floorplot}[a.cmd](a)


if __name__ == "__main__":
    main()
