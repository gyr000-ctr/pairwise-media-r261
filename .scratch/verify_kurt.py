# -*- coding: utf-8 -*-
"""q25_online_kurt 综合验收（题目 prose 全口径 + 与字节码 gold 对照）。

运行：python3 -I /home/gyr/feedback/uid82264/.scratch/verify_kurt.py
"""
import itertools
import math
import os
import random
import re
import sys
import threading
import time
import tracemalloc
from decimal import Decimal

TASK = "/home/gyr/feedback/uid82264/q25_online_kurt"
sys.path.insert(0, TASK)

import cases  # noqa: E402
from core import MomentOnline  # noqa: E402
from core.gold import MomentOnline as Gold  # noqa: E402

FAILS = []
NOTES = []


def check(cond, msg):
    if cond:
        print("  ok  ", msg)
    else:
        FAILS.append(msg)
        print("  FAIL", msg)


def rel(a, b):
    return abs(a - b) / max(1.0, abs(b))


def feed(cls, vals):
    m = cls()
    for v in vals:
        m.update(v)
    return m


def max_rel(got, want, idxs=(1, 2, 3)):
    return max(rel(got[i], want[i]) for i in idxs)


def gold_safe(vals):
    """返回 (gold_result 或 None, 错误信息或 None)；gold 自身溢出时不拖垮脚本。"""
    g = Gold()
    try:
        for v in vals:
            g.update(v)
        return g.result(), None
    except Exception as e:  # gold 自身在极端量级可能溢出崩溃
        return None, "%s: %s" % (type(e).__name__, e)


# ---------------------------------------------------------------- 1. 官方场景
print("\n[1] 官方 check.py 场景 + 误差量化")

vals = cases.symmetric(61)
want = feed(Gold, vals).result()
got = feed(MomentOnline, vals).result()
print("  seed61 gold:", want)
print("  seed61 ours:", got)
e61 = max_rel(got, want)
print("  seed61 max rel = %.3e  (mean %.2e m2 %.2e m4 %.2e)" % (
    e61, rel(got[1], want[1]), rel(got[2], want[2]), rel(got[3], want[3])))
check(got[0] == want[0], "seed61 count")
check(e61 <= 1e-12, "seed61 误差 <=1e-12 (实际 %.2e)" % e61)
check(e61 <= 1e-13, "seed61 误差 <=1e-13 加严档 (实际 %.2e)" % e61)
check(got[2] > 0 and got[3] > 0, "seed61 中心矩退化")
check(got[1] == want[1], "seed61 均值与 gold 逐位一致 (%r vs %r)" % (got[1], want[1]))

parts = cases.chunked(62, 4)
flat = [v for p in parts for v in p]
want2 = feed(Gold, flat).result()
states = [feed(MomentOnline, p) for p in parts]
worst_order = 0.0
for order in list(itertools.permutations(range(4)))[:6]:
    m = MomentOnline()
    for idx in order:
        m.merge(states[idx])
    r = m.result()
    e = max_rel(r, want2)
    worst_order = max(worst_order, e)
    check(r[0] == want2[0] and e <= 1e-12,
          "seed62 合并顺序 %r 误差 %.2e" % (order, e))
    check(e <= 1e-13, "seed62 顺序 %r 达 1e-13 (%.2e)" % (order, e))
seq = feed(MomentOnline, flat).result()
check(max_rel(seq, want2) <= 1e-13, "seed62 切批整体累计达 1e-13 (%.2e)" % max_rel(seq, want2))
print("  seed62 六顺序最大 rel = %.3e" % worst_order)

# 全部 24 种顺序的离散度
order_results = []
for order in itertools.permutations(range(4)):
    m = MomentOnline()
    for idx in order:
        m.merge(states[idx])
    order_results.append(m.result())
m4s = [r[3] for r in order_results]
means = [r[1] for r in order_results]
spread_m4 = (max(m4s) - min(m4s)) / max(1.0, abs(want2[3]))
spread_mean = (max(means) - min(means)) / max(1.0, abs(want2[1]))
print("  24 顺序 mean 极差 rel %.2e, m4 极差 rel %.2e" % (spread_mean, spread_m4))
check(spread_m4 <= 1e-14, "24 种合并顺序 m4 离散 <=1e-14 (%.2e)" % spread_m4)
check(spread_mean == 0.0, "24 种合并顺序均值逐位一致")

