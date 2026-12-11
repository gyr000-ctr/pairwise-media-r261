# -*- coding: utf-8 -*-
"""诊断极端相消语料上的误差来源，并对比候选算法。"""
import math
import random
import sys
from decimal import Decimal, getcontext

TASK = "/home/gyr/feedback/uid82264/q25_online_kurt"
sys.path.insert(0, TASK)
from core import MomentOnline as Cur  # noqa
from core.gold import MomentOnline as Gold  # noqa

getcontext().prec = 70


def true_moments(vals):
    """Decimal 高精度 oracle：均值与中心矩和（输入是 float 的精确值）。"""
    D = [Decimal(v) for v in vals]
    n = len(D)
    mean = sum(D, Decimal(0)) / n
    m2 = sum((x - mean) ** 2 for x in D)
    m4 = sum((x - mean) ** 4 for x in D)
    return float(mean), float(m2), float(m4)


def rel(a, b):
    return abs(a - b) / abs(b) if b != 0 else (0.0 if a == 0 else float("inf"))


cancels = {
    "zeroish": [1e15] * 2000 + [-1e15] * 2000 + [0.125],
    "randoff": [1e15 + random.Random(1).uniform(-1, 1) for _ in range(20000)],
    "altramp": [(1e15 if i % 2 else -1e15) + i * 0.125 for i in range(20000)],
    "smallbig": [-1e15, 1e15 + 0.1] * 10000,
    "ext1e15_003": [1e15 + 0.03 * random.Random(107).gauss(0, 1) for _ in range(4096)],
    "base1e100": [1e100 + 1e90 * random.Random(108).gauss(0, 1) for _ in range(4096)],
}

for name, seq in cancels.items():
    print("=" * 80)
    print(name, "n=", len(seq), "first=", repr(seq[0]), "second=", repr(seq[1]))
    g = Gold()
    gold_err = None
    try:
        for v in seq:
            g.update(v)
        gr = g.result()
        print(" gold  :", gr)
    except Exception as e:
        gr = None
        gold_err = "%s: %s" % (type(e).__name__, e)
        print(" gold CRASH:", gold_err)
    try:
        tm, t2, t4 = true_moments(seq)
        print(" true  : mean=%r m2=%r m4=%r" % (tm, t2, t4))
        if gr is not None:
            print(" gold-vs-true rel: mean %.2e m2 %.2e m4 %.2e" %
                  (rel(gr[1], tm), rel(gr[2], t2), rel(gr[3], t4)))
    except Exception as e:
        print(" decimal oracle failed:", e)
    c = Cur()
    for v in seq:
        c.update(v)
    cr = c.result()
    print(" current:", cr)
    if gr is not None:
        print(" current-vs-gold rel: mean %.2e m2 %.2e m4 %.2e" %
              (rel(cr[1], gr[1]), rel(cr[2], gr[2]), rel(cr[3], gr[3])))
    else:
        print(" current-vs-true rel: mean %.2e m2 %.2e m4 %.2e" %
              (rel(cr[1], tm), rel(cr[2], t2), rel(cr[3], t4)))
