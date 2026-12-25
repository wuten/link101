#!/usr/bin/env python3
"""《链路101》第 9 章：速率、带宽与距离。

用法：
    python3 rate_range.py shannon --bw 10e6 --snr 8 14 23
        香农容量，以及与“启航-1”图传实际速率的对比
    python3 rate_range.py ebn0 --snr -20 --bw 125e3 --rb 293
        信噪比与每比特信噪比 Eb/N0 互换
    python3 rate_range.py sens --rb 36e3 --nf 4 --ebn0 14.4
        由比特率、噪声系数和所需 Eb/N0 计算灵敏度
    python3 rate_range.py packet --rates 500 150 50 [--bits 240] [--margin-ref 35.1 --d-ref 5 --req 25]
        遥控包率、比特率、灵敏度、刷新间隔与可靠距离
    python3 rate_range.py lora [--nf 6]
        LoRa 各扩频因子的比特率、灵敏度与 Eb/N0
    python3 rate_range.py plot
        画出香农容量曲线（含表 8-1 各档位置）和“灵敏度—比特率”关系图

MIT License
"""
import argparse
import math

KT = -174.0
LORA_SNR = {7: -7.5, 8: -10.0, 9: -12.5, 10: -15.0, 11: -17.5, 12: -20.0}
# 表 8-1：调制、码率、物理层速率（10 MHz）、工程门限
MCS = [("BPSK 1/2", 3e6, 5), ("QPSK 1/2", 6e6, 8), ("QPSK 3/4", 9e6, 11), ("16QAM 1/2", 12e6, 14),
       ("16QAM 3/4", 18e6, 17), ("64QAM 2/3", 24e6, 21), ("64QAM 3/4", 27e6, 23)]


def shannon_bps(bw, snr_db):
    return bw * math.log2(1 + 10 ** (snr_db / 10))


def ebn0_from_snr(snr_db, bw, rb):
    return snr_db + 10 * math.log10(bw / rb)


def sens_from_rate(rb, nf, ebn0):
    return KT + nf + 10 * math.log10(rb) + ebn0


def lora_rb(sf, bw, cr=4 / 5):
    return sf * bw / 2 ** sf * cr


def cmd_shannon(a):
    for s in a.snr:
        c = shannon_bps(a.bw, s)
        print(f"带宽 {a.bw / 1e6:g} MHz、SNR {s:g} dB：香农容量 {c / 1e6:.1f} Mbps"
              f"（{c / a.bw:.2f} bit/s/Hz）")


def cmd_ebn0(a):
    e = ebn0_from_snr(a.snr, a.bw, a.rb)
    print(f"SNR {a.snr:g} dB，带宽 {a.bw:g} Hz，比特率 {a.rb:g} bit/s → Eb/N0 = {e:.1f} dB")


def cmd_sens(a):
    s = sens_from_rate(a.rb, a.nf, a.ebn0)
    print(f"灵敏度 = −174 + {a.nf:g} + 10lg({a.rb:g}) + {a.ebn0:g} = {s:.1f} dBm")


def cmd_packet(a):
    ref_rb = a.ref_rate * a.bits
    ref_s = sens_from_rate(ref_rb, a.nf, a.ebn0)
    print(f"每包 {a.bits} bit，NF {a.nf:g} dB，所需 Eb/N0 {a.ebn0:g} dB；"
          f"参考：{a.ref_rate:g} Hz 时 {a.d_ref:g} km 处余量 {a.margin_ref:g} dB，所需余量 {a.req:g} dB")
    print(f"{'包率':>6}{'比特率':>12}{'刷新间隔':>10}{'灵敏度':>11}{'余量':>9}{'可靠距离':>10}")
    for r in a.rates:
        rb = r * a.bits
        s = sens_from_rate(rb, a.nf, a.ebn0)
        m = a.margin_ref + (ref_s - s)
        d = a.d_ref * 10 ** ((m - a.req) / 20)
        print(f"{r:>5g}Hz{rb / 1e3:>9.1f} kbps{1000 / r:>8.1f} ms{s:>8.1f} dBm{m:>7.1f} dB{d:>8.1f} km")


def cmd_lora(a):
    print(f"{'SF':>3}{'比特率(bps)':>13}{'灵敏度(dBm)':>13}{'Eb/N0(dB)':>11}")
    for sf, snr in LORA_SNR.items():
        rb = lora_rb(sf, a.bw)
        s = KT + 10 * math.log10(a.bw) + a.nf + snr
        print(f"{sf:>3}{rb:>13.0f}{s:>13.1f}{ebn0_from_snr(snr, a.bw, rb):>11.1f}")


