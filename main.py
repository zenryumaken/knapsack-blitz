"""Exact 0/1 knapsack solver (Python 3.13, stdlib only).

Reads one batch from a file and writes one answer line per case.
Usage: python3 main.py [input_file output_file]
With no arguments it reads /input/<id>.in and writes /output/<id>.out
(the only file in /input). Standard input is never read and standard
output is never used.

Per case the solver picks the fastest exact method for the bound the
case meets (every case meets at least one of the four):
  * all usable items fit            -> their total value
  * n*W small                       -> SWAR packed DP over capacities
  * n*total-value small             -> SWAR packed DP over values
  * n <= 30                         -> meet in the middle

SWAR DP: the whole DP table is one big integer, one lane per capacity
(or per value). One item costs a handful of big-int ops executed in C,
updating every lane at once. Lane-wise max/min uses the guard-bit
trick: with a zero guard bit above each lane, (a|G)-b keeps its guard
bit exactly on the lanes where a >= b, and that guard pattern
broadcasts to a full-lane mask.

Capacity DP stores a prefix max: lane w holds the best value with
total weight at most w. Then the update D'[w] = max(D[w], D[w-wt]+v)
packs as cand = ((D + v*REP) << wt*LW) & ALL: adding v to every lane
then shifting is exactly right, because a lane whose source held 0
(nothing fits in w-wt) correctly becomes v -- the item alone -- and
lanes below wt stay 0 (the shift leaves them empty), so no
reachability mask is needed and D[W] is the answer.
"""

import os
import sys


def _solve_capacity(items, W, tot_v):
    """DP over capacities, SWAR-packed. items: usable (w, v), v >= 1."""
    VB = tot_v.bit_length()          # value fits in VB bits
    LW = VB + 1                      # + guard bit
    ALL = (1 << ((W + 1) * LW)) - 1
    REP = ALL // ((1 << LW) - 1)     # 1 in the low bit of every lane
    G = REP << VB                    # guard bit of every lane
    dp = 0
    VMASK = (1 << VB) - 1
    for wt, val in items:
        cand = ((dp + val * REP) << (wt * LW)) & ALL
        s = (dp | G) - cand
        # sel: guard bits (set where dp >= cand) broadcast to full lanes.
        # (s & G) >> VB has a 1 at each winning lane's start; times
        # VMASK spreads it over the lane's value bits.
        sel = ((s & G) >> VB) * VMASK
        dp = cand ^ ((dp ^ cand) & sel)
    return (dp >> (W * LW)) & VMASK


def _solve_value(items, W, tot_v):
    """DP over values, SWAR-packed: lane v holds the min weight that
    achieves value v exactly (flag bit set) or 0 when unreachable."""
    WB = W.bit_length() + 1          # weight fits in WB bits, with room
    LW = WB + 2                      # + flag bit + guard bit
    lanes = tot_v + 1
    ALL = (1 << (lanes * LW)) - 1
    REP = ALL // ((1 << LW) - 1)
    GF = REP << WB                   # flag bit of every lane
    G = REP << (LW - 1)              # guard bit of every lane
    dp = 1 << WB                     # lane 0: reachable, weight 0
    LMASK = (1 << LW) - 1
    for wt, val in items:
        sh = (dp << (val * LW)) & ALL
        g2 = sh & GF
        fm = g2 - (g2 >> WB)
        cand = sh + ((wt * REP) & fm)
        # Per-lane min. Unreachable lanes are 0, which would win a
        # plain min, so compare with the flag bit flipped: reachable
        # lanes then read as their weight, unreachable lanes as 2**WB
        # (above any reachable weight). Guard of the flipped
        # (cand|G)-dp is set where cand >= dp, i.e. where dp is min.
        s = ((cand ^ GF) | G) - (dp ^ GF)
        sel = ((s & G) >> (LW - 1)) * LMASK
        dp = cand ^ ((dp ^ cand) & sel)
    # Drop lanes whose min weight exceeds W: a lane is bad iff
    # flag*2**WB + weight >= 2**WB + W + 1.
    thr = ((1 << WB) + W + 1) * REP
    bad = ((dp | G) - thr) & G
    selbad = (bad >> (LW - 1)) * LMASK
    good = dp & (ALL ^ selbad)
    fb = good & GF
    return (fb.bit_length() - 1 - WB) // LW


