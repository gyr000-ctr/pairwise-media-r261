# -*- coding: utf-8 -*-
"""变长键合并组件（桩）。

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
"""


class KeyRunMerger:
    def __init__(self, max_key=256, max_value=256):
        raise NotImplementedError

    def add_block(self, shard, chunk):
        """接纳某一路的一块字节。"""
        raise NotImplementedError

    def merge(self):
        """产出合并后的 (key, value) 序列（升序）。"""
        raise NotImplementedError
