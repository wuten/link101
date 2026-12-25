#!/usr/bin/env python3
"""《链路101》第 13 章：CRSF 协议解析与遥控链路延迟估算。

ExpressLRS、Crossfire 等接收机通过 CRSF 串口协议把舵量和链路统计送给飞控。
把接收机的 TX 引脚接到 USB 转串口（3.3 V 电平，420000 波特），本脚本就能实时解码。

用法：
    python3 crsf.py selftest
        生成一帧舵量和一帧链路统计，逐字节解释，并校验 CRC
    python3 crsf.py monitor --port /dev/ttyUSB0 [--baud 420000] [--log link.csv]
        实时显示 16 个通道（μs）、上行 RSSI / LQ / SNR，可记录到 CSV
    python3 crsf.py decode capture.bin
        解码一段保存下来的原始串口数据
    python3 crsf.py latency
        比较几种“空中包率 + 接收机到飞控协议”组合的平均延迟（示意）

帧格式：[地址/同步 0xC8][长度 = 类型 + 载荷 + CRC][类型][载荷 …][CRC8]
CRC8 多项式 0xD5（DVB-S2），覆盖“类型 + 载荷”。
舵量帧 0x16：16 通道 × 11 bit，小端打包，共 22 字节；数值 172～1811，中点 992。
链路统计帧 0x14：10 字节，见 LINK_FIELDS。

MIT License
"""
import argparse
import csv
import sys
import time

SYNC = 0xC8
T_LINK = 0x14
T_RC = 0x16
LINK_FIELDS = ["up_rssi1_dbm", "up_rssi2_dbm", "up_lq_pct", "up_snr_db", "active_ant",
               "rf_mode", "up_tx_power", "down_rssi_dbm", "down_lq_pct", "down_snr_db"]


def crc8_dvb_s2(data):
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0xD5) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def ticks_to_us(v):
    return (v - 992) * 5 / 8 + 1500


def us_to_ticks(us):
    return int(round((us - 1500) * 8 / 5 + 992))


def pack_channels(ticks):
    acc, nbits, out = 0, 0, bytearray()
    for v in ticks:
        acc |= (v & 0x7FF) << nbits
        nbits += 11
        while nbits >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            nbits -= 8
    return bytes(out)


def unpack_channels(payload):
    acc = int.from_bytes(payload[:22], "little")
    return [(acc >> (11 * i)) & 0x7FF for i in range(16)]


def make_frame(ftype, payload):
    body = bytes([ftype]) + payload
    return bytes([SYNC, len(body) + 1]) + body + bytes([crc8_dvb_s2(body)])


def parse_link(p):
    v = list(p[:10])
    s8 = lambda x: x - 256 if x > 127 else x
    return {"up_rssi1_dbm": -v[0], "up_rssi2_dbm": -v[1], "up_lq_pct": v[2], "up_snr_db": s8(v[3]),
            "active_ant": v[4], "rf_mode": v[5], "up_tx_power": v[6],
            "down_rssi_dbm": -v[7], "down_lq_pct": v[8], "down_snr_db": s8(v[9])}


class Parser:
    """逐字节喂入，产出 (类型, 载荷)；自动丢弃 CRC 错误的帧。"""

    def __init__(self):
        self.buf = bytearray()
        self.bad = 0

    def feed(self, data):
        self.buf += data
        while len(self.buf) >= 4:
            if self.buf[0] not in (SYNC, 0xEA, 0xEE, 0xEC):
                del self.buf[0]
                continue
            n = self.buf[1]
            if n < 2 or n > 62:
                del self.buf[0]
                continue
            if len(self.buf) < n + 2:
                break
            frame = bytes(self.buf[: n + 2])
            del self.buf[: n + 2]
            body, crc = frame[2:-1], frame[-1]
            if crc8_dvb_s2(body) != crc:
                self.bad += 1
                continue
            yield body[0], body[1:]


def cmd_selftest(a):
    us = [1500, 1500, 1000, 1500, 1000, 1500, 2000, 1500] + [1500] * 8
    rc = make_frame(T_RC, pack_channels([us_to_ticks(x) for x in us]))
    link = make_frame(T_LINK, bytes([75, 78, 100, 9, 0, 6, 3, 70, 100, 11]))
    print("舵量帧（%d 字节）：" % len(rc), rc.hex(" "))
    print(f"  地址 0x{rc[0]:02X}，长度 {rc[1]}，类型 0x{rc[2]:02X}，CRC 0x{rc[-1]:02X}")
    print("链路统计帧（%d 字节）：" % len(link), link.hex(" "))
    p = Parser()
    for t, pl in p.feed(rc + b"\x00\x13" + link):  # 中间插入两个垃圾字节，测试重同步
        if t == T_RC:
            ch = unpack_channels(pl)
            print("  解出通道（ticks）：", ch[:8], "…")
            print("  换算为 μs：      ", [round(ticks_to_us(x)) for x in ch[:8]], "…")
        elif t == T_LINK:
            print("  解出链路统计：", parse_link(pl))
    bad = bytearray(rc)
    bad[10] ^= 0x01
    list(p.feed(bytes(bad)))
    print(f"  故意翻转 1 个比特后的舵量帧被 CRC 拒绝：{'是' if p.bad == 1 else '否'}")
    t_frame = len(rc) * 10 / 420000 * 1e3
    print(f"  一帧舵量在 420000 波特下的传输时间：{t_frame:.2f} ms（每字节 10 位）")


