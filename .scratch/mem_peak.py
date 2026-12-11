# -*- coding: utf-8 -*-
"""采样定位峰值发生在更新循环还是 result。"""
import sys
import tracemalloc

sys.path.insert(0, "/home/gyr/feedback/uid82264/q25_online_kurt")
import cases  # noqa: E402
from core import MomentOnline  # noqa: E402

data = cases.long_stream(64)
tracemalloc.start()
m = MomentOnline()
max_during_loop = 0
at = -1
for i, v in enumerate(data):
    m.update(v)
    if i & 4095 == 4095:
        cur, _ = tracemalloc.get_traced_memory()
        if cur > max_during_loop:
            max_during_loop = cur
            at = i
print("max current during loop =", max_during_loop, "at i=", at)
cur_before_result, peak_before = tracemalloc.get_traced_memory()
print("before result: cur=", cur_before_result, "peak=", peak_before)
r = m.result()
cur_after, peak_after = tracemalloc.get_traced_memory()
print("after result: cur=", cur_after, "peak=", peak_after)
# 再做一次 result（已封盘，走纯槽位路径）
r2 = m.result()
cur2, peak2 = tracemalloc.get_traced_memory()
print("after 2nd result: cur=", cur2, "peak=", peak2)
