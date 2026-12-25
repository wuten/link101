#!/usr/bin/env python3
"""《链路101》第 12 章：纠错编码、交织与重传。

用法：
    python3 coding.py ber [--max 10] [--bits 100000]
        BPSK 下比较：未编码、重复码(3,1)、汉明码(7,4) 硬判决、
        卷积码(K=7, 1/2) 硬判决与软判决 Viterbi 的误比特率（横轴 Eb/N0）
    python3 coding.py burst [--burst 6] [--depth 1 7 14]
        突发错误下，汉明码(7,4) 配合不同深度的块交织
    python3 coding.py per --bits 512 --ber 1e-5 1e-4 1e-3
        由误比特率估算包错误率，以及 ARQ 的平均发送次数
    python3 coding.py pktfec --k 8 --m 4 --loss 0.05 0.1 0.2
        包级纠删码：k 个数据包 + m 个校验包，任意 k 个即可恢复
    python3 coding.py gain --from 4.4 --to 1.5
        编码增益换算成距离倍数

MIT License
"""
import argparse
import math

import numpy as np

# ---------------------------------------------------------------- 编码器与译码器

G74 = np.array([[1, 0, 0, 0, 1, 1, 0],
                [0, 1, 0, 0, 1, 0, 1],
                [0, 0, 1, 0, 0, 1, 1],
                [0, 0, 0, 1, 1, 1, 1]])
H74 = np.array([[1, 1, 0, 1, 1, 0, 0],
                [1, 0, 1, 1, 0, 1, 0],
                [0, 1, 1, 1, 0, 0, 1]])
SYN = {tuple(H74[:, i]): i for i in range(7)}


def hamming_enc(b):
    return (b.reshape(-1, 4) @ G74 % 2).ravel()


def hamming_dec(c):
    c = c.reshape(-1, 7).copy()
    s = c @ H74.T % 2
    for i, row in enumerate(s):
        t = tuple(row)
        if any(t):
            c[i, SYN[t]] ^= 1
    return c[:, :4].ravel()


# 卷积码 K=7，生成多项式 133、171（八进制），码率 1/2
K = 7
NS = 1 << (K - 1)
G1, G2 = 0o133, 0o171


def _parity(x):
    return bin(x).count("1") & 1


OUT = np.zeros((NS, 2, 2), dtype=np.int8)  # [state, input] -> 2 coded bits
NXT = np.zeros((NS, 2), dtype=np.int64)
for s in range(NS):
    for u in (0, 1):
        reg = (u << (K - 1)) | s
        OUT[s, u] = (_parity(reg & G1), _parity(reg & G2))
        NXT[s, u] = reg >> 1


def conv_enc(b):
    b = np.concatenate([b, np.zeros(K - 1, dtype=b.dtype)])  # 收尾
    s = 0
    out = np.empty(2 * len(b), dtype=np.int8)
    for i, u in enumerate(b):
        out[2 * i: 2 * i + 2] = OUT[s, u]
        s = NXT[s, u]
    return out


# 预先构造“前驱”表，便于向量化的加比选
PREV = [[] for _ in range(NS)]
for s in range(NS):
    for u in (0, 1):
        PREV[NXT[s, u]].append((s, u))
PREV_S = np.array([[p[0] for p in PREV[n]] for n in range(NS)])
PREV_U = np.array([[p[1] for p in PREV[n]] for n in range(NS)])
EXP = np.array([[1 - 2 * OUT[PREV_S[n, j], PREV_U[n, j]] for j in range(2)] for n in range(NS)], dtype=float)


