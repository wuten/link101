#!/usr/bin/env python3
"""《链路101》第 7 章：链路预算计算器。

用法：
    python3 link_budget.py table  qihang1_links.json [-d 5] [--profile open]
        在给定距离上逐项列出每条链路的预算、余量与最大距离
    python3 link_budget.py table  qihang1_links.json --upgrade lna=1.5:20 rxgain=16
        评估改进措施：lna=噪声系数:增益（装在接收天线根部）；rxgain=接收天线增益 dBi；
        txgain=发射天线增益 dBi；tx=发射功率 dBm；bw=带宽 Hz；snr=信噪比门限 dB；extra=附加损耗 dB
    python3 link_budget.py plot   qihang1_links.json [--profile open] [--dmax 20]
        画出各链路余量随距离的变化
    python3 link_budget.py xlsx   qihang1_links.json [-o link_budget.xlsx]
        生成带公式的 Excel 链路预算表，改输入单元格即可重算
    python3 link_budget.py compare qihang1_links.json field.csv --link 0
        与外场实测对比。field.csv 两列：distance_m,rssi_dbm；
        输出实测与预测的偏差，以及拟合的路径损耗指数

所有功率参考点：接收机输入端（与第 2、4 章的表格一致）。
装了天线根部 LNA 时，接收端馈线损耗并入系统噪声系数，并在表中注明。

MIT License
"""
import argparse
import copy
import csv
import json
import math

KT = -174.0


def fspl_db(f_mhz, d_km):
    return 32.45 + 20 * math.log10(f_mhz) + 20 * math.log10(d_km)


def cascade_nf(stages):
    f_tot, g_tot = 0.0, 1.0
    for i, (nf, g) in enumerate(stages):
        f = 10 ** (nf / 10)
        f_tot = f if i == 0 else f_tot + (f - 1) / g_tot
        g_tot *= 10 ** (g / 10)
    return 10 * math.log10(f_tot)


def required_margin(cfg, profile):
    p = cfg["margin_profiles"][profile]
    return sum(v for k, v in p.items() if not k.startswith("_")), p


def budget(link, d_km):
    """返回逐项列表与汇总结果。"""
    rows = []
    add = rows.append
    add(("发射功率", link["tx_dbm"], "dBm"))
    add(("发射端馈线", -link["tx_loss_db"], "dB"))
    add(("发射天线", link["tx_gain_dbi"], "dBi"))
    eirp = link["tx_dbm"] - link["tx_loss_db"] + link["tx_gain_dbi"]
    lp = fspl_db(link["f_mhz"], d_km)
    add(("自由空间损耗", -lp, "dB"))
    extra = link.get("extra_loss_db", 0.0)
    if extra:
        add(("附加损耗", -extra, "dB"))
    add(("接收天线", link["rx_gain_dbi"], "dBi"))
    if "lna" in link:
        lna_nf, lna_g = link["lna"]
        nf_sys = cascade_nf([(lna_nf, lna_g), (link["rx_loss_db"], -link["rx_loss_db"]), (link["nf_db"], 0)])
        # 参考点移到天线端口：馈线损耗已计入系统噪声系数
        pr = eirp - lp - extra + link["rx_gain_dbi"]
        add(("接收端馈线（已并入系统噪声系数）", 0.0, "dB"))
    else:
        nf_sys = link["nf_db"]
        pr = eirp - lp - extra + link["rx_gain_dbi"] - link["rx_loss_db"]
        add(("接收端馈线", -link["rx_loss_db"], "dB"))
    sens = KT + 10 * math.log10(link["bw_hz"]) + nf_sys + link["snr_db"]
    return {"rows": rows, "eirp": eirp, "lp": lp, "pr": pr, "nf_sys": nf_sys,
            "sens": sens, "margin": pr - sens}


def max_range_km(margin_at_d, d_km, required):
    """自由空间条件下，余量恰好等于所需余量时的距离。"""
    return d_km * 10 ** ((margin_at_d - required) / 20)


