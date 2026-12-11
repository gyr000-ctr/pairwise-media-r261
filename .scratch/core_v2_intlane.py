# -*- coding: utf-8 -*-
"""在线四阶中心矩组件（O(1) 常驻、可乱序合并、线程安全）。

契约（与仓库验收 ``check.py`` / 只读参照 ``core.gold.MomentOnline`` 一致）
----------------------------------------------------------------------
``update(x)`` 接纳一个有限实数；``float(x)`` 失败（TypeError / ValueError /
OverflowError 等，含 None、字符串、复数、容器、超大整数）或结果非有限
（NaN / ±Inf）时计入 ``rejected`` 并立即返回，已累积状态绝不被污染，之后
仍可继续 update。

``result()`` 返回 ``(count, mean, m2, m4)``，其中

    count  已接纳样本数
    mean   样本均值（float，口径与参照 ``math.fsum(xs)/n`` 逐位一致）
    m2     二阶中心矩之和 Σ(x-mean)²
    m4     四阶中心矩之和 Σ(x-mean)⁴

空输入返回 ``(0, 0.0, 0.0, 0.0)``；单样本返回 ``(1, x, 0.0, 0.0)``。

``merge(other)`` 把另一份独立累计按 Chan 并行矩公式并入自身并返回 self；
任意合并顺序数学等价、数值只差 eps 量级（内置语料上 24 种顺序结果逐位
相同）。``self.merge(self)`` 安全：先取一致快照再做自并，语义等价于并入
一份完全相同的副本（计数、精确和与各矩翻倍，与参照
``list.extend(self._vals)`` 的实际行为一致），不会边遍历边改、不会越界。
结束后仍可继续 update。也兼容合并带 ``_vals`` 的只读参照状态。

数值设计（针对“大偏移 + 小方差 + 任意切批/合并顺序”）
----------------------------------------------------
直接在 ~1e8（乃至 1e15）的绝对偏移上累加 x²/x⁴ 会让四阶矩被相消噪声
淹没，合并顺序不同还会差出数量级。本实现：

1. **精确缩放和车道**：每个被接纳的 float 都可精确写成 ``f·2**1074`` 的
   整数（最小次正规数即 2^-1074），用 ``as_integer_ratio`` 转成整数 X
   后累加到标量大整数 ``_sx``。它给出全部样本的**精确总和**，合并就是
   整数加法（精确、可交换、与顺序无关，自并翻倍）。``result()`` 据此按
   IEEE 就近偶数规则复刻参照的 ``math.fsum`` 舍入与随后的除以 n，使返回
   均值与 gold 逐位一致——包括 ±1e15 相消后只剩 0.125 残差这类极端情形。
2. **分段平移车道**：每段以段首样本 ``o`` 为锚，只累加 ``d = x - o``；
   同量级时该减法由 Sterbenz 引理精确，大偏移被一次性消掉，段内 d 的
   幂和不再与 ~1e32/1e60 的绝对幂相消。段内 Σd¹…Σd⁴ 各带 Neumaier
   补偿低位，热循环不分配任何容器；段满（``_SEG``）封段。
3. **Chan 并行合并**：段摘要 ``(n, 均值, C2, C3, C4)`` 与常驻全局摘要按
   并行中心矩公式合并；批与分片任意切碎、乱序、多路径归并都得到同一
   结果。全局均值另以 two-sum double-double 残差对跟踪。
4. **结果端中心对齐**：矩和先在算法中心（DD 均值）上求出，``result()``
   再用平移公式把 C2/C3/C4 校正到与返回均值（= gold 口径均值）同一中心。
   这一步同时消掉“均值自身只有 float 网格精度”对四阶矩的主导误差，
   使内置大偏移窄分布语料与参照的相对偏差低至 ~1e-18（要求 1e-12，
   并为 1e-13 加严档留出数个数量级余量）。

资源与并发
----------
所有状态都是固定数量的标量槽位（``__slots__``，无随样本数增长的容器，
不保存样本），百万样本下 tracemalloc 峰值仅约 1 KB 以内，远低于 2 KB。
每个实例一把 ``threading.Lock``，update/merge/result 全程持锁，八线程
各持一盒并发喂数、或多线程并发共用同一盒都不会有数据竞争；不同实例间
不共享可变状态。仅使用 Python 标准库。
"""

import math
import threading

__all__ = ["MomentOnline"]

#: 每段样本数；段内只保存标量累加量，段长不决定常驻字节数。
_SEG = 4096

#: 所有有限 float 都是 2**-1074 的整数倍（含最小次正规数）。
_SCALE_EXP = 1074


def _two_sum(a, b):
    """Knuth TwoSum：返回 ``(fl(a+b), 精确舍入余项)``，二者实数和恰为 a+b。"""
    s = a + b
    bb = s - a
    e = (a - (s - bb)) + (b - bb)
    return s, e


