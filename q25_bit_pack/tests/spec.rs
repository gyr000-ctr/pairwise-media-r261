//! 性质测试：金标逐项一致、分段打包等价、往返一致、非法输入被拒。
use q25_bit_pack::{BitPacker, BitReader};

fn hex(data: &[u8]) -> String {
    let mut s = String::with_capacity(data.len() * 2);
    for b in data.iter() {
        s.push_str(&format!("{:02x}", b));
    }
    s
}

fn mask(width: u32) -> u64 {
    if width == 64 {
        u64::MAX
    } else {
        (1u64 << width) - 1
    }
}

fn values(seed: u64, n: usize, width: u32) -> Vec<u64> {
    let mut x = seed | 1;
    let mut out = Vec::with_capacity(n);
    for _ in 0..n {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        out.push(x & mask(width));
    }
    out
}

fn pack_all(vals: &[u64], width: u32) -> Vec<u8> {
    let cap = (vals.len() * width as usize + 7) / 8;
    let mut buf = std::vec![0u8; cap];
    let mut p = BitPacker::new();
    let wrote = p.pack(vals, width, &mut buf);
    let mut out = buf[..wrote].to_vec();
    let mut tail = [0u8; 1];
    let n = p.flush(&mut tail);
    out.extend_from_slice(&tail[..n]);
    assert_eq!(out.len(), cap, "打包总长度不符");
    out
}

#[test]
fn golden_rows_match() {
    let text = include_str!("gold_bits.txt");
    let mut rows = 0;
    for line in text.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let mut it = line.split_whitespace();
        let width: u32 = it.next().unwrap().parse().unwrap();
        let count: usize = it.next().unwrap().parse().unwrap();
        let mut vals = Vec::with_capacity(count);
        for _ in 0..count {
            vals.push(u64::from_str_radix(it.next().unwrap(), 16).unwrap());
        }
        let want = it.next().unwrap();
        let got = pack_all(&vals, width);
        assert_eq!(hex(&got), want, "width={} count={}", width, count);

        let mut out = std::vec![0u64; count];
        let mut r = BitReader::new();
        assert_eq!(r.unpack(&got, width, count, &mut out), count);
        assert_eq!(out, vals, "width={} count={}", width, count);
        rows += 1;
    }
    assert!(rows >= 12, "金标行数不足：{}", rows);
}

#[test]
fn chunked_pack_matches_one_shot() {
    for &width in &[1u32, 2, 3, 5, 7, 8, 11, 13, 17, 31, 32, 33, 63, 64] {
        let vals = values(0x9E37_79B9_7F4A_7C15 ^ width as u64, 777, width);
        let one = pack_all(&vals, width);
        for &step in &[1usize, 2, 7, 64, 777] {
            let mut out: Vec<u8> = Vec::new();
            let mut p = BitPacker::new();
            for chunk in vals.chunks(step) {
                let cap = (p.pending() as usize + chunk.len() * width as usize + 7) / 8;
                let start = out.len();
                out.resize(start + cap, 0);
                let wrote = p.pack(chunk, width, &mut out[start..]);
                assert!(wrote <= cap, "width={} step={}", width, step);
                out.truncate(start + wrote);
            }
            let mut tail = [0u8; 1];
            let n = p.flush(&mut tail);
            out.extend_from_slice(&tail[..n]);
            assert_eq!(out, one, "width={} step={}", width, step);
        }
    }
}

