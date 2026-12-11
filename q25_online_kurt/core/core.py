# -*- coding: utf-8 -*-
"""在线峰度组件（桩）。

update(x) 接纳一个有限实数；非有限值（NaN、正负无穷）计入 rejected。

result() 返回四元组 (count, mean, m2, m4)：

    count  已接纳的样本数
    mean   样本均值
    m2     二阶中心矩 Σ(x-mean)²
    m4     四阶中心矩 Σ(x-mean)⁴

merge(other) 把另一份独立累计并进来，结果应与把两批样本按同一顺序送入同一个
累计器逐项一致；任意合并顺序都应得到同一个结果。结束后仍可继续 update。
"""


class MomentOnline:
    def __init__(self):
        raise NotImplementedError

    def update(self, x):
        """接纳一个样本。"""
        raise NotImplementedError

    def merge(self, other):
        """并入另一份独立累计，返回自身。"""
        raise NotImplementedError

    def result(self):
        """返回 (count, mean, m2, m4)。"""
        raise NotImplementedError