def apply_upgrades(links, ups):
    links = copy.deepcopy(links)
    for u in ups or []:
        k, v = u.split("=")
        for ln in links:
            if k == "lna":
                nf, g = v.split(":")
                ln["lna"] = (float(nf), float(g))
            elif k == "rxgain":
                ln["rx_gain_dbi"] = float(v)
            elif k == "txgain":
                ln["tx_gain_dbi"] = float(v)
            elif k == "tx":
                ln["tx_dbm"] = float(v)
            elif k == "bw":
                ln["bw_hz"] = float(v)
            elif k == "snr":
                ln["snr_db"] = float(v)
            elif k == "extra":
                ln["extra_loss_db"] = float(v)
            else:
                raise SystemExit(f"未知的改进项：{k}")
    return links


def cmd_table(cfg, a):
    d = a.d or cfg["distance_km"]
    req, prof = required_margin(cfg, a.profile)
    links = apply_upgrades(cfg["links"], a.upgrade)
    if a.only is not None:
        links = [links[i] for i in a.only]
    detail = "，".join(f"{k.replace('_db', '')} {v:g}" for k, v in prof.items() if not k.startswith("_"))
    print(f"距离 {d:g} km；所需余量（{prof.get('_label', a.profile)}）{req:g} dB = {detail}")
    if a.upgrade:
        print("改进措施：" + "，".join(a.upgrade))
    print()
    for ln in links:
        b = budget(ln, d)
        print(f"■ {ln['name']}")
        for name, val, unit in b["rows"]:
            print(f"    {name:<24}{val:>+8.1f} {unit}")
        print(f"    {'接收功率':<24}{b['pr']:>8.1f} dBm")
        print(f"    {'灵敏度（系统 NF ' + format(b['nf_sys'], '.1f') + ' dB）':<24}{b['sens']:>8.1f} dBm")
        ok = "满足" if b["margin"] >= req else "不足"
        print(f"    {'余量':<24}{b['margin']:>+8.1f} dB   （需 {req:g} dB，{ok}）")
        print(f"    最大距离：零余量 {max_range_km(b['margin'], d, 0):.1f} km；"
              f"留足余量 {max_range_km(b['margin'], d, req):.1f} km（自由空间）\n")


def cmd_plot(cfg, a):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams["axes.unicode_minus"] = False
    req, prof = required_margin(cfg, a.profile)
    links = apply_upgrades(cfg["links"], a.upgrade)
    d = np.linspace(0.2, a.dmax, 400)
    fig, ax = plt.subplots(figsize=(10, 5.5), layout="constrained")
    names_en = a.labels.split(",") if a.labels else None
    for i, ln in enumerate(links):
        m = [budget(ln, x)["margin"] for x in d]
        lab = names_en[i] if names_en else ln["name"]
        ax.plot(d, m, label=lab)
    ax.axhline(req, color="r", ls="--", lw=0.9)
    ax.text(d[-1], req + 1, f"required margin {req:g} dB ({a.profile})", color="r", ha="right")
    ax.axhline(0, color="k", lw=0.6)
    ax.axvline(cfg["distance_km"], color="0.4", ls=":", lw=0.8)
    ax.text(cfg["distance_km"], 46, " design radius", color="0.3")
    ax.set_xlabel("distance (km)")
    ax.set_ylabel("link margin (dB)")
    ax.set_ylim(-25, 50)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=9)
    ax.set_title("Link margin vs distance (free space)")
    out = a.output or "margin_vs_distance.png"
    fig.savefig(out, dpi=120)
    print("->", out)


