# -*- coding: utf-8 -*-
"""种子语料：带转义符的定界帧流。"""
import random

FLAG = 0x7E
ESC = 0x7D
MASK = 0x20
MAX_PAYLOAD = 512


def escape(payload):
    out = bytearray()
    for b in payload:
        if b == FLAG or b == ESC:
            out.append(ESC)
            out.append(b ^ MASK)
        else:
            out.append(b)
    return bytes(out)


def frame(payload):
    return bytes((FLAG,)) + escape(payload) + bytes((FLAG,))


def make_stream(seed, n_frames=40, corrupt_every=9, garbage=0):
    """混入空帧、孤立转义符、超长净荷与尾部未闭合帧。"""
    rng = random.Random(seed)
    out = bytearray()
    if garbage:
        out += bytes(rng.randrange(0, FLAG) for _ in range(garbage))
    bad = 0
    for i in range(n_frames):
        ln = rng.randrange(1, 140)
        payload = rng.randbytes(ln)
        if corrupt_every and i and i % corrupt_every == 0:
            kind = bad % 3
            bad += 1
            if kind == 0:
                out += bytes((FLAG,)) + escape(payload) + bytes((ESC, FLAG))
            elif kind == 1:
                out += bytes((FLAG, FLAG))
            else:
                big = rng.randbytes(MAX_PAYLOAD + 17)
                out += bytes((FLAG,)) + escape(big) + bytes((FLAG,))
        else:
            out += frame(payload)
    if bad % 2 == 0:
        out += bytes((FLAG,)) + escape(b"tail")
    return bytes(out)


def big_stream(seed, total):
    rng = random.Random(seed)
    out = bytearray()
    while len(out) < total:
        ln = rng.randrange(120, 500)
        out += frame(rng.randbytes(ln))
    return bytes(out[:total])


def sizes_for(length, step):
    step = max(1, int(step))
    out = []
    left = length
    while left > 0:
        out.append(min(step, left))
        left -= step
    return out


def blocks(data, size):
    return [data[i:i + size] for i in range(0, len(data), size)]