# with_bad
bv = cases.with_bad(63)
bw = feed(Gold, bv).result()
bm = feed(MomentOnline, bv)
br = bm.result()
check(bm.rejected == 3, "with_bad rejected==3 (实际 %d)" % bm.rejected)
check(max_rel(br, bw) <= 1e-13, "with_bad 结果达 1e-13 (%.2e)" % max_rel(br, bw))
bm.update(5.0)
check(bm.result()[0] == bw[0] + 1, "拒绝后入口可用且计数 +1")

# ---------------------------------------------------------------- 2. 五类正确性
print("\n[2] 五类正确性")

# 2a 单样本
single_vals = [0.0, 1.0, -1.0, 2.5, 1e8, -1e8, 1e308, -1e308, 5e-324,
               1e-300, 3.141592653589793, 123456789.123456789, -0.0]
for x in single_vals:
    m = MomentOnline()
    m.update(x)
    r = m.result()
    ok = (r[0] == 1 and r[1] == x and r[2] == 0.0 and r[3] == 0.0)
    check(ok, "单样本 %r -> %r" % (x, r))

# 2b 等权小批（已知精确答案）
small_cases = [
    [1.0, 2.0, 3.0, 4.0],
    [2.0, 2.0, 2.0],
    [0.0] * 100,
    list(range(1, 11)),
    [1.0, -1.0] * 50,
    [0.5, 0.25, 0.125, 0.0625],
]
for seq in small_cases:
    gw, ge = gold_safe(seq)
    if ge is not None:
        check(False, "等权小批 gold 异常 n=%d: %s" % (len(seq), ge))
    else:
        r = feed(MomentOnline, seq).result()
        e = max_rel(r, gw)
        check(e <= 1e-13, "等权小批 n=%d gold=%s ours=%s err=%.2e" % (len(seq), gw, r, e))
    # 等权切块合并
    K = 4
    chunks = [seq[i::K] for i in range(K)]
    sts = [feed(MomentOnline, c) for c in chunks if c]
    mm = MomentOnline()
    for s in sts:
        mm.merge(s)
    r = mm.result()
    if ge is None:
        check(max_rel(r, gw) <= 1e-13, "等权小批 4 路合并 n=%d err=%.2e" %
              (len(seq), max_rel(r, gw)))

# 2c 极端量级（大偏移窄分布 + 正负相消）
extreme_bases = [
    (1e8, 0.05), (1e8, 0.03), (1e9, 1e-3), (1e12, 1e-6), (1e15, 0.03),
    (1e6, 1e-9), (-1e12, 1e-6), (1e100, 1e90), (-1e100, 1e90),
    (1e50, 1e40), (1e-5, 1e-15), (0.0, 1e-300),
]
worst_ext = 0.0
for bi, (base, sp) in enumerate(extreme_bases):
    rng = random.Random(100 + bi)
    seq = [base + sp * rng.gauss(0, 1) for _ in range(4096)]
    gr, err = gold_safe(seq)
    m = feed(MomentOnline, seq)
    r = m.result()
    if gr is None:
        NOTES.append("extreme base=%g sp=%g gold 不可算: %s ; ours=%r" % (base, sp, err, r))
        ok_ext = (r[0] == len(seq)
                  and all(math.isfinite(r[i]) for i in (1, 2))
                  and not math.isnan(r[3]))
        check(ok_ext, "极端 base=%g sp=%g gold 不可算时 ours 不崩/不 nan (%r)" %
              (base, sp, r))
        m.update(1.0)
        check(m.result()[0] == len(seq) + 1, "极端语料后入口仍可用")
        continue
    e = max_rel(r, gr)
    worst_ext = max(worst_ext, e)
    # 切 64 块 + 逆序合并
    chunks = [seq[i:i + 64] for i in range(0, len(seq), 64)]
    sts = [feed(MomentOnline, c) for c in chunks]
    mm = MomentOnline()
    for s in reversed(sts):
        mm.merge(s)
    em = max_rel(mm.result(), gr)
    worst_ext = max(worst_ext, em)
    check(e <= 1e-12 and em <= 1e-12,
          "极端 base=%g sp=%g 顺序 err=%.2e 逆序合并 err=%.2e m4gold=%.3e" %
          (base, sp, e, em, gr[3]))
    check(e <= 1e-13 and em <= 1e-13,
          "极端 base=%g sp=%g 达 1e-13 (%.2e/%.2e)" % (base, sp, e, em))
