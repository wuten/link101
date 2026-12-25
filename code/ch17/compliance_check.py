#!/usr/bin/env python3
"""《链路101》第 17 章：我的设备合规吗？——无人机直连链路用频自查工具。

把每一台发射机的频率、功率、馈线、天线写进一个 JSON 文件，脚本会逐项对照
《民用无人驾驶航空器无线电管理暂行办法》（工信部无〔2023〕252 号，2024-01-01 施行）
附件中的主要射频指标，给出“通过 / 不通过 / 需人工核对”的结论，并算出在限值内
允许的最大传导功率。

用法：
    python3 compliance_check.py check qihang1_v1_840.json      逐台发射机体检
    python3 compliance_check.py check qihang1_v2.json --md report.md
                                                                同时输出 Markdown 自查表
    python3 compliance_check.py airframe qihang1_v2.json        机型类别与飞行活动提示
    python3 compliance_check.py budget                          840 MHz → 2.4 GHz 搬家前后的链路余量
    python3 compliance_check.py plot-bands [-o fig.png]         画频段地图（图 17-3）
    python3 compliance_check.py plot-psd [-o fig.png]           画 EIRP 上限与带宽的关系（图 17-2）

重要说明：
  * 本脚本只覆盖“直连通信”的主要射频指标（频段、EIRP、谱密度、频率容限），
    不覆盖杂散、带外、邻道等需要仪器测量的项目，不能替代型号核准检测。
  * 法规会更新。表 RULES 中的数值请以工信部发布的最新原文为准；
    标注 verified=False 的条目是尚未核对到终稿原文的数值（目前没有）。
  * 本工具不构成法律意见。

MIT License
"""
import argparse
import json
import math
import sys

# --------------------------------------------------------------------------
# 规则表（对照工信部无〔2023〕252 号附件整理，以最新原文为准）
# --------------------------------------------------------------------------
RULES = {
    "1.4G": {
        "label": "1430-1444 MHz",
        "f_low": 1430.0, "f_high": 1444.0,
        "directions": ["down"],              # 仅用于遥测与信息传输下行
        "police_only": (1430.0, 1438.0),     # 1430-1438 专用于警用
        "eirp_max_dbm": 42.0,                # 功率等级 1/2/3：42/35/23 dBm/通道
        "eirp_classes": [42.0, 35.0, 23.0],
        "psd": None,
        "ppm": 20.0,
        "license": True,                     # 需频率使用许可 + 无线电台执照 + 频率占用费
        "verified": True,
    },
    "2.4G": {
        "label": "2400-2476 MHz",
        "f_low": 2400.0, "f_high": 2476.0,
        "directions": ["up", "down"],
        "eirp_max_dbm": 20.0,
        # 跳频：≤20 dBm/100 kHz；直扩及其他方式按附件公式，本脚本不内置
        "psd": {"fhss": (20.0, 100e3)},
        "ppm": 20.0,
        "license": False,
        "verified": True,
    },
    "5.8G": {
        "label": "5725-5829 MHz",
        "f_low": 5725.0, "f_high": 5829.0,
        "directions": ["up", "down"],
        "eirp_max_dbm": 30.0,
        "psd": {"any": (19.0, 1e6)},         # ≤19 dBm/MHz
        "ppm": 20.0,
        "license": False,
        "verified": True,
    },
}

# 微型无人驾驶航空器（微功率短距离）——只能用 2400-2476 / 5725-5829 MHz。
# 2.4 GHz EIRP ≤ 10 dBm（10 mW），5.8 GHz EIRP ≤ 14 dBm（约 25 mW）。
MICRO = {
    "2.4G": {"eirp_max_dbm": 10.0, "verified": True},
    "5.8G": {"eirp_max_dbm": 14.0, "verified": True},
}

# 已从直连可用频率中移除的旧频段（工信部无〔2015〕75 号已于 2024-01-01 废止）
LEGACY = {"840.5-845 MHz": (840.5, 845.0)}