def cmd_monitor(a):
    import serial  # pyserial
    ser = serial.Serial(a.port, a.baud, timeout=0.05)
    p = Parser()
    w = None
    if a.log:
        f = open(a.log, "w", newline="")
        w = csv.writer(f)
        w.writerow(["t"] + LINK_FIELDS)
    last_ch, last_link, n_rc, t0 = None, None, 0, time.time()
    try:
        while True:
            for t, pl in p.feed(ser.read(256)):
                if t == T_RC:
                    last_ch = [round(ticks_to_us(x)) for x in unpack_channels(pl)]
                    n_rc += 1
                elif t == T_LINK:
                    last_link = parse_link(pl)
                    if w:
                        w.writerow([f"{time.time():.3f}"] + [last_link[k] for k in LINK_FIELDS])
            if time.time() - t0 >= 0.5:
                rate = n_rc / (time.time() - t0)
                n_rc, t0 = 0, time.time()
                line = f"RC 帧率 {rate:5.0f}/s"
                if last_link:
                    L = last_link
                    line += (f" | 上行 RSSI {L['up_rssi1_dbm']}/{L['up_rssi2_dbm']} dBm"
                             f" LQ {L['up_lq_pct']}% SNR {L['up_snr_db']} dB"
                             f" | 下行 RSSI {L['down_rssi_dbm']} dBm LQ {L['down_lq_pct']}%")
                if last_ch:
                    line += " | CH1-4 " + " ".join(str(x) for x in last_ch[:4])
                print(line.ljust(140), end="\r")
    except KeyboardInterrupt:
        print(f"\nCRC 错误帧 {p.bad} 个")


def cmd_decode(a):
    p = Parser()
    n = {T_RC: 0, T_LINK: 0}
    for t, pl in p.feed(open(a.file, "rb").read()):
        if t in n:
            n[t] += 1
        if t == T_LINK and n[t] <= 5:
            print(parse_link(pl))
    print(f"舵量帧 {n[T_RC]}，链路统计帧 {n[T_LINK]}，CRC 错误 {p.bad}")


def cmd_latency(a):
    # 平均延迟 ≈ 空中包间隔/2 + 空中传输 + 接收机处理 + （异步输出时）输出帧间隔/2 + 输出帧传输
    # PWM、SBUS 等按固定周期输出，与空中包不同步，平均还要多等半个输出周期；
    # CRSF 由接收机在收到空中包后立即转发，不再额外等待。
    combos = [
        ("老式 2.4 GHz 系统（空中 22 ms）+ PWM（20 ms）", 22, 1.5, 0.5, 20, 1.5, True),
        ("老式 2.4 GHz 系统（空中 11 ms）+ SBUS（14 ms）", 11, 1.5, 0.5, 14, 3.0, True),
        ("ELRS 150 Hz + CRSF", 6.7, 3.0, 0.3, 0, 0.6, False),
        ("ELRS 500 Hz + CRSF", 2.0, 1.0, 0.3, 0, 0.6, False),
        ("ELRS 50 Hz + CRSF", 20.0, 5.0, 0.3, 0, 0.6, False),
    ]
    print(f"{'组合':<36}{'平均延迟':>10}{'最坏延迟':>10}")
    for name, air_int, air_dur, proc, out_int, out_dur, asyn in combos:
        extra_avg = out_int / 2 if asyn else 0
        extra_max = out_int if asyn else 0
        avg = air_int / 2 + air_dur + proc + extra_avg + out_dur
        worst = air_int + air_dur + proc + extra_max + out_dur
        print(f"{name:<36}{avg:>8.1f} ms{worst:>8.1f} ms")
    print("说明：数值为示意，用于比较量级，未计遥控器摇杆采样和飞控控制周期。")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selftest")
    p = sub.add_parser("monitor")
    p.add_argument("--port", required=True)
    p.add_argument("--baud", type=int, default=420000)
    p.add_argument("--log")
    p = sub.add_parser("decode")
    p.add_argument("file")
    sub.add_parser("latency")
    a = ap.parse_args()
    {"selftest": cmd_selftest, "monitor": cmd_monitor, "decode": cmd_decode, "latency": cmd_latency}[a.cmd](a)


if __name__ == "__main__":
    main()
