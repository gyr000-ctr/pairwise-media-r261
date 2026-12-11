//! 位流打包组件。
//!
//! 位序约定：整个位流从第 0 字节的第 0 位开始，按写入顺序低位在前排列：
//! 每个数值占 width 位，先写最低位，数值依次紧邻；最后一个字节中剩余的位补 0。
//!
//! pack() 只把凑满的字节落到目标缓冲区，不足一字节的残余位留在内部；
//! flush() 把残余位补 0 写出。unpack() 与 pack() 对称，同样允许分段调用。
//!
//! 实现要点：
//! - 打包在栈上 u64 累加器、回读在栈上 u128 累加器里按位拼接，
//!   凑满 64 位一次落 8 字节（回读为整字填充），不逐位搬运，全程不申请堆内存。
//! - 所有畸形输入（位宽为 0、位宽超过 64、值放不进声明位宽、缓冲区不足）
//!   在改动任何内部状态之前拒绝，返回 0，调用方可在修正后继续使用同一实例。
//! - 分段调用与整段一次写入严格等价：状态只有 (acc, nbits)，与调用切分方式无关。

/// 位流打包器：把等宽 u64 值压进 LSB-first 的连续位流。
#[derive(Clone, Debug)]
pub struct BitPacker {
    /// 已接纳但尚未完整落盘的位，低位在前。
    acc: u64,
    /// acc 中有效位的个数，取值 0..64。
    nbits: u32,
}

impl Default for BitPacker {
    fn default() -> Self {
        Self::new()
    }
}

impl BitPacker {
    pub fn new() -> Self {
        BitPacker { acc: 0, nbits: 0 }
    }

    /// 把 values 按 width 位写入 dst，返回写出的完整字节数。
    ///
    /// 拒绝条件（满足任一即返回 0 且内部状态保持不变）：
    /// - `width == 0` 或 `width > 64`；
    /// - 某个值的有效位超过 width；
    /// - dst 容不下本次调用产生的全部完整字节。
    pub fn pack(&mut self, values: &[u64], width: u32, dst: &mut [u8]) -> usize {
        if width == 0 || width > 64 {
            return 0;
        }
        // 值超宽检查：width == 64 时任何 u64 都合法。
        if width < 64 {
            let fit = values.iter().all(|&v| v >> width == 0);
            if !fit {
                return 0;
            }
        }
        // 容量预检：本次结束时一共能凑出多少完整字节。用 u128 防溢出。
        let total_bits = self.nbits as u128 + values.len() as u128 * width as u128;
        let full_bytes = (total_bits / 8) as usize;
        if dst.len() < full_bytes {
            return 0;
        }

        let mut acc = self.acc;
        let mut nbits = self.nbits;
        let mut pos = 0usize;

        for &v in values {
            let sum = nbits + width;
            if sum == 64 {
                // 恰好凑满一个字。
                let word = acc | (v << nbits);
                dst[pos..pos + 8].copy_from_slice(&word.to_le_bytes());
                pos += 8;
                acc = 0;
                nbits = 0;
            } else if sum < 64 {
                // 整个值都能放进累加器。
                acc |= v << nbits;
                nbits = sum;
            } else {
                // 跨字：低 (64-nbits) 位补满当前字，剩余位留在新累加器里。
                let word = acc | (v << nbits);
                dst[pos..pos + 8].copy_from_slice(&word.to_le_bytes());
                pos += 8;
                nbits = sum - 64;
                // v 中尚未写入的高位。nbits < width（width == 64 时 nbits 也小于 64），
                // 两个移位量 nbits、width-nbits 都在 0..64 内，合法。
                acc = v >> (width - nbits);
            }
        }

        // 排空累加器里的完整字节，保证残余位始终不足一字节（flush 至多写 1 字节）。
        while nbits >= 8 {
            dst[pos] = acc as u8;
            pos += 1;
            acc >>= 8;
            nbits -= 8;
        }

        self.acc = acc;
        self.nbits = nbits;
        pos
    }

    /// 把残余位补零写出，返回 0 或 1。
    ///
    /// 没有残余位时返回 0；dst 为空时不动状态、返回 0，调用方扩容后可重试。
    pub fn flush(&mut self, dst: &mut [u8]) -> usize {
        if self.nbits == 0 {
            return 0;
        }
        if dst.is_empty() {
            return 0;
        }
        // acc 的高位本就是 0，直接落盘即等价于补零。
        dst[0] = self.acc as u8;
        self.acc = 0;
        self.nbits = 0;
        1
    }

    /// 返回尚未落盘的位数（始终小于 8）。
    pub fn pending(&self) -> u32 {
        self.nbits
    }
}

/// 位流回读器：从 LSB-first 连续位流中逐个取等宽值。
///
/// 内部用 u128 累加器缓存：字节粒度补位时有效位最多到 71（63+8），
/// 不会发生 u64 上的移位溢出，width == 64 也无需特例处理。
#[derive(Clone, Debug)]
pub struct BitReader {
    /// 已读入但尚未消费的位，低位在前。
    acc: u128,
    /// acc 中有效位的个数。
    nbits: u32,
}

impl Default for BitReader {
    fn default() -> Self {
        Self::new()
    }
}

impl BitReader {
    pub fn new() -> Self {
        BitReader { acc: 0, nbits: 0 }
    }

    /// 从 src 连读 count 个 width 位值写入 out，返回读出的值个数。
    ///
    /// 拒绝条件（满足任一即返回 0 且内部状态保持不变）：
    /// - `width == 0` 或 `width > 64`；
    /// - out 容不下 count 个值；
    /// - 内部残余位加 src 提供的位仍不够 count 个值。
    pub fn unpack(&mut self, src: &[u8], width: u32, count: usize, out: &mut [u64]) -> usize {
        if width == 0 || width > 64 || out.len() < count {
            return 0;
        }
        // 位数预检：现有残余位 + 源字节提供的位必须覆盖本次需求。u128 防溢出。
        let need_bits = count as u128 * width as u128;
        let have_bits = self.nbits as u128 + src.len() as u128 * 8;
        if need_bits > have_bits {
            return 0;
        }

        let mask: u128 = if width == 64 {
            u128::MAX
        } else {
            (1u128 << width) - 1
        };
        let mut acc = self.acc;
        let mut nbits = self.nbits;
        let mut pos = 0usize;

        for slot in out.iter_mut().take(count) {
            if nbits < width {
                if nbits == 0 && pos + 8 <= src.len() {
                    // 快速路径：整字填充。
                    acc = u64::from_le_bytes(src[pos..pos + 8].try_into().unwrap()) as u128;
                    pos += 8;
                    nbits = 64;
                } else {
                    // 兜底：逐字节填充。进入时 nbits < width <= 64，故移位量
                    // 至多 63；补满后 nbits 至多 71，u128 完全容纳，无截断。
                    while nbits < width && pos < src.len() {
                        acc |= (src[pos] as u128) << nbits;
                        nbits += 8;
                        pos += 1;
                    }
                }
            }

            *slot = (acc & mask) as u64;
            acc >>= width;
            nbits -= width;
        }

        self.acc = acc;
        self.nbits = nbits;
        count
    }

    /// 返回尚未消费的位数。
    pub fn pending(&self) -> u32 {
        self.nbits
    }
}
