# -*- coding: utf-8 -*-
"""转义字符帧流解析组件（桩）。

线上字节流由定界帧组成：

    0x7E | 净荷的转义编码 | 0x7E

净荷中出现的 0x7E 与 0x7D 必须先写成 0x7D 再跟上原字节异或 0x20 后的字节；
其余字节原样出现。相邻两个定界标志之间没有净荷时是空帧。

调用方把同一段流按任意字节数切成若干块依次传给 feed()，块边界可能落在
转义序列中间或帧中间；结束后调用 finish()。

feed() 返回本次新闭合帧的净荷列表（bytes）。以下情形都计入 rejected：
净荷解码后为空、净荷解码后长度超过构造参数 max_payload（默认 512）、
净荷以孤立转义符结尾、finish() 时仍有未闭合的帧。
"""

FLAG = 0x7E
ESC = 0x7D


class StreamFramer:
    def __init__(self, max_payload=512):
        raise NotImplementedError

    def feed(self, chunk):
        """接纳一块字节，返回本次新闭合帧的净荷列表。"""
        raise NotImplementedError

    def finish(self):
        """结束输入，返回剩余帧列表；未闭合帧计入 rejected。"""
        raise NotImplementedError
