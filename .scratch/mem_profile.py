# -*- coding: utf-8 -*-
"""定位 fresh 进程下 tracemalloc 峰值的分配来源。"""
import sys
import tracemalloc

sys.path.insert(0, "/home/gyr/feedback/uid82264/q25_online_kurt")
import cases  # noqa: E402
from core import MomentOnline  # noqa: E402

data = cases.long_stream(64)
tracemalloc.start(8)
m = MomentOnline()
snap0 = tracemalloc.take_snapshot()
for v in data:
    m.update(v)
snap1 = tracemalloc.take_snapshot()
n, mean, m2, m4 = m.result()
snap2 = tracemalloc.take_snapshot()
cur, peak = tracemalloc.get_traced_memory()
print("after-init current/peak:", tracemalloc.get_traced_memory())
print("FINAL current=%d peak=%d" % (cur, peak))
for tag, snap in (("after-loop", snap1), ("after-result", snap2)):
    print("=" * 30, tag, "top by size")
    for st in snap.statistics("lineno")[:12]:
        print(st.size, "B", st.traceback.format()[0].strip() if st.traceback else "?")