def cmd_xlsx(cfg, a):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter as L

    wb = Workbook()
    ws = wb.active
    ws.title = "链路预算"
    inp = PatternFill("solid", fgColor="FFF2CC")
    bold = Font(bold=True)
    links = cfg["links"]
    ws["A1"] = "《链路101》第 7 章 链路预算表（黄色为输入，其余为公式）"
    ws["A1"].font = Font(bold=True, size=12)
    ws["A3"], ws["B3"] = "距离 (km)", cfg["distance_km"]
    req, _ = required_margin(cfg, "open")
    ws["A4"], ws["B4"] = "所需余量 (dB)", req
    for c in ("B3", "B4"):
        ws[c].fill = inp
    labels = [
        ("链路", None), ("频率 (MHz)", "f_mhz"), ("发射功率 (dBm)", "tx_dbm"),
        ("发射端馈线损耗 (dB)", "tx_loss_db"), ("发射天线增益 (dBi)", "tx_gain_dbi"),
        ("EIRP (dBm)", "=EIRP"), ("自由空间损耗 (dB)", "=FSPL"), ("附加损耗 (dB)", "extra_loss_db"),
        ("接收天线增益 (dBi)", "rx_gain_dbi"), ("接收端馈线损耗 (dB)", "rx_loss_db"),
        ("接收功率 (dBm)", "=PR"), ("带宽 (Hz)", "bw_hz"), ("噪声系数 (dB)", "nf_db"),
        ("所需信噪比 (dB)", "snr_db"), ("噪声底 (dBm)", "=NOISE"), ("灵敏度 (dBm)", "=SENS"),
        ("余量 (dB)", "=MARGIN"), ("是否满足", "=OK"), ("最大距离·零余量 (km)", "=D0"),
        ("最大距离·留足余量 (km)", "=DREQ"),
    ]
    r0 = 6
    rowof = {}
    for i, (lab, key) in enumerate(labels):
        r = r0 + i
        ws.cell(r, 1, lab).font = bold if key is None or str(key).startswith("=") else Font()
        if key:
            rowof[key] = r
    for j, ln in enumerate(links):
        c = 2 + j
        col = L(c)
        ws.cell(r0, c, ln["name"]).font = bold
        ws.cell(r0, c).alignment = Alignment(wrap_text=True)
        for key in ("f_mhz", "tx_dbm", "tx_loss_db", "tx_gain_dbi", "extra_loss_db",
                    "rx_gain_dbi", "rx_loss_db", "bw_hz", "nf_db", "snr_db"):
            cell = ws.cell(rowof[key], c, ln.get(key, 0))
            cell.fill = inp
        R = lambda k: f"{col}{rowof[k]}"
        ws[R("=EIRP")] = f"={R('tx_dbm')}-{R('tx_loss_db')}+{R('tx_gain_dbi')}"
        ws[R("=FSPL")] = f"=32.45+20*LOG10({R('f_mhz')})+20*LOG10($B$3)"
        ws[R("=PR")] = (f"={R('=EIRP')}-{R('=FSPL')}-{R('extra_loss_db')}"
                        f"+{R('rx_gain_dbi')}-{R('rx_loss_db')}")
        ws[R("=NOISE")] = f"=-174+10*LOG10({R('bw_hz')})+{R('nf_db')}"
        ws[R("=SENS")] = f"={R('=NOISE')}+{R('snr_db')}"
        ws[R("=MARGIN")] = f"={R('=PR')}-{R('=SENS')}"
        ws[R("=OK")] = f'=IF({R("=MARGIN")}>=$B$4,"满足","不足")'
        ws[R("=D0")] = f"=$B$3*10^({R('=MARGIN')}/20)"
        ws[R("=DREQ")] = f"=$B$3*10^(({R('=MARGIN')}-$B$4)/20)"
        for k in ("=EIRP", "=FSPL", "=PR", "=NOISE", "=SENS", "=MARGIN", "=D0", "=DREQ"):
            ws[R(k)].number_format = "0.0"
        ws.column_dimensions[col].width = 16
    ws.column_dimensions["A"].width = 24
    ws.row_dimensions[r0].height = 32
    note = r0 + len(labels) + 1
    ws.cell(note, 1, "说明：最大距离按自由空间（每 6 dB 距离翻倍）推算，未计地球曲率、两径断点与遮挡，"
                     "须结合第 3、4 章检查几何条件。")
    m = wb.create_sheet("余量分配")
    m.append(["项目", "开阔视距 (dB)", "城市/部分遮挡 (dB)", "依据"])
    basis = {"fading_db": ("衰落余量", "两径起伏、多径衰落（第 3、4 章，R4.5）"),
             "pattern_attitude_db": ("方向图与姿态", "天线方向图与机身姿态（第 5 章）"),
             "polarization_db": ("极化失配", "极化失配（第 5 章，R5.4）"),
             "noise_rise_db": ("噪声抬升", "环境噪声与干扰抬升（第 6 章，R6.6）")}
    po, pc = cfg["margin_profiles"]["open"], cfg["margin_profiles"]["complex"]
    for k, (name, why) in basis.items():
        m.append([name, po[k], pc[k], why])
    n = m.max_row
    m.append(["合计", f"=SUM(B2:B{n})", f"=SUM(C2:C{n})", "链路预算表 B4 默认引用开阔视距合计，可改为 C 列"])
    ws["B4"] = f"=余量分配!B{n + 1}"
    for c, w in zip("ABCD", (22, 14, 18, 40)):
        m.column_dimensions[c].width = w
    out = a.output or "link_budget.xlsx"
    wb.save(out)
    print("->", out)