print("  极端量级最差 rel = %.3e" % worst_ext)

# 相消专门语料（来自前次对抗脚本）
cancels = {
    "alt1e15": [1e15 if i % 2 else -1e15 for i in range(20000)],
    "altramp": [(1e15 if i % 2 else -1e15) + i * 0.125 for i in range(20000)],
    "tripl": [1e15, -1e15, -1e15, 1e15] * 5000,
    "zeroish": [1e15] * 2000 + [-1e15] * 2000 + [0.125],
    "randoff": (lambda r: [1e15 + r.uniform(-1, 1) for _ in range(20000)])(random.Random(1)),
    "smallbig": [-1e15, 1e15 + 0.1] * 10000,
    "nearsub": [1e15 + math.ldexp(1.0, -42) * (i % 2) for i in range(20000)],
}
for name, seq in cancels.items():
    gr, err = gold_safe(seq)
    r = feed(MomentOnline, seq).result()
    if gr is None:
        NOTES.append("cancel %s gold: %s ours=%r" % (name, err, r))
        check(r[0] == len(seq), "相消语料 %s 计数正确且不崩" % name)
        continue
    e = max_rel(r, gr)
    check(e <= 1e-12, "相消语料 %s err=%.2e (gold m4=%.3e ours=%.3e)" %
          (name, e, gr[3], r[3]))
    print("    cancel %-10s rel=%.2e m2=%.6e m4=%.6e" % (name, e, r[2], r[3]))

# 2d 多路合并：8 不等长分片 + 随机顺序 + 合并树
rng = random.Random(2026)
big = cases.long_stream(77, n=200000)
cuts = []
i = 0
while i < len(big):
    k = rng.randrange(1, 5000)
    cuts.append(big[i:i + k])
    i += k
sts = [feed(MomentOnline, c) for c in cuts]
gr, _ = gold_safe(big)
order = list(range(len(sts)))
rng.shuffle(order)
m = MomentOnline()
for idx in order:
    m.merge(sts[idx])
r = m.result()
e = max_rel(r, gr)
check(e <= 1e-13, "多路不等长合并(%d 路) err=%.2e" % (len(sts), e))
# 合并树：两两归并
def tree_merge(ss):
    layer = list(ss)
    while len(layer) > 1:
        nxt = []
        for j in range(0, len(layer), 2):
            a = layer[j]
            if j + 1 < len(layer):
                t = MomentOnline()
                t.merge(a)
                t.merge(layer[j + 1])
                nxt.append(t)
            else:
                nxt.append(a)
        layer = nxt
    return layer[0].result()
rt = tree_merge(sts)
check(max_rel(rt, gr) <= 1e-13, "合并树结果 err=%.2e" % max_rel(rt, gr))

# 2e 空输入
check(MomentOnline().result() == (0, 0.0, 0.0, 0.0), "全新空盒 result 四零")
e1 = MomentOnline(); e2 = MomentOnline()
e1.merge(e2)
check(e1.result() == (0, 0.0, 0.0, 0.0), "空合并空仍为空")
ne = MomentOnline(); ne.update(3.0)
ne.merge(MomentOnline())
check(ne.result() == (1, 3.0, 0.0, 0.0), "非空合并空不变")
ee = MomentOnline(); ee.merge(ne)
check(ee.result() == (1, 3.0, 0.0, 0.0), "空合并非空得到该摘要")
empty_then = MomentOnline()
empty_then.merge(MomentOnline())
empty_then.update(7.0)
check(empty_then.result() == (1, 7.0, 0.0, 0.0), "空合并后仍可 update")

# ---------------------------------------------------------------- 3. 四类畸形
print("\n[3] 四类畸形输入")

# 3a 非有限值
nf = [float("nan"), float("inf"), float("-inf"), float("nan"),
      float("inf"), float("-inf")]
m = MomentOnline()
for v in nf:
    m.update(v)
