# -*- coding: utf-8 -*-
"""变长键合并组件。

每一路的字节流由若干记录连续排列而成，记录格式（字段间无空隙）：

    key_len | key(key_len 字节) | value_len | value(value_len 字节)

其中 key_len 与 value_len 是无符号变长整数：小端 7 位一组，最高位为续位标志，
最多 5 字节，数值不得超过 2³²-1。

同一路内记录按 (key, value) 的字节序升序排列；不同路的到达先后任意，
同一路的数据可能被上游切成任意大小的块依次送入。

add_block(shard, chunk) 接纳某一路的一块字节，shard 是路的标识。
merge() 逐条产出所有路的记录，按 (key, value) 字节序全局升序，元素为 (key, value)。

以下情形计入 rejected：变长整数截断或溢出、key_len 超过构造参数 max_key、
value_len 超过构造参数 max_value、记录被截断、尾部残留不足一条记录。
某一路出现非法记录后该路不再产出，其余路不受影响。

实现要点：
- add_block 只保存块的引用，不做任何拼接，因此常驻内存与输入规模无关；
- merge() 是生成器：每路一个流式解析器（跨块状态机，单条记录最多占
  max_key + max_value + 5 字节的临时拼装缓冲），堆式 k 路归并逐条产出；
- 畸形输入只让对应路的解析器终止并累计 rejected，不影响其他路；
- add_block 与 merge 的快照取同一把锁，并发投递与并发合并无数据竞争。
"""

import heapq
import threading

_LIMIT = 1 << 32          # 变长整数取值上界（2³²，取到即溢出）
_BUF_TYPES = (bytes, bytearray, memoryview)


class KeyRunMerger:
    def __init__(self, max_key=256, max_value=256):
        self._mk = int(max_key)
        self._mv = int(max_value)
        self._shards = {}          # shard -> [bytes, ...]（仅引用，不拷贝）
        self._lock = threading.Lock()
        self.rejected = 0

    def add_block(self, shard, chunk):
        """接纳某一路的一块字节。"""
        if not isinstance(chunk, _BUF_TYPES):
            self.rejected += 1
            return
        # bytearray / memoryview 可能被调用方复用或改写，落成不可变 bytes；
        # chunk 已是 bytes 时 bytes() 原样返回，不产生拷贝。
        if type(chunk) is not bytes:
            chunk = bytes(chunk)
        with self._lock:
            buf = self._shards.get(shard)
            if buf is None:
                self._shards[shard] = [chunk]
            else:
                buf.append(chunk)

    # ---- 跨块慢路径（仅记录落在块边界时触发，输入为已定位的状态） ----

    @staticmethod
    def _varint_rest(first, chunks, ci, pos):
        """已读到含续位的首字节 first，继续解析变长整数。

        返回 (value, ci, pos)；截断或溢出返回 (None, ci, pos)。
        """
        val = first & 127
        shift = 7
        nc = len(chunks)
        for _ in range(4):
            while True:
                if ci >= nc:
                    return None, ci, pos
                buf = chunks[ci]
                if pos < len(buf):
                    break
                ci += 1
                pos = 0
            b = buf[pos]
            pos += 1
            val |= (b & 127) << shift
            if b < 128:
                if val >= _LIMIT:
                    return None, ci, pos
                return val, ci, pos
            shift += 7
        return None, ci, pos

    @staticmethod
    def _read_across(chunks, ci, pos, size):
        """当前块剩余不足 size 字节时，跨块拼装 size 字节。

        返回 (data, ci, pos)；数据不足（记录被截断）返回 (None, ci, pos)。
        """
        buf = chunks[ci]
        parts = [buf[pos:]]
        need = size - (len(buf) - pos)
        nc = len(chunks)
        ci += 1
        while True:
            if ci >= nc:
                return None, ci, pos
            buf = chunks[ci]
            n = len(buf)
            if n >= need:
                parts.append(buf[:need])
                return b"".join(parts), ci, need
            parts.append(buf[:])
            need -= n
            ci += 1

    # ---- 单路流式解析器：生成该路全部合法 (key, value)，遇错即停 ----

    def _records(self, chunks):
        mk = self._mk
        mv = self._mv
        nc = len(chunks)
        ci = -1                 # 当前 buf 在 chunks 中的下标
        pos = 0
        buf = b""
        n = 0
        while True:
            # 记录起点：推进到还有剩余字节的块；无剩余则该路正常结束
            while pos >= n:
                ci += 1
                if ci >= nc:
                    return
                buf = chunks[ci]
                n = len(buf)
                pos = 0
            # key_len（单字节快路径）
            b = buf[pos]
            pos += 1
            if b < 128:
                klen = b
            else:
                klen, ci, pos = self._varint_rest(b, chunks, ci, pos)
                if klen is None:
                    self.rejected += 1
                    return
                buf = chunks[ci]
                n = len(buf)
            if klen > mk:
                self.rejected += 1
                return
            # key
            end = pos + klen
            if end <= n:
                key = buf[pos:end]
                pos = end
            else:
                key, ci, pos = self._read_across(chunks, ci, pos, klen)
                if key is None:
                    self.rejected += 1
                    return
                buf = chunks[ci]
                n = len(buf)
            # value_len（单字节快路径）；记录中途耗尽即截断
            while pos >= n:
                ci += 1
                if ci >= nc:
                    self.rejected += 1
                    return
                buf = chunks[ci]
                n = len(buf)
                pos = 0
            b = buf[pos]
            pos += 1
            if b < 128:
                vlen = b
            else:
                vlen, ci, pos = self._varint_rest(b, chunks, ci, pos)
                if vlen is None:
                    self.rejected += 1
                    return
                buf = chunks[ci]
                n = len(buf)
            if vlen > mv:
                self.rejected += 1
                return
            # value
            end = pos + vlen
            if end <= n:
                val = buf[pos:end]
                pos = end
            else:
                val, ci, pos = self._read_across(chunks, ci, pos, vlen)
                if val is None:
                    self.rejected += 1
                    return
                buf = chunks[ci]
                n = len(buf)
            yield key, val

    def merge(self):
        """产出合并后的 (key, value) 序列（升序）。"""
        with self._lock:
            snap = [list(c) for c in self._shards.values()]
        heap = []
        for si, chunks in enumerate(snap):
            it = self._records(chunks)
            first = next(it, None)
            if first is not None:
                heap.append((first[0], first[1], si, it))
        heapq.heapify(heap)
        pop = heapq.heappop
        replace = heapq.heapreplace
        while heap:
            key, val, si, it = heap[0]
            yield key, val
            nxt = next(it, None)
            if nxt is None:
                pop(heap)
            else:
                replace(heap, (nxt[0], nxt[1], si, it))
