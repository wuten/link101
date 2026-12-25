#!/usr/bin/env python3
"""《链路101》附录生成器：用代码算出附录 A 的换算表，并从正文抽取附录 C 的速算法则。

正文修改后重新运行即可保持附录与正文一致：
    python3 make_appendix.py            生成 ../../appendix/a.md 与 ../../appendix/c.md
    python3 make_appendix.py --check    只检查各章法则编号是否连续，不写文件

MIT License
"""
import argparse
import glob
import math
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def fmt(x):
    """把数字写成工程上好读的样子。"""
    if x == 0:
        return "0"
    a = abs(x)
    if a < 1e-3:
        e = round(math.log10(a))
        if abs(a - 10 ** e) < 1e-12:
            sup = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
            return "10" + str(e).translate(sup)
        return f"{x:.3g}"
    if a >= 100:
        return f"{x:,.0f}"
    if a >= 10:
        return f"{x:.1f}".rstrip("0").rstrip(".")
    if a >= 1:
        return f"{x:.2f}".rstrip("0").rstrip(".")
    return f"{x:.3g}"


def power_str(mw):
    """mW 换成合适单位。"""
    units = [(1e3, "W"), (1, "mW"), (1e-3, "μW"), (1e-6, "nW"), (1e-9, "pW"), (1e-12, "fW"), (1e-15, "aW"),
             (1e-18, "zW")]
    for scale, u in units:
        if mw >= scale * 0.9995:
            return f"{fmt(mw / scale)} {u}"
    return f"{mw:.3g} mW"


