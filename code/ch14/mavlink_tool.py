#!/usr/bin/env python3
"""《链路101》第 14 章：MAVLink 帧解析、签名、带宽预算与航线上传时间。

不依赖 pymavlink，用最少的代码把 MAVLink v1/v2 的帧结构讲清楚；
若已安装 pymavlink，selftest 会用它交叉验证。

用法：
    python3 mavlink_tool.py selftest
        编码一帧 HEARTBEAT（v1、v2、v2 签名），逐字节解释并校验
    python3 mavlink_tool.py listen --udp 14550 [--seconds 10]
        监听 UDP（如 SITL 仿真或地面站转发），统计各消息的频率、字节数与带宽
    python3 mavlink_tool.py stats capture.bin
        统计一段原始串口抓包（如数传电台输出）中的消息
    python3 mavlink_tool.py budget [--capacity 9000]
        “启航-1”遥测下行的带宽预算
    python3 mavlink_tool.py mission --items 200 --rtt 0.06 --per 0.05 0.4 --timeout 1.5
        航线上传所需时间：每丢一包，要等一次超时才重发

MIT License
"""
import argparse
import hashlib
import socket
import struct
import time
from collections import defaultdict

STX1, STX2 = 0xFE, 0xFD
# 消息 ID: (名称, CRC_EXTRA, 打包格式（字段已按 MAVLink 规则按大小排序）, 字段名)
MSGS = {
    0: ("HEARTBEAT", 50, "<IBBBBB", ["custom_mode", "type", "autopilot", "base_mode", "system_status", "mavlink_version"]),
    30: ("ATTITUDE", 39, "<Iffffff", ["time_boot_ms", "roll", "pitch", "yaw", "rollspeed", "pitchspeed", "yawspeed"]),
    33: ("GLOBAL_POSITION_INT", 104, "<IiiiihhhH",
         ["time_boot_ms", "lat", "lon", "alt", "relative_alt", "vx", "vy", "vz", "hdg"]),
    109: ("RADIO_STATUS", 185, "<HHBBBBB", ["rxerrors", "fixed", "rssi", "remrssi", "txbuf", "noise", "remnoise"]),
}
# 其他常见消息只用于带宽预算（基本载荷长度，字节）
PAYLOAD_LEN = {"HEARTBEAT": 9, "SYS_STATUS": 31, "GPS_RAW_INT": 30, "ATTITUDE": 28,
               "GLOBAL_POSITION_INT": 28, "VFR_HUD": 20, "RADIO_STATUS": 9, "BATTERY_STATUS": 36}
CRC_EXTRA_ALL = {0: 50, 1: 124, 24: 24, 30: 39, 33: 104, 74: 20, 109: 185, 147: 154}


def x25_crc(data, crc=0xFFFF):
    """MAVLink 使用的 CRC-16/MCRF4XX（X.25）。"""
    for b in data:
        tmp = b ^ (crc & 0xFF)
        tmp = (tmp ^ (tmp << 4)) & 0xFF
        crc = ((crc >> 8) ^ (tmp << 8) ^ (tmp << 3) ^ (tmp >> 4)) & 0xFFFF
    return crc


def encode(msgid, values, seq=0, sysid=1, compid=1, v2=True, key=None, link_id=0, timestamp=None):
    name, extra, fmt, _ = MSGS[msgid]
    payload = struct.pack(fmt, *values)
    if v2:
        payload = payload.rstrip(b"\x00") or b"\x00"  # v2 截断末尾零字节（至少保留 1 字节）
        incompat = 0x01 if key else 0x00
        hdr = bytes([STX2, len(payload), incompat, 0, seq, sysid, compid]) + msgid.to_bytes(3, "little")
    else:
        hdr = bytes([STX1, len(payload), seq, sysid, compid, msgid])
    crc = x25_crc(hdr[1:] + payload + bytes([extra]))
    frame = hdr + payload + struct.pack("<H", crc)
    if v2 and key:
        if timestamp is None:  # 自 2015-01-01 起的 10 μs 计数
            timestamp = int((time.time() - 1420070400) * 1e5)
        ts = timestamp.to_bytes(6, "little")
        sig = hashlib.sha256(key + frame + bytes([link_id]) + ts).digest()[:6]
        frame += bytes([link_id]) + ts + sig
    return frame