def _solve_pareto(items, W):
    """Exact fallback: the list of nondominated (weight, value) pairs,
    built item by item. Only used when no DP bound applies (the rules
    guarantee every case meets a bound, so this should not be reached).
    """
    pts = [(0, 0)]
    for wt, val in items:
        cand = [(pw + wt, pv + val) for pw, pv in pts if pw + wt <= W]
        merged = sorted(pts + cand)
        keep = []
        best = -1
        for pw, pv in merged:
            if pv > best:
                best = pv
                keep.append((pw, pv))
        pts = keep
    return pts[-1][1] if pts else 0


def _subsets(items, W):
    subs = [(0, 0)]
    for wt, val in items:
        subs += [(w + wt, v + val) for w, v in subs if w + wt <= W]
    return subs


def _solve_mitm(items, W):
    """Meet in the middle for n <= 30."""
    from bisect import bisect_right

    h = len(items) // 2
    left = _subsets(items[:h], W)
    right = _subsets(items[h:], W)
    right.sort()
    bw = []
    bv = []
    best = -1
    for w, v in right:
        if v > best:
            best = v
            bw.append(w)
            bv.append(v)
    ans = 0
    for w, v in left:
        i = bisect_right(bw, W - w) - 1
        if i >= 0 and v + bv[i] > ans:
            ans = v + bv[i]
    return ans


def solve_case(items, W):
    """items: usable (weight, value) pairs with value >= 1."""
    n = len(items)
    if n == 0:
        return 0
    tot_w = 0
    tot_v = 0
    for w, v in items:
        tot_w += w
        tot_v += v
    if tot_w <= W:
        return tot_v
    c_cap = n * W
    c_val = n * tot_v
    if c_cap <= 2000000 and c_val <= 2000000:
        # Cheaper SWAR wins; cost ~ cells * lane width in bits.
        if c_cap * tot_v.bit_length() <= c_val * W.bit_length():
            return _solve_capacity(items, W, tot_v)
        return _solve_value(items, W, tot_v)
    if c_cap <= 2000000:
        return _solve_capacity(items, W, tot_v)
    if c_val <= 2000000:
        return _solve_value(items, W, tot_v)
    if n <= 30:
        return _solve_mitm(items, W)
    # Guaranteed unreachable by the bounds, but stay exact instead of
    # failing: the Pareto-frontier method works for any case.
    return _solve_pareto(items, W)


def main(argv):
    if len(argv) >= 3:
        inp, outp = argv[1], argv[2]
    else:
        in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
        out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
        names = os.listdir(in_dir)
        name = names[0]
        inp = os.path.join(in_dir, name)
        outp = os.path.join(out_dir, name[:-3] + ".out" if name.endswith(".in") else name + ".out")
        os.makedirs(out_dir, exist_ok=True)
    with open(inp, "rb") as fh:
        data = list(map(int, fh.read().split()))
    out = []
    i = 1
    t = data[0]
    for _ in range(t):
        n_in = data[i]
        W = data[i + 1]
        i += 2
        if n_in:
            items = [
                (w, v)
                for w, v in zip(data[i : i + 2 * n_in : 2], data[i + 1 : i + 2 * n_in : 2])
                if w <= W and v
            ]
        else:
            items = []
        i += 2 * n_in
        out.append(str(solve_case(items, W)))
    with open(outp, "w") as fh:
        fh.write("\n".join(out))
        fh.write("\n")


if __name__ == "__main__":
    main(sys.argv)
