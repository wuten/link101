#!/usr/bin/env python3
"""《链路101》第 10 章实验：用 RTL-SDR 录下 GPS L1 信号，再用相关运算把卫星“捞”出来。

GPS 民用信号在接收机里比噪声低约 20 dB，频谱上什么也看不见；
但只要用每颗卫星的 C/A 码做相关，就能看到明显的峰值。这就是扩频处理增益。

用法：
    python3 gps_acq.py selftest
        生成一段含 4 颗“卫星”、信噪比 −20 dB 的合成信号并捕获，验证程序
    python3 gps_acq.py acquire gps.bin [--fs 2.048e6] [--ms 10] [--prn 1-32]
        对 rtl_sdr 录制的 8 位 IQ 文件做捕获，列出每颗卫星的峰值比与多普勒
    python3 gps_acq.py spectrum gps.bin [--fs 2.048e6]
        画出录制信号的功率谱：你会发现它只是一片噪声

录制示例（需要有源 GPS 天线并开启 RTL-SDR 的偏置供电）：
    rtl_sdr -f 1575420000 -s 2048000 -g 40 -n 4096000 gps.bin

MIT License
"""
import argparse
import math

import numpy as np

CHIP_RATE = 1.023e6
CODE_LEN = 1023
# C/A 码 G2 相位选择抽头（IS-GPS-200），PRN 1–32
G2_TAPS = {
    1: (2, 6), 2: (3, 7), 3: (4, 8), 4: (5, 9), 5: (1, 9), 6: (2, 10), 7: (1, 8), 8: (2, 9),
    9: (3, 10), 10: (2, 3), 11: (3, 4), 12: (5, 6), 13: (6, 7), 14: (7, 8), 15: (8, 9), 16: (9, 10),
    17: (1, 4), 18: (2, 5), 19: (3, 6), 20: (4, 7), 21: (5, 8), 22: (6, 9), 23: (1, 3), 24: (4, 6),
    25: (5, 7), 26: (6, 8), 27: (7, 9), 28: (8, 10), 29: (1, 6), 30: (2, 7), 31: (3, 8), 32: (4, 9),
}


def ca_code(prn):
    """生成 1023 码片的 C/A 码，取值 ±1。"""
    g1 = [1] * 10
    g2 = [1] * 10
    t1, t2 = G2_TAPS[prn]
    out = np.empty(CODE_LEN, dtype=np.int8)
    for i in range(CODE_LEN):
        bit = g1[9] ^ g2[t1 - 1] ^ g2[t2 - 1]
        out[i] = 1 - 2 * bit  # 0 → +1，1 → −1
        f1 = g1[2] ^ g1[9]
        f2 = g2[1] ^ g2[2] ^ g2[5] ^ g2[7] ^ g2[8] ^ g2[9]
        g1 = [f1] + g1[:9]
        g2 = [f2] + g2[:9]
    return out


def first_chips_octal(prn):
    """前 10 个码片（0/1）的八进制表示，用于与 IS-GPS-200 表格核对。"""
    bits = (1 - ca_code(prn)[:10]) // 2
    return format(int("".join(str(b) for b in bits), 2), "o")


def sampled_code(prn, fs, n):
    idx = (np.arange(n) * CHIP_RATE / fs).astype(int) % CODE_LEN
    return ca_code(prn)[idx].astype(float)


def acquire(iq, fs, prns, dop_max=5000, dop_step=250, n_ms=10):
    """非相干累加 n_ms 个 1 ms 相关结果，返回 {prn: (峰值比, 多普勒, 码相位)}。"""
    n = int(round(fs * 1e-3))
    blocks = iq[: n * n_ms].reshape(n_ms, n)
    t = np.arange(n) / fs
    dops = np.arange(-dop_max, dop_max + 1, dop_step)
    res = {}
    for prn in prns:
        code_f = np.conj(np.fft.fft(sampled_code(prn, fs, n)))
        best = (0, 0, 0)
        grid = np.zeros((len(dops), n))
        for i, fd in enumerate(dops):
            lo = np.exp(-2j * np.pi * fd * t)
            acc = np.zeros(n)
            for b in blocks:
                acc += np.abs(np.fft.ifft(np.fft.fft(b * lo) * code_f)) ** 2
            grid[i] = acc
        k = np.unravel_index(np.argmax(grid), grid.shape)
        peak = grid[k]
        # 次峰：排除最高峰附近 ±2 个码片的位置
        row = grid[k[0]].copy()
        w = int(2 * fs / CHIP_RATE) + 1
        lo_i, hi_i = max(0, k[1] - w), min(n, k[1] + w + 1)
        row[lo_i:hi_i] = 0
        ratio = peak / max(row.max(), 1e-30)
        res[prn] = (ratio, dops[k[0]], k[1] * CHIP_RATE / fs)
    return res


def load_rtl(path, max_samples=None):
    raw = np.fromfile(path, dtype=np.uint8, count=-1 if max_samples is None else 2 * max_samples)
    raw = raw.astype(np.float32) - 127.5
    return raw[0::2] + 1j * raw[1::2]


def parse_prns(s):
    out = []
    for part in s.split(","):
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def report(res, thresh):
    print(f"{'PRN':>4}{'峰值比':>8}{'多普勒(Hz)':>12}{'码相位(码片)':>14}")
    for prn, (r, fd, ph) in sorted(res.items(), key=lambda x: -x[1][0]):
        mark = "  ← 捕获" if r >= thresh else ""
        print(f"{prn:>4}{r:>8.2f}{fd:>12.0f}{ph:>14.1f}{mark}")