def eirp_dbm(t):
    return t["tx_dbm"] - t.get("loss_db", 0.0) + t.get("gain_dbi", 0.0)


def occupied_edges(t):
    """返回发射机实际占用的最低、最高频率（MHz）：最低信道下沿、最高信道上沿。"""
    half = t["bw_hz"] / 2e6
    return t["f_min_mhz"] - half, t["f_max_mhz"] + half


def find_band(lo, hi):
    for key, r in RULES.items():
        if lo < r["f_high"] and hi > r["f_low"]:
            return key, r
    return None, None


def psd_dbm(eirp, bw_hz, ref_hz):
    """把 EIRP 摊到参考带宽内：信号带宽不超过参考带宽时，全部功率都落在一个参考带宽里。"""
    return eirp - 10 * math.log10(max(bw_hz, ref_hz) / ref_hz)


def max_eirp_by_psd(limit_dbm, ref_hz, bw_hz):
    """谱密度限值换算成的 EIRP 上限（R17.4）。"""
    return limit_dbm + 10 * math.log10(max(bw_hz, ref_hz) / ref_hz)


def check_tx(t, micro=False, police=False):
    """对一台发射机做体检。返回 (结论列表, 允许的最大传导功率 dBm 或 None)。"""
    out = []
    lo, hi = occupied_edges(t)
    for name, (a, b) in LEGACY.items():
        if lo < b and hi > a:
            out.append(("FAIL", f"占用了旧频段 {name}：新办法已不再列为直连可用频率；"
                                 f"已核准设备可用到报废，新设计不能再用"))
            return out, None
    key, r = find_band(lo, hi)
    if r is None:
        out.append(("FAIL", f"占用 {lo:.2f}～{hi:.2f} MHz，不在任何直连可用频段内"))
        return out, None
    # 1) 频段边界
    if lo < r["f_low"] or hi > r["f_high"]:
        out.append(("FAIL", f"占用 {lo:.2f}～{hi:.2f} MHz，越出 {r['label']} 的边界"))
    else:
        g = min(lo - r["f_low"], r["f_high"] - hi)
        out.append(("PASS", f"占用 {lo:.2f}～{hi:.2f} MHz，在 {r['label']} 内（离边界最近 {g:.2f} MHz）"))
    # 2) 方向与专用段
    if t["dir"] not in r["directions"]:
        out.append(("FAIL", f"{r['label']} 只能用于下行（遥测与信息传输），不能用于{t['dir']}行"))
    if r.get("police_only"):
        pa, pb = r["police_only"]
        if lo < pb and hi > pa and not police:
            out.append(("FAIL", f"{pa:.0f}-{pb:.0f} MHz 专用于警用无人驾驶航空器/警用直升机"))
    # 3) 微型机
    if micro:
        if key not in MICRO:
            out.append(("FAIL", "微型无人驾驶航空器只能用 2400-2476 / 5725-5829 MHz"))
            return out, None
        lim = MICRO[key]["eirp_max_dbm"]
        tag = "" if MICRO[key]["verified"] else "（征求意见稿数值，请核对终稿）"
    else:
        lim = r["eirp_max_dbm"]
        tag = ""
    # 4) EIRP
    e = eirp_dbm(t)
    caps = [lim]
    psd_note = None
    if r.get("psd") and not micro:
        if "any" in r["psd"]:
            plim, ref = r["psd"]["any"]
        elif t["mode"] in r["psd"]:
            plim, ref = r["psd"][t["mode"]]
        else:
            plim = ref = None
            psd_note = ("CHECK", f"{t['mode']} 方式的谱密度限值按附件公式核算（本脚本未内置）")
        if plim is not None:
            p = psd_dbm(e, t["bw_hz"], ref)
            cap = max_eirp_by_psd(plim, ref, t["bw_hz"])
            caps.append(cap)
            unit = "100 kHz" if ref == 100e3 else "MHz"
            st = "PASS" if p <= plim + 1e-9 else "FAIL"
            psd_note = (st, f"谱密度 {p:.1f} dBm/{unit}，限值 {plim:.0f} dBm/{unit}"
                            f"（按此带宽，EIRP 最多 {cap:.1f} dBm）")
    cap = min(caps)
    st = "PASS" if e <= lim + 1e-9 else "FAIL"
    out.append((st, f"EIRP = {t['tx_dbm']:.1f} − {t.get('loss_db', 0):.1f} + {t.get('gain_dbi', 0):.1f}"
                    f" = {e:.1f} dBm，限值 {lim:.0f} dBm{tag}"))
    if psd_note:
        out.append(psd_note)
    if key == "1.4G" and not micro:
        cls = [c for c in r["eirp_classes"] if e <= c + 1e-9]
        if cls:
            out.append(("INFO", f"对应功率等级：EIRP ≤ {min(cls):.0f} dBm 档；能满足需要时应尽量用低功率"))
    # 5) 频率容限
    ppm = t.get("ppm")
    if ppm is None:
        out.append(("CHECK", "未填写频率容限（ppm）"))
    else:
        st = "PASS" if abs(ppm) <= r["ppm"] else "FAIL"
        hz = (t["f_max_mhz"]) * abs(ppm)  # MHz × ppm = Hz
        out.append((st, f"频率容限 ±{abs(ppm):g} ppm（最高频点约 ±{hz / 1e3:.0f} kHz），限值 ±{r['ppm']:g} ppm"))
    # 6) 许可
    if r["license"]:
        out.append(("INFO", "需向省级无线电管理机构申请频率使用许可、办理无线电台执照并缴纳频率占用费"))
    elif not micro:
        out.append(("INFO", "免频率许可和电台执照（参照公众移动通信终端管理），但不得提出干扰保护要求"))
    # 7) 型号核准
    if micro:
        out.append(("INFO", "微功率短距离设备：无需型号核准、频率许可和电台执照"))
    elif t.get("cmiit"):
        out.append(("PASS", f"型号核准代码：{t['cmiit']}（请到官方系统查询核准的频段与功率是否与实际设置一致）"))
    else:
        out.append(("CHECK", "未填写型号核准代码（CMIIT ID）：整机或模块应已取得型号核准"))
    max_cond = cap + t.get("loss_db", 0.0) - t.get("gain_dbi", 0.0)
    return out, max_cond


