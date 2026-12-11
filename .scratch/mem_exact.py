# -*- coding: utf-8 -*-
"""精确复刻 check.py 的内存测量段，打印字节级峰值。"""
import sys
import tracemalloc

sys.path.insert(0, "/home/gyr/feedback/uid82264/q25_online_kurt")
import cases  # noqa: E402
from core import MomentOnline  # noqa: E402

mode = sys.argv[1] if len(sys.argv) > 1 else "check-like"

if mode == "check-like":
    vals = cases.long_stream(64)
    tracemalloc.start()
    m = MomentOnline()
    for v in vals:
        m.update(v)
    n, mean, m2, m4 = m.result()
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print("check-like: current=%d peak=%d (%.2f KiB)" % (cur, peak, peak / 1024))
elif mode == "keep-r":
    data = cases.long_stream(64, n=1 << 20)
    tracemalloc.start()
    m = MomentOnline()
    for v in data:
        m.update(v)
    r = m.result()
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print("keep-r: current=%d peak=%d (%.2f KiB) r=%r" % (cur, peak, peak / 1024, r[:2]))
elif mode == "state-size":
    m = MomentOnline()
    print("instance getsizeof:", sys.getsizeof(m))
    for sl in MomentOnline.__slots__:
        try:
            v = getattr(m, sl)
            print("  slot", sl, type(v).__name__, sys.getsizeof(v))
        except AttributeError:
            print("  slot", sl, "<unset>")
    # feed 1M then inspect live state sizes under tracing-free
    data = cases.long_stream(64, n=1 << 20)
    for v in data:
        m.update(v)
    m.result()
    total = sys.getsizeof(m)
    for sl in MomentOnline.__slots__:
        v = getattr(m, sl)
        total += sys.getsizeof(v)
        print("  after slot", sl, type(v).__name__, sys.getsizeof(v),
              (len(v) if isinstance(v, int) and v.bit_length() > 64 else ""))
    print("sum getsizeof instance+slots ~", total)