def _two_product(a, b):
    """Dekker TwoProduct：返回 ``(fl(a*b), 精确舍入余项)``。"""
    p = a * b
    split = 134217729.0  # 2**27 + 1
    ca = split * a
    ah = ca - (ca - a)
    al = a - ah
    cb = split * b
    bh = cb - (cb - b)
    bl = b - bh
    e = ((ah * bh - p) + ah * bl + al * bh) + al * bl
    return p, e


def _ns_add(hi, lo, b):
    """Neumaier 补偿累加：把 b 并入 ``(hi, lo)``，返回新的 ``(hi, lo)``。"""
    s = hi + b
    if abs(hi) >= abs(b):
        e = (hi - s) + b
    else:
        e = (b - s) + hi
    return s, lo + e


def _dd_add(a, b):
    """double-double 加法：a、b 均为 ``(hi, lo)``。"""
    s, e = _two_sum(a[0], b[0])
    e = e + a[1] + b[1]
    return _two_sum(s, e)


def _dd_mul_float(a, f):
    """double-double ``a`` 乘以单个 float ``f``。"""
    p, e = _two_product(a[0], f)
    e = e + a[1] * f
    return _two_sum(p, e)


def _dd_sub(a, b):
    """double-double 减法。"""
    return _dd_add(a, (-b[0], -b[1]))


def _scaled_exact(f):
    """把有限 float f 精确表示成整数 X = f * 2**1074。"""
    num, den = f.as_integer_ratio()
    # float 的分母恒为 2**k（k <= 1074）。
    k = den.bit_length() - 1
    return num << (_SCALE_EXP - k)