class Parser:
    def __init__(self):
        self.buf = bytearray()
        self.bad = 0

    def feed(self, data):
        self.buf += data
        while len(self.buf) >= 8:
            stx = self.buf[0]
            if stx not in (STX1, STX2):
                del self.buf[0]
                continue
            plen = self.buf[1]
            if stx == STX2:
                signed = self.buf[2] & 0x01
                hlen, total = 10, 10 + plen + 2 + (13 if signed else 0)
            else:
                hlen, total = 6, 6 + plen + 2
            if len(self.buf) < total:
                break
            frame = bytes(self.buf[:total])
            if stx == STX2:
                msgid = int.from_bytes(frame[7:10], "little")
                seq, sysid, compid = frame[4], frame[5], frame[6]
            else:
                msgid, seq, sysid, compid = frame[5], frame[2], frame[3], frame[4]
            extra = CRC_EXTRA_ALL.get(msgid)
            body = frame[1: hlen + plen]
            crc = struct.unpack("<H", frame[hlen + plen: hlen + plen + 2])[0]
            if extra is not None and x25_crc(body + bytes([extra])) != crc:
                self.bad += 1
                del self.buf[0]
                continue
            del self.buf[:total]
            yield {"v": 2 if stx == STX2 else 1, "msgid": msgid, "seq": seq, "sysid": sysid,
                   "compid": compid, "payload": frame[hlen: hlen + plen], "len": total,
                   "signed": stx == STX2 and bool(frame[2] & 1), "crc_known": extra is not None}


def decode_payload(msgid, payload):
    if msgid not in MSGS:
        return None
    name, _, fmt, fields = MSGS[msgid]
    full = payload + b"\x00" * (struct.calcsize(fmt) - len(payload))  # 补回 v2 截掉的零
    return name, dict(zip(fields, struct.unpack(fmt, full[: struct.calcsize(fmt)])))


def cmd_selftest(a):
    hb = [0, 2, 3, 81, 4, 3]  # 四旋翼、ArduPilot、base_mode 0x51（自定义模式+增稳+手动输入，未解锁）、ACTIVE
    f1 = encode(0, hb, seq=7, v2=False)
    f2 = encode(0, hb, seq=7, v2=True)
    key = hashlib.sha256(b"qihang-1 demo key").digest()
    f3 = encode(0, hb, seq=7, v2=True, key=key, link_id=0, timestamp=123456789)
    for name, f in (("v1", f1), ("v2", f2), ("v2 签名", f3)):
        print(f"HEARTBEAT {name}（{len(f)} 字节）：{f.hex(' ')}")
    print("v2 逐字节：起始 FD | 载荷长度 %d | 不兼容标志 %02X | 兼容标志 %02X | 序号 %d | 系统 %d | 组件 %d |"
          " 消息 ID %d | 载荷 %s | CRC %s" % (f2[1], f2[2], f2[3], f2[4], f2[5], f2[6],
                                         int.from_bytes(f2[7:10], 'little'), f2[10:-2].hex(' '), f2[-2:].hex(' ')))
    p = Parser()
    for m in p.feed(f1 + b"\x55\xAA" + f2 + f3):
        print("  解析：", m["v"], "签名" if m["signed"] else "", decode_payload(m["msgid"], m["payload"]))
    att = encode(30, [123456, 0.05, -0.02, 1.57, 0.0, 0.0, 0.01], seq=8)
    print(f"ATTITUDE v2 帧长 {len(att)} 字节（载荷 28 + 开销 12）")
    try:
        from pymavlink.dialects.v20 import common as mv
        mav = mv.MAVLink(None, srcSystem=1, srcComponent=1)
        mav.seq = 7
        ref = mav.heartbeat_encode(2, 3, 81, 0, 4, 3).pack(mav)
        print("与 pymavlink 生成的 HEARTBEAT v2 一致：", "是" if ref == f2 else f"否（{ref.hex(' ')}）")
        mav.seq = 8
        ref2 = mav.attitude_encode(123456, 0.05, -0.02, 1.57, 0.0, 0.0, 0.01).pack(mav)
        print("与 pymavlink 生成的 ATTITUDE v2 一致：", "是" if ref2 == att else "否")
        # 签名交叉验证
        mav2 = mv.MAVLink(None, srcSystem=1, srcComponent=1)
        mav2.seq = 7
        mav2.signing.secret_key = key
        mav2.signing.link_id = 0
        mav2.signing.timestamp = 123456789
        mav2.signing.sign_outgoing = True
        ref3 = mav2.heartbeat_encode(2, 3, 81, 0, 4, 3).pack(mav2)
        print("与 pymavlink 生成的签名帧一致：", "是" if ref3 == f3 else f"否（{ref3.hex(' ')}）")
    except ImportError:
        print("（未安装 pymavlink，跳过交叉验证）")


def summarize(frames, seconds):
    cnt, byt = defaultdict(int), defaultdict(int)
    for m in frames:
        name = MSGS[m["msgid"]][0] if m["msgid"] in MSGS else f"ID {m['msgid']}"
        cnt[name] += 1
        byt[name] += m["len"]
    total = sum(byt.values())
    print(f"{'消息':<22}{'个数':>6}{'频率 Hz':>9}{'字节/秒':>9}")
    for k in sorted(byt, key=lambda x: -byt[x]):
        print(f"{k:<22}{cnt[k]:>6}{cnt[k] / seconds:>9.1f}{byt[k] / seconds:>9.0f}")
    print(f"合计 {total / seconds:.0f} 字节/秒 = {total * 8 / seconds / 1e3:.1f} kbps")


