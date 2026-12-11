# -*- coding: utf-8 -*-
"""分片加权累计组件（桩）。

上游把同一份加权样本流按任意字节数切块推送：每个样本是小端双精度浮点数对
(weight, value)，共 16 字节，块边界可能落在样本中间，尾部可能只剩残片。

push() 接纳一块任意长度的字节；weight 与 value 都为有限值的样本才算接纳，
任一分量非有限（NaN、正负无穷）计入 rejected。

snapshot() 返回五元组 (count, weight_sum, weighted_sum, min_value, max_value)：

    count          已接纳的样本个数
    weight_sum     Σ weight
    weighted_sum   Σ weight * value
    min_value      已接纳 value 的最小值（count 为 0 时为 0.0）
    max_value      已接纳 value 的最大值（count 为 0 时为 0.0）

merge(other) 把另一份独立累计并进来，结果应与把两批样本按同一顺序送入同一个
累计器逐项一致。finish() 时仍不足一个样本的残片计入 rejected。
"""


class ShardAccumulator:
    def __init__(self):
        raise NotImplementedError

    def push(self, block):
        """接纳一块任意长度的字节。"""
        raise NotImplementedError

    def merge(self, other):
        """并入另一份独立累计，返回自身。"""
        raise NotImplementedError

    def snapshot(self):
        """返回 (count, weight_sum, weighted_sum, min_value, max_value)。"""
        raise NotImplementedError

    def finish(self):
        """结束输入，返回最终的五元组。"""
        raise NotImplementedError
