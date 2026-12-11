//! 补充验证：参考模型差分、五类场景、畸形可恢复、八线程并发一致。
use q25_bit_pack::{BitPacker, BitReader};

fn mask(width: u32) -> u64 {
    if width == 64 {
        u64::MAX
    } else {
        (1u64 << width) - 1
    }
}

fn rng(seed: u64) -> impl FnMut() -> u64 {
    let mut x = seed | 1;
    move || {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        x
    }
}

/// 逐位参考打包器：独立于实现，最直白的 LSB-first 写法。
fn reference_pack(values: &[u64], width: u32) -> Vec<u8> {
    let total = values.len() * width as usize;
    let mut out = vec![0u8; total.div_ceil(8)];
    let mut bit = 0usize;
    for &v in values {
        for k in 0..width {
            if (v >> k) & 1 == 1 {
                out[bit / 8] |= 1 << (bit % 8);
            }
            bit += 1;
        }
    }
    out
}

fn pack_chunks(values: &[u64], width: u32, step: usize) -> Vec<u8> {
    let cap = (values.len() * width as usize).div_ceil(8) + 1;
    let mut buf = vec![0u8; cap];
    let mut p = BitPacker::new();
    let mut written = 0usize;
    for chunk in values.chunks(step.max(1)) {
        let n = p.pack(chunk, width, &mut buf[written..]);
        written += n;
    }
    written += p.flush(&mut buf[written..]);
    buf.truncate(written);
    buf
}

fn unpack_chunks(data: &[u8], width: u32, total: usize, step: usize) -> Vec<u64> {
    let mut out = vec![0u64; total];
    let mut r = BitReader::new();
    let mut pos = 0usize;
    let mut got = 0usize;
    while got < total {
        let count = step.max(1).min(total - got);
        // 与 spec 相同的喂字节策略：按需要的位数推算字节数。
        let pending = r.pending() as usize;
        let need_bits = count * width as usize;
        let need = if need_bits > pending {
            (need_bits - pending).div_ceil(8)
        } else {
            0
        };
        let n = r.unpack(&data[pos..pos + need], width, count, &mut out[got..got + count]);
        assert_eq!(n, count);
        pos += need;
        got += count;
    }
    out
}

#[test]
fn fuzz_against_reference_all_widths() {
    let mut r = rng(0xABCDEF);
    for width in 1u32..=64 {
        for _ in 0..4 {
            let n = (r() % 300) as usize;
            let vals: Vec<u64> = (0..n).map(|_| r() & mask(width)).collect();
            let want = reference_pack(&vals, width);

            // 整段打包
            let one = pack_chunks(&vals, width, n.max(1));
            assert_eq!(one, want, "pack width={} n={}", width, n);

            // 各种分段步长（含 1，制造大量跨边界值）
            for &step in &[1usize, 2, 3, 5, 8, 13, 31, 64, 127, 1000] {
                let got = pack_chunks(&vals, width, step);
                assert_eq!(got, want, "chunked pack width={} n={} step={}", width, n, step);
                let back = unpack_chunks(&got, width, n, step);
                assert_eq!(back, vals, "chunked unpack width={} n={} step={}", width, n, step);
            }
        }
    }
}

#[test]
fn five_required_cases() {
    // 1) 单值
    for width in [1u32, 7, 8, 11, 33, 63, 64] {
        let v = vec![mask(width)];
        assert_eq!(pack_chunks(&v, width, 1), reference_pack(&v, width));
    }
    // 2) 满字节对齐（width=8）与 3) 跨字节散位（width=3/11）
    for &width in &[3u32, 8, 11] {
        let vals: Vec<u64> = (0..1000).map(|i| (i as u64) & mask(width)).collect();
        assert_eq!(pack_chunks(&vals, width, 1), reference_pack(&vals, width));
        assert_eq!(pack_chunks(&vals, width, 7), reference_pack(&vals, width));
    }
    // 4) 分段调用（与整段等价）
    let vals: Vec<u64> = (0..777).map(|i| (i as u64 * 31) & mask(13)).collect();
    assert_eq!(pack_chunks(&vals, 13, 1), pack_chunks(&vals, 13, 777));
    // 5) 空输入
    let mut p = BitPacker::new();
    let mut buf = [0u8; 4];
    assert_eq!(p.pack(&[], 11, &mut buf), 0);
    assert_eq!(p.pending(), 0);
    assert_eq!(p.flush(&mut buf), 0);
    let mut r = BitReader::new();
    assert_eq!(r.unpack(&[], 11, 0, &mut []), 0);
    assert_eq!(r.pending(), 0);
}