check(m.rejected == 6 and m.result()[0] == 0, "6 个非有限值全拒且计数 0")
m.update(1.0); m.update(2.0)
check(m.result() == (2, 1.5, 0.5, 0.125), "非有限值后继续正确 (got %r)" % (m.result(),))

# 3b 无法转实数
junk = [None, "x", "1e", "  ", [1, 2], (1, 2), {"a": 1}, object(),
        1 + 2j, 2 + 0j, 10 ** 500, 10 ** 4000, b"z", bytearray(b"??"),
        float("nan"), float("inf"), float("-inf"), 1e309,
        "0x1p3", "hello", [], {}, [float("nan")]]
mj = MomentOnline()
gj = Gold()
gold_junk_ok = True
for v in junk:
    mj.update(v)
    try:
        gj.update(v)
    except Exception:
        gold_junk_ok = False
check(mj.rejected == len(junk), "全部畸形值被拒 (ours rejected=%d/%d)" % (mj.rejected, len(junk)))
check(mj.result()[0] == 0, "全畸形后无样本")
mj.update(42.0)
check(mj.result()[0] == 1 and mj.result()[1] == 42.0, "畸形风暴后入口可用")
print("  junk 中 gold 自身崩溃/抛错: %s ; ours rejected=%d" % (not gold_junk_ok, mj.rejected))

# 字符串数字边界：与 gold 对齐接纳/拒绝计数与结果
strseq = ["1", "2.5", " 1_000 ", b"2", "0x1p3", "nan", "inf", "1e", "  ",
          "3.", "+.5", "-infinity", "NaN", "1e308", "1e309", "1_000.5"]
ms = MomentOnline(); gs = Gold()
g_err = None
for v in strseq:
    ms.update(v)
    try:
        gs.update(v)
    except Exception as ex:
        g_err = type(ex).__name__
rs = ms.result()
try:
    rg = gs.result()
    g_res_err = None
except Exception as ex:
    rg = None
    g_res_err = type(ex).__name__
check(ms.rejected == gs.rejected or g_err is not None,
      "字符串数字拒绝计数与 gold 一致 (ours=%d gold=%d goldupdate=%s)" %
      (ms.rejected, gs.rejected, g_err))
if g_res_err is None:
    check(max_rel(rs, rg) <= 1e-12, "字符串数字序列结果一致 err=%.2e" % max_rel(rs, rg))
else:
    NOTES.append("strseq gold result 溢出 %s（参照自身不可算），ours=%r" % (g_res_err, rs))
print("  strseq ours=%r rej=%d ; gold=%r rej=%d updateErr=%s resultErr=%s" %
      (rs, ms.rejected, rg, gs.rejected, g_err, g_res_err))

# Decimal / bool / int 车道（gold 经 float() 接纳）
misc = [True, False, 3, 0, -2, Decimal("1.5"), Decimal("2.25"), 10**30]
mm2 = feed(MomentOnline, misc)
gg2 = feed(Gold, misc)
check(mm2.rejected == 0 and max_rel(mm2.result(), gg2.result()) <= 1e-13,
      "bool/int/Decimal 与 gold 一致 %r vs %r" % (mm2.result(), gg2.result()))

# 3c 合并到自身（含/不含拒绝）
for seq in ([1.0, 2.0, 3.0], [1e8 + 0.1, 1e8 - 0.1, 1e8 + 0.03],
            cases.symmetric(7, 512), [1.0, float("nan"), 2.0, float("inf"), 3.0]):
    a = feed(MomentOnline, seq)
    r_self = a.result()
    a.merge(a)
    r_after = a.result()
    gdup = feed(Gold, seq * 2)
    gw = gdup.result()
    check(a.rejected == feed(MomentOnline, seq).rejected * 2,
          "自合并 rejected 翻倍 (seq len %d, rej=%d)" % (len(seq), a.rejected))
    check(r_after[0] == gw[0] and max_rel(r_after, gw) <= 1e-12,
          "自合并等价 seq*2: n %d==%d err=%.2e (before=%r after=%r gold=%r)" %
          (r_after[0], gw[0], max_rel(r_after, gw), r_self, r_after, gw))
    # 自合并后继续 update
    a.update(9.0)
    gcont = feed(Gold, seq * 2 + [9.0])
    check(max_rel(a.result(), gcont.result()) <= 1e-12, "自合并后可继续 update")

