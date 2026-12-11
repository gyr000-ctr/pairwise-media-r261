# -*- coding: utf-8 -*-
"""种子语料：大偏移、小方差、偏度近似为零的指标流。"""
import random


def symmetric(seed, n=4096, base=1e8, scale=0.05):
    """以 base 为中心成对生成，样本偏度为零。"""
    rng = random.Random(seed)
    out = []
    while len(out) < n:
        d = scale * rng.random()
        out.append(base + d)
        out.append(base - d)
    return out[:n]


def chunked(seed, parts=4, n=4096):
    vals = symmetric(seed, n)
    size = n // parts
    return [vals[i * size:(i + 1) * size] for i in range(parts)]


def long_stream(seed, n=1 << 20, base=1e8, scale=0.05):
    rng = random.Random(seed)
    return [base + scale * rng.uniform(-1.0, 1.0) for _ in range(n)]


def with_bad(seed, n=1000):
    rng = random.Random(seed)
    vals = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    vals[3] = float("nan")
    vals[5] = float("inf")
    vals[8] = float("-inf")
    return vals
