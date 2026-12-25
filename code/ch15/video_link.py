#!/usr/bin/env python3
"""《链路101》第 15 章：图传的码率、延迟与关键帧。

用法：
    python3 video_link.py raw --w 1920 --h 1080 --fps 30 --bitrate 8e6
        未压缩码率与压缩倍数
    python3 video_link.py budget [--plot]
        比较“按帧处理、30 fps”与“按条带处理、60 fps”两条图传流水线的延迟预算（示意）
    python3 video_link.py iframe --bitrate 8e6 --fps 30 --gop 30 --iratio 6 --net 8.4e6 [--plot]
        关键帧（I 帧）造成的周期性传输尖峰，以及帧内刷新的效果
    python3 video_link.py rate --phy 12e6 --mac 0.7 --fec 8 4 --headroom 0.8
        从物理层速率倒推可用的视频码率
    python3 video_link.py stats measure.csv
        统计实测延迟（CSV 一列 latency_ms），给出平均值、中位数、95% 分位
    python3 video_link.py timer [-o timer.html]
        生成一个毫秒计时网页，用于“拍秒表”法测延迟

MIT License
"""
import argparse
import csv
import statistics

PIPELINES = {
    "frame-based, 30 fps": [
        ("sensor exposure + readout", 20), ("ISP", 5), ("encoder (whole frame)", 33),
        ("packetize + FEC block", 8), ("air (avg P frame)", 27), ("FEC wait + reassembly", 8),
        ("decoder (whole frame)", 20), ("display buffer + vsync", 25),
    ],
    "slice-based, 60 fps": [
        ("sensor exposure + readout", 10), ("ISP", 2), ("encoder (slices)", 4),
        ("packetize + FEC block", 3), ("air (per slice)", 6), ("FEC wait + reassembly", 3),
        ("decoder (slices)", 4), ("display buffer + vsync", 9),
    ],
}


def cmd_raw(a):
    raw = a.w * a.h * 12 * a.fps  # YUV 4:2:0 每像素 12 bit
    print(f"{a.w}×{a.h} @ {a.fps:g} fps，YUV 4:2:0：未压缩约 {raw / 1e6:.0f} Mbps")
    if a.bitrate:
        print(f"压缩到 {a.bitrate / 1e6:g} Mbps，压缩倍数约 {raw / a.bitrate:.0f} 倍")


def cmd_budget(a):
    for name, steps in PIPELINES.items():
        tot = sum(v for _, v in steps)
        print(f"■ {name}：合计约 {tot} ms")
        for s, v in steps:
            print(f"    {s:<28}{v:>4} ms")
    if a.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plt.rcParams["axes.unicode_minus"] = False
        fig, ax = plt.subplots(figsize=(10, 3.6), layout="constrained")
        colors = plt.cm.tab10.colors
        labels = [s for s, _ in PIPELINES["frame-based, 30 fps"]]
        for row, (name, steps) in enumerate(PIPELINES.items()):
            left = 0
            for i, (s, v) in enumerate(steps):
                ax.barh(row, v, left=left, color=colors[i % 10], edgecolor="white",
                        label=labels[i] if row == 0 else None)
                if v >= 8:
                    ax.text(left + v / 2, row, str(v), ha="center", va="center", fontsize=8, color="white")
                left += v
            ax.text(left + 2, row, f"{left} ms", va="center", fontsize=9)
        ax.set_yticks(range(len(PIPELINES)))
        ax.set_yticklabels(list(PIPELINES))
        ax.invert_yaxis()
        ax.set_xlabel("latency (ms), illustrative")
        ax.set_xlim(0, 170)
        ax.legend(ncol=4, fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.28))
        out = a.output or "latency_budget.png"
        fig.savefig(out, dpi=120)
        print("->", out)


