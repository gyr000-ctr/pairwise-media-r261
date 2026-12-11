# -*- coding: utf-8 -*-
"""转义字符帧流解析组件。

线上字节流由定界帧组成：

    0x7E | 净荷的转义编码 | 0x7E

净荷中出现的 0x7E 与 0x7D 必须先写成 0x7D 再跟上原字节异或 0x20 后的字节；
其余字节原样出现。相邻两个定界标志之间没有净荷时是空帧。

调用方把同一段流按任意字节数切成若干块依次传给 feed()，块边界可能落在
转义序列中间或帧中间；结束后调用 finish()。

feed() 返回本次新闭合帧的净荷列表（bytes）。以下情形都计入 rejected：
净荷解码后为空、净荷解码后长度超过构造参数 max_payload（默认 512）、
净荷以孤立转义符结尾、finish() 时仍有未闭合的帧。

实现要点：
- 状态全部挂在实例上（_open/_over/_raw/rejected/accepted），模块级只有
  不可变的常量与预编译正则，因此多线程各自持有实例并发拆帧时无共享可变
  状态，结果与单线程逐条一致，不存在数据竞争。
- 用 bytes.find 按块定位定界符，避免逐字节 Python 循环；转义序列只在
  帧闭合时一次性解码，块边界的孤立转义符靠“原始字节缓存”天然跨块拼合，
  无需显式转义状态机。
- 原始字节缓存一旦超过 2*max_payload（此时解码后必然超长）即停止累积，
  常驻内存与单帧净荷上限同阶，与流总长无关。
"""

import re

FLAG = 0x7E
ESC = 0x7D
_MASK = 0x20

_FLAG_B = b"\x7e"
_ESC_B = b"\x7d"
_ESC_RE = re.compile(b"\\x7d(.)", re.S)
_XOR = tuple(bytes((i ^ _MASK,)) for i in range(256))


def _repl(m):
    return _XOR[m.group(1)[0]]


def _unescape(raw):
    return _ESC_RE.sub(_repl, raw)


class StreamFramer:
    def __init__(self, max_payload=512):
        self._max = int(max_payload)
        self._limit = 2 * self._max       # 原始字节超过此值则解码后必然超长
        self._cap = self._limit + 1       # 缓存上限（含触发线本身）
        self._raw = bytearray()
        self._open = False
        self._over = False
        self._done = False
        self.rejected = 0
        self.accepted = 0

    def feed(self, chunk):
        """接纳一块字节，返回本次新闭合帧的净荷列表。"""
        if self._done:
            raise ValueError("finish() 之后不可再送入数据")
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            self.rejected += 1
            return []
        data = chunk if type(chunk) is bytes else bytes(chunk)
        out = []
        raw = self._raw
        limit = self._limit
        cap = self._cap
        find = data.find
        pos = 0
        n = len(data)
        while pos < n:
            if not self._open:
                i = find(_FLAG_B, pos)
                if i < 0:
                    break
                self._open = True
                self._over = False
                pos = i + 1
                continue
            i = find(_FLAG_B, pos)
            end = n if i < 0 else i
            if not self._over and end > pos:
                room = cap - len(raw)
                if room > 0:
                    if end - pos <= room:
                        raw += data[pos:end]
                    else:
                        raw += data[pos:pos + room]
                if len(raw) > limit:
                    self._over = True
                    del raw[:]
            if i < 0:
                break
            self._close(out)
            pos = i + 1
        return out

    def _close(self, out):
        self._open = False
        if self._over:
            self._over = False
            self.rejected += 1
            return
        raw = bytes(self._raw)
        del self._raw[:]
        if not raw or raw[-1] == ESC:
            self.rejected += 1
            return
        dec = _unescape(raw) if _ESC_B in raw else raw
        if not dec or len(dec) > self._max:
            self.rejected += 1
            return
        out.append(dec)
        self.accepted += 1

    def finish(self):
        """结束输入，返回剩余帧列表；未闭合帧计入 rejected。"""
        if self._done:
            return []
        self._done = True
        if self._open:
            self.rejected += 1
            self._open = False
        del self._raw[:]
        return []
