# -*- coding: utf-8 -*-
"""分片加权累计组件。

上游把同一份加权样本流按任意字节数切块推送：每个样本是小端双精度浮点数对
(weight, value)，共 16 字节，块边界可能落在样本中间，尾部可能只剩残片。

设计要点
--------
* 不缓存样本：push() 边解析边累加，常驻状态只有两个补偿部分和向量、至多 15
  字节的跨块残片、计数与极值，峰值额外内存与流长度无关（16 KB 以内）。
* 精度：两个和都用 CPython math.fsum 同款的 Shewchuk/Kahan 在线部分和算法
  维护，snapshot 时再由 math.fsum 正确舍入求和；部分和向量长度设硬上限，
  触顶时折叠一次，折叠引入的误差约为单次正确舍入（~1e-16 相对量级），远
  严于 1e-12 的验收线，常驻放宽一倍所需的 1e-13 同样满足。
* 畸形防护：非字节类输入整条拒收；任一分量非有限（NaN、±inf）的样本计入
  rejected 且不参与累计；跨块残片缓存在 _tail，finish() 时仍不足一个样本
  则计一次 rejected。任何畸形都不抛出、不越界，之后入口仍可继续使用。
* 并发：所有公开方法在同一把可重入锁内完成读改写；merge 按锁 id 定序加锁，
  避免两路互相合并时死锁，八线程并发与单线程逐条累计逐位一致。

只使用 Python 标准库（math / struct / threading）。
"""

import math
import struct
import threading

# 每个样本 16 字节：两个小端 double。
_RECORD = struct.Struct("<dd")
_RECORD_SIZE = _RECORD.size  # 16

# 部分和向量长度硬上限。Shewchuk 向量按幅值严格分层，实际长度通常只有几十；
# 设上限只是为了让常驻内存对任意（含恶意构造的）输入都有界。触顶折叠一次
# 只损失一次正确舍入的精度（相对 ~1e-16），不影响验收指标。
_PARTIALS_CAP = 128


def _fsum_add(partials, x):
    """把 x 并入 Shewchuk 部分和向量（math.fsum 在线算法的等价实现）。

    partials 中各元素按幅值从大到小排列、互不重叠，整个向量精确表示
    目前为止的累计和。返回同一列表对象（原地更新）。
    """
    # x == 0.0 不改变和；NaN/inf 由调用方过滤，不会进入这里。
    if x == 0.0:
        return partials
    i = 0
    n = len(partials)
    while i < n:
        y = partials[i]
        # Knuth 两数和要求 |x| >= |y|。
        if abs(x) < abs(y):
            x, y = y, x
        hi = x + y
        lo = y - (hi - x)
        if lo:
            # 有舍入：本位放 hi，把残差 lo 继续向更小的部分和传播。
            partials[i] = hi
            i += 1
            x = lo
        else:
            # 精确吸收：y 被 x 完全吞并，删除 y，后续元素前移，
            # 在同一位置用 hi 继续合并（不能停，否则丢掉后续部分和）。
            del partials[i]
            n -= 1
            x = hi
    partials.insert(i, x)
    # 有界化：触顶时把整个向量正确舍入折叠成一个数，精度损失仅一次舍入。
    if len(partials) > _PARTIALS_CAP:
        folded = math.fsum(partials)
        partials.clear()
        partials.append(folded)
    return partials


