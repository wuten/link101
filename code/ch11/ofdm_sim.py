#!/usr/bin/env python3
"""《链路101》第 11 章：OFDM 仿真——多径、循环前缀、频偏与峰均比。

用法：
    python3 ofdm_sim.py compare [--delays 0 1.0 2.0] [--gains 0 -3 -6] [--snr 25]
        同一条多径信道下，比较单载波（无均衡）、OFDM（无循环前缀）、OFDM（有循环前缀）
        的星座图与误码率，并画出信道频率响应
    python3 ofdm_sim.py cfo [--offsets 0 1 2 5 10]
        载波频偏（以子载波间隔的百分比计）对 OFDM 星座的影响
    python3 ofdm_sim.py papr
        OFDM 与单载波 QPSK 的峰均比分布（CCDF）
    python3 ofdm_sim.py params [--bw 10e6]
        802.11 风格参数在不同信道带宽下的子载波间隔、符号时间、循环前缀与开销

参数取 802.11a/g 风格：64 点 FFT，48 个数据子载波 + 4 个导频，循环前缀 16 个样点。
时延单位 μs，增益单位 dB，信道带宽默认 10 MHz（采样率 = 带宽）。

MIT License
"""
import argparse
import math

import numpy as np

NFFT, NCP = 64, 16
DATA_SC = [k for k in range(-26, 27) if k != 0 and k not in (-21, -7, 7, 21)]  # 48 个
PILOT_SC = [-21, -7, 7, 21]
QPSK = np.array([1 + 1j, -1 + 1j, -1 - 1j, 1 - 1j]) / math.sqrt(2)


def sc_index(k):
    return k % NFFT


def ofdm_tx(nsym, rng, cp=True):
    idx = rng.integers(0, 4, (nsym, len(DATA_SC)))
    X = np.zeros((nsym, NFFT), complex)
    X[:, [sc_index(k) for k in DATA_SC]] = QPSK[idx]
    X[:, [sc_index(k) for k in PILOT_SC]] = 1.0
    x = np.fft.ifft(X, axis=1) * math.sqrt(NFFT)
    if cp:
        x = np.concatenate([x[:, -NCP:], x], axis=1)
    return idx, X, x.ravel()


def channel(x, fs, delays_us, gains_db, snr_db, rng, cfo_hz=0.0):
    taps = np.zeros(int(round(max(delays_us) * 1e-6 * fs)) + 1, complex)
    for d, g in zip(delays_us, gains_db):
        taps[int(round(d * 1e-6 * fs))] += 10 ** (g / 20) * np.exp(1j * rng.uniform(0, 2 * np.pi))
    taps /= np.sqrt(np.sum(np.abs(taps) ** 2))
    y = np.convolve(x, taps)[: len(x)]
    if cfo_hz:
        y = y * np.exp(2j * np.pi * cfo_hz * np.arange(len(y)) / fs)
    p = np.mean(np.abs(x) ** 2)
    n0 = p * 10 ** (-snr_db / 10)
    y = y + rng.normal(0, math.sqrt(n0 / 2), len(y)) + 1j * rng.normal(0, math.sqrt(n0 / 2), len(y))
    return y, taps


def ofdm_rx(y, nsym, cp=True):
    L = NFFT + (NCP if cp else 0)
    y = y[: nsym * L].reshape(nsym, L)
    if cp:
        y = y[:, NCP:]
    Y = np.fft.fft(y, axis=1) / math.sqrt(NFFT)
    # 用导频做最简单的信道估计：对导频之间线性插值（理想情况下也可用前导）
    pil = np.array(PILOT_SC)
    H = np.zeros_like(Y)
    for s in range(nsym):
        hp = Y[s, [sc_index(k) for k in pil]]
        ks = np.array(DATA_SC)
        H[s, [sc_index(k) for k in ks]] = np.interp(ks, pil, hp.real) + 1j * np.interp(ks, pil, hp.imag)
    return Y, H


def ofdm_rx_ideal(y, nsym, taps, cp=True):
    """已知信道（理想估计），突出循环前缀本身的作用。"""
    L = NFFT + (NCP if cp else 0)
    y = y[: nsym * L].reshape(nsym, L)
    if cp:
        y = y[:, NCP:]
    Y = np.fft.fft(y, axis=1) / math.sqrt(NFFT)
    Hf = np.fft.fft(taps, NFFT)
    return Y / Hf[None, :], Hf