def cmd_selftest(a):
    for prn, octal in ((1, "1440"), (2, "1620"), (3, "1710"), (4, "1744")):
        got = first_chips_octal(prn)
        print(f"PRN {prn} 前 10 码片八进制 {got}（IS-GPS-200 表为 {octal}）{'✓' if got == octal else '✗'}")
    rng = np.random.default_rng(7)
    fs, n_ms = 2.048e6, a.ms
    n = int(fs * 1e-3) * n_ms
    t = np.arange(n) / fs
    sats = {3: 1250, 11: -2750, 19: 500, 27: 3500}
    sig = np.zeros(n, complex)
    amp = math.sqrt(10 ** (a.snr / 10))  # 噪声功率为 1
    for prn, fd in sats.items():
        shift = rng.integers(0, 1023)
        idx = ((np.arange(n) * CHIP_RATE / fs).astype(int) + shift) % CODE_LEN
        sig += amp * ca_code(prn)[idx] * np.exp(2j * np.pi * fd * t)
    noise = (rng.normal(size=n) + 1j * rng.normal(size=n)) / math.sqrt(2)
    iq = sig + noise
    print(f"\n合成信号：每颗卫星 SNR {a.snr:g} dB（2.048 MHz 带宽内），卫星 {list(sats)}，多普勒 {list(sats.values())} Hz")
    res = acquire(iq, fs, range(1, 33), n_ms=n_ms)
    report(res, a.thresh)
    if a.plot:
        _spectrum(iq, fs, "selftest_spectrum.png", "synthetic GPS: 4 satellites at SNR %g dB" % a.snr)
        _bars(res, a.thresh, "selftest_acq.png")


def cmd_acquire(a):
    iq = load_rtl(a.file, int(a.fs * 1e-3) * (a.ms + 5))
    iq = iq[int(a.fs * 1e-3) * 5:]  # 丢掉开头 5 ms，避开设备启动瞬态
    iq -= iq.mean()
    res = acquire(iq, a.fs, parse_prns(a.prn), dop_max=a.dop_max, n_ms=a.ms)
    report(res, a.thresh)
    if a.plot:
        _bars(res, a.thresh, a.file.rsplit(".", 1)[0] + "_acq.png")


def cmd_spectrum(a):
    iq = load_rtl(a.file, int(a.fs * 0.2))
    iq -= iq.mean()
    _spectrum(iq, a.fs, a.file.rsplit(".", 1)[0] + "_spectrum.png", "recorded L1 band")


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def _spectrum(iq, fs, out, title):
    plt = _plt()
    nfft = 2048
    segs = len(iq) // nfft
    p = np.mean(np.abs(np.fft.fftshift(np.fft.fft(iq[: segs * nfft].reshape(segs, nfft), axis=1), axes=1)) ** 2, axis=0)
    f = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs)) / 1e3
    fig, ax = plt.subplots(figsize=(9, 3.8), layout="constrained")
    ax.plot(f, 10 * np.log10(p / np.median(p)), lw=0.8)
    ax.set_ylim(-6, 6)
    ax.set_xlabel("offset from 1575.42 MHz (kHz)")
    ax.set_ylabel("PSD relative to median (dB)")
    ax.set_title(title + " - nothing but noise")
    ax.grid(alpha=0.3)
    fig.savefig(out, dpi=120)
    print("->", out)


def _bars(res, thresh, out):
    plt = _plt()
    prns = sorted(res)
    r = [res[p][0] for p in prns]
    fig, ax = plt.subplots(figsize=(9, 3.8), layout="constrained")
    ax.bar(prns, r, color=["C3" if x >= thresh else "C0" for x in r])
    ax.axhline(thresh, color="0.4", ls=":")
    ax.set_xlabel("PRN")
    ax.set_ylabel("peak / second peak")
    ax.set_title("after correlating with each C/A code, satellites stand out")
    ax.set_xticks(prns)
    ax.tick_params(axis="x", labelsize=7)
    fig.savefig(out, dpi=120)
    print("->", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("selftest")
    p.add_argument("--snr", type=float, default=-20)
    p.add_argument("--ms", type=int, default=10)
    p.add_argument("--thresh", type=float, default=2.5)
    p.add_argument("--plot", action="store_true")
    p = sub.add_parser("acquire")
    p.add_argument("file")
    p.add_argument("--fs", type=float, default=2.048e6)
    p.add_argument("--ms", type=int, default=10)
    p.add_argument("--prn", default="1-32")
    p.add_argument("--dop-max", type=float, default=5000,
                   help="多普勒搜索范围 ±Hz；RTL-SDR 晶振偏差大时要加大，1 ppm 约 1.6 kHz")
    p.add_argument("--thresh", type=float, default=2.5)
    p.add_argument("--plot", action="store_true")
    p = sub.add_parser("spectrum")
    p.add_argument("file")
    p.add_argument("--fs", type=float, default=2.048e6)
    a = ap.parse_args()
    {"selftest": cmd_selftest, "acquire": cmd_acquire, "spectrum": cmd_spectrum}[a.cmd](a)


if __name__ == "__main__":
    main()