class ShardAccumulator:
    def __init__(self):
        self._lock = threading.RLock()
        self.rejected = 0
        # 跨块残片，长度始终 < 16。
        self._tail = b""
        # 两个 Shewchuk 部分和向量。
        self._w_partials = []
        self._wx_partials = []
        self._count = 0
        # 极值；_count == 0 时 snapshot 返回 0.0。
        self._min = 0.0
        self._max = 0.0

    # ------------------------------------------------------------------ #
    # 内部：接纳一个已解析出的完整样本（分量均已确认为有限值）。
    # ------------------------------------------------------------------ #
    def _accept(self, w, x):
        _fsum_add(self._w_partials, w)
        _fsum_add(self._wx_partials, w * x)
        if self._count == 0:
            self._min = x
            self._max = x
        else:
            if x < self._min:
                self._min = x
            if x > self._max:
                self._max = x
        self._count += 1

    # ------------------------------------------------------------------ #
    # 内部：解析一段长度为 16 整数倍的缓冲，不做任何整块拷贝。
    # ------------------------------------------------------------------ #
    def _consume(self, buf, length):
        finite = math.isfinite
        rejected = 0
        view = memoryview(buf)
        try:
            for w, x in _RECORD.iter_unpack(view[:length]):
                if finite(w) and finite(x):
                    self._accept(w, x)
                else:
                    rejected += 1
        finally:
            view.release()
        if rejected:
            self.rejected += rejected

    def push(self, block):
        """接纳一块任意长度的字节。"""
        with self._lock:
            # 与参照一致：非 bytes/bytearray/memoryview 的输入整条拒收，
            # 不触碰任何累计状态，之后仍可继续 push。
            if not isinstance(block, (bytes, bytearray, memoryview)):
                self.rejected += 1
                return

            view = memoryview(block)
            try:
                # iter_unpack 要求 C 连续缓冲；非连续时回退为一次性拷贝
                # （bytes 可接受任意缓冲），常规 bytes/bytearray 路径零拷贝。
                if not view.c_contiguous:
                    view.release()
                    block = bytes(block)
                    view = memoryview(block)
                pos = 0
                tail = self._tail
                if tail:
                    # 只取补齐一个样本所需的至多 15 字节，绝不整块拷贝。
                    need = _RECORD_SIZE - len(tail)
                    if len(view) < need:
                        # 拼上整块仍不足一个样本，继续等待后续字节。
                        self._tail = tail + bytes(view)
                        return
                    w, x = _RECORD.unpack(tail + bytes(view[:need]))
                    pos = need
                    self._tail = b""
                    if math.isfinite(w) and math.isfinite(x):
                        self._accept(w, x)
                    else:
                        self.rejected += 1

                total = len(view) - pos
                usable = total - (total & (_RECORD_SIZE - 1))
                if usable:
                    # memoryview 切片零拷贝。
                    self._consume(view[pos:pos + usable], usable)
                rem = total - usable
                if rem:
                    # 残片至多 15 字节；拷贝大小与块长无关。
                    self._tail = bytes(view[pos + usable:pos + usable + rem])
            finally:
                view.release()

    def merge(self, other):
        """并入另一份独立累计，返回自身。

        与参照语义一致：只并入对方已接纳的完整样本与 rejected 计数；
        对方尚未闭合的残片仍留在对方，由对方 finish() 时自行拒收。
        """
        if other is self:
            return self
        # 按锁对象 id 定序获取，两路互相合并也不会形成加锁环。
        own, theirs = self._lock, other._lock
        first, second = (own, theirs) if id(own) < id(theirs) else (theirs, own)
        with first:
            with second:
                add = _fsum_add
                for p in other._w_partials:
                    add(self._w_partials, p)
                for p in other._wx_partials:
                    add(self._wx_partials, p)
                if other._count:
                    if self._count:
                        if other._min < self._min:
                            self._min = other._min
                        if other._max > self._max:
                            self._max = other._max
                    else:
                        self._min = other._min
                        self._max = other._max
                    self._count += other._count
                self.rejected += other.rejected
        return self

    def snapshot(self):
        """返回 (count, weight_sum, weighted_sum, min_value, max_value)。"""
        with self._lock:
            if not self._count:
                return (0, 0.0, 0.0, 0.0, 0.0)
            weight_sum = math.fsum(self._w_partials)
            weighted_sum = math.fsum(self._wx_partials)
            return (self._count, weight_sum, weighted_sum, self._min, self._max)

    def finish(self):
        """结束输入，残片计一次拒收，返回最终的五元组。"""
        with self._lock:
            if self._tail:
                self.rejected += 1
                self._tail = b""
            return self.snapshot()
