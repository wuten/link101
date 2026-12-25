#!/usr/bin/env python3
"""《链路101》第 1 章实验：把 rtl_power 的 CSV 输出画成瀑布图。

用法：
    python3 plot_rtl_power.py baseline.csv [signal.csv ...]

每个 CSV 画一张瀑布图（横轴频率，纵轴时间，颜色为功率 dB），
并在下方画出整段时间内每个频点的最大功率，便于对比本底与信号。
输出 PNG 与 CSV 同名，放在同一目录。

MIT License
"""
import sys
from collections import OrderedDict

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def load_rtl_power(path):
    """读取 rtl_power CSV，返回 (频率数组 Hz, 时间标签列表, 功率矩阵 dB)。

    rtl_power 每行格式：日期, 时间, 起始Hz, 终止Hz, 步进Hz, 采样数, dB1, dB2, ...
    一次扫描跨越较宽频段时，会被拆成多行，这里按时间戳拼接。
    """
    sweeps = OrderedDict()
    for line in open(path):
        cols = [c.strip() for c in line.split(",")]
        if len(cols) < 7:
            continue
        stamp = cols[0] + " " + cols[1]
        f_lo, step = float(cols[2]), float(cols[4])
        vals = []
        for c in cols[6:]:
            try:
                vals.append(float(c))
            except ValueError:
                vals.append(np.nan)
        freqs = f_lo + step * np.arange(len(vals))
        sweeps.setdefault(stamp, []).append((freqs, np.array(vals)))

    times, rows, freq_axis = [], [], None
    for stamp, segs in sweeps.items():
        segs.sort(key=lambda s: s[0][0])
        f = np.concatenate([s[0] for s in segs])
        p = np.concatenate([s[1] for s in segs])
        if freq_axis is None:
            freq_axis = f
        if len(p) != len(freq_axis):  # 最后一行可能不完整
            continue
        times.append(stamp)
        rows.append(p)
    if not rows:
        raise SystemExit(f"{path}: 没有读到有效数据")
    return freq_axis, times, np.vstack(rows)


def plot(path, vmin=None, vmax=None):
    f, times, p = load_rtl_power(path)
    f_mhz = f / 1e6
    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(10, 7), sharex=True, layout="constrained", gridspec_kw={"height_ratios": [3, 1]}
    )
    im = ax1.imshow(
        p, aspect="auto", origin="upper", cmap="viridis",
        extent=[f_mhz[0], f_mhz[-1], len(times), 0], vmin=vmin, vmax=vmax,
    )
    ax1.set_ylabel("time (s)")
    ax1.set_title(path)
    fig.colorbar(im, ax=[ax1, ax2], label="power (dB, uncalibrated)", fraction=0.04, pad=0.02)

    ax2.plot(f_mhz, np.nanmax(p, axis=0), lw=0.8, label="max hold")
    ax2.plot(f_mhz, np.nanmedian(p, axis=0), lw=0.8, label="median")
    ax2.set_xlabel("frequency (MHz)")
    ax2.set_ylabel("dB")
    ax2.legend(loc="upper right")
    ax2.grid(alpha=0.3)

    out = path.rsplit(".", 1)[0] + ".png"
    fig.savefig(out, dpi=120)
    print(f"{path}: {len(times)} 次扫描, {f_mhz[0]:.3f}-{f_mhz[-1]:.3f} MHz -> {out}")
    return p


def main(paths):
    if not paths:
        raise SystemExit(__doc__)
    # 所有图使用同一色标范围，方便对比本底与信号
    allp = np.concatenate([load_rtl_power(x)[2].ravel() for x in paths])
    vmin, vmax = np.nanpercentile(allp, 1), np.nanpercentile(allp, 99.9)
    for x in paths:
        plot(x, vmin, vmax)


if __name__ == "__main__":
    main(sys.argv[1:])