def decide(z):
    return np.argmin(np.abs(z[..., None] - QPSK[None, None, :]), axis=-1)


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def cmd_params(a):
    fs = a.bw
    df = fs / NFFT
    tu = 1 / df
    tcp = NCP / fs
    eff = len(DATA_SC) / NFFT * tu / (tu + tcp)
    print(f"信道带宽 {a.bw / 1e6:g} MHz（采样率同），64 点 FFT")
    print(f"  子载波间隔 {df / 1e3:.2f} kHz，有效符号时间 {tu * 1e6:.2f} μs，循环前缀 {tcp * 1e6:.2f} μs")
    print(f"  循环前缀能吸收的最大路程差 {tcp * 3e8:.0f} m")
    print(f"  每秒数据子载波符号 {len(DATA_SC) / (tu + tcp) / 1e6:.2f} M，资源效率 {eff * 100:.0f}%")


def cmd_compare(a):
    plt = _plt()
    rng = np.random.default_rng(3)
    fs = a.bw
    nsym = 300
    res = {}
    # 单载波 QPSK：每个样点一个符号，无均衡
    idx = rng.integers(0, 4, nsym * 64)
    y, taps = channel(QPSK[idx], fs, a.delays, a.gains, a.snr, np.random.default_rng(5))
    # 只做最强径的相位/幅度校正（单抽头），模拟“没有长均衡器”的单载波接收机
    k = np.argmax(np.abs(taps))
    z = np.roll(y, -k) / taps[k]
    res["single carrier"] = (z[:-k or None], idx[:len(z[:-k or None])])
    for cp in (False, True):
        idx_o, X, x = ofdm_tx(nsym, rng, cp)
        y, taps = channel(x, fs, a.delays, a.gains, a.snr, np.random.default_rng(5))
        Z, Hf = ofdm_rx_ideal(y, nsym, taps, cp)
        zd = Z[:, [sc_index(k) for k in DATA_SC]]
        res[f"OFDM, {'with' if cp else 'no'} cyclic prefix"] = (zd.ravel(), idx_o.ravel())
    fig, axs = plt.subplots(1, 4, figsize=(13, 3.6), layout="constrained")
    print(f"多径：时延 {a.delays} μs，相对功率 {a.gains} dB；SNR {a.snr:g} dB；带宽 {a.bw / 1e6:g} MHz")
    for ax, (name, (z, ref)) in zip(axs[:3], res.items()):
        z = z[: len(ref)]
        ser = np.mean(decide(z[None, :])[0] != ref[: len(z)])
        print(f"  {name:<28} 符号错误率 {ser:.2e}")
        ax.plot(z[:4000].real, z[:4000].imag, ".", ms=1, alpha=0.4)
        ax.plot(QPSK.real, QPSK.imag, "r+", ms=8)
        ax.set_xlim(-2, 2)
        ax.set_ylim(-2, 2)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(f"{name}\nSER {ser:.1e}", fontsize=9)
    f = np.fft.fftshift(np.fft.fftfreq(NFFT, 1 / fs)) / 1e6
    axs[3].plot(f, 20 * np.log10(np.abs(np.fft.fftshift(np.fft.fft(taps, NFFT)))), ".-", ms=3)
    axs[3].set_xlabel("frequency (MHz)")
    axs[3].set_ylabel("|H| (dB)")
    axs[3].set_title("channel response seen by\nthe 64 subcarriers", fontsize=9)
    axs[3].grid(alpha=0.3)
    out = a.output or "ofdm_compare.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_cfo(a):
    plt = _plt()
    rng = np.random.default_rng(4)
    fs = 10e6
    df = fs / NFFT
    fig, axs = plt.subplots(1, len(a.offsets), figsize=(2.9 * len(a.offsets), 3.7), layout="constrained")
    for ax, pct in zip(np.atleast_1d(axs), a.offsets):
        idx, X, x = ofdm_tx(200, rng, True)
        y, taps = channel(x, fs, [0], [0], 40, np.random.default_rng(6), cfo_hz=pct / 100 * df)
        Z, Hf = ofdm_rx_ideal(y, 200, taps, True)
        # 去掉公共相位旋转（真实接收机用导频完成），只留子载波间干扰
        Zd = Z[:, [sc_index(k) for k in DATA_SC]]
        Zp = Z[:, [sc_index(k) for k in PILOT_SC]]
        Zd = Zd * np.exp(-1j * np.angle(Zp.mean(axis=1)))[:, None]
        ser = np.mean(decide(Zd) != idx)
        evm = np.sqrt(np.mean(np.abs(Zd - QPSK[idx]) ** 2))
        print(f"频偏 {pct:g}% 子载波间隔（{pct / 100 * df / 1e3:.2f} kHz）：EVM {evm * 100:.1f}%，"
              f"约 {-20 * math.log10(max(evm, 1e-6)):.1f} dB")
        ax.plot(Zd.ravel().real, Zd.ravel().imag, ".", ms=1, alpha=0.4)
        ax.set_xlim(-1.6, 1.6)
        ax.set_ylim(-1.6, 1.6)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(f"CFO {pct:g}% of spacing\nEVM {evm * 100:.1f}%", fontsize=9)
    out = a.output or "ofdm_cfo.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_papr(a):
    plt = _plt()
    rng = np.random.default_rng(5)
    _, _, x = ofdm_tx(4000, rng, cp=False)
    # 4 倍过采样以接近模拟波形的峰值
    X = np.fft.fft(x.reshape(-1, NFFT), axis=1)
    Xo = np.zeros((X.shape[0], NFFT * 4), complex)
    Xo[:, :NFFT // 2] = X[:, :NFFT // 2]
    Xo[:, -NFFT // 2:] = X[:, NFFT // 2:]
    xo = np.fft.ifft(Xo, axis=1)
    papr_ofdm = 10 * np.log10(np.max(np.abs(xo) ** 2, axis=1) / np.mean(np.abs(xo) ** 2, axis=1))
    # 单载波 QPSK，升余弦滚降 0.25 成形
    sym = QPSK[rng.integers(0, 4, 4000 * 64)]
    up = np.zeros(len(sym) * 4, complex)
    up[::4] = sym
    t = np.arange(-32, 33) / 4
    beta = 0.25
    with np.errstate(divide="ignore", invalid="ignore"):
        h = np.sinc(t) * np.cos(np.pi * beta * t) / (1 - (2 * beta * t) ** 2)
    h[~np.isfinite(h)] = np.pi / 4 * np.sinc(1 / (2 * beta))
    sc = np.convolve(up, h, mode="same").reshape(-1, NFFT * 4)
    papr_sc = 10 * np.log10(np.max(np.abs(sc) ** 2, axis=1) / np.mean(np.abs(sc) ** 2, axis=1))
    th = np.linspace(0, 13, 200)
    fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")
    for p, name in ((papr_sc, "single-carrier QPSK (roll-off 0.25)"), (papr_ofdm, "OFDM, 52 subcarriers")):
        ax.semilogy(th, [np.mean(p > v) for v in th], label=name)
        print(f"{name:<36} 99.9% 情况下峰均比不超过 {np.percentile(p, 99.9):.1f} dB")
    ax.set_xlabel("PAPR threshold (dB)")
    ax.set_ylabel("probability PAPR exceeds threshold")
    ax.set_ylim(1e-3, 1)
    ax.grid(alpha=0.3, which="both")
    ax.legend()
    out = a.output or "ofdm_papr.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("compare")
    p.add_argument("--delays", type=float, nargs="+", default=[0, 0.5, 1.2])
    p.add_argument("--gains", type=float, nargs="+", default=[0, -3, -6])
    p.add_argument("--snr", type=float, default=25)
    p.add_argument("--bw", type=float, default=10e6)
    p.add_argument("-o", "--output")
    p = sub.add_parser("cfo")
    p.add_argument("--offsets", type=float, nargs="+", default=[0, 2, 5, 10, 20])
    p.add_argument("-o", "--output")
    p = sub.add_parser("papr")
    p.add_argument("-o", "--output")
    p = sub.add_parser("params")
    p.add_argument("--bw", type=float, default=10e6)
    a = ap.parse_args()
    {"compare": cmd_compare, "cfo": cmd_cfo, "papr": cmd_papr, "params": cmd_params}[a.cmd](a)


if __name__ == "__main__":
    main()
