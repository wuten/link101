#!/usr/bin/env python3
"""《链路101》第 8 章：数字调制、星座图、误码率与 EVM。

用法：
    python3 modulation.py const [--snr 10 20 30]
        画出 BPSK / QPSK / 16QAM / 64QAM 在不同信噪比下的星座图
    python3 modulation.py ber [--max 30]
        仿真各调制方式（未编码）的误比特率随信噪比的变化
    python3 modulation.py evm --snr-ch 30 --evm 4
        发射机 EVM 与信道信噪比合成后的总信噪比
    python3 modulation.py rates [--bw 10e6] [--nf 6]
        “启航-1”图传各调制编码方式的速率、门限与灵敏度

约定：信噪比指每符号信噪比 Es/N0（dB），等于在符号速率带宽内测得的 SNR。

MIT License
"""
import argparse
import math

import numpy as np

# 教学取值：工程门限 = 编码后 AWGN 门限 + 3 dB 实现损耗。
# 相对间隔与 IEEE 802.11a 各速率接收灵敏度要求大致相当。
MCS = [
    ("BPSK", 1, "1/2", 0.5, 5),
    ("QPSK", 2, "1/2", 0.5, 8),
    ("QPSK", 2, "3/4", 0.75, 11),
    ("16QAM", 4, "1/2", 0.5, 14),
    ("16QAM", 4, "3/4", 0.75, 17),
    ("64QAM", 6, "2/3", 2 / 3, 21),
    ("64QAM", 6, "3/4", 0.75, 23),
]


def constellation(name):
    """返回单位平均功率的星座点（格雷码顺序不影响本脚本的统计）。"""
    if name == "BPSK":
        pts = np.array([-1, 1], dtype=complex)
    elif name == "QPSK":
        pts = np.array([1 + 1j, -1 + 1j, -1 - 1j, 1 - 1j]) / math.sqrt(2)
    else:
        m = {"16QAM": 4, "64QAM": 8, "256QAM": 16}[name]
        lv = np.arange(-(m - 1), m, 2)
        pts = (lv[:, None] + 1j * lv[None, :]).ravel()
    return pts / np.sqrt(np.mean(np.abs(pts) ** 2))


def bits_per_symbol(name):
    return int(math.log2(len(constellation(name))))


def awgn(sym, snr_db, rng):
    n0 = 10 ** (-snr_db / 10)
    noise = rng.normal(0, math.sqrt(n0 / 2), sym.shape) + 1j * rng.normal(0, math.sqrt(n0 / 2), sym.shape)
    return sym + noise


def gray_bits_table(name):
    """为每个星座点生成格雷码比特标签（PAM 每维格雷映射）。"""
    pts = constellation(name)
    k = bits_per_symbol(name)
    if name == "BPSK":
        return pts, np.array([[0], [1]])
    if name == "QPSK":
        return pts, np.array([[0, 0], [1, 0], [1, 1], [0, 1]])
    m = int(math.sqrt(len(pts)))
    half = k // 2
    gray = [i ^ (i >> 1) for i in range(m)]
    labels = []
    for a in range(m):
        for b in range(m):
            ga, gb = gray[a], gray[b]
            labels.append([(ga >> (half - 1 - t)) & 1 for t in range(half)] +
                          [(gb >> (half - 1 - t)) & 1 for t in range(half)])
    return pts, np.array(labels)


def simulate_ber(name, snr_db, nsym, rng):
    pts, labels = gray_bits_table(name)
    idx = rng.integers(0, len(pts), nsym)
    rx = awgn(pts[idx], snr_db, rng)
    dec = np.argmin(np.abs(rx[:, None] - pts[None, :]), axis=1)
    errs = np.sum(labels[idx] != labels[dec])
    return errs / (nsym * labels.shape[1])


