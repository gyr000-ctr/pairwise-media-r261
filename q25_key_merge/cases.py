# -*- coding: utf-8 -*-
"""种子语料：多路升序的变长键记录流。"""
import random


def uvarint(v):
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def encode(pairs):
    out = bytearray()
    for key, val in pairs:
        out += uvarint(len(key))
        out += key
        out += uvarint(len(val))
        out += val
    return bytes(out)


def pairs(seed, n=3000):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        kl = rng.randrange(1, 13)
        vl = rng.randrange(0, 21)
        out.append((rng.randbytes(kl), rng.randbytes(vl)))
    out.sort()
    return out


def runs(seed, k=5, n=3000):
    return [encode(pairs(seed * 1000 + i, n)) for i in range(k)]


def broken(seed):
    """四路各带一处缺陷：截断、变长整数溢出、键过长、值过长。"""
    good = encode(pairs(seed, 60))
    cut = len(good) // 2
    return [
        good[:cut],
        good + b"\x80" * 5,
        good + uvarint(300) + b"x" * 10,
        good + uvarint(10) + b"abcdefghij" + uvarint(300) + b"z" * 20,
    ]


def blocks(data, size):
    return [data[i:i + size] for i in range(0, len(data), size)]