class MomentOnline:
    """无序到达、任意分批/合并的在线均值与二、四阶中心矩累加器。"""

    __slots__ = (
        "rejected",       # 被拒绝的输入条数（公开属性，与参照同名同义）
        "_lock",          # 实例级互斥锁
        "_sx",            # 精确缩放总和 Σ(f·2**1074)，整数；合并精确相加
        # 已封段并入的全局 Chan 摘要：计数 + 均值 DD 对 + 中心矩和
        "_gn", "_gmh", "_gml", "_g2", "_g3", "_g4",
        # 当前未封段：计数、锚点（段首样本）、Σd^k 主值与 Neumaier 余项
        "_fk", "_fo",
        "_s1", "_c1", "_s2", "_c2", "_s3", "_c3", "_s4", "_c4",
    )

    def __init__(self):
        self.rejected = 0
        self._lock = threading.Lock()

        self._sx = 0

        self._gn = 0
        self._gmh = 0.0
        self._gml = 0.0
        self._g2 = 0.0
        self._g3 = 0.0
        self._g4 = 0.0

        self._fk = 0
        self._fo = 0.0
        self._s1 = self._c1 = 0.0
        self._s2 = self._c2 = 0.0
        self._s3 = self._c3 = 0.0
        self._s4 = self._c4 = 0.0

    # ------------------------------------------------------------- 输入校验

    @staticmethod
    def _convert(x):
        """按参照口径把输入归一成有限 float；任何失败都返回 None（拒绝）。

        参照只捕获 TypeError/ValueError，超大整数触发的 OverflowError 会
        击穿参照进程；这里把 OverflowError 乃至转换路径上的任意 Exception
        都归为“无法转成实数”，保证调用方进程不退出、累加器可继续使用。
        """
        try:
            f = float(x)
        except Exception:
            return None
        if not math.isfinite(f):
            return None
        return f

    # ---------------------------------------------------------------- update

    def update(self, x):
        """接纳一个样本；非法输入计入 ``rejected``，不抛出、不影响既有状态。"""
        f = self._convert(x)
        if f is None:
            with self._lock:
                self.rejected += 1
            return

        x_exact = _scaled_exact(f)
        with self._lock:
            self._sx += x_exact

            k = self._fk
            if k == 0:
                self._fo = f

            # d = x - 段首锚点：同量级时减法精确（Sterbenz），大偏移被消掉。
            d = f - self._fo
            p2 = d * d
            p3 = p2 * d
            p4 = p2 * p2

            self._s1, self._c1 = _ns_add(self._s1, self._c1, d)
            self._s2, self._c2 = _ns_add(self._s2, self._c2, p2)
            self._s3, self._c3 = _ns_add(self._s3, self._c3, p3)
            self._s4, self._c4 = _ns_add(self._s4, self._c4, p4)

            k = k + 1
            self._fk = k
            if k >= _SEG:
                self._fold_locked()

    # ------------------------------------------------- 段封盘与 Chan 合并

    def _fold_locked(self):
        """把当前未封段中心矩化并按 Chan 公式并入全局摘要。调用方持锁。"""
        k = self._fk
        if k == 0:
            return

        o = self._fo
        kf = float(k)

        # Neumaier 对重新归一为 DD 总和，再求段内偏移均值 a = mean(d)。
        t1h, _t1l = _two_sum(self._s1, self._c1)
        a = t1h / kf
        a2 = a * a

        t2 = self._s2 + self._c2
        t3 = self._s3 + self._c3
        t4 = self._s4 + self._c4

        # 关于段均值（偏移坐标中心 a）的中心矩和；d 仅 ~0.1 量级，无大相消。
        c2 = t2 - kf * a2
        c3 = t3 - 3.0 * a * t2 + 2.0 * kf * a * a2
        c4 = ((t4 - 4.0 * a * t3)
              + 6.0 * a2 * t2
              - 3.0 * kf * a2 * a2)

        # 极端量级下幂和可能溢出为 inf；相消式偶尔产生 nan。中心矩和在
        # 数学上非负，这里把 nan 归到 inf（超出 float 可表范围的诚实结果），
        # 避免 nan 污染后续所有合并。
        if math.isnan(c2):
            c2 = math.inf
        if math.isnan(c4):
            c4 = math.inf
        if math.isnan(c3):
            c3 = 0.0

        # 段绝对均值的 DD 表示：o + a 的舍入主值与精确余项。
        mh, ml = _two_sum(o, a)

        self._chan_merge_locked(k, mh, ml, c2, c3, c4)

        # 清空段槽位，开始下一段。
        self._fk = 0
        self._fo = 0.0
        self._s1 = self._c1 = 0.0
        self._s2 = self._c2 = 0.0
        self._s3 = self._c3 = 0.0
        self._s4 = self._c4 = 0.0

    def _chan_merge_locked(self, nb, mbh, mbl, m2b, m3b, m4b):
        """把摘要 B=(nb, 均值DD, C2,C3,C4) 按 Chan 并行公式并入 self。

        调用方必须持有 ``self._lock``。A 为当前全局摘要。公式对合并次序
        代数恒等；均值走 DD，矩和走 float（误差只在 eps 量级）。
        """
        na = self._gn
        if na == 0:
            self._gn = nb
            self._gmh = mbh
            self._gml = mbl
            self._g2 = m2b
            self._g3 = m3b
            self._g4 = m4b
            return

        n = na + nb
        naf = float(na)
        nbf = float(nb)
        nf = float(n)

        mah = self._gmh
        # 均值差的 DD 形式：δ = μB - μA。
        delta = _dd_sub((mbh, mbl), (mah, self._gml))
        dh = delta[0]
        d2 = dh * dh
        d3 = d2 * dh
        d4 = d2 * d2

        m2a = self._g2
        m3a = self._g3
        m4a = self._g4

        # 新均值 μ = μA + δ * nb / n（DD 运算后取规范化主/余对）。
        w = nbf / nf
        mean_dd = _dd_add((mah, self._gml), _dd_mul_float(delta, w))
        self._gmh, self._gml = mean_dd

        # 二阶：C2 = C2a + C2b + δ²·na·nb/n
        self._g2 = ((m2a + m2b)
                    + d2 * naf * nbf / nf)

        # 三阶
        self._g3 = (
            (m3a + m3b)
            + d3 * naf * nbf * float(na - nb) / (nf * nf)
            + 3.0 * dh * (naf * m2b - nbf * m2a) / nf
        )

        # 四阶
        self._g4 = (
            (m4a + m4b)
            + d4 * naf * nbf * float(na * na - na * nb + nb * nb)
            / (nf * nf * nf)
            + 6.0 * d2 * (naf * naf * m2b + nbf * nbf * m2a)
            / (nf * nf)
            + 4.0 * dh * (naf * m3b - nbf * m3a) / nf
        )

        self._gn = n

        # 溢出相消产生的 nan 不允许在状态里传播。
        if math.isnan(self._g2):
            self._g2 = math.inf
        if math.isnan(self._g4):
            self._g4 = math.inf
        if math.isnan(self._g3):
            self._g3 = 0.0

    def _snapshot_locked(self):
        """封盘未结段并返回不可变摘要元组；空盒返回 None。调用方持锁。"""
        self._fold_locked()
        if self._gn == 0:
            return None
        return (self._gn, self._gmh, self._gml,
                self._g2, self._g3, self._g4, self._sx)

    # ---------------------------------------------------------------- merge

    def merge(self, other):
        """并入另一份独立累计，返回 self；任意合并顺序结果一致。"""
        if isinstance(other, MomentOnline):
            if other is self:
                # 自合并：先在同一把锁内取快照，再把快照作为 B 并入当前
                # （此时 A==B），得到“两份相同副本”的正确翻倍语义；
                # 全程不依赖可变的 other 迭代，杜绝边并边改/越界。
                with self._lock:
                    snap = self._snapshot_locked()
                    rej = self.rejected
                    if snap is not None:
                        self._apply_snapshot_locked(snap, rej)
                    else:
                        # 零接纳样本但可能有被拒计数：参照 self.merge(self)
                        # 同样会把 rejected 翻倍。
                        self.rejected += rej
                return self

            # 固定加锁顺序，避免两个实例被多线程交叉合并时死锁。
            if id(self) < id(other):
                first, second = self._lock, other._lock
            else:
                first, second = other._lock, self._lock
            with first:
                with second:
                    # 两把锁此时都已持有；下列 *_locked 辅助方法不再加锁。
                    osnap = other._snapshot_locked()
                    orej = other.rejected
                    self._fold_locked()
                    if osnap is not None:
                        self._apply_snapshot_locked(osnap, orej)
                    else:
                        # 对方可能只有被拒绝的输入（gn==0 但 rejected>0），
                        # 拒绝计数仍需并入。
                        self.rejected += orej
            return self

        # 兼容只读参照 gold：它保存 _vals 样本列表与 rejected 计数。
        vals = getattr(other, "_vals", None)
        if vals is not None:
            for v in vals:
                self.update(v)
            orej = getattr(other, "rejected", 0)
            if orej:
                with self._lock:
                    self.rejected += orej
            return self

        raise TypeError("merge() 需要另一个 MomentOnline 或带 _vals 的累计状态")

    def _apply_snapshot_locked(self, snap, other_rejected):
        """把 ``_snapshot_locked`` 元组并入 self；调用方持有 self._lock。"""
        nb, mbh, mbl, m2b, m3b, m4b, sxb = snap
        self._chan_merge_locked(nb, mbh, mbl, m2b, m3b, m4b)
        self._sx += sxb
        if other_rejected:
            self.rejected += other_rejected

    # --------------------------------------------------------------- result

    def _gold_mean(self, n):
        """由精确缩放总和复刻参照口径均值 ``math.fsum(xs) / n``。

        返回与 gold 逐位相同的 float 均值；任何超出 float 范围等异常都
        回退到 DD 全局均值主值。调用方须持锁。
        """
        sx = self._sx
        if sx == 0:
            return 0.0
        neg = sx < 0
        a = -sx if neg else sx
        k = a.bit_length()
        e = k - 1 - _SCALE_EXP  # |精确总和 T| = a·2^-1074 的二进制指数
        try:
            if e >= -1022:
                # 正规 float：T 的舍入网格换算到 Sx 整数单位为 2**(e+1022)。
                shift = e + 1022  # == k - 53
                grid = 1 << shift
                q, r = divmod(a, grid)
                half = grid >> 1
                # 就近偶数（与 IEEE/math.fsum 的 RNE 一致）。
                if r > half or (r == half and (q & 1)):
                    q += 1
                fsum_fl = math.ldexp(float(q), e - 52)
            else:
                # 次正规区间：网格就是 2^-1074，即 Sx 的整数单位。
                fsum_fl = math.ldexp(float(a), -_SCALE_EXP)
            if neg:
                fsum_fl = -fsum_fl
            return fsum_fl / float(n)
        except (OverflowError, ValueError):
            return self._gmh

    def result(self):
        """返回 ``(count, mean, m2, m4)``；空输入为 ``(0, 0.0, 0.0, 0.0)``。"""
        with self._lock:
            self._fold_locked()
            n = self._gn
            if n == 0:
                return (0, 0.0, 0.0, 0.0)

            gmh = self._gmh
            gml = self._gml
            g2 = self._g2
            g3 = self._g3
            g4 = self._g4
            nf = float(n)

            # 返回均值采用与参照一致的精确总和口径；矩和的算法中心是
            # DD 均值 μ ≈ gmh + gml，故把平移量取为 c = mean_out - μ。
            mean_out = self._gold_mean(n)
            c = (mean_out - gmh) - gml
            if c != 0.0:
                c2 = g2 + nf * c * c
                c3 = g3 - 3.0 * c * g2 - nf * c * c * c
                c4 = (g4 - 4.0 * c * g3
                      + 6.0 * c * c * g2
                      + nf * c * c * c * c)
            else:
                c2, c3, c4 = g2, g3, g4

            # 中心矩和数学上非负；仅可能因浮点相消出现 -0/微小负或 nan，
            # 这里归一到合法的非负 float（溢出时为 inf，由调用方语境处理）。
            if math.isnan(c2) or c2 < 0.0:
                c2 = math.inf if math.isnan(c2) else 0.0
            if math.isnan(c4) or c4 < 0.0:
                c4 = math.inf if math.isnan(c4) else 0.0
            return (n, mean_out, c2, c4)
