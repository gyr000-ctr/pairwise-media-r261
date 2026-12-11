//! 指标打印：打包吞吐、回读吞吐、堆分配次数。
use std::alloc::{GlobalAlloc, Layout, System};
use std::hint::black_box;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

use q25_bit_pack::{BitPacker, BitReader};

struct Counting;

static ALLOCS: AtomicUsize = AtomicUsize::new(0);

unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        ALLOCS.fetch_add(1, Ordering::Relaxed);
        System.alloc(layout)
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        System.dealloc(ptr, layout)
    }

    unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, new_size: usize) -> *mut u8 {
        ALLOCS.fetch_add(1, Ordering::Relaxed);
        System.realloc(ptr, layout, new_size)
    }
}

#[global_allocator]
static GLOBAL: Counting = Counting;

const VALUES: usize = 1 << 20;
const WIDTH: u32 = 11;
const ROUNDS: usize = 24;
const MIN_GBPS: f64 = 0.8;

fn main() {
    let cap = (VALUES * WIDTH as usize + 7) / 8;
    let mut values = std::vec![0u64; VALUES];
    let mut x: u64 = 0x243F_6A88_85A3_08D3;
    for v in values.iter_mut() {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        *v = x & ((1u64 << WIDTH) - 1);
    }
    let mut dst = std::vec![0u8; cap];
    let mut unpacked = std::vec![0u64; VALUES];

    let mut packer = BitPacker::new();
    let before = ALLOCS.load(Ordering::Relaxed);
    let start = Instant::now();
    let mut written = 0usize;
    for _ in 0..ROUNDS {
        written = packer.pack(black_box(&values), WIDTH, &mut dst);
    }
    let pack_time = start.elapsed();
    let pack_allocs = ALLOCS.load(Ordering::Relaxed) - before;

    let mut reader = BitReader::new();
    let before = ALLOCS.load(Ordering::Relaxed);
    let start = Instant::now();
    let mut read = 0usize;
    for _ in 0..ROUNDS {
        read = reader.unpack(black_box(&dst), WIDTH, VALUES, &mut unpacked);
    }
    let unpack_time = start.elapsed();
    let unpack_allocs = ALLOCS.load(Ordering::Relaxed) - before;

    let gbps = (written * ROUNDS) as f64 / pack_time.as_secs_f64() / 1e9;
    let rgbps = (cap * ROUNDS) as f64 / unpack_time.as_secs_f64() / 1e9;

    std::println!("values={} width={} bytes={}", VALUES, WIDTH, written);
    std::println!("pack_throughput={:.3} GB/s", gbps);
    std::println!("unpack_throughput={:.3} GB/s", rgbps);
    std::println!("allocs_pack={} allocs_unpack={}", pack_allocs, unpack_allocs);

    assert_eq!(written, cap, "pack 写出的字节数不对");
    assert_eq!(read, VALUES, "unpack 读出的值个数不对");
    assert_eq!(pack_allocs, 0, "打包期间出现 {} 次堆分配", pack_allocs);
    assert_eq!(unpack_allocs, 0, "回读期间出现 {} 次堆分配", unpack_allocs);
    assert_eq!(&unpacked[..], &values[..], "回读值与写入值不一致");
    assert!(gbps >= MIN_GBPS, "打包吞吐 {:.3} GB/s 低于 {:.1} GB/s", gbps, MIN_GBPS);
}
