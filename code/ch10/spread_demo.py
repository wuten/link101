#!/usr/bin/env python3
"""《链路101》第 10 章：直接序列扩频如何对付窄带干扰（仿真）。

用法：
    python3 spread_demo.py psd [--chips 127] [--jsr 10]
        画三幅频谱：原始窄带信号；扩频信号叠加窄带干扰；解扩后的结果
    python3 spread_demo.py ber [--chips 1 15 63 127] [--jsr 10]
        在单音干扰下，比较不同扩频倍数的误比特率
    python3 spread_demo.py hop [--channels 40] [--jammed 3] [--rate 150]
        跳频：部分信道被干扰时的丢包率与连续丢包概率

约定：jsr 为干扰与信号功率之比（dB），以接收机输入端计。

MIT License
"""
import argparse
import math

import numpy as np


def pn(n, rng):
    return rng.choice([-1.0, 1.0], n)


def make_signal(nbits, chips, rng, sps=4):
    bits = rng.choice([-1.0, 1.0], nbits)
    code = pn(chips, rng)
    chip_seq = (bits[:, None] * code[None, :]).ravel()
    x = np.repeat(chip_seq, sps)
    return bits, code, x


def tone(n, f_norm, jsr_db, rng):
    a = math.sqrt(10 ** (jsr_db / 10))
    ph = rng.uniform(0, 2 * np.pi)
    return a * np.cos(2 * np.pi * f_norm * np.arange(n) + ph)


def despread(rx, code, sps):
    chips = len(code)
    r = rx.reshape(-1, chips, sps).mean(axis=2)
    return (r * code[None, :]).mean(axis=1)


def psd_db(x, nfft=1024):
    segs = len(x) // nfft
    p = np.mean(np.abs(np.fft.fftshift(np.fft.fft(x[: segs * nfft].reshape(segs, nfft) * np.hanning(nfft), axis=1), axes=1)) ** 2, axis=0)
    return 10 * np.log10(p + 1e-12)


def cmd_psd(a):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    rng = np.random.default_rng(1)
    sps = 4
    nb = 400
    bits, code, x = make_signal(nb, a.chips, rng, sps)
    narrow = np.repeat(bits, a.chips * sps)  # 不扩频、同样的比特率
    j = tone(len(x), 0.02, a.jsr, rng)
    rx = x + j
    # 解扩：逐码片乘回本地码（保持采样率，以便画谱）
    local = np.repeat(np.tile(code, nb), sps)
    after = rx * local
    f = np.fft.fftshift(np.fft.fftfreq(1024))
    fig, axs = plt.subplots(3, 1, figsize=(9, 7), sharex=True, layout="constrained")
    ref = psd_db(narrow).max()
    for ax, y, t in zip(axs, (narrow, rx, after),
                        ("1) data before spreading: narrow and tall",
                         f"2) after spreading x{a.chips}: wide and flat, plus a narrowband interferer (J/S = {a.jsr:g} dB)",
                         "3) after despreading: data is narrow again, the interferer is smeared flat")):
        ax.plot(f, psd_db(y) - ref, lw=0.8)
        ax.set_title(t, fontsize=10, loc="left")
        ax.set_ylim(-50, 25)
        ax.grid(alpha=0.3)
        ax.set_ylabel("dB")
    axs[-1].set_xlabel("normalized frequency")
    out = a.output or "dsss_psd.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_ber(a):
    rng = np.random.default_rng(2)
    sps = 2
    print(f"单音干扰 J/S = {a.jsr:g} dB，加入少量热噪声（Eb/N0 = 12 dB）")
    print(f"{'扩频倍数':>8}{'处理增益':>10}{'误比特率':>12}")
    for c in a.chips:
        nb = max(2000, 200000 // c)
        bits, code, x = make_signal(nb, c, rng, sps)
        n0 = 10 ** (-12 / 10) * c * sps  # 每比特能量 = c*sps（每样点功率 1）
        noise = rng.normal(0, math.sqrt(n0 / 2), len(x))
        rx = x + tone(len(x), 0.013, a.jsr, rng) + noise
        dec = np.sign(despread(rx, code, sps))
        ber = np.mean(dec != bits)
        print(f"{c:>8}{10 * math.log10(c):>8.1f} dB{ber:>12.2e}")


def cmd_hop(a):
    p = a.jammed / a.channels
    lost_per_s = p * a.rate
    print(f"{a.channels} 个跳频信道中有 {a.jammed} 个被干扰：每包被打中的概率 {p * 100:.1f}%")
    print(f"包率 {a.rate:g} Hz 时，平均每秒丢 {lost_per_s:.1f} 包，收到 {a.rate - lost_per_s:.1f} 包")
    for k in (3, 5, 10):
        print(f"  连续丢 {k} 包的概率（随机跳频近似）：{p ** k:.1e}")
    print("对照：若固定在被干扰的信道上，丢包率 100%。")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("psd")
    p.add_argument("--chips", type=int, default=127)
    p.add_argument("--jsr", type=float, default=10)
    p.add_argument("-o", "--output")
    p = sub.add_parser("ber")
    p.add_argument("--chips", type=int, nargs="+", default=[1, 15, 63, 127])
    p.add_argument("--jsr", type=float, default=10)
    p = sub.add_parser("hop")
    p.add_argument("--channels", type=int, default=40)
    p.add_argument("--jammed", type=int, default=3)
    p.add_argument("--rate", type=float, default=150)
    a = ap.parse_args()
    {"psd": cmd_psd, "ber": cmd_ber, "hop": cmd_hop}[a.cmd](a)


if __name__ == "__main__":
    main()
