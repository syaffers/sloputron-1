#!/usr/bin/env python3
"""T7 (D-011): a superoptimiser for the kernels' hot-loop steps.

usage: bench/t7/superopt.py [--max-len 3] [--frag crc_bit ...]      (crc_bit, length 3: ~25 s)

It enumerates every instruction sequence up to --max-len long, over the whole candidate
pool, and keeps those that compute a fragment correctly on every test vector:
  - ALU operations: the 14 the Phase 4 ALU computes from its control lines (D-011), plus
    shl/shr (and rcl/rcr, the register form with rs bit 0 set), each in the immediate form
    (rd, imm) and the register form (rd, rs), with or without a register write;
  - skips on the 13 candidate predicates of rd and C.
A skipped instruction takes no clock (the PC steps by 2), so the cost of a sequence is the
mean number of instructions executed over the test vectors. The result: for each fragment,
the cheapest sequences and the operations and predicates they need.

Correctness is checked on random vectors plus edge cases (0, 1, 0x7FFF, 0x8000, 0xFFFF in
every input), one vector at a time, stopping at the first mismatch (almost every wrong
sequence fails on the first vector). A sequence that passes is then re-checked on 20,000
fresh random vectors. Plain Python, no new packages.
"""
import argparse, itertools, random

M = 0xFFFF


# ---- the pool ----------------------------------------------------------------------------
def adder(x, s, inv, cin):
    sp = (s ^ M) if inv else s
    t = x + sp + cin
    return t & M, (t >> 16) & 1


def alu(name, x, s, C):
    """(y, C') for one ALU operation. Arithmetic sets C to the adder's carry out; logic
    leaves C; shifts put the bit shifted out into C."""
    if name == "add":  return adder(x, s, 0, 0)
    if name == "sub":  return adder(x, s, 1, 1)
    if name == "adc":  return adder(x, s, 0, C)
    if name == "sbc":  return adder(x, s, 1, C)
    if name == "inc+": return adder(x, s, 0, 1)        # x + s + 1
    if name == "dec-": return adder(x, s, 1, 0)        # x - s - 1
    if name == "and":  return x & s, C
    if name == "or":   return x | s, C
    if name == "xor":  return x ^ s, C
    if name == "pass": return s, C
    if name == "andn": return x & (s ^ M), C
    if name == "orn":  return (x | (s ^ M)) & M, C
    if name == "xnor": return (x ^ s) ^ M, C
    if name == "not":  return s ^ M, C
    if name == "shl":  return (x << 1) & M, (x >> 15) & 1
    if name == "rcl":  return ((x << 1) | C) & M, (x >> 15) & 1
    if name == "shr":  return x >> 1, x & 1
    if name == "rcr":  return (x >> 1) | (C << 15), x & 1
    raise KeyError(name)


ALU_OPS = ["add", "sub", "adc", "sbc", "inc+", "dec-", "and", "or", "xor", "pass", "andn",
           "orn", "xnor", "not", "shl", "shr"]
SHIFT_REG = ["rcl", "rcr"]           # register form only (rs field bit 0)
PREDS = {
    "z": lambda v, C: v == 0, "nz": lambda v, C: v != 0,
    "neg": lambda v, C: v >> 15 == 1, "nneg": lambda v, C: v >> 15 == 0,
    "cc": lambda v, C: C == 0, "cs": lambda v, C: C == 1,
    "odd": lambda v, C: v & 1 == 1, "even": lambda v, C: v & 1 == 0,
    "cs&nz": lambda v, C: C == 1 and v != 0, "cc|z": lambda v, C: C == 0 or v == 0,
    "cs|z": lambda v, C: C == 1 or v == 0, "cc&nz": lambda v, C: C == 0 and v != 0,
}
ISA10_PREDS = ["al", "z", "nz", "neg", "nneg", "cc", "cs", "odd"]


# ---- fragments ---------------------------------------------------------------------------
# regs: the registers the fragment may use (names), consts: immediates worth trying,
# spec(R, C) -> dict of outputs that must match ('C' for the carry flag); inputs random.
def crc_bit(R, C):
    crc, poly = R["crc"], R["poly"]
    return {"crc": ((crc << 1) & M) ^ (poly if crc >> 15 else 0)}


def mul_bit(R, C):
    """One bit of the right-shifting multiply: if b's low bit is set, hi += a (carry into
    C); then (C:hi:lo) >>= 1 and b >>= 1. Outputs hi, lo, b."""
    hi, lo, a, b = R["hi"], R["lo"], R["a"], R["b"]
    t = hi + (a if b & 1 else 0)
    c = (t >> 16) & 1
    hi2 = t & M
    return {"hi": (hi2 >> 1) | (c << 15), "lo": (lo >> 1) | ((hi2 & 1) << 15), "b": b >> 1}