MARK = {"PASS": "✓ 通过", "FAIL": "✗ 不通过", "CHECK": "? 需核对", "INFO": "· 说明"}


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def cmd_check(a):
    cfg = load(a.file)
    af = cfg.get("airframe", {})
    micro = classify(af)[0] == "微型"
    police = af.get("police", False)
    md = [f"# 无人机直连链路用频自查表：{cfg.get('name', a.file)}", "",
          "> 对照工信部无〔2023〕252 号附件主要射频指标自动生成；不含杂散、带外等需仪器测量的项目，",
          "> 不能替代型号核准检测。法规以最新原文为准。", ""]
    nfail = 0
    print(f"== {cfg.get('name', a.file)} ==")
    if micro:
        print("（按微型无人驾驶航空器的微功率短距离要求检查）")
    for t in cfg["transmitters"]:
        res, mx = check_tx(t, micro=micro, police=police)
        print(f"\n[{t['name']}]")
        md += [f"## {t['name']}", "", "| 结论 | 项目 |", "| --- | --- |"]
        for st, msg in res:
            print(f"  {MARK[st]}  {msg}")
            md.append(f"| {MARK[st]} | {msg} |")
            nfail += st == "FAIL"
        if mx is not None:
            line = (f"在限值内，这台发射机允许的最大传导功率约 {mx:.1f} dBm"
                    f"（当前 {t['tx_dbm']:.1f} dBm，{'需降低' if mx < t['tx_dbm'] - 1e-9 else '有余地'}"
                    f" {abs(mx - t['tx_dbm']):.1f} dB）")
            print(f"  → {line}")
            md += ["", f"→ {line}"]
        md.append("")
    print(f"\n合计不通过项：{nfail}")
    md += [f"**合计不通过项：{nfail}**", ""]
    if a.md:
        with open(a.md, "w", encoding="utf-8") as f:
            f.write("\n".join(md))
        print(f"已写出 {a.md}")
    return nfail