def fspl(f, d):
    return 32.45 + 20 * math.log10(f) + 20 * math.log10(d)


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join(["---"] * len(header)) + " |"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def build_a():
    s = ["# 附录 A dB 与常用单位换算表", "",
         "> 本附录的数值表由 `code/appendix/make_appendix.py` 计算生成，保留到工程够用的精度。"
         "心算方法见第 2 章 R2.1～R2.6。", ""]
    # A.1
    rows = []
    for db in [0, 0.5, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 15, 17, 20, 23, 30, 40, 50, 60]:
        rows.append([f"{db:g}", fmt(10 ** (db / 10)), fmt(10 ** (-db / 10)), fmt(10 ** (db / 20))])
    s += ["## A.1 dB 与比值", "",
          "功率比 = 10^(dB/10)；电压（或场强、电流）比 = 10^(dB/20)。", "",
          table(["dB", "功率比（+dB）", "功率比（−dB）", "电压比（+dB）"], rows), "",
          "**心算锚点：** 1 dB ≈ 1.25 倍，2 dB ≈ 1.6 倍，3 dB ≈ 2 倍，5 dB ≈ 3 倍，7 dB ≈ 5 倍，10 dB = 10 倍。", ""]
    # A.2
    rows = []
    marks = {-174: "1 Hz 带宽内的热噪声（R6.1）", -130: "GPS L1 C/A 到达地面的量级（R1.2）",
             -120: "100 kHz 带宽、NF 4 dB 的噪声底（“启航-1”遥控）", -110: "“启航-1”遥控灵敏度",
             -90: "“启航-1”图传低码率灵敏度（量级）", 10: "微型无人机微功率 2.4 GHz 的 EIRP 上限",
             20: "2.4 GHz 无人机直连 EIRP 上限（R17.2）", 23: "“启航-1”图传机载功率",
             30: "5.8 GHz 无人机直连 EIRP 上限（R17.2）",
             42: "1.4 GHz 功率等级 1 的 EIRP 上限"}
    for dbm in [-174, -150, -140, -130, -120, -110, -100, -90, -80, -70, -60, -50, -40, -30, -20, -10,
                0, 3, 7, 10, 13, 14, 17, 20, 23, 25, 27, 30, 33, 37, 40, 42]:
        rows.append([f"{dbm:+d}" if dbm else "0", power_str(10 ** (dbm / 10)), marks.get(dbm, "")])
    s += ["## A.2 dBm 与功率", "", "P(mW) = 10^(dBm/10)；dBW = dBm − 30。", "",
          table(["dBm", "功率", "备注"], rows), ""]
    # A.3
    s += ["## A.3 其他常用 dB 单位", "",
          table(["单位", "含义", "换算"], [
              ["dBW", "相对 1 W", "dBW = dBm − 30"],
              ["dBμV", "相对 1 μV（电压）", "50 Ω 系统中：dBm = dBμV − 107"],
              ["dBμV/m", "相对 1 μV/m（场强）",
               "接收功率 dBm = 场强 dBμV/m − 20 lg f(MHz) + 天线增益 dBi − 77.2"],
              ["dBi", "相对理想全向天线的增益", "dBi = dBd + 2.15（R2.6）"],
              ["dBd", "相对半波偶极子的增益", "dBd = dBi − 2.15"],
              ["dBic", "圆极化天线相对全向圆极化天线", "与线极化天线配合时约损失 3 dB（R5.4）"],
              ["EIRP / ERP", "等效全向 / 等效半波偶极子辐射功率", "EIRP = ERP + 2.15 dB"],
              ["dBc", "相对载波功率", "常用于杂散、相位噪声、邻道泄漏"],
              ["dB-Hz", "载噪比 C/N0 的单位", "C/N0 = 接收功率 + 174 − NF（R6.5）"],
              ["dBFS", "相对 ADC 满量程", "SDR 读数常用，不是绝对功率"],
          ]), ""]
    # A.4
    rows = []
    for v in [1.0, 1.1, 1.2, 1.3, 1.5, 1.8, 2.0, 2.5, 3.0, 4.0, 5.0, 10.0]:
        g = (v - 1) / (v + 1)
        rl = "∞" if g == 0 else fmt(-20 * math.log10(g))
        ml = 0 if g == 0 else -10 * math.log10(1 - g * g)
        rows.append([f"{v:g}", fmt(g), rl, f"{ml:.2f}", f"{(1 - g * g) * 100:.1f}%"])
    s += ["## A.4 驻波比、回波损耗与失配损耗", "",
          "反射系数 Γ = (VSWR − 1)/(VSWR + 1)；回波损耗 = −20 lg Γ；失配损耗 = −10 lg(1 − Γ²)。", "",
          table(["驻波比", "反射系数 Γ（绝对值）", "回波损耗（dB）", "失配损耗（dB）", "送达功率"], rows), "",
          "驻波比 2 只损失约 0.5 dB（R5.5）；但驻波比很差时，反射回发射机的功率可能损坏功放。", ""]
    # A.5
    rows = []
    for name, b in [("1 kHz", 1e3), ("25 kHz", 25e3), ("100 kHz", 1e5), ("125 kHz", 125e3), ("250 kHz", 250e3),
                    ("500 kHz", 5e5), ("812.5 kHz", 812.5e3), ("1 MHz", 1e6), ("2 MHz", 2e6),
                    ("4 MHz", 4e6), ("10 MHz", 1e7), ("20 MHz", 2e7), ("40 MHz", 4e7)]:
        n = -174 + 10 * math.log10(b)
        rows.append([name, f"{10 * math.log10(b):.1f}", f"{n:.1f}"])
    s += ["## A.5 噪声", "", "热噪声功率 = −174 dBm/Hz + 10 lg B（290 K，R6.1）；接收机噪声底再加上噪声系数 NF。", "",
          table(["带宽 B", "10 lg B（dB）", "热噪声（dBm）"], rows), ""]
    rows = []
    for nf in [0.5, 1, 1.5, 2, 3, 4, 5, 6, 8, 10]:
        rows.append([f"{nf:g}", fmt(10 ** (nf / 10)), f"{290 * (10 ** (nf / 10) - 1):.0f}"])
    s += ["噪声系数 NF 与等效噪声温度 Te = 290 × (10^(NF/10) − 1)：", "",
          table(["NF（dB）", "噪声因子 F", "Te（K）"], rows), "",
          "SNR 与 Eb/N0 的换算：SNR = Eb/N0 + 10 lg(比特率 ÷ 噪声带宽)。", ""]
    # A.6
    freqs = [(433, "433 MHz"), (840, "840 MHz"), (1440, "1.44 GHz"), (1575.42, "1575 MHz"),
             (2440, "2.44 GHz"), (5800, "5.8 GHz")]
    dists = [0.1, 0.5, 1, 2, 3, 5, 10, 20]
    rows = [[f"{d:g} km"] + [f"{fspl(f, d):.1f}" for f, _ in freqs] for d in dists]
    s += ["## A.6 自由空间损耗速查（dB）", "",
          "FSPL = 32.45 + 20 lg f(MHz) + 20 lg d(km)；距离或频率翻倍各加 6 dB（R3.1）。", "",
          table(["距离"] + [n for _, n in freqs], rows), ""]
    # A.7
    rows = []
    for f, n in [(433, "433 MHz"), (840, "840 MHz"), (915, "915 MHz"), (1176.45, "1176.45 MHz（L5/B2a）"),
                 (1440, "1440 MHz"), (1575.42, "1575.42 MHz（L1/B1C）"), (2440, "2440 MHz"), (5800, "5800 MHz")]:
        lam = 299.792458 / f  # m
        r_fres = 8.7 * math.sqrt(1 / (f / 1000))  # 1 km 链路中点，R3.4
        rows.append([n, f"{lam * 100:.1f}", f"{lam * 100 / 4:.1f}", f"{14.3 / (f / 1000):.1f}", f"{r_fres:.1f}"])
    s += ["## A.7 波长、天线尺寸与菲涅尔区", "",
          "波长 λ(m) = 300 ÷ f(MHz)。半波偶极子实际长度约为 0.95 × λ/2（R5.2）。"
          "菲涅尔区中点半径按 R3.4 以 1 km 链路计算，其他距离乘以 √d(km)。", "",
          table(["频率", "波长（cm）", "λ/4（cm）", "半波偶极子（cm）", "1 km 链路菲涅尔区中点半径（m）"], rows), ""]
    # A.8
    rows = []
    for f, n in [(840, "840 MHz"), (1440, "1.44 GHz"), (1575.42, "1575.42 MHz"), (2440, "2.44 GHz"),
                 (5800, "5.8 GHz")]:
        rows.append([n] + [f"±{f * p / 1000:.1f}" for p in (1, 2.5, 10, 20)])
    s += ["## A.8 时间、距离与频率容限", "",
          "- 电波 1 μs 走 300 m，1 ns 走 30 cm（R11.1）。",
          "- 频率误差（Hz）= 频率（MHz）× ppm（R17.6）。", "",
          table(["频率", "±1 ppm（kHz）", "±2.5 ppm（kHz）", "±10 ppm（kHz）", "±20 ppm（kHz）"], rows), ""]
    s += ["## A.9 视距", "", "无线电视距 ≈ 4.1 × (√h₁ + √h₂) km，h 单位为米（R4.1，等效地球半径系数 4/3）。", ""]
    hs = [2, 10, 30]
    alts = [30, 50, 100, 120, 200, 300]
    rows = [[f"{a} m"] + [f"{4.1 * (math.sqrt(h) + math.sqrt(a)):.1f}" for h in hs] for a in alts]
    s += [table(["飞行高度"] + [f"地面天线 {h} m" for h in hs], rows), "",
          "注：120 m 以上为管制空域（第 17 章 R17.7），表中较高高度仅用于计算练习。", ""]
    return "\n".join(s)