# 3d 批次切成半个样本：任意样点切分（含 1 个样本的碎批、奇尾）+ 乱序合并
rng = random.Random(909)
stream = cases.symmetric(88, 2048)
for cut_sizes in ([1], [2], [3], [7], [13], [100], [1, 1, 1, 1],
                   [rng.randrange(1, 9) for _ in range(400)]):
    chunks, pos = [], 0
    sizes = cut_sizes if isinstance(cut_sizes, list) else [cut_sizes]
    si = 0
    while pos < len(stream):
        sz = sizes[si % len(sizes)] if sizes else 1
        si += 1
        if sz <= 0:
            sz = 1
        chunks.append(stream[pos:pos + sz])
        pos += sz
    sts = [feed(MomentOnline, c) for c in chunks]
    order = list(range(len(sts)))
    rng.shuffle(order)
    acc = MomentOnline()
    for idx in order:
        acc.merge(sts[idx])
    gw = feed(Gold, stream).result()
    r = acc.result()
    check(r[0] == len(stream) and max_rel(r, gw) <= 1e-12,
          "碎切 sizes=%s 路数=%d err=%.2e" % (str(cut_sizes)[:40], len(chunks), max_rel(r, gw)))

# 残片形态的值（半个记录/容器碎片）作为样本输入不得崩
frag_like = [b"\x01\x02", bytearray(b"\xff"), (1.5,), [1.5], memoryview(b"3.5")]
fm = MomentOnline()
for v in frag_like:
    try:
        fm.update(v)
    except Exception as ex:
        check(False, "碎片输入抛异常 %r: %s" % (v, ex))
check(fm.result()[0] == 1 and fm.rejected == len(frag_like) - 1,
      "半样本碎片被安全归类 (accepted=%d rejected=%d)" % (fm.result()[0], fm.rejected))

# ---------------------------------------------------------------- 4. 八线程并发
print("\n[4] 八线程并发")