def classify(af):
    """按《无人驾驶航空器飞行管理暂行条例》第六十二条的数值部分粗分类。
    注意：轻型、小型还要求“空域保持能力和可靠被监视能力”等，脚本只检查数值。"""
    if not af:
        return "未填写", []
    e, m, v = af.get("empty_kg"), af.get("mtow_kg"), af.get("vmax_kmh")
    agl, radio_micro = af.get("max_agl_m", 9999), af.get("radio_micro_power", False)
    if e is not None and e < 0.25 and agl <= 50 and v <= 40 and radio_micro:
        return "微型", []
    notes = ["还需具备空域保持能力和可靠被监视能力，全程可随时人工介入操控"]
    if e <= 4 and m <= 7 and v <= 100:
        return "轻型", notes
    if e <= 15 and m <= 25:
        return "小型", notes
    if m <= 150:
        return "中型", []
    return "大型", []


def cmd_airframe(a):
    cfg = load(a.file)
    af = cfg.get("airframe", {})
    cls, notes = classify(af)
    print(f"机型类别（按数值粗分）：{cls}")
    for n in notes:
        print(f"  注意：{n}")
    tips = ["所有者应依法实名登记；产品应有唯一产品识别码（第九、十条）"]
    if cls != "微型":
        tips.append("单位使用除微型以外的机型从事飞行活动，需取得运营合格证（第十一条；常规农用作业例外）")
        tips.append("飞行时应向一体化综合监管服务平台报送识别信息（第二十四条）")
    if cls in ("微型", "轻型", "小型"):
        tips.append("飞行过程中应广播式自动发送识别信息（第二十四条）")
    if cls in ("小型", "中型", "大型"):
        tips.append("操控员需取得操控员执照（第十六条）")
    elif cls == "轻型":
        tips.append("操控员无需执照，但在管制空域内飞行须经培训合格（第十七条）")
    if af.get("commercial") or cls in ("小型", "中型", "大型"):
        tips.append("应依法投保责任保险（第十二条）")
    if af.get("max_agl_m", 0) > 120:
        tips.append(f"计划最高真高 {af['max_agl_m']} m：真高 120 m 以上属于管制空域，须经批准，"
                    "一般在飞行前 1 日 12 时前提出申请（第十九、二十六条）")
    if af.get("uses_cellular"):
        tips.append("通过通信基站或互联网中继飞行，即使在适飞空域也要提出飞行活动申请（第三十一条）；"
                    "并应使用无人驾驶航空器专用 SIM 卡（无线电管理暂行办法第五条）")
    for t in tips:
        print(f"  · {t}")
    print("以上依据《无人驾驶航空器飞行管理暂行条例》，具体以最新原文和当地规定为准。")


# --------------------------------------------------------------------------
# 链路预算：840 MHz → 2.4 GHz
# --------------------------------------------------------------------------
def fspl_db(f_mhz, d_km):
    return 32.45 + 20 * math.log10(f_mhz) + 20 * math.log10(d_km)


def margin(eirp, f_mhz, d_km, rx_gain, rx_loss, sens):
    return eirp - fspl_db(f_mhz, d_km) + rx_gain - rx_loss - sens


