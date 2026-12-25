#!/usr/bin/env python3
"""《链路101》第 18 章：断链了怎么办——用飞行日志给链路“看病”。

思路：先用链路预算算出“这个位置本该收到多强的信号”，再看实测与预测的差（残差）
怎样随距离、机头方向、地点和时间变化。不同病因留下的“指纹”不同：
    整体偏弱（残差始终为负）     → 天线、馈线、极化、功率设置
    随机头方向周期性下跌         → 机身遮挡、天线方向图
    RSSI 正常而 SNR 掉、且扎堆在某地 → 干扰
    信号余量充足时突然全断       → 设备：供电、接头、接收机重启
    残差正常、余量随距离耗尽       → 真的飞远了（或被遮挡）

用法：
    python3 link_doctor.py demo                       生成四段合成飞行日志（文件名带 synthetic）
    python3 link_doctor.py [--cfg my_link.json] diagnose flight.csv
    python3 link_doctor.py plot flight.csv [-o fig.png]   画 RSSI/预测、SNR、LQ 三联图
    python3 link_doctor.py gallery [-o fig.png]       四种病因的残差“指纹”对照图
    python3 link_doctor.py card [-o card.md]          输出外场故障排查流程卡

日志格式（CSV，每行一个采样，建议 10 Hz，来自飞控黑匣子或接收机日志）：
    t_s, x_m, y_m, alt_m, heading_deg, rssi_dbm, snr_db, lq_pct, rx_uptime_s, failsafe
    lq_pct 为最近 1 s 的收包率（%）；
    x/y 为相对地面站的东/北坐标；heading 为机头方向（0=北，顺时针）；
    断链期间 rssi/snr 可留空；failsafe 为 0/1。

MIT License
"""
import argparse
import csv
import json
import math
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CFG = os.path.join(HERE, "qihang1_v2_uplink.json")
LOGS = ["flight_A_weak_synthetic.csv", "flight_B_interference_synthetic.csv",
        "flight_C_attitude_synthetic.csv", "flight_D_reboot_synthetic.csv"]
TITLES = {"A": "A 整体偏弱（机载天线接头脱开）", "B": "B 干扰（某片区域噪声抬高）",
          "C": "C 机头方向（机身遮挡）", "D": "D 设备（接收机重启）"}


