#!/usr/bin/env python3
"""T7 (D-011): sort's inner loop, three ways.

usage: bench/t7/sort_loops.py

The scored kernel (bench/kernels.py, ISA 1.0) tests j >= base and key < a[j] with two
compare-and-branch pairs per inner iteration: 8 instructions.
  merged   a new skip predicate cc&nneg (C clear and rd >= 0), in the slot of `odd` (which the
           kernels never run; `shr(no write) rd; skip cs` still gives it in 2 instructions),
           tests both with one compare and a counter c = j - base: 7 per iteration.
  rotated  ISA 1.0 unchanged: a counter c = base - p counts up to 0, and the back-edge
           `add c, 1; bcc inner` is also the j >= base test: 7 per iteration, fewer at exit.
Each runs on 1, 4 and 8 threads and must match the D-002 check values. Prints instructions
per thread.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import kernels as K  # noqa: E402

CC_AND_NNEG = 7          # the predicate slot `odd` had


def run(words, mem, thread, x, preds):
    """kernels.run with the skip predicate table replaced."""
    R, pc, skips, C = [0] * 16, 0, 0, 0
    R[15] = thread
    sext = lambda i: (i - 256 if i & 0x80 else i) & 0xFFFF
    for n in range(1, 2_000_000):
        w = words[pc]
        cls, d, s, nxt = w >> 12, (w >> 8) & 15, (w >> 4) & 15, (pc + 1) & 0x7FF
        if cls == 12:
            if preds[w & 7](R[d], C):
                nxt, skips = (nxt + 1) & 0x7FF, skips + 1
            pc = nxt
            continue
        # everything else exactly as kernels.run: execute one instruction there
        # every other class exactly as kernels.run with x = B|S|O
        if cls <= 8:
            reg = cls == 8
            op, xv = (w & 7, R[d]) if reg else (cls & 7, R[d])
            y = R[s] if reg else sext(w & 0xFF)
            if op >= 6:
                ci = C if reg and s & 1 else 0
                out = (((xv << 1) | ci) if op == 6 else ((xv >> 1) | (ci << 15))) & 0xFFFF
                C = (xv >> 15) & 1 if op == 6 else xv & 1
            else:
                out = K.alu(op, xv, y)
                C = K.carry(op, xv, y, C)
            if not (reg and w & 8):
                R[d] = out
        elif cls == 9:
            R[d] = mem[(R[s] + (w & 15)) % K.DEPTH]
        elif cls == 10:
            a = (R[s] + (w & 15)) % K.DEPTH
            mem[a] = R[d]
            if a == K.DONE:
                return n, skips
        elif cls == 11:
            R[d] = ((w & 0xFF) << 8) | (R[d] & 0xFF)
        elif cls == 13:
            nxt, R[d] = R[s] & 0x7FF, pc + 1
        else:
            jc = (w >> 11) & 3
            if jc != 1 and jc != 2 or (jc == 1) == bool(C):
                nxt = w & 0x7FF
        pc = nxt
    raise RuntimeError("no store to DONE")


PREDS_10 = [lambda v, C: True, lambda v, C: v == 0, lambda v, C: v != 0,
            lambda v, C: v >= 0x8000, lambda v, C: v < 0x8000, lambda v, C: not C,
            lambda v, C: C, lambda v, C: v & 1]
PREDS_NEW = PREDS_10[:7] + [lambda v, C: not C and v < 0x8000]


def k_sort_merged():
    x = K.B | K.S | K.O
    a = K.Asm(x)
    a.prologue()
    a.mov(13, 14); a.alui("add", 13, 64)         # end
    a.mov(1, 14); a.alui("add", 1, 1)            # p = &a[1]
    a.label("outer")
    a.ld(2, 1)                                   # key = *p
    a.mov(4, 1); a.alui("add", 4, -1)            # j = p - 1
    a.mov(6, 4); a.alur("sub", 6, 14)            # c = j - base (>= 0 while j >= base)
    a.label("inner")
    a.ld(5, 4)                                   # a[j] (read even when j < base; then unused)
    a.cmp(2, 5)                                  # C = key >= a[j]
    a.code.append(0xC000 | (6 << 8) | CC_AND_NNEG)   # skip if key < a[j] and c >= 0
    a.jmp("place")
    a.st(5, 4, 1)                                # a[j + 1] = a[j]
    a.alui("add", 4, -1)
    a.alui("add", 6, -1)
    a.jmp("inner")
    a.label("place")
    a.st(2, 4, 1)
    a.alui("add", 1, 1)
    a.cmp(1, 13)
    a.skip_jmp("cs", "outer")                    # p == end: done
    a.finish(1)
    return a.words()


def k_sort_rotated():
    x = K.B | K.S | K.O
    a = K.Asm(x)
    a.prologue()
    a.mov(13, 14); a.alui("add", 13, 64)         # end
    a.mov(1, 14); a.alui("add", 1, 1)            # p = &a[1]
    a.label("outer")
    a.ld(2, 1)                                   # key = *p
    a.mov(4, 1); a.alui("add", 4, -1)            # j = p - 1
    a.mov(6, 14); a.alur("sub", 6, 1)            # c = base - p: minus the shifts allowed
    a.label("inner")
    a.ld(5, 4)                                   # a[j]
    a.cmp(2, 5)                                  # C = key >= a[j]
    a.br("cs", "place")
    a.st(5, 4, 1)                                # a[j + 1] = a[j]
    a.alui("add", 4, -1)
    a.alui("add", 6, 1)                          # C = 1 when c reaches 0, i.e. j < base
    a.br("cc", "inner")
    a.label("place")
    a.st(2, 4, 1)
    a.alui("add", 1, 1)
    a.cmp(1, 13)
    a.skip_jmp("cs", "outer")                    # p == end: done
    a.finish(1)
    return a.words()


def main():
    x = K.B | K.S | K.O
    variants = [("scored (ISA 1.0)", K.k_sort(x), PREDS_10), ("merged (new predicate)", k_sort_merged(), PREDS_NEW),
                ("rotated (ISA 1.0)", k_sort_rotated(), PREDS_10)]
    base = None
    for name, words, preds in variants:
        out = []
        for n in (1, 4, 8):
            mem = K.data_image("sort", n)
            counts = {run(words, mem, t, x, preds)[0] for t in range(n)}
            K.check("sort", mem, n)                 # asserts the D-002 check values
            out.append(max(counts))
        base = base or out[0]
        print(f"{name:24s} instructions per thread {out[0]:5d} (N = 1, 4, 8: {out})  "
              f"{out[0] / base:.3f}x  code {len(words)} words")


if __name__ == "__main__":
    main()
