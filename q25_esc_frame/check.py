# -*- coding: utf-8 -*-
"""验收：只断行为（与只读参照一致 / 非法输入被拒且入口可用 / 资源与吞吐）。"""
import time
import tracemalloc

import cases
from core import StreamFramer
from core.gold import StreamFramer as GoldFramer

MAX = 512


def run(cls, data, sizes):
    fr = cls(MAX)
    frames = []
    pos = 0
    for k in sizes:
        frames.extend(fr.feed(data[pos:pos + k]))
        pos += k
    frames.extend(fr.finish())
    return frames, fr.rejected


def main():
    seen = 0
    for seed in (11, 12, 13):
        data = cases.make_stream(seed, 40, 9, 48)
        want, want_rej = run(GoldFramer, data, [len(data)])
        assert want, "只读参照没有产出任何帧"
        assert want_rej >= 3, "对照语料里没有足够的坏帧"
        for step in (1, 7, 131, 4096):
            got, got_rej = run(StreamFramer, data, cases.sizes_for(len(data), step))
            assert got == want, "切块 %d 下帧序列与参照不一致（%d != %d）" % (
                step, len(got), len(want))
            assert got_rej == want_rej, "切块 %d 下坏帧计数 %d != 参照 %d" % (
                step, got_rej, want_rej)
            seen += len(got)

    payload = b"\x00\x01\x7e\x7d\x02"
    good = cases.frame(payload)
    bad = bytes((cases.FLAG,)) + cases.escape(b"abc") + bytes((cases.ESC, cases.FLAG))
    fr = StreamFramer(MAX)
    got = fr.feed(b"??" + bad + good)
    assert got == [payload], "坏帧之后的好帧未被接纳"
    assert fr.rejected == 1, "孤立转义符未被拒绝（%d）" % fr.rejected
    assert fr.feed(good) == [payload], "拒绝坏帧后入口不可用"

    fr = StreamFramer(MAX)
    assert fr.feed(good[:-1]) == [], "未闭合帧不该被接纳"
    fr.finish()
    assert fr.rejected == 1, "尾部未闭合帧未被拒绝"

    big = bytes((cases.FLAG,)) + cases.escape(b"\x00" * (MAX + 3)) + bytes((cases.FLAG,))
    fr = StreamFramer(MAX)
    got = fr.feed(big + good)
    assert got == [payload], "超长帧之后的好帧未被接纳"
    assert fr.rejected == 1, "超长净荷未被拒绝"

    fr = StreamFramer(MAX)
    got = fr.feed(bytes((cases.FLAG, cases.FLAG)) + good)
    assert got == [payload] and fr.rejected == 1, "空帧未被拒绝或影响了后续"

    data = cases.big_stream(21, 8 << 20)
    blocks = cases.blocks(data, 4096)
    total = sum(len(b) for b in blocks)
    del data

    tracemalloc.start()
    fr = StreamFramer(MAX)
    for b in blocks:
        fr.feed(b)
    fr.finish()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak <= 64 * 1024, "峰值额外内存 %d 字节超过 64 KB" % peak

    t0 = time.perf_counter()
    fr = StreamFramer(MAX)
    for b in blocks:
        fr.feed(b)
    fr.finish()
    dt = time.perf_counter() - t0
    mbs = (total / 1048576.0) / dt
    assert mbs >= 8.0, "吞吐 %.2f MB/s 低于 8 MB/s" % mbs
    assert fr.accepted > 1000, "大流里接纳的帧太少（%d）" % fr.accepted

    print("frames=%d rejected=%d peak=%.1f KiB throughput=%.1f MB/s"
          % (seen, fr.rejected, peak / 1024.0, mbs))


if __name__ == "__main__":
    main()