def viterbi(r, nbits):
    """r：接收到的软值（BPSK，+1 表示 0），长度 2*(nbits+K-1)。硬判决时传入 ±1。"""
    steps = len(r) // 2
    metric = np.full(NS, -1e18)
    metric[0] = 0.0
    surv = np.empty((steps, NS), dtype=np.int8)
    rr = r.reshape(steps, 2)
    for t in range(steps):
        bm = EXP[:, :, 0] * rr[t, 0] + EXP[:, :, 1] * rr[t, 1]  # 相关度量，越大越好
        cand = metric[PREV_S] + bm
        j = np.argmax(cand, axis=1)
        metric = cand[np.arange(NS), j]
        surv[t] = j
    s = 0  # 收尾后回到全零状态
    bits = np.empty(steps, dtype=np.int8)
    for t in range(steps - 1, -1, -1):
        j = surv[t, s]
        bits[t] = PREV_U[s, j]
        s = PREV_S[s, j]
    return bits[:nbits]


# ---------------------------------------------------------------- 仿真

def bpsk_awgn(c, ebn0_db, rate, rng):
    es = 1.0
    n0 = es / (rate * 10 ** (ebn0_db / 10))
    return (1 - 2 * c.astype(float)) + rng.normal(0, math.sqrt(n0 / 2), len(c))


def run_ber(ebn0, nbits, rng):
    b = rng.integers(0, 2, nbits).astype(np.int8)
    res = {}
    r = bpsk_awgn(b, ebn0, 1.0, rng)
    res["uncoded"] = np.mean((r < 0) != b)
    c = np.repeat(b, 3)
    r = bpsk_awgn(c, ebn0, 1 / 3, rng)
    res["repetition (3,1)"] = np.mean((r.reshape(-1, 3).sum(axis=1) < 0) != b)
    nb = nbits - nbits % 4
    c = hamming_enc(b[:nb])
    r = bpsk_awgn(c, ebn0, 4 / 7, rng)
    res["Hamming (7,4) hard"] = np.mean(hamming_dec((r < 0).astype(np.int8)) != b[:nb])
    nc = nbits
    c = conv_enc(b[:nc])
    r = bpsk_awgn(c, ebn0, 1 / 2, rng)
    res["conv K=7 1/2 hard"] = np.mean(viterbi(np.sign(r), nc) != b[:nc])
    res["conv K=7 1/2 soft"] = np.mean(viterbi(r, nc) != b[:nc])
    return res


def cmd_ber(a):
    rng = np.random.default_rng(1)
    pts = np.arange(0, a.max + 0.01, a.step)
    table = {}
    for e in pts:
        for k, v in run_ber(e, a.bits, rng).items():
            table.setdefault(k, []).append(v)
    print("Eb/N0(dB) " + "".join(f"{k:>22}" for k in table))
    for i, e in enumerate(pts):
        print(f"{e:>9.1f} " + "".join(f"{table[k][i]:>22.1e}" for k in table))
    if a.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plt.rcParams["axes.unicode_minus"] = False
        fig, ax = plt.subplots(figsize=(9, 5.5), layout="constrained")
        for k, v in table.items():
            v = np.array(v)
            ax.semilogy(pts, np.where(v > 0, v, np.nan), "o-", ms=3, label=k)
        ax.axvline(-1.6, color="k", ls=":", lw=0.8)
        ax.text(-1.5, 1.5e-1, "Shannon\nlimit\n-1.6 dB", fontsize=8)
        ax.axvspan(1.0, 2.0, color="C2", alpha=0.12)
        ax.text(1.05, 1.5e-5, "modern codes\n(LDPC/Turbo,\nrate 1/2,\ntypical)", fontsize=8)
        ax.set_xlim(-2, a.max)
        ax.set_ylim(1e-5, 0.5)
        ax.set_xlabel("Eb/N0 (dB)")
        ax.set_ylabel("bit error rate")
        ax.grid(alpha=0.3, which="both")
        ax.legend(loc="upper right", fontsize=9)
        out = a.output or "coding_ber.png"
        fig.savefig(out, dpi=120)
        print("->", out)