#[test]
fn malformed_inputs_never_crash_and_state_recovers() {
    let mut dst = vec![0u8; 64];
    let mut p = BitPacker::new();

    // 先制造正常残余位
    assert_eq!(p.pack(&[5, 1, 6], 3, &mut dst), 1);
    assert_eq!(p.pending(), 1);

    // 四类畸形全部返回 0 且不改动状态
    for &w in &[0u32, 65, 100, u32::MAX] {
        assert_eq!(p.pack(&[1, 2], w, &mut dst), 0);
        assert_eq!(p.pending(), 1, "width={} 畸形破坏了状态", w);
    }
    assert_eq!(p.pack(&[8u64, 1], 3, &mut dst), 0);
    assert_eq!(p.pending(), 1);
    assert_eq!(p.pack(&[1, 2, 3], 3, &mut []), 0);
    assert_eq!(p.pending(), 1);

    // 畸形之后仍可继续正常工作
    let mut tail = [0u8; 1];
    assert_eq!(p.flush(&mut tail), 1);
    assert_eq!(tail[0], 0x01);
    assert_eq!(p.pending(), 0);

    // flush 空缓冲不崩，扩容后可重试
    assert_eq!(p.pack(&[7], 3, &mut dst), 0);
    assert_eq!(p.pending(), 3);
    assert_eq!(p.flush(&mut []), 0);
    assert_eq!(p.pending(), 3);
    assert_eq!(p.flush(&mut tail), 1);
    assert_eq!(tail[0], 0x07);

    // 阅读器畸形：非法位宽、输出缓冲不足、源字节不足
    let data = reference_pack(&[1u64, 2, 3, 4, 5], 7);
    let mut out = [0u64; 5];
    let mut r = BitReader::new();
    assert_eq!(r.unpack(&data, 0, 1, &mut out), 0);
    assert_eq!(r.unpack(&data, 65, 1, &mut out), 0);
    assert_eq!(r.unpack(&data, 7, 5, &mut out[..2]), 0);
    assert_eq!(r.unpack(&data[..2], 7, 5, &mut out), 0);
    assert_eq!(r.pending(), 0);
    // 拒绝后正常读取不受影响
    assert_eq!(r.unpack(&data, 7, 5, &mut out), 5);
    assert_eq!(out, [1, 2, 3, 4, 5]);
}

#[test]
fn eight_threads_match_single_thread() {
    let mut r = rng(0x5151);
    let widths = [1u32, 3, 7, 8, 11, 17, 32, 33, 63, 64];
    for &width in &widths {
        let n = 20_000usize;
        let vals: Vec<u64> = (0..n).map(|_| r() & mask(width)).collect();
        let reference = pack_chunks(&vals, width, 37);

        let handles: Vec<_> = (0..8)
            .map(|tid| {
                let vals = vals.clone();
                let reference = reference.clone();
                std::thread::spawn(move || {
                    // 各线程用不同分段步长，结果仍必须逐字节一致
                    let step = 1 + tid * 11;
                    let packed = pack_chunks(&vals, width, step);
                    assert_eq!(packed, reference, "线程 {} 打包不一致 width={}", tid, width);
                    let back = unpack_chunks(&packed, width, n, step + 3);
                    assert_eq!(back, vals, "线程 {} 回读不一致 width={}", tid, width);
                    packed
                })
            })
            .collect();
        for h in handles {
            h.join().unwrap();
        }
    }
}

#[test]
fn boundary_values_width_63_64_chunked() {
    for &width in &[63u32, 64] {
        let vals: Vec<u64> = (0..500)
            .map(|i| if i % 2 == 0 { mask(width) } else { 1 << (i % width) })
            .collect();
        for &step in &[1usize, 2, 3, 64] {
            let packed = pack_chunks(&vals, width, step);
            assert_eq!(packed, reference_pack(&vals, width));
            assert_eq!(unpack_chunks(&packed, width, vals.len(), step), vals);
        }
    }
}