# --------------------------------------------------------------------------
# 预测
# --------------------------------------------------------------------------
def load_cfg(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def fspl_db(f_mhz, d_km):
    return 32.45 + 20 * math.log10(f_mhz) + 20 * math.log10(max(d_km, 1e-3))


def slant_km(x, y, alt, cfg):
    return math.sqrt(x * x + y * y + (alt - cfg["station_h_m"]) ** 2) / 1000


def predicted_rssi(x, y, alt, cfg):
    """R18.4：预测 RSSI = EIRP − 自由空间损耗 + 接收天线增益 − 接收馈线损耗。"""
    return cfg["eirp_dbm"] - fspl_db(cfg["f_mhz"], slant_km(x, y, alt, cfg)) + cfg["rx_gain_dbi"] - cfg["rx_loss_db"]


def rel_bearing(x, y, heading):
    """地面站相对机头的方位：0° 表示机头对着地面站，180° 表示机尾对着地面站。"""
    to_station = math.degrees(math.atan2(-x, -y)) % 360  # 0=北，顺时针
    d = (to_station - heading + 180) % 360 - 180
    return abs(d)


# --------------------------------------------------------------------------
# 合成数据
# --------------------------------------------------------------------------
def flight_path(start=(0.0, 0.0, 0.0, 2.0), rth=False):
    """出航 3.4 km → 往返三条测线 → 返航。高度 100 m（低于 120 m，适飞空域）。
    rth=True 时从 start 位置直接返航（模拟失控保护触发后的飞控动作）。"""
    pts, dt, v = [], 0.1, 12.0
    t, x, y, alt = start

    def go(tx, ty, talt=None):
        nonlocal x, y, alt, t
        talt = alt if talt is None else talt
        dx, dy = tx - x, ty - y
        dist = math.hypot(dx, dy)
        hdg = math.degrees(math.atan2(dx, dy)) % 360 if dist > 0 else 0
        n = max(1, int(max(dist, abs(talt - alt) * 4) / v / dt))
        for i in range(n):
            x += dx / n
            y += dy / n
            alt += (talt - alt) / (n - i)
            t += dt
            pts.append((t, x, y, alt, hdg))

    if rth:
        go(0, 0)
        go(0, 0, 2)
        return pts
    go(0, 0, 100)
    go(0, 3000)
    for i, yy in enumerate([3000, 3200, 3400]):
        go(-600 if i % 2 == 0 else 600, yy)
        if i < 2:
            go(x, yy + 200)
    go(0, 0)
    go(0, 0, 2)
    return pts


def simulate(kind, cfg, seed=1):
    rnd = random.Random(seed)
    rows, last_ok, up0, fs = [], 0.0, 0.0, False
    nf, smin = cfg["noise_floor_dbm"], cfg["snr_min_db"]
    reboot = (520.0, 521.5) if kind == "D" else None
    shadow = 0.0
    path, i, rth = flight_path(), 0, False
    win = []  # 最近 1 s（10 行 × 15 包 = 150 包）的收包数，LQ 按此统计
    while i < len(path):
        t, x, y, alt, hdg = path[i]
        i += 1
        pr = predicted_rssi(x, y, alt, cfg)
        shadow = 0.9 * shadow + 0.1 * rnd.gauss(0, 2.0)  # 慢变阴影衰落
        extra, noise = 0.0, nf
        if kind == "A":
            extra = -25.0
        if kind == "C":
            rb = rel_bearing(x, y, hdg)
            extra = -14.0 * max(0.0, (rb - 110) / 70) ** 1.5
        if kind == "B" and 2600 < y < 3500 and -700 < x < 0:
            noise = nf + 24.0
        mean_rssi = pr + extra + shadow
        # 一行 = 0.1 s = 15 个遥控包（150 Hz），每包独立小尺度衰落（近似 Rician，取高斯 2.5 dB）
        ok = 0
        in_reboot = reboot and reboot[0] <= t < reboot[1]
        for k in range(15):
            inst = mean_rssi + rnd.gauss(0, 2.5) - (rnd.expovariate(1.0) * 4 if rnd.random() < 0.05 else 0)
            snr = inst - noise if noise == nf else inst - 10 * math.log10(10 ** (noise / 10) + 10 ** (nf / 10))
            if snr >= smin and not in_reboot:
                ok += 1
                last_ok = t
        if reboot and t >= reboot[1] and up0 == 0.0:
            up0 = reboot[1]
        uptime = (t - up0) if not in_reboot else None
        fs = (t - last_ok) >= cfg["failsafe_s"]
        if fs and not rth:  # 飞控执行返航：用返航航线替换剩余航线
            rth = True
            path, i = flight_path(start=(t, x, y, alt), rth=True), 0
        if ok == 0:
            rssi_s = snr_s = ""
        else:
            rssi_s = f"{mean_rssi + rnd.gauss(0, 0.5):.1f}"
            n_eff = 10 * math.log10(10 ** (noise / 10) + (10 ** (nf / 10) if noise != nf else 0))
            snr_s = f"{mean_rssi - n_eff + rnd.gauss(0, 0.5):.1f}"
        win = (win + [ok])[-10:]
        rows.append([f"{t:.1f}", f"{x:.0f}", f"{y:.0f}", f"{alt:.0f}", f"{hdg:.0f}", rssi_s, snr_s,
                     f"{sum(win) / (15 * len(win)) * 100:.0f}", "" if uptime is None else f"{uptime:.1f}", int(fs)])
    return rows


HEADER = ["t_s", "x_m", "y_m", "alt_m", "heading_deg", "rssi_dbm", "snr_db", "lq_pct", "rx_uptime_s", "failsafe"]


def cmd_demo(a):
    cfg = load_cfg(a.cfg)
    for name, kind in zip(LOGS, "ABCD"):
        rows = simulate(kind, cfg, seed=ord(kind))
        with open(os.path.join(HERE, name), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(HEADER)
            w.writerows(rows)
        print(f"已生成 {name}（{len(rows)} 行，合成数据）")


# --------------------------------------------------------------------------
# 诊断
# --------------------------------------------------------------------------
def read_log(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            d = {k: (float(v) if v not in ("", None) else None) for k, v in r.items()}
            out.append(d)
    return out


def median(v):
    v = sorted(v)
    n = len(v)
    if n == 0:
        return None
    m = v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2
    return round(m, 1) + 0.0  # 避免打印出 −0.0


def analyze(rows, cfg):
    nf = cfg["noise_floor_dbm"]
    air = [r for r in rows if r["alt_m"] is not None and r["alt_m"] >= 20]
    for r in air:
        r["pred"] = predicted_rssi(r["x_m"], r["y_m"], r["alt_m"], cfg)
        r["dist_km"] = slant_km(r["x_m"], r["y_m"], r["alt_m"], cfg)
        r["rb"] = rel_bearing(r["x_m"], r["y_m"], r["heading_deg"])
        r["resid"] = None if r["rssi_dbm"] is None else r["rssi_dbm"] - r["pred"]
        r["snr_def"] = None if (r["rssi_dbm"] is None or r["snr_db"] is None) else (r["rssi_dbm"] - nf) - r["snr_db"]
    res = [r["resid"] for r in air if r["resid"] is not None]
    nose = [r["resid"] for r in air if r["resid"] is not None and r["rb"] < 60]
    tail = [r["resid"] for r in air if r["resid"] is not None and r["rb"] > 135]
    intf = [r for r in air if r["snr_def"] is not None and r["snr_def"] > 6]
    # 断链事件：LQ（最近 1 s 的收包率）低于 50% 的连续段（间隔不足 2 s 的合并）
    roll = [r["lq_pct"] or 0 for r in rows]
    events, cur = [], None
    for i, r in enumerate(rows):
        if roll[i] < 50:
            if cur and r["t_s"] - rows[cur["i1"]]["t_s"] < 2.0:
                cur["i1"] = i
            else:
                cur = {"i0": i, "i1": i}
                events.append(cur)
    for e in events:
        i0 = max(0, e["i0"] - 9)  # 往前退 1 s：LQ 是 1 s 窗口统计，滞后约 1 s
        e["i0"] = i0
        prior = [rows[j] for j in range(max(0, i0 - 50), i0) if rows[j]["snr_db"] is not None]
        e["t0"], e["t1"] = rows[i0]["t_s"], rows[e["i1"]]["t_s"]
        e["prior_margin"] = median([p["snr_db"] - cfg["snr_min_db"] for p in prior]) if prior else None
        fsj = [j for j in range(i0, e["i1"] + 1) if rows[j]["failsafe"]]
        e["fs"] = bool(fsj)
        if fsj:
            r = rows[fsj[0]]
            e["fs_t"], e["fs_km"] = r["t_s"], slant_km(r["x_m"], r["y_m"], r["alt_m"], cfg)
        ups = [rows[j]["rx_uptime_s"] for j in range(max(0, i0 - 1), min(len(rows), e["i1"] + 2))]
        ups = [u for u in ups if u is not None]
        e["reboot"] = any(b < a for a, b in zip(ups, ups[1:]))
        x, y, al = rows[i0]["x_m"], rows[i0]["y_m"], rows[i0]["alt_m"]
        e["dist_km"] = slant_km(x, y, al, cfg)
        e["xy"] = (x, y)
    return dict(air=air, res_med=median(res), nose=median(nose), tail=median(tail), n_tail=len(tail),
                intf=intf, n_valid=sum(1 for r in air if r["snr_def"] is not None), events=events)


def cmd_diagnose(a):
    cfg = load_cfg(a.cfg)
    rows = read_log(a.file)
    A = analyze(rows, cfg)
    print(f"== {os.path.basename(a.file)} ==")
    print(f"残差（实测 − 预测 RSSI）中位数：{A['res_med']:+.1f} dB")
    if A["nose"] is not None and A["tail"] is not None:
        print(f"机头对站时残差中位数 {A['nose']:+.1f} dB；机尾对站时 {A['tail']:+.1f} dB"
              f"（{A['n_tail']} 个采样）")
    frac = len(A["intf"]) / max(1, A["n_valid"])
    print(f"SNR 亏损 > 6 dB 的采样：{len(A['intf'])} 个（占 {frac * 100:.1f}%）")
    print(f"断链/严重降级事件（LQ < 50%）：{len(A['events'])} 次")
    for e in A["events"][:6]:
        pm = "未知" if e["prior_margin"] is None else f"{e['prior_margin']:+.1f} dB"
        print(f"  t = {e['t0']:.1f}～{e['t1']:.1f} s，距离 {e['dist_km']:.2f} km，事前 SNR 余量 {pm}，"
              f"{('t = %.1f s 在 %.2f km 处触发失控保护' % (e['fs_t'], e['fs_km'])) if e['fs'] else '未触发失控保护'}{'，接收机运行时间归零（重启）' if e['reboot'] else ''}")
    print("\n诊断：")
    found = False
    if A["res_med"] is not None and A["res_med"] < -8:
        found = True
        print(f"  ● 整体偏弱：实测比预测低约 {-A['res_med']:.0f} dB，且与方向、地点无关。"
              "先查天线接头、馈线、天线型号与极化、发射功率设置（R18.4）。")
    if A["nose"] is not None and A["tail"] is not None and A["nose"] - A["tail"] > 6:
        found = True
        print(f"  ● 方向相关：机尾对着地面站时比机头对站低约 {A['nose'] - A['tail']:.0f} dB。"
              "查机载天线位置（机身、电池、云台遮挡）和方向图；返航段让机头朝向地面站（R18.2）。")
    if frac > 0.02:
        found = True
        xs = [r["x_m"] for r in A["intf"]]
        ys = [r["y_m"] for r in A["intf"]]
        print(f"  ● 干扰：RSSI 符合预测而 SNR 偏低，集中在 x {min(xs):.0f}～{max(xs):.0f} m、"
              f"y {min(ys):.0f}～{max(ys):.0f} m。到该区域做频谱监测（只收不发），"
              "考虑缩小跳频信道表、换频段或调整航线（R18.3）。")
    for e in A["events"]:
        if e["reboot"] or (e["prior_margin"] is not None and e["prior_margin"] > 15 and frac <= 0.02):
            found = True
            print(f"  ● 设备：t = {e['t0']:.1f} s 事前 SNR 余量 {e['prior_margin']:+.0f} dB 仍很充足，"
                  f"{'接收机运行时间归零，' if e['reboot'] else ''}属于“突变型”。"
                  "查接收机供电（电压跌落、BEC 过载）、接插件、振动（R18.2）。")
    if not found:
        far = max((r["dist_km"] for r in A["air"]), default=0)
        print(f"  ● 未见明显异常指纹。最远 {far:.2f} km；若余量随距离耗尽，是真的到了链路边缘，"
              "回到第 7 章重算预算。")
    print("\n本结论基于“实测与预测的差”做的模式判断，只给排查方向，仍需到现场逐项验证（R18.7）。")


# --------------------------------------------------------------------------
# 作图
# --------------------------------------------------------------------------
def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def cmd_plot(a):
    plt = _plt()
    cfg = load_cfg(a.cfg)
    rows = read_log(a.file)
    A = analyze(rows, cfg)
    air = A["air"]
    t = [r["t_s"] for r in air]
    fig, ax = plt.subplots(3, 1, figsize=(8, 6.6), sharex=True)
    ax[0].plot(t, [r["pred"] for r in air], color="#888", lw=1.5, label="预测 RSSI（链路预算）")
    ax[0].plot(t, [r["rssi_dbm"] if r["rssi_dbm"] is not None else math.nan for r in air], color="#4c78a8",
               lw=0.8, label="实测 RSSI")
    ax[0].axhline(cfg["sensitivity_dbm"], color="#e45756", ls="--", lw=1, label="灵敏度")
    ax[0].set_ylabel("dBm")
    ax[0].legend(fontsize=7, loc="lower left", ncol=3)
    ax[1].plot(t, [r["snr_db"] if r["snr_db"] is not None else math.nan for r in air], color="#54a24b", lw=0.8,
               label="实测 SNR")
    ax[1].plot(t, [r["pred"] - cfg["noise_floor_dbm"] for r in air], color="#888", lw=1.2, label="预测 SNR")
    ax[1].axhline(cfg["snr_min_db"], color="#e45756", ls="--", lw=1, label="门限")
    ax[1].set_ylabel("dB")
    ax[1].legend(fontsize=7, loc="lower left", ncol=3)
    ax[2].plot(t, [r["lq_pct"] for r in air], color="#f58518", lw=0.8)
    fs = [r["t_s"] for r in air if r["failsafe"]]
    if fs:
        ax[2].axvspan(min(fs), max(fs), color="#e45756", alpha=0.2, label="失控保护")
        ax[2].legend(fontsize=7, loc="lower left")
    ax[2].set_ylabel("LQ（%）")
    ax[2].set_xlabel("时间（s）")
    ax[2].set_ylim(-5, 105)
    fig.suptitle(a.title or os.path.basename(a.file), fontsize=10)
    fig.tight_layout()
    fig.savefig(a.output, dpi=150)
    print(f"已保存 {a.output}")


def cmd_gallery(a):
    plt = _plt()
    cfg = load_cfg(a.cfg)
    fig, axes = plt.subplots(2, 2, figsize=(10, 6.2), sharey=True)
    for ax, name, k in zip(axes.flat, LOGS, "ABCD"):
        A = analyze(read_log(os.path.join(HERE, name)), cfg)
        air = A["air"]
        t = [r["t_s"] for r in air]
        ax.plot(t, [r["resid"] if r["resid"] is not None else math.nan for r in air], lw=0.7, color="#4c78a8",
                label="RSSI 残差（实测 − 预测）")
        ax.plot(t, [-r["snr_def"] if r["snr_def"] is not None else math.nan for r in air], lw=0.7,
                color="#e45756", label="SNR 残差（实测 − 按 RSSI 推算）")
        for e in A["events"]:
            ax.axvspan(e["t0"], e["t1"], color="#f58518", alpha=0.35)
        ax.axhline(0, color="#999", lw=0.8)
        ax.set_title(TITLES[k], fontsize=10)
        ax.set_ylim(-28, 10)
        ax.grid(alpha=0.25)
    for ax in axes[1]:
        ax.set_xlabel("时间（s）")
    for ax in axes[:, 0]:
        ax.set_ylabel("dB")
    h, l = axes[0, 0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=2, fontsize=8, frameon=False)
    fig.suptitle("图 18-2 四种病因的“指纹”（合成数据；橙色带为断链）", fontsize=11)
    fig.tight_layout(rect=(0, 0.05, 1, 0.97))
    fig.savefig(a.output, dpi=150)
    print(f"已保存 {a.output}")


CARD = """# 外场故障排查流程卡（《链路101》第 18 章）

> 打印后塑封，放在地面站箱子里。原则：先保飞机，再找原因；一次只改一样。

## 0 飞行中：先保飞机
- [ ] LQ 持续下降或余量跌破 12 dB（开阔）/ 25 dB（遮挡）→ **立即返航，不要等失控保护**
- [ ] 失控保护触发 → 不要反复拨杆“抢”信号；确认飞机进入返航，地面站天线对准飞机方向
- [ ] 记录：时间、飞机位置/高度/机头方向、当时在做什么（转弯、悬停、开新设备）

## 1 落地后：哪条链路、哪个方向
- [ ] 断的是遥控、遥测、图传、导航还是网联？是全部同时断，还是只断一条？
- [ ] 上行（地→机）还是下行（机→地）？只看地面日志会漏掉上行——**拷出飞控黑匣子**
- [ ] 全部同时断 → 优先怀疑共用的东西：供电、共用天线/馈线、机载计算机、地面站本身

## 2 看形状（R18.2）
| 现象 | 优先怀疑 | 下一步 |
| --- | --- | --- |
| 实测始终比预测低 8 dB 以上 | 天线、接头、馈线、极化、功率设置 | 目视/摇晃接头，测驻波，核对功率档位 |
| 随机头方向周期性下跌 | 机身遮挡、天线方向图 | 改天线位置，返航段机头对站 |
| RSSI 正常、SNR/LQ 差，集中在某片区域 | 干扰 | 该区域只收不发做频谱监测，缩小信道表/换频段/改航线 |
| 余量充足时突然全断，运行时间归零 | 设备：供电、接插件、振动、重启 | 查 BEC 电压、接收机供电线、焊点与插头 |
| 残差正常，余量随距离平滑耗尽 | 真的飞远了或被遮挡 | 重算链路预算与视距/菲涅尔区，升高地面天线 |

## 3 复现与验证
- [ ] 卸桨台架：开关机载设备逐一排除自干扰（第 16 章方法同样适用于遥控和图传）
- [ ] 地面测距：两人拉开 100～300 m，用同一位置对比“换件前/换件后”的 RSSI
- [ ] 失控保护演练（卸桨）：关遥控器，确认飞控 1 s 内进入预设动作
- [ ] 一次只改一样，改完重飞同一航线，对比日志

## 4 不要做
- [ ] 不要靠加大功率解决问题（先算 EIRP 是否合规，第 17 章）
- [ ] 不要在 GNSS 频段发射任何测试信号；不要使用任何干扰/反制设备“排查”
- [ ] 不要在问题没复现、没解释之前恢复作业
"""


def cmd_card(a):
    with open(a.output, "w", encoding="utf-8") as f:
        f.write(CARD)
    print(f"已写出 {a.output}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cfg", default=DEFAULT_CFG, help="链路参数 JSON")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo")
    p = sub.add_parser("diagnose")
    p.add_argument("file")
    p = sub.add_parser("plot")
    p.add_argument("file")
    p.add_argument("-o", "--output", default="fig18_plot.png")
    p.add_argument("--title")
    p = sub.add_parser("gallery")
    p.add_argument("-o", "--output", default="fig18-2_fingerprints.png")
    p = sub.add_parser("card")
    p.add_argument("-o", "--output", default="field_card.md")
    a = ap.parse_args()
    {"demo": cmd_demo, "diagnose": cmd_diagnose, "plot": cmd_plot, "gallery": cmd_gallery,
     "card": cmd_card}[a.cmd](a)


if __name__ == "__main__":
    main()
