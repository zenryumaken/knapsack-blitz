"""Exact 0/1 knapsack, Python 3.13 stdlib only. Reads a batch from a
file, writes one answer line per case. Usage: python3 main.py
[input_file output_file]; with no arguments it reads /input/<id>.in
(the only file in /input, or MAKEFUN_INPUT_DIR) and writes
/output/<id>.out (or MAKEFUN_OUTPUT_DIR). stdin is never read.

Per case the solver picks the fastest exact method for the bound the
case meets: all usable items fit -> their total value; n*W small ->
SWAR packed DP over capacities; n*total-value small -> SWAR packed DP
over values; n <= 30 -> meet in the middle. Every case meets one of
these bounds, so no other method is needed.

SWAR DP: the whole table is one big integer, one lane per capacity (or
per value). Lanes are REVERSED: lane k sits at bits [(K-k)*LW, ...), so
lane K is the lowest lane. Shifting the (dp + val) sum RIGHT by wt*LW
moves dp[k-wt] into lane k and drops exactly the lanes not needed --
no & ALL mask, and the answer is the lowest lane. One item costs a
handful of big-int ops executed in C, updating every lane at once.
Per-lane max/min uses the guard-bit trick: with a zero guard bit above
each lane, (a|G)-b keeps its guard bit exactly on the lanes where
a >= b, and that guard pattern broadcasts to a full-lane mask.
"""
import os, sys

def _cap(it, W):
    s = sorted(it, key=lambda x: x[1] / x[0], reverse=True)
    c = W; u = 0
    for w, v in s:
        if w <= c:
            c -= w; u += v
        else:
            u += (v * c + w - 1) // w; break
    V = u.bit_length(); L = V + 1
    R = ((1 << ((W + 1) * L)) - 1) // ((1 << L) - 1)
    G = R << V; d = 0; M = (1 << V) - 1
    for w, v in it:
        cand = (d + v * R) >> (w * L)
        g = ((d | G) - cand) & G
        d = cand ^ ((d ^ cand) & (g - (g >> V)))
    return d & M

def _val(it, W, tv):
    B = W.bit_length() + 1; L = B + 2; n = tv + 1
    R = ((1 << (n * L)) - 1) // ((1 << L) - 1)
    F = R << B; G = R << (L - 1); d = 1 << (tv * L + B); M = (1 << L) - 1
    for w, v in it:
        s = d >> (v * L)
        g = s & F
        c = s + ((w * R) & (g - (g >> B)))
        t = ((c ^ F) | G) - (d ^ F)
        d = c ^ ((d ^ c) & (((t & G) >> (L - 1)) * M))
    th = ((1 << B) + W + 1) * R
    b = ((d | G) - th) & G
    d &= ~((b >> (L - 1)) * M)
    fb = d & F
    return tv - ((((fb & -fb).bit_length() - 1) - B) // L)

def _sub(it, W):
    s = [(0, 0)]
    for w, v in it:
        s += [(a + w, b + v) for a, b in s if a + w <= W]
    return s

def _mitm(it, W):
    from bisect import bisect_right
    h = len(it) // 2
    r = sorted(_sub(it[h:], W))
    bw = []; bv = []; best = -1
    for w, v in r:
        if v > best:
            best = v; bw.append(w); bv.append(v)
    ans = 0
    for w, v in _sub(it[:h], W):
        i = bisect_right(bw, W - w) - 1
        if i >= 0 and v + bv[i] > ans:
            ans = v + bv[i]
    return ans

def solve_case(it, W):
    n = len(it)
    if not n:
        return 0
    tw = 0; tv = 0
    for w, v in it:
        tw += w; tv += v
    if tw <= W:
        return tv
    a = n * W; b = n * tv
    if a <= 2000000 and b <= 2000000:
        return _cap(it, W) if a * tv.bit_length() <= b * W.bit_length() else _val(it, W, tv)
    if a <= 2000000:
        return _cap(it, W)
    if b <= 2000000:
        return _val(it, W, tv)
    if n <= 30:
        return _mitm(it, W)
    return _cap(it, W)

def main(a):
    if len(a) >= 3:
        inp, outp = a[1], a[2]
    else:
        idir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
        odir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
        nm = os.listdir(idir)[0]
        inp = os.path.join(idir, nm)
        outp = os.path.join(odir, nm[:-3] + ".out" if nm.endswith(".in") else nm + ".out")
        os.makedirs(odir, exist_ok=True)
    data = list(map(int, os.read(os.open(inp, os.O_RDONLY), 1 << 26).split()))
    out = []
    i = 1; t = data[0]
    for _ in range(t):
        n, W = data[i], data[i + 1]; i += 2
        it = [(w, v) for w, v in zip(data[i:i + 2 * n:2], data[i + 1:i + 2 * n:2]) if w <= W and v] if n else []
        i += 2 * n
        out.append(str(solve_case(it, W)))
    os.write(os.open(outp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644), ("\n".join(out) + "\n").encode())
    os._exit(0)

if __name__ == "__main__":
    main(sys.argv)