def cmd_plot(a):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams["axes.unicode_minus"] = False

    # 图 1：香农容量与实际档位
    snr = np.linspace(-5, 30, 300)
    fig, ax = plt.subplots(figsize=(9, 5.2), layout="constrained")
    ax.plot(snr, np.log2(1 + 10 ** (snr / 10)), "k-", label="Shannon limit  C/B = log2(1+SNR)")
    for name, rate, thr in MCS:
        ax.plot(thr, rate / 10e6, "o", color="C3")
        ax.annotate(name, (thr, rate / 10e6), (6, -10), textcoords="offset points", fontsize=8.5)
    ax.set_xlabel("SNR (dB)")
    ax.set_ylabel("spectral efficiency (bit/s/Hz)")
    ax.set_title("Qihang-1 video MCS (red) vs Shannon limit: room left for better codes")
    ax.grid(alpha=0.3)
    ax.legend(loc="upper left")
    out1 = (a.output or "fig9") + "_shannon.png"
    fig.savefig(out1, dpi=120)

    # 图 2：灵敏度与比特率
    fig, ax = plt.subplots(figsize=(9, 5.2), layout="constrained")
    rb = np.logspace(1.5, 8, 200)
    for e, ls in ((-1.6, ":"), (6, "--"), (14.4, "-")):
        ax.semilogx(rb, KT + 6 + 10 * np.log10(rb) + e, "k", ls=ls, lw=0.9,
                    label=f"NF 6 dB, Eb/N0 = {e:g} dB")
    for sf, snr_ in LORA_SNR.items():
        r = lora_rb(sf, 125e3)
        ax.plot(r, KT + 10 * math.log10(125e3) + 6 + snr_, "o", color="C0")
        if sf in (7, 12):
            ax.annotate(f"LoRa SF{sf} / 125 kHz", (r, KT + 10 * math.log10(125e3) + 6 + snr_), (8, -12),
                        textcoords="offset points", fontsize=8)
    for name, rate, thr in MCS[::2]:
        s = KT + 70 + 6 + thr
        ax.plot(rate, s, "s", color="C3")
        ax.annotate("video " + name, (rate, s), (5, -12), textcoords="offset points", fontsize=8)
    ax.plot(36e3, -110, "^", color="C2", ms=8)
    ax.annotate("Qihang-1 RC 36 kbps (NF 4 dB)", (36e3, -110), (6, -4), textcoords="offset points", fontsize=8)
    ax.set_xlabel("bit rate (bit/s)")
    ax.set_ylabel("sensitivity (dBm)")
    ax.set_title("Sensitivity follows bit rate: 10 dB per decade")
    ax.grid(alpha=0.3, which="both")
    ax.legend(loc="upper left", fontsize=8.5)
    out2 = (a.output or "fig9") + "_sens_vs_rate.png"
    fig.savefig(out2, dpi=120)
    print("->", out1, out2)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("shannon")
    p.add_argument("--bw", type=float, required=True)
    p.add_argument("--snr", type=float, nargs="+", required=True)
    p = sub.add_parser("ebn0")
    p.add_argument("--snr", type=float, required=True)
    p.add_argument("--bw", type=float, required=True)
    p.add_argument("--rb", type=float, required=True)
    p = sub.add_parser("sens")
    p.add_argument("--rb", type=float, required=True)
    p.add_argument("--nf", type=float, required=True)
    p.add_argument("--ebn0", type=float, required=True)
    p = sub.add_parser("packet")
    p.add_argument("--rates", type=float, nargs="+", default=[500, 150, 50])
    p.add_argument("--bits", type=int, default=240)
    p.add_argument("--nf", type=float, default=4)
    p.add_argument("--ebn0", type=float, default=14.4)
    p.add_argument("--ref-rate", type=float, default=150)
    p.add_argument("--margin-ref", type=float, default=35.1)
    p.add_argument("--d-ref", type=float, default=5)
    p.add_argument("--req", type=float, default=25)
    p = sub.add_parser("lora")
    p.add_argument("--nf", type=float, default=6)
    p.add_argument("--bw", type=float, default=125e3)
    p = sub.add_parser("plot")
    p.add_argument("-o", "--output")
    a = ap.parse_args()
    {"shannon": cmd_shannon, "ebn0": cmd_ebn0, "sens": cmd_sens, "packet": cmd_packet,
     "lora": cmd_lora, "plot": cmd_plot}[a.cmd](a)


if __name__ == "__main__":
    main()
