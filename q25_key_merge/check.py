# -*- coding: utf-8 -*-
"""验收：只断行为（与只读参照一致 / 到达顺序无关 / 非法输入被拒 / 资源与吞吐）。"""
import time
import tracemalloc

import cases
from core import KeyRunMerger
from core.gold import KeyRunMerger as GoldMerger


def collect(cls, streams):
    m = cls()
    for i, data in enumerate(streams):
        m.add_block(i, data)
    out = list(m.merge())
    return out, m.rejected


def main():
    for seed, k, n in ((71, 4, 800), (72, 7, 400), (73, 1, 1200)):
        corpus = cases.runs(seed, k, n)
        want, want_rej = collect(GoldMerger, corpus)
        assert want == sorted(want), "参照输出未升序"
        for split in (1, 3, 97, 1 << 20):
            streams = [[p for p in cases.blocks(r, split)] for r in corpus]
            m = KeyRunMerger()
            for i, pieces in enumerate(streams):
                for p in pieces:
                    m.add_block(i, p)
            got = list(m.merge())
            assert got == want, "切块 %d 下合并结果与参照不一致（%d != %d）" % (
                split, len(got), len(want))
            assert m.rejected == want_rej, "切块 %d 下坏记录计数 %d != 参照 %d" % (
                split, m.rejected, want_rej)

        m = KeyRunMerger()
        for i in reversed(range(len(corpus))):
            m.add_block(i, corpus[i])
        assert list(m.merge()) == want, "分片到达顺序反过来后结果与参照不一致"

    corpus = cases.broken(74)
    want, want_rej = collect(GoldMerger, corpus)
    got, got_rej = collect(KeyRunMerger, corpus)
    assert got == want, "畸形流下合并结果与参照不一致"
    assert got_rej == want_rej and got_rej >= 4, "畸形记录未被拒绝（%d）" % got_rej

    m = KeyRunMerger()
    m.add_block(0, cases.broken(74)[0])
    m.add_block(1, cases.encode([(b"", b"")]))
    out = list(m.merge())
    assert (b"", b"") in out, "空键记录被丢弃"
    assert out == sorted(out), "拒绝畸形记录后入口不可用"

    corpus = cases.runs(75, 4, 50000)
    total = sum(len(r) for r in corpus)
    chunks = [cases.blocks(r, 1 << 16) for r in corpus]
    tracemalloc.start()
    m = KeyRunMerger()
    for i, pieces in enumerate(chunks):
        for p in pieces:
            m.add_block(i, p)
    n = 0
    for _ in m.merge():
        n += 1
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak <= 16 * 1024, "峰值额外内存 %d 字节超过 16 KB" % peak

    t0 = time.perf_counter()
    m = KeyRunMerger()
    for i, pieces in enumerate(chunks):
        for p in pieces:
            m.add_block(i, p)
    n2 = 0
    for _ in m.merge():
        n2 += 1
    dt = time.perf_counter() - t0
    mbs = (total / 1048576.0) / dt
    assert mbs >= 2.0, "吞吐 %.2f MB/s 低于 2 MB/s" % mbs
    assert n2 == 200000, "记录条数 %d 不等于 200000" % n2

    print("records=%d peak=%.1f KiB throughput=%.2f MB/s rejected=%d"
          % (n2, peak / 1024.0, mbs, m.rejected))


if __name__ == "__main__":
    main()