def cmd_burst(a):
    rng = np.random.default_rng(2)
    nblk = 2000
    print(f"平均每 {a.every} 个码字随机出现一次长度 {a.burst} 的突发错误；汉明码(7,4) 每个码字只能纠 1 位")
    for d in a.depth:
        # 块交织：d 行 × 7 列，按行写入码字、按列读出
        b = rng.integers(0, 2, nblk * 4 * d).astype(np.int8)
        c = hamming_enc(b).reshape(-1, d, 7)
        tx = c.transpose(0, 2, 1).ravel() if d > 1 else c.ravel()
        err = np.zeros_like(tx)
        nburst = len(tx) // (7 * a.every)
        for start in np.random.default_rng(9).integers(0, len(tx) - a.burst, nburst):
            err[start: start + a.burst] = 1
        rx = tx ^ err
        rx = rx.reshape(-1, 7, d).transpose(0, 2, 1).ravel() if d > 1 else rx
        dec = hamming_dec(rx)
        ber = np.mean(dec != b)
        lat = d * 7
        print(f"  交织深度 {d:>2}：译码后误比特率 {ber:.2e}，交织带来的额外延迟约 {lat} 个码片")


def cmd_per(a):
    print(f"包长 {a.bits} bit")
    for p in a.ber:
        per = 1 - (1 - p) ** a.bits
        tx = 1 / (1 - per) if per < 1 else float("inf")
        print(f"  BER {p:.0e} → 包错误率 {per * 100:6.2f}%  ARQ 平均发送 {tx:.2f} 次")


def cmd_pktfec(a):
    n = a.k + a.m
    print(f"{a.k} 个数据包 + {a.m} 个校验包（码率 {a.k}/{n}），丢失不超过 {a.m} 个即可恢复")
    for p in a.loss:
        fail = sum(math.comb(n, j) * p ** j * (1 - p) ** (n - j) for j in range(a.m + 1, n + 1))
        nofec = 1 - (1 - p) ** a.k
        print(f"  随机丢包率 {p * 100:>4.0f}%：无纠删时一组 {a.k} 包有丢失的概率 {nofec * 100:5.1f}%；"
              f"有纠删时无法恢复的概率 {fail * 100:.3f}%")


def cmd_gain(a):
    g = a.from_ - a.to
    print(f"所需 Eb/N0 从 {a.from_:g} dB 降到 {a.to:g} dB，编码增益 {g:.1f} dB")
    print(f"自由空间距离 ×{10 ** (g / 20):.2f}；两径远区（每倍距离 12 dB）×{10 ** (g / 40):.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ber")
    p.add_argument("--max", type=float, default=10)
    p.add_argument("--bits", type=int, default=100000)
    p.add_argument("--step", type=float, default=1.0)
    p.add_argument("--plot", action="store_true")
    p.add_argument("-o", "--output")
    p = sub.add_parser("burst")
    p.add_argument("--burst", type=int, default=6)
    p.add_argument("--every", type=int, default=50, help="平均每多少个码字出现一次突发")
    p.add_argument("--depth", type=int, nargs="+", default=[1, 3, 7, 14])
    p = sub.add_parser("per")
    p.add_argument("--bits", type=int, default=512)
    p.add_argument("--ber", type=float, nargs="+", default=[1e-5, 1e-4, 1e-3])
    p = sub.add_parser("pktfec")
    p.add_argument("--k", type=int, default=8)
    p.add_argument("--m", type=int, default=4)
    p.add_argument("--loss", type=float, nargs="+", default=[0.05, 0.1, 0.2])
    p = sub.add_parser("gain")
    p.add_argument("--from", dest="from_", type=float, required=True)
    p.add_argument("--to", type=float, required=True)
    a = ap.parse_args()
    {"ber": cmd_ber, "burst": cmd_burst, "per": cmd_per, "pktfec": cmd_pktfec, "gain": cmd_gain}[a.cmd](a)


if __name__ == "__main__":
    main()