def evm_percent_to_snr(evm):
    return -20 * math.log10(evm / 100)


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def cmd_const(a):
    plt = _plt()
    rng = np.random.default_rng(1)
    mods = ["BPSK", "QPSK", "16QAM", "64QAM"]
    fig, axes = plt.subplots(len(a.snr), 4, figsize=(11, 2.9 * len(a.snr)), layout="constrained")
    axes = np.atleast_2d(axes)
    for i, snr in enumerate(a.snr):
        for j, m in enumerate(mods):
            ax = axes[i, j]
            pts = constellation(m)
            rx = awgn(pts[rng.integers(0, len(pts), 3000)], snr, rng)
            ax.plot(rx.real, rx.imag, ".", ms=1.2, alpha=0.5)
            ax.plot(pts.real, pts.imag, "r+", ms=6, mew=1)
            ax.set_xlim(-1.8, 1.8)
            ax.set_ylim(-1.8, 1.8)
            ax.set_aspect("equal")
            ax.set_xticks([])
            ax.set_yticks([])
            if i == 0:
                ax.set_title(f"{m} ({bits_per_symbol(m)} bit/symbol)")
            if j == 0:
                ax.set_ylabel(f"SNR {snr:g} dB")
    out = a.output or "constellations.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_ber(a):
    plt = _plt()
    rng = np.random.default_rng(2)
    snrs = np.arange(0, a.max + 0.1, 1.0)
    fig, ax = plt.subplots(figsize=(9, 5.5), layout="constrained")
    print("误比特率 1e-4 时所需信噪比（未编码，仿真）：")
    for m in ("BPSK", "QPSK", "16QAM", "64QAM"):
        ber = []
        for s in snrs:
            b = simulate_ber(m, s, a.nsym, rng)
            ber.append(b)
        ber = np.array(ber)
        ax.semilogy(snrs, np.where(ber > 0, ber, np.nan), "o-", ms=3, label=m)
        ok = np.where(ber <= 1e-4)[0]
        if len(ok):
            print(f"  {m:<6} 约 {snrs[ok[0]]:.0f} dB")
    ax.axhline(1e-4, color="0.5", ls=":", lw=0.8)
    ax.set_ylim(1e-6, 0.5)
    ax.set_xlabel("SNR per symbol, Es/N0 (dB)")
    ax.set_ylabel("bit error rate (uncoded)")
    ax.grid(alpha=0.3, which="both")
    ax.legend()
    ax.set_title("Each 4x denser constellation needs about 6-7 dB more SNR")
    out = a.output or "ber_curves.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_evm(a):
    s_evm = evm_percent_to_snr(a.evm)
    tot = -10 * math.log10(10 ** (-a.snr_ch / 10) + 10 ** (-s_evm / 10))
    print(f"发射机 EVM {a.evm:g}% → 等效 SNR {s_evm:.1f} dB")
    print(f"信道 SNR {a.snr_ch:g} dB 与之合成 → 总 SNR {tot:.1f} dB")


def cmd_rates(a):
    # 以 10 MHz OFDM、每秒约 6×10^6 个有效数据子载波符号计（20 MHz 802.11a 的一半）
    sym_rate = a.bw / 10e6 * 6e6
    noise = -174 + 10 * math.log10(a.bw) + a.nf
    print(f"带宽 {a.bw / 1e6:g} MHz，噪声系数 {a.nf:g} dB，噪声底 {noise:.1f} dBm，有效符号率 {sym_rate / 1e6:g} M/s")
    print(f"{'调制':<7}{'码率':<6}{'物理层速率':>10}{'工程门限':>9}{'灵敏度':>10}")
    for m, k, cr, r, snr in MCS:
        rate = sym_rate * k * r / 1e6
        print(f"{m:<7}{cr:<6}{rate:>8.1f} Mbps{snr:>6} dB{noise + snr:>9.1f} dBm")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("const")
    p.add_argument("--snr", type=float, nargs="+", default=[10, 20, 30])
    p.add_argument("-o", "--output")
    p = sub.add_parser("ber")
    p.add_argument("--max", type=float, default=30)
    p.add_argument("--nsym", type=int, default=200000)
    p.add_argument("-o", "--output")
    p = sub.add_parser("evm")
    p.add_argument("--snr-ch", type=float, required=True)
    p.add_argument("--evm", type=float, required=True, help="百分比")
    p = sub.add_parser("rates")
    p.add_argument("--bw", type=float, default=10e6)
    p.add_argument("--nf", type=float, default=6)
    a = ap.parse_args()
    {"const": cmd_const, "ber": cmd_ber, "evm": cmd_evm, "rates": cmd_rates}[a.cmd](a)


if __name__ == "__main__":
    main()
