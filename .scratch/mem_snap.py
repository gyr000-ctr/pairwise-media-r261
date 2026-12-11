# -*- coding: utf-8 -*-
import sys
import tracemalloc

sys.path.insert(0, "/home/gyr/feedback/uid82264/q25_online_kurt")
import cases  # noqa: E402
from core import MomentOnline  # noqa: E402

data = cases.long_stream(64)
tracemalloc.start(1)
m = MomentOnline()
for v in data:
    m.update(v)
snap = tracemalloc.take_snapshot()
cur, peak = tracemalloc.get_traced_memory()
print("after loop: cur=%d peak=%d" % (cur, peak))
stats = snap.statistics("lineno")
total = sum(s.size for s in stats)
cnt = sum(s.count for s in stats)
print("snapshot summed size=%d blocks=%d entries=%d" % (total, cnt, len(stats)))
for st in sorted(stats, key=lambda s: -s.size)[:25]:
    tb = st.traceback
    loc = tb.format()[0].strip().split("\n")[-1] if tb else "?"
    print("%6d B x%-5d %s" % (st.size, st.count, loc))
r = m.result()
cur2, peak2 = tracemalloc.get_traced_memory()
print("after result: cur=%d peak=%d" % (cur2, peak2))
