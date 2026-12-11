# -*- coding: utf-8 -*-
"""种子语料：被任意字节边界切开的加权样本流。"""
import array
import random
import sys


def encode(pairs):
    out = bytearray()
    for w, x in pairs:
        piece = array.array("d", (float(w), float(x)))
        if sys.byteorder != "little":
            piece.byteswap()
        out += piece.tobytes()
    return bytes(out)


def adversarial(seed, n_triplets=512):
    """正负量级相消的加权样本。"""
    rng = random.Random(seed)
    out = []
    for _ in range(n_triplets):
        w = rng.choice((1.0, 0.5, 2.0, 0.25))
        big = rng.choice((1e16, 3.7e15, 1e20)) * rng.choice((1.0, -1.0))
        out.append((w, big))
        out.append((1.0, 1.0))
        out.append((w, -big))
    return out


def noise_stream(seed, n=1 << 17):
    rng = random.Random(seed)
    return [(rng.uniform(0.25, 4.0), rng.uniform(-1e6, 1e6)) for _ in range(n)]


def mixed(seed, n=2048):
    """含非有限值与残片的畸形流。"""
    rng = random.Random(seed)
    pairs = [(rng.uniform(0.5, 1.5), rng.uniform(-100.0, 100.0)) for _ in range(n)]
    pairs[5] = (float("nan"), 1.0)
    pairs[9] = (1.0, float("inf"))
    pairs[13] = (float("-inf"), 2.0)
    return pairs


def blocks(data, size):
    return [data[i:i + size] for i in range(0, len(data), size)]


def sizes_for(length, step):
    step = max(1, int(step))
    out = []
    left = length
    while left > 0:
        out.append(min(step, left))
        left -= step
    return out
