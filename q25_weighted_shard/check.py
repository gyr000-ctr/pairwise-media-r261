# -*- coding: utf-8 -*-
"""验收：只断行为（与只读参照一致 / 合并顺序无关 / 非法输入被拒 / 资源）。"""
import itertools
import tracemalloc

import cases
from core import ShardAccumulator
from core.gold import ShardAccumulator as GoldAccumulator


def feed(cls, blocks):
    acc = cls()
    for b in blocks:
        acc.push(b)
    return acc


def rel(got, want):
    return abs(got - want) / max(1.0, abs(want))


def main():
    for seed, cut in ((31, 5), (32, 7), (33, 16)):
        data = cases.encode(cases.adversarial(seed))
        want = feed(GoldAccumulator, [data]).finish()
        got = feed(ShardAccumulator, cases.blocks(data, cut)).finish()
        got2 = feed(ShardAccumulator, cases.blocks(data, 4096)).finish()
        for other in (got, got2):
            assert other[0] == want[0], "计数 %d != 参照 %d" % (other[0], want[0])
            assert other[3] == want[3] and other[4] == want[4], "极值与参照不一致"
            assert rel(other[1], want[1]) <= 1e-12, "权重和相对误差 %.3e" % rel(other[1], want[1])
            assert rel(other[2], want[2]) <= 1e-12, "加权和相对误差 %.3e" % rel(other[2], want[2])
    main_res = want

    pairs = cases.adversarial(34)
    data = cases.encode(pairs)
    want = feed(GoldAccumulator, [data]).finish()
    part = len(pairs) // 4
    states = [feed(ShardAccumulator, [cases.encode(pairs[i * part:(i + 1) * part])])
              for i in range(4)]
    for order in list(itertools.permutations(range(4)))[:6]:
        merged = ShardAccumulator()
        for idx in order:
            merged.merge(states[idx])
        res = merged.finish()
        assert res[0] == want[0], "合并顺序 %r 下计数不一致" % (order,)
        assert res[3] == want[3] and res[4] == want[4], "合并顺序 %r 下极值不一致" % (order,)
        assert rel(res[1], want[1]) <= 1e-12, "合并顺序 %r 下权重和相对误差 %.3e" % (
            order, rel(res[1], want[1]))
        assert rel(res[2], want[2]) <= 1e-12, "合并顺序 %r 下加权和相对误差 %.3e" % (
            order, rel(res[2], want[2]))

    data = cases.encode(cases.mixed(41)) + b"\x01\x02\x03"
    want = feed(GoldAccumulator, [data]).finish()
    acc = feed(ShardAccumulator, cases.blocks(data, 5))
    got = acc.finish()
    assert got[0] == want[0], "含非有限值的计数 %d != 参照 %d" % (got[0], want[0])
    assert got[3] == want[3] and got[4] == want[4], "含非有限值的极值与参照不一致"
    assert acc.rejected >= 4, "非有限值与残片未被拒绝（%d）" % acc.rejected
    acc.push(cases.encode([(1.0, 2.0)]))
    assert acc.snapshot()[0] == want[0] + 1, "拒绝非有限值后入口不可用"

    pairs = cases.noise_stream(51)
    data = cases.encode(pairs)
    blocks = cases.blocks(data, 1 << 16)
    del pairs
    tracemalloc.start()
    acc = ShardAccumulator()
    for b in blocks:
        acc.push(b)
    acc.finish()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak <= 16 * 1024, "峰值额外内存 %d 字节超过 16 KB" % peak

    count, w_sum, wx_sum, lo, hi = got
    print("count=%d w_sum=%.9e wx_sum=%.9e peak=%.1f KiB rejected=%d"
          % (count, w_sum, wx_sum, peak / 1024.0, acc.rejected))


if __name__ == "__main__":
    main()