# 4a 八线程各喂一盒，主线程合并 -> 与单线程逐条一致
v = [1e8 + 0.03 * random.Random(1).gauss(0, 1) for _ in range(8192)]
K = 8
strided = [v[i::K] for i in range(K)]
contig = [v[i * len(v) // K:(i + 1) * len(v) // K] for i in range(K)]
for label, shards in (("strided", strided), ("contig", contig)):
    boxes = [MomentOnline() for _ in range(K)]
    errs = []

    def work(i):
        try:
            for x in shards[i]:
                boxes[i].update(x)
        except Exception as e:  # noqa
            errs.append(e)

    ts = [threading.Thread(target=work, args=(i,)) for i in range(K)]
    t0 = time.perf_counter()
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    dt = time.perf_counter() - t0
    check(not errs, "%s 八线程喂数无异常" % label)
    merged = MomentOnline()
    for b in boxes:
        merged.merge(b)
    r = merged.result()
    ref = feed(MomentOnline, v).result()
    gw = feed(Gold, v).result()
    check(r[0] == len(v), "%s 并发合并计数 %d" % (label, r[0]))
    check(max_rel(r, ref) <= 1e-13, "%s 并发合并 vs 单线程 err=%.2e" % (label, max_rel(r, ref)))
    check(max_rel(r, gw) <= 1e-13, "%s 并发合并 vs gold err=%.2e (%.2fs)" %
          (label, max_rel(r, gw), dt))

# 4b 多轮重复，捕捉调度相关问题
for rep in range(20):
    boxes = [MomentOnline() for _ in range(8)]
    shards = [v[i::8] for i in range(8)]
    ts = [threading.Thread(target=lambda i=i: [boxes[i].update(x) for x in shards[i]])
          for i in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    m = MomentOnline()
    for b in boxes:
        m.merge(b)
    r = m.result()
    if max_rel(r, feed(Gold, v).result()) > 1e-12:
        check(False, "并发重复轮 %d 误差超限 %r" % (rep, r))
check(True, "20 轮八线程并发合并全部一致")

# 4c 八个线程 hammer 同一实例（update/result/merge 混合）
shared = MomentOnline()
hammer_errs = []
accepted_total = 0
lock_counter = threading.Lock()


def hammer(seed):
    global accepted_total
    rng = random.Random(seed)
    local_acc = 0
    for _ in range(3000):
        x = rng.uniform(-100, 100)
        shared.update(x)
        local_acc += 1
        if rng.random() < 0.1:
            try:
                shared.result()
            except Exception as e:  # noqa
                hammer_errs.append(("result", e))
        if rng.random() < 0.05:
            sh = MomentOnline()
            sh.update(rng.uniform(-1, 1))
            shared.merge(sh)
            local_acc += 1  # 合并进来的 singleton 也算一个样本
    with lock_counter:
        accepted_total += local_acc


ths = [threading.Thread(target=hammer, args=(i,)) for i in range(8)]
for t in ths:
    t.start()
for t in ths:
    t.join()
sr = shared.result()
check(not hammer_errs, "共享实例 hammer 无异常 (%s)" % hammer_errs[:3])
check(sr[0] == accepted_total, "共享实例计数闭合 %d==%d (self-merge 会翻倍, 见注)" %
      (sr[0], accepted_total))
print("  hammer shared result:", sr, "tracked ops samples ~", accepted_total,
      "rejected", shared.rejected)

# ---------------------------------------------------------------- 5. 内存
print("\n[5] 峰值常驻内存（以官方 check.py 子进程的 ≤2KB 断言为权威闸门）")
import subprocess  # noqa: E402

chk = subprocess.run([sys.executable, os.path.join(TASK, "check.py")],
                     cwd=TASK, capture_output=True, text=True, timeout=180)
print(chk.stdout.strip().splitlines()[-1] if chk.stdout.strip() else "(no stdout)")
if chk.returncode != 0:
    print(chk.stderr[-2000:])
check(chk.returncode == 0, "官方 check.py 子进程全绿（含 peak<=2048 断言）")
m = re.search(r"peak=([0-9.]+) KiB", chk.stdout)
if m:
    check(float(m.group(1)) <= 2.0, "官方口径峰值 %.2f KiB <= 2.0 KiB" % float(m.group(1)))

# 进程内诊断：固定 O(1) 槽位状态在不同语料下的 tracemalloc 高水位
# （仅观察；tracemalloc 峰值受同进程先前 workload/会话上下文影响，
#  权威阈值以上方子进程中 check.py 的断言为准）。
_uniform_rng = random.Random(5)
for name, mk in (
    ("long-1M-1e8", lambda: cases.long_stream(64, n=1 << 20)),
    ("long-1M-uniform", lambda: [_uniform_rng.uniform(-1, 1) for _ in range(1 << 20)]),
    ("small-4k", lambda: cases.symmetric(61)),
):
    data = mk()
    tracemalloc.start()
    m = MomentOnline()
    for x in data:
        m.update(x)
    r = m.result()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    del data
    print("  diag %-16s peak=%6d B (%.2f KiB) n=%d m2=%.4e m4=%.4e" %
          (name, peak, peak / 1024, r[0], r[2], r[3]))

# 大量小状态 + 64 路合并后的合并器峰值（诊断）
parts64 = cases.chunked(3, 64)
states64 = [feed(MomentOnline, p) for p in parts64]
tracemalloc.start()
acc = MomentOnline()
for s in states64:
    acc.merge(s)
acc.result()
peak64 = tracemalloc.get_traced_memory()[1]
tracemalloc.stop()
print("  diag merge-64 accumulator peak=%d B" % peak64)

# ---------------------------------------------------------------- 性能
print("\n[6] 吞吐（1M 逐条 update）")
data = cases.long_stream(9, n=1 << 20)
t0 = time.perf_counter()
m = MomentOnline()
for x in data:
    m.update(x)
m.result()
dt = time.perf_counter() - t0
print("  rate=%.0f samples/s (%.3fs)" % (len(data) / dt, dt))
check(dt < 15.0, "百万样本耗时 %.2fs < 15s" % dt)

# ---------------------------------------------------------------- 汇总
print("\n" + "=" * 70)
if FAILS:
    print("失败 %d 项：" % len(FAILS))
    for f in FAILS:
        print(" -", f)
    if NOTES:
        print("备注：")
        for n in NOTES:
            print(" *", n)
    sys.exit(1)
print("全部综合检查通过；备注 %d 条" % len(NOTES))
for n in NOTES:
    print(" *", n)