def cmd_compare(cfg, a):
    ln = cfg["links"][a.link]
    pts = [(float(r["distance_m"]), float(r["rssi_dbm"])) for r in csv.DictReader(open(a.csv))]
    pts = [(x, y) for x, y in pts if x > 0]
    diffs = [y - budget(ln, x / 1e3)["pr"] for x, y in pts]
    diffs.sort()
    med = diffs[len(diffs) // 2]
    xs = [10 * math.log10(x) for x, _ in pts]
    ys = [y for _, y in pts]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    print(f"链路：{ln['name']}，{len(pts)} 个测点")
    print(f"实测 − 预测 的中位数：{med:+.1f} dB（负值表示实际比预算差）")
    print(f"拟合路径损耗指数 n = {-slope:.2f}（自由空间为 2，两径远区约 4）")
    if a.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
        plt.rcParams["axes.unicode_minus"] = False
        dd = np.linspace(min(x for x, _ in pts), max(x for x, _ in pts), 200)
        fig, ax = plt.subplots(figsize=(9, 5), layout="constrained")
        ax.plot([x for x, _ in pts], ys, ".", ms=3, alpha=0.5, label="measured")
        ax.plot(dd, [budget(ln, x / 1e3)["pr"] for x in dd], "k-", label="budget (free space)")
        ax.plot(dd, [budget(ln, x / 1e3)["pr"] + med for x in dd], "k--", lw=0.8,
                label=f"budget {med:+.1f} dB")
        ax.axhline(budget(ln, 1)["sens"], color="r", ls=":", label="sensitivity")
        ax.set_xlabel("distance (m)")
        ax.set_ylabel("received power (dBm)")
        ax.grid(alpha=0.3)
        ax.legend()
        out = a.output or "compare.png"
        fig.savefig(out, dpi=120)
        print("->", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("table", "plot", "xlsx", "compare"):
        p = sub.add_parser(name)
        p.add_argument("config")
        p.add_argument("-o", "--output")
        if name in ("table", "plot"):
            p.add_argument("--profile", default="open")
            p.add_argument("--upgrade", nargs="*")
        if name == "table":
            p.add_argument("-d", type=float)
            p.add_argument("--only", type=int, nargs="*")
        if name == "plot":
            p.add_argument("--dmax", type=float, default=20)
            p.add_argument("--labels", help="图例英文名，逗号分隔（避免中文字体问题）")
        if name == "compare":
            p.add_argument("csv")
            p.add_argument("--link", type=int, default=0)
            p.add_argument("--plot", action="store_true")
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding="utf-8"))
    {"table": cmd_table, "plot": cmd_plot, "xlsx": cmd_xlsx, "compare": cmd_compare}[a.cmd](cfg, a)


if __name__ == "__main__":
    main()