def cmd_listen(a):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("0.0.0.0", a.udp))
    s.settimeout(0.5)
    p, frames, t0 = Parser(), [], time.time()
    while time.time() - t0 < a.seconds:
        try:
            data, _ = s.recvfrom(4096)
        except socket.timeout:
            continue
        for m in p.feed(data):
            frames.append(m)
            if m["msgid"] == 109:
                print("RADIO_STATUS", decode_payload(109, m["payload"])[1])
    summarize(frames, a.seconds)
    print(f"CRC 错误 {p.bad} 个")


def cmd_stats(a):
    p = Parser()
    frames = list(p.feed(open(a.file, "rb").read()))
    summarize(frames, a.seconds)
    seqs = [m["seq"] for m in frames if m["sysid"] == 1]
    lost = sum(((b - a_) % 256) - 1 for a_, b in zip(seqs, seqs[1:]) if (b - a_) % 256 > 1)
    print(f"按序号推算丢失约 {lost} 帧；CRC 错误 {p.bad} 个")


def cmd_budget(a):
    plan = [("HEARTBEAT", 1), ("SYS_STATUS", 2), ("GPS_RAW_INT", 5), ("ATTITUDE", 10),
            ("GLOBAL_POSITION_INT", 5), ("VFR_HUD", 4), ("RADIO_STATUS", 1), ("BATTERY_STATUS", 1)]
    over = 12 + (13 if a.signed else 0)
    total = 0
    print(f"每帧开销 {over} 字节（v2{'，签名' if a.signed else ''}）；下行容量 {a.capacity:g} bit/s")
    print(f"{'消息':<22}{'频率':>6}{'帧长':>6}{'bit/s':>8}")
    for name, hz in plan:
        L = PAYLOAD_LEN[name] + over
        bps = L * 8 * hz
        total += bps
        print(f"{name:<22}{hz:>5}Hz{L:>6}{bps:>8}")
    print(f"合计 {total} bit/s，占容量 {total / a.capacity * 100:.0f}%")
    if total > a.capacity:
        print("超出容量：队列会越积越长，延迟持续增加，最终丢包。需要降低频率或删减消息。")


def cmd_mission(a):
    if a.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
        plt.rcParams["axes.unicode_minus"] = False
        per = np.linspace(0, 0.6, 121)
        fig, ax = plt.subplots(figsize=(9, 5), layout="constrained")
        ax.plot(per * 100, a.items * a.rtt / (1 - per), "k--", label="ideal: retry after one round trip")
        for to in (0.5, 1.5, 3.0):
            ax.plot(per * 100, a.items * (a.rtt + per / (1 - per) * to), label=f"retry after timeout {to:g} s")
        ax.set_xlabel("packet error rate (%)")
        ax.set_ylabel(f"time to upload {a.items} waypoints (s)")
        ax.set_title("Lost packets cost a timeout, not a round trip")
        ax.grid(alpha=0.3)
        ax.legend()
        out = a.output or "mission_upload.png"
        fig.savefig(out, dpi=120)
        print("->", out)
    for p in a.per:
        retries = p / (1 - p)
        t = a.items * (a.rtt + retries * a.timeout)
        t_naive = a.items * a.rtt / (1 - p)
        print(f"包错误率 {p * 100:.0f}%：{a.items} 个航点约需 {t:.1f} s"
              f"（若重发只需一个往返则为 {t_naive:.1f} s；差别来自等待超时）")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selftest")
    p = sub.add_parser("listen")
    p.add_argument("--udp", type=int, default=14550)
    p.add_argument("--seconds", type=float, default=10)
    p = sub.add_parser("stats")
    p.add_argument("file")
    p.add_argument("--seconds", type=float, default=1.0, help="抓包时长（秒），用于换算频率")
    p = sub.add_parser("budget")
    p.add_argument("--capacity", type=float, default=9000)
    p.add_argument("--signed", action="store_true")
    p = sub.add_parser("mission")
    p.add_argument("--items", type=int, default=200)
    p.add_argument("--rtt", type=float, default=0.06)
    p.add_argument("--per", type=float, nargs="+", default=[0.05, 0.4])
    p.add_argument("--timeout", type=float, default=1.5)
    p.add_argument("--plot", action="store_true")
    p.add_argument("-o", "--output")
    a = ap.parse_args()
    {"selftest": cmd_selftest, "listen": cmd_listen, "stats": cmd_stats,
     "budget": cmd_budget, "mission": cmd_mission}[a.cmd](a)


if __name__ == "__main__":
    main()