def cmd_budget(a):
    d, sens = a.distance, -110.0
    req = {"开阔视距": 12.0, "城市/部分遮挡": 25.0}   # 第 7 章两种余量分配
    rows = [
        ("遥控上行 840 MHz（原方案）", 27 - 1 + 3, 840, 2, 1),
        ("遥测下行 840 MHz（原方案）", 20 - 1 + 2, 840, 3, 1),
        ("遥控上行 2.44 GHz（EIRP 20 dBm）", 20.0, 2440, 2, 1),
        ("遥测下行 2.44 GHz（EIRP 20 dBm）", 20.0, 2440, 3, 1),
        ("遥测下行 2.44 GHz + 地面 10 dBi 定向", 20.0, 2440, 10, 1),
    ]
    print(f"距离 {d} km，灵敏度 {sens:.0f} dBm（第 6 章低速模式）")
    print(f"{'链路':<34}{'EIRP':>7}{'损耗':>8}{'余量':>8}  可靠距离（开阔 / 遮挡）")
    for name, e, f, g, l in rows:
        m = margin(e, f, d, g, l, sens)
        r1 = d * 10 ** ((m - req['开阔视距']) / 20)
        r2 = d * 10 ** ((m - req['城市/部分遮挡']) / 20)
        print(f"{name:<34}{e:>6.1f} {fspl_db(f, d):>7.1f} {m:>+7.1f}   {r1:5.1f} km / {r2:4.1f} km")
    print("注：可靠距离按“余量每 6 dB 距离翻倍”外推（第 7 章 R7.1），所需余量取 R7.3，未计地平线与菲涅尔区限制。")


# --------------------------------------------------------------------------
# 作图
# --------------------------------------------------------------------------
def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def cmd_plot_bands(a):
    plt = _plt()
    from matplotlib.patches import Rectangle
    v1 = load(a.v1)
    v2 = load(a.v2)
    windows = [("840 MHz 附近", 838, 848), ("1.4 GHz", 1426, 1448),
               ("2.4 GHz", 2395, 2490), ("5.8 GHz", 5715, 5860)]
    fig, axes = plt.subplots(1, 4, figsize=(11, 3.6), gridspec_kw={"width_ratios": [1, 1.2, 1.6, 1.6]})
    for ax, (title, x0, x1) in zip(axes, windows):
        ax.set_xlim(x0, x1)
        ax.set_ylim(0, 4)
        ax.set_yticks([])
        ax.set_title(title, fontsize=10)
        ax.tick_params(axis="x", labelsize=7)
        # 法规层
        if x0 < 845 < x1:
            ax.add_patch(Rectangle((840.5, 2.6), 4.5, 0.8, fc="#bbbbbb", ec="#666", hatch="///"))
            ax.text(842.75, 3.0, "旧 75 号文\n2024 年起移除", ha="center", va="center", fontsize=7,
                    bbox=dict(fc="white", ec="none", pad=1))
        if x0 < 1440 < x1:
            ax.add_patch(Rectangle((1430, 2.6), 8, 0.8, fc="#9db4d6", ec="#333"))
            ax.add_patch(Rectangle((1438, 2.6), 6, 0.8, fc="#4c78a8", ec="#333"))
            ax.text(1434, 3.0, "警用", ha="center", va="center", fontsize=7)
            ax.text(1441, 3.0, "其他\n仅下行", ha="center", va="center", fontsize=7, color="white")
        if x0 < 2450 < x1:
            ax.add_patch(Rectangle((2400, 2.6), 83.5, 0.8, fc="none", ec="#999", ls="--"))
            ax.add_patch(Rectangle((2400, 2.6), 76, 0.8, fc="#4c78a8", ec="#333", alpha=0.85))
            ax.text(2438, 3.0, "无人机 2400-2476\nEIRP ≤ 20 dBm", ha="center", va="center", fontsize=7,
                    color="white")
            ax.text(2480, 3.55, "ISM 到 2483.5", ha="center", fontsize=6, color="#666")
        if x0 < 5800 < x1:
            ax.add_patch(Rectangle((5725, 2.6), 125, 0.8, fc="none", ec="#999", ls="--"))
            ax.add_patch(Rectangle((5725, 2.6), 104, 0.8, fc="#4c78a8", ec="#333", alpha=0.85))
            ax.text(5777, 3.0, "无人机 5725-5829\nEIRP ≤ 30 dBm", ha="center", va="center", fontsize=7,
                    color="white")
            ax.text(5842, 3.55, "到 5850", ha="center", fontsize=6, color="#666")
        for y, cfg, color, lab in [(1.5, v1, "#e45756", "原方案"), (0.4, v2, "#54a24b", "合规版")]:
            ax.text(x0 + (x1 - x0) * 0.01, y + 0.75, lab, fontsize=7, color=color)
            for t in cfg["transmitters"]:
                lo, hi = occupied_edges(t)
                if hi < x0 or lo > x1:
                    continue
                ax.add_patch(Rectangle((lo, y), max(hi - lo, (x1 - x0) * 0.008), 0.55, fc=color, alpha=0.7))
    axes[0].set_ylabel("")
    fig.suptitle("图 17-3 直连通信可用频段与“启航-1”两版方案的占用（MHz）", fontsize=11)
    fig.tight_layout()
    fig.savefig(a.output, dpi=150)
    print(f"已保存 {a.output}")