FRAGS = {
    # name: (spec, registers, immediates, outputs compared, 1.0 sequence's mean cost)
    "crc_bit": (crc_bit, ["crc", "poly"], [], ["crc"], 2.5),
    "mul_bit": (mul_bit, ["hi", "lo", "a", "b"], [], ["hi", "lo", "b"], 4.5),
}


# ---- evaluation --------------------------------------------------------------------------
def vectors(regs, n, seed):
    """n input vectors: (registers, C). The first ones put each edge value in each input."""
    rng = random.Random(seed)
    edge = [0, 1, 0x7FFF, 0x8000, 0xFFFF]
    out = []
    for i in range(n):
        R = {r: rng.getrandbits(16) for r in regs}
        if i < len(regs) * len(edge):
            R[regs[i // len(edge)]] = edge[i % len(edge)]
        out.append((R, rng.getrandbits(1)))
    rng.shuffle(out)
    return out


def insns(regs, consts):
    """Every instruction over the pool: ('alu', op, rd, src, write) with src a register
    name or ('#', imm); ('skip', pred, rd)."""
    out = []
    for op in ALU_OPS:
        for d in regs:
            for s in regs:
                for w in (1, 0):
                    out.append(("alu", op, d, s, w))
            for k in consts:
                out.append(("alu", op, d, ("#", k), 1))
    for op in SHIFT_REG:
        for d in regs:
            for w in (1, 0):
                out.append(("alu", op, d, d, w))
    for p in PREDS:
        for d in regs:
            out.append(("skip", p, d))
    return out


def run1(seq, R0, C):
    """Execute seq on one vector. Returns (registers, C, instructions executed)."""
    R = dict(R0)
    executed, skip = 0, False
    for ins in seq:
        if skip:
            skip = False
            continue
        executed += 1
        if ins[0] == "skip":
            skip = PREDS[ins[1]](R[ins[2]], C)
        else:
            _, op, d, s, w = ins
            y, C = alu(op, R[d], (s[1] & M) if isinstance(s, tuple) else R[s], C)
            if w:
                R[d] = y
    return R, C, executed


def check(seq, vecs, spec, outs):
    """Mean instructions executed if seq is correct on every vector, else None."""
    total = 0
    for R0, C in vecs:
        R, _, ex = run1(seq, R0, C)
        want = spec(R0, C)
        for o in outs:
            if R[o] != want[o]:
                return None
        total += ex
    return total / len(vecs)


def useful(seq):
    """Prune: a trailing skip does nothing; a no-write instruction is useful only if a later
    skip reads C (approximation: keep it unless it is last)."""
    last = seq[-1]
    return last[0] != "skip" and not (last[0] == "alu" and last[4] == 0)


def search(name, max_len):
    spec, regs, consts, outs, base = FRAGS[name]
    vecs = vectors(regs, 400, 1)
    alphabet = insns(regs, consts)
    found = []
    for L in range(1, max_len + 1):
        n = 0
        for seq in itertools.product(alphabet, repeat=L):
            if not useful(seq):
                continue
            n += 1
            cost = check(seq, vecs, spec, outs)
            if cost is not None:
                found.append(seq)
        print(f"  {name}: length {L}: {n} sequences tried, {len(found)} correct so far", flush=True)
    fresh = vectors(regs, 20000, 2)
    ok = []
    for seq in found:
        cost = check(seq, fresh, spec, outs)
        if cost is not None:
            ok.append((cost, seq))
    ok.sort(key=lambda t: t[0])
    return ok, base


def fmt(seq):
    out = []
    for ins in seq:
        if ins[0] == "skip":
            out.append(f"skip {ins[1]}, {ins[2]}")
        else:
            _, op, d, s, w = ins
            src = f"#{s[1]}" if isinstance(s, tuple) else s
            out.append(f"{op}{'' if w else '(no write)'} {d}, {src}")
    return "; ".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-len", type=int, default=3)
    ap.add_argument("--frag", nargs="*", default=["crc_bit"],
                    help="mul_bit has 4 registers: length 3 is ~190M sequences, too slow here")
    a = ap.parse_args()
    for name in a.frag:
        ok, base = search(name, a.max_len)
        print(f"{name}: ISA 1.0 costs {base} instructions on average; {len(ok)} correct "
              f"sequences up to length {a.max_len}")
        for cost, seq in ok[:30]:
            print(f"  {cost:5.3f}  {fmt(seq)}")


if __name__ == "__main__":
    main()