def cmd_iframe(a):
    per_gop = a.bitrate * a.gop / a.fps
    p = per_gop / (a.iratio + a.gop - 1)
    i = a.iratio * p
    flat = per_gop / a.gop
    print(f"码率 {a.bitrate / 1e6:g} Mbps，{a.fps:g} fps，GOP {a.gop}，I 帧是 P 帧的 {a.iratio:g} 倍")
    print(f"  P 帧约 {p / 1e3:.0f} kbit，I 帧约 {i / 1e3:.0f} kbit")
    print(f"  净吞吐 {a.net / 1e6:g} Mbps 下的空口时间：P 帧 {p / a.net * 1e3:.0f} ms，I 帧 {i / a.net * 1e3:.0f} ms")
    print(f"  采用帧内刷新后，每帧约 {flat / 1e3:.0f} kbit，空口时间 {flat / a.net * 1e3:.0f} ms")
    if a.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plt.rcParams["axes.unicode_minus"] = False
        n = 3 * a.gop
        t = [k / a.fps * 1e3 for k in range(n)]
        gop_air = [(i if k % a.gop == 0 else p) / a.net * 1e3 for k in range(n)]
        flat_air = [flat / a.net * 1e3] * n
        fig, ax = plt.subplots(figsize=(10, 3.8), layout="constrained")
        ax.bar(t, gop_air, width=1e3 / a.fps * 0.8, label="I/P frames (periodic key frame)")
        ax.plot(t, flat_air, "r-", lw=1.5, label="intra refresh (key frame spread over all frames)")
        ax.axhline(1e3 / a.fps, color="0.4", ls=":", lw=0.8)
        ax.text(t[-1], 1e3 / a.fps + 3, "frame interval", ha="right", fontsize=8, color="0.3")
        ax.set_xlabel("time (ms)")
        ax.set_ylabel("air time of each frame (ms)")
        ax.set_title("A key frame takes several frame intervals to send: a latency spike every GOP")
        ax.legend(loc="upper center", bbox_to_anchor=(0.255, 0.95), fontsize=7.8)
        ax.grid(alpha=0.3, axis="y")
        out = a.output or "iframe_burst.png"
        fig.savefig(out, dpi=120)
        print("->", out)


def cmd_rate(a):
    net = a.phy * a.mac
    k, m = a.fec
    after_fec = net * k / (k + m)
    video = after_fec * a.headroom
    print(f"物理层 {a.phy / 1e6:g} Mbps × 协议开销系数 {a.mac:g} = 净吞吐 {net / 1e6:.1f} Mbps")
    print(f"包级纠删 {k}+{m}（码率 {k}/{k + m}）后 = {after_fec / 1e6:.1f} Mbps")
    print(f"再留 {100 - a.headroom * 100:.0f}% 余地应对波动 = 建议视频码率 {video / 1e6:.1f} Mbps")


def cmd_stats(a):
    v = [float(r["latency_ms"]) for r in csv.DictReader(open(a.csv))]
    v.sort()
    p95 = v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]
    print(f"{len(v)} 次测量：平均 {statistics.mean(v):.1f} ms，中位数 {statistics.median(v):.1f} ms，"
          f"95% 分位 {p95:.1f} ms，最小 {v[0]:.1f} ms，最大 {v[-1]:.1f} ms")


TIMER_HTML = """<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8"><title>毫秒计时器</title>
<style>body{margin:0;background:#000;color:#fff;font-family:monospace;display:flex;
height:100vh;align-items:center;justify-content:center;flex-direction:column}
#t{font-size:18vw;letter-spacing:.05em}#hint{font-size:2vw;color:#888}</style></head>
<body><div id="t">0000.000</div>
<div id="hint">《链路101》第 15 章 · 显示器刷新率越高，读数越准（60 Hz 时分辨率约 17 ms）</div>
<script>
const t0 = performance.now(), el = document.getElementById('t');
function f(){ const s = (performance.now() - t0) / 1000; el.textContent = s.toFixed(3).padStart(8,'0');
requestAnimationFrame(f);} f();
</script></body></html>
"""


def cmd_timer(a):
    out = a.output or "timer.html"
    open(out, "w", encoding="utf-8").write(TIMER_HTML)
    print("->", out, "（用浏览器全屏打开）")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("raw")
    p.add_argument("--w", type=int, default=1920)
    p.add_argument("--h", type=int, default=1080)
    p.add_argument("--fps", type=float, default=30)
    p.add_argument("--bitrate", type=float)
    p = sub.add_parser("budget")
    p.add_argument("--plot", action="store_true")
    p.add_argument("-o", "--output")
    p = sub.add_parser("iframe")
    p.add_argument("--bitrate", type=float, default=8e6)
    p.add_argument("--fps", type=float, default=30)
    p.add_argument("--gop", type=int, default=30)
    p.add_argument("--iratio", type=float, default=6)
    p.add_argument("--net", type=float, default=8.4e6)
    p.add_argument("--plot", action="store_true")
    p.add_argument("-o", "--output")
    p = sub.add_parser("rate")
    p.add_argument("--phy", type=float, default=12e6)
    p.add_argument("--mac", type=float, default=0.7)
    p.add_argument("--fec", type=int, nargs=2, default=[8, 4])
    p.add_argument("--headroom", type=float, default=0.8)
    p = sub.add_parser("stats")
    p.add_argument("csv")
    p = sub.add_parser("timer")
    p.add_argument("-o", "--output")
    a = ap.parse_args()
    {"raw": cmd_raw, "budget": cmd_budget, "iframe": cmd_iframe, "rate": cmd_rate,
     "stats": cmd_stats, "timer": cmd_timer}[a.cmd](a)


if __name__ == "__main__":
    main()
