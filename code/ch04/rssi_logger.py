#!/usr/bin/env python3
"""《链路101》第 4 章实验：记录 LoRa 接收板串口输出的 RSSI，并按测点统计。

接收板的固件只需每收到一包就在串口打印一行，其中包含 RSSI 数值，
例如 "RSSI: -87" 或 "rx ok rssi=-87 snr=9.5"。本脚本用正则提取第一个
“rssi”后面的数字。

用法：
    python3 rssi_logger.py log --port /dev/ttyUSB0 -o walk.csv
        边走边记录。在终端输入测点名称并回车（如 A1、楼后5m），
        之后收到的数据都会标上这个测点；输入 q 回车结束。
    python3 rssi_logger.py log --stdin -o test.csv
        从标准输入读取串口文本（调试用）。
    python3 rssi_logger.py stats walk.csv
        按测点输出包数、RSSI 中位数、最小值与标准差。

依赖：pyserial（log --port 时需要）。

MIT License
"""
import argparse
import csv
import queue
import re
import statistics
import sys
import threading
import time

PAT = re.compile(r"rssi\s*[:=]?\s*(-?\d+(?:\.\d+)?)", re.I)


def parse_rssi(line):
    m = PAT.search(line)
    return float(m.group(1)) if m else None


def keyboard(q):
    for line in sys.stdin:
        q.put(line.strip())


def cmd_log(a):
    label = {"v": "start"}
    out = open(a.output, "w", newline="")
    w = csv.writer(out)
    w.writerow(["t", "point", "rssi_dbm"])
    n = 0
    if a.stdin:
        for line in sys.stdin:
            if line.startswith("#"):
                label["v"] = line[1:].strip()
                continue
            r = parse_rssi(line)
            if r is not None:
                w.writerow([f"{time.time():.3f}", label["v"], r])
                n += 1
    else:
        import serial  # pyserial
        ser = serial.Serial(a.port, a.baud, timeout=0.2)
        q = queue.Queue()
        threading.Thread(target=keyboard, args=(q,), daemon=True).start()
        print("开始记录。输入测点名称后回车切换测点，输入 q 回车结束。")
        while True:
            try:
                cmd = q.get_nowait()
                if cmd == "q":
                    break
                if cmd:
                    label["v"] = cmd
                    print(f"[测点] {cmd}")
            except queue.Empty:
                pass
            line = ser.readline().decode(errors="ignore")
            r = parse_rssi(line)
            if r is not None:
                w.writerow([f"{time.time():.3f}", label["v"], r])
                out.flush()
                n += 1
                print(f"{label['v']:>10}  {r:6.1f} dBm", end="\r")
    out.close()
    print(f"\n共记录 {n} 包 -> {a.output}")


def cmd_stats(a):
    data = {}
    for row in csv.DictReader(open(a.csv)):
        data.setdefault(row["point"], []).append(float(row["rssi_dbm"]))
    print(f"{'测点':<12}{'包数':>6}{'中位数':>9}{'最小':>8}{'标准差':>8}")
    for k, v in data.items():
        sd = statistics.pstdev(v) if len(v) > 1 else 0.0
        print(f"{k:<12}{len(v):>6}{statistics.median(v):>9.1f}{min(v):>8.1f}{sd:>8.1f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("log")
    p.add_argument("--port")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--stdin", action="store_true", help="从标准输入读取，行首 # 表示切换测点")
    p.add_argument("-o", "--output", default="rssi.csv")
    p = sub.add_parser("stats")
    p.add_argument("csv")
    a = ap.parse_args()
    if a.cmd == "log" and not (a.stdin or a.port):
        ap.error("log 需要 --port 或 --stdin")
    {"log": cmd_log, "stats": cmd_stats}[a.cmd](a)


if __name__ == "__main__":
    main()
