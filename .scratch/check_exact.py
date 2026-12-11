# -*- coding: utf-8 -*-
"""验收：只断行为（与只读参照一致 / 合并顺序不变 / 非法输入被拒 / 资源）。"""
import itertools
import tracemalloc
import sys
sys.path.insert(0, "/home/gyr/feedback/uid82264/q25_online_kurt")

import cases
from core import MomentOnline
from core.gold import MomentOnline as GoldMoment


def feed(cls, values):
    m = cls()
    for v in values:
        m.update(v)
    return m


def rel(got, want):
    return abs(got - want) / max(1.0, abs(want))


def same(res, want, tag):
    assert res[0] == want[0], "%s 计数不一致" % tag
    for idx, name in ((1, "均值"), (2, "二阶中心矩"), (3, "四阶中心矩")):
        err = rel(res[idx], want[idx])
        assert err <= 1e-12, "%s %s相对误差 %.3e" % (tag, name, err)


def main():
    vals = cases.symmetric(61)
    want = feed(GoldMoment, vals).result()
    got = feed(MomentOnline, vals).result()
    same(got, want, "顺序累计")
    assert got[2] > 0.0 and got[3] > 0.0, "中心矩退化"

    parts = cases.chunked(62, 4)
    flat = [v for p in parts for v in p]
    want2 = feed(GoldMoment, flat).result()
    states = [feed(MomentOnline, p) for p in parts]
    for order in list(itertools.permutations(range(4)))[:6]:
        merged = MomentOnline()
        for idx in order:
            merged.merge(states[idx])
        same(merged.result(), want2, "合并顺序 %r" % (order,))

    seq = feed(MomentOnline, flat).result()
    same(seq, want2, "切批后整体累计")

    vals = cases.with_bad(63)
    want = feed(GoldMoment, vals).result()
    m = feed(MomentOnline, vals)
    got = m.result()
    same(got, want, "含非有限值")
    assert m.rejected == 3, "非有限值未被拒绝（%d）" % m.rejected
    m.update(5.0)
    assert m.result()[0] == want[0] + 1, "拒绝非有限值后入口不可用"

    vals = cases.long_stream(64)
    tracemalloc.start()
    m = MomentOnline()
    for v in vals:
        m.update(v)
    n, mean, m2, m4 = m.result()
    cur_exact, peak = tracemalloc.get_traced_memory()
    print("EXACT PEAK", peak, "CUR", cur_exact)
    tracemalloc.stop()
    assert peak <= 2 * 1024, "峰值常驻内存 %d 字节超过 2 KB" % peak
    assert m2 > 0.0, "百万级样本的二阶中心矩退化"
    del vals

    print("count=%d mean=%.9f m2=%.9e m4=%.9e peak=%.1f KiB rejected=%d"
          % (n, mean, m2, m4, peak / 1024.0, m.rejected))


if __name__ == "__main__":
    main()