def cmd_plot_psd(a):
    plt = _plt()
    import numpy as np
    bw = np.logspace(-1, np.log10(40), 200)  # MHz
    cap58 = np.minimum(30, 19 + 10 * np.log10(np.maximum(bw, 1)))
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    ax.semilogx(bw, cap58, lw=2.2, color="#4c78a8", label="5725-5829 MHz：min(30, 19 + 10lg B)")
    ax.semilogx(bw, np.full_like(bw, 20), lw=2.2, color="#f58518", label="2400-2476 MHz：EIRP ≤ 20 dBm")
    bstar = 10 ** (11 / 10)
    ax.axvline(bstar, color="#999", ls=":", lw=1)
    ax.annotate(f"B ≈ {bstar:.1f} MHz 起\n才能用满 30 dBm", (bstar, 30), (bstar * 1.35, 24.5), fontsize=8,
                arrowprops=dict(arrowstyle="->", color="#666"))
    pts = [(10, 23.5, "启航-1 图传 5.8 GHz（原设置）"), (10, 29.0, "同带宽可用的上限 29 dBm"),
           (20, 30.0, "改用 20 MHz 信道")]
    for x, y, s in pts:
        ax.plot(x, y, "o", color="#e45756" if "原" in s else "#54a24b", ms=6)
        ax.annotate(s, (x, y), (-8, 6) if "上限" in s else ((8, -14) if "原" in s else (6, 6)),
                    textcoords="offset points", fontsize=8, ha="right" if "上限" in s else "left")
    ax.set_xticks([0.1, 0.3, 1, 3, 10, 30])
    ax.set_xticklabels(["0.1", "0.3", "1", "3", "10", "30"])
    ax.set_xlabel("信号占用带宽 B（MHz）")
    ax.set_ylabel("允许的最大 EIRP（dBm）")
    ax.set_ylim(10, 34)
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(loc="lower right", fontsize=8)
    ax.set_title("图 17-2 谱密度限值让窄带信号用不满总功率（非微型机）", fontsize=10)
    fig.tight_layout()
    fig.savefig(a.output, dpi=150)
    print(f"已保存 {a.output}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check")
    p.add_argument("file")
    p.add_argument("--md", help="同时写出 Markdown 自查表")
    p = sub.add_parser("airframe")
    p.add_argument("file")
    p = sub.add_parser("budget")
    p.add_argument("--distance", type=float, default=5.0)
    p = sub.add_parser("plot-bands")
    p.add_argument("--v1", default="qihang1_v1_840.json")
    p.add_argument("--v2", default="qihang1_v2.json")
    p.add_argument("-o", "--output", default="fig17-3_bands.png")
    p = sub.add_parser("plot-psd")
    p.add_argument("-o", "--output", default="fig17-2_psd_cap.png")
    a = ap.parse_args()
    if a.cmd == "check":
        sys.exit(1 if cmd_check(a) else 0)
    {"airframe": cmd_airframe, "budget": cmd_budget,
     "plot-bands": cmd_plot_bands, "plot-psd": cmd_plot_psd}[a.cmd](a)


if __name__ == "__main__":
    main()