#[test]
fn chunked_unpack_matches_one_shot() {
    for &width in &[1u32, 3, 7, 11, 17, 32, 33, 64] {
        let vals = values(0xDEAD_BEEF_1234_5678 ^ width as u64, 501, width);
        let packed = pack_all(&vals, width);
        for &step in &[1usize, 5, 64, 501] {
            let mut out = std::vec![0u64; vals.len()];
            let mut r = BitReader::new();
            let mut pos = 0usize;
            let mut i = 0usize;
            while i < vals.len() {
                let count = step.min(vals.len() - i);
                let need_bits = count * width as usize;
                let pending = r.pending() as usize;
                let need = if need_bits > pending {
                    (need_bits - pending + 7) / 8
                } else {
                    0
                };
                let got = r.unpack(&packed[pos..pos + need], width, count, &mut out[i..i + count]);
                assert_eq!(got, count, "width={} step={} i={}", width, step, i);
                pos += need;
                i += count;
            }
            assert_eq!(out, vals, "width={} step={}", width, step);
        }
    }
}

#[test]
fn invalid_inputs_are_rejected_without_state_change() {
    let mut dst = std::vec![0u8; 32];
    let mut p = BitPacker::new();
    assert_eq!(p.pack(&[1, 2], 0, &mut dst), 0);
    assert_eq!(p.pack(&[1, 2], 65, &mut dst), 0);
    assert_eq!(p.pack(&[8, 1], 3, &mut dst), 0, "超出位宽的数值未被拒绝");
    assert_eq!(p.pending(), 0);

    assert_eq!(p.pack(&[0, 1, 2, 3, 4, 5, 6, 7], 3, &mut dst[..2]), 0, "容量不足时应拒绝");
    assert_eq!(p.pending(), 0);
    assert_eq!(p.pack(&[0, 1, 2, 3, 4, 5, 6, 7], 3, &mut dst), 3);
    assert_eq!(p.pending(), 0);
    assert_eq!(&dst[..3], &[0x88, 0xC6, 0xFA]);

    let mut q = BitPacker::new();
    assert_eq!(q.pack(&[5, 1, 6], 3, &mut dst), 1);
    let pending_before = q.pending();
    assert_eq!(pending_before, 1);
    assert_eq!(q.pack(&[9], 3, &mut dst), 0, "超出位宽的数值未被拒绝");
    assert_eq!(q.pending(), pending_before, "拒绝后内部状态被改动");
    let mut tail = [0u8; 1];
    assert_eq!(q.flush(&mut tail), 1);
    assert_eq!(tail[0], 0x01);

    let data = pack_all(&[1, 2, 3, 4, 5], 7);
    let mut out = [0u64; 5];
    let mut r = BitReader::new();
    assert_eq!(r.unpack(&data[..2], 7, 5, &mut out), 0, "字节不足时应拒绝");
    assert_eq!(r.pending(), 0);
    assert_eq!(r.unpack(&data, 7, 5, &mut out), 5);
    assert_eq!(out[..], [1, 2, 3, 4, 5]);
    assert_eq!(r.unpack(&data, 0, 1, &mut out), 0);
    assert_eq!(r.unpack(&data, 65, 1, &mut out), 0);
}

#[test]
fn extreme_widths_roundtrip() {
    let one = values(0x11, 300, 1);
    let packed = pack_all(&one, 1);
    assert_eq!(packed.len(), 38);
    let mut out = std::vec![0u64; one.len()];
    let mut r = BitReader::new();
    assert_eq!(r.unpack(&packed, 1, one.len(), &mut out), one.len());
    assert_eq!(out, one);

    let mut wide = values(0x22, 97, 64);
    wide[0] = u64::MAX;
    wide[1] = 0;
    wide[2] = 0x8000_0000_0000_0000;
    let packed = pack_all(&wide, 64);
    assert_eq!(packed.len(), 97 * 8);
    let mut out = std::vec![0u64; wide.len()];
    let mut r = BitReader::new();
    assert_eq!(r.unpack(&packed, 64, wide.len(), &mut out), wide.len());
    assert_eq!(out, wide);

    let empty: [u64; 0] = [];
    let mut p = BitPacker::new();
    let mut buf = [0u8; 4];
    assert_eq!(p.pack(&empty, 13, &mut buf), 0);
    assert_eq!(p.pending(), 0);
    assert_eq!(p.flush(&mut buf), 0);
}