def chapters():
    files = glob.glob(os.path.join(ROOT, "part*", "ch*.md"))
    return sorted(files, key=lambda p: int(re.search(r"ch(\d+)", p).group(1)))


def build_c(check_only=False):
    out = ["# 附录 C 速算法则汇总", "",
           "> 本附录由 `code/appendix/make_appendix.py` 从正文自动抽取，正文修改后重新运行即可同步。"
           "每条法则后的说明是正文的原话；用法和适用条件请回到对应章节。", "",
           "速算法则是“够用的近似”，用来快速判断量级、发现异常和检查计算结果。"
           "正式设计和验收仍以完整计算和实测为准。", ""]
    problems, total = [], 0
    for f in chapters():
        text = open(f, encoding="utf-8").read()
        title = text.splitlines()[0].lstrip("# ").strip()
        ch = int(re.search(r"ch(\d+)", f).group(1))
        rules = re.findall(r"^> \*\*(R(\d+)\.(\d+)) (.+?)\*\*(.*)$", text, re.M)
        if not rules:
            continue
        nums = [int(r[2]) for r in rules]
        if any(int(r[1]) != ch for r in rules) or nums != list(range(1, len(nums) + 1)):
            problems.append(f"第 {ch} 章编号异常：{[r[0] for r in rules]}")
        rel = os.path.relpath(f, os.path.join(ROOT, "appendix")).replace(os.sep, "/")
        out += [f"## [{title}]({rel})", ""]
        for rid, _, _, head, body in rules:
            body = body.strip()
            out.append(f"- **{rid} {head}**" + (f" {body}" if body else ""))
        out.append("")
        total += len(rules)
    out.insert(4, f"目前收录已发布章节的 {total} 条，随连载更新。")
    out.insert(5, "")
    if check_only:
        return None, problems, total
    return "\n".join(out), problems, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    c, problems, total = build_c(check_only=a.check)
    for p in problems:
        print("警告：" + p)
    print(f"共抽取速算法则 {total} 条")
    if a.check:
        return
    with open(os.path.join(ROOT, "appendix", "a.md"), "w", encoding="utf-8") as fp:
        fp.write(build_a())
    with open(os.path.join(ROOT, "appendix", "c.md"), "w", encoding="utf-8") as fp:
        fp.write(c)
    print("已写出 appendix/a.md、appendix/c.md")


if __name__ == "__main__":
    main()
