//! 位流打包组件（桩）。
//!
//! 位序约定：整个位流从第 0 字节的第 0 位开始，按写入顺序低位在前排列：
//! 每个数值占 width 位，先写最低位，数值依次紧邻；最后一个字节中剩余的位补 0。
//!
//! pack() 只把凑满的字节落到目标缓冲区，不足一字节的残余位留在内部；
//! flush() 把残余位补 0 写出。unpack() 与 pack() 对称，同样允许分段调用。

#[derive(Clone, Debug)]
pub struct BitPacker {
    _priv: (),
}

impl Default for BitPacker {
    fn default() -> Self {
        Self::new()
    }
}

impl BitPacker {
    pub fn new() -> Self {
        todo!("构造打包器")
    }

    pub fn pack(&mut self, values: &[u64], width: u32, dst: &mut [u8]) -> usize {
        todo!("把 values 按 width 位写入 dst，返回写出的完整字节数")
    }

    pub fn flush(&mut self, dst: &mut [u8]) -> usize {
        todo!("把残余位补零写出，返回 0 或 1")
    }

    pub fn pending(&self) -> u32 {
        todo!("返回尚未落盘的位数")
    }
}

#[derive(Clone, Debug)]
pub struct BitReader {
    _priv: (),
}

impl Default for BitReader {
    fn default() -> Self {
        Self::new()
    }
}

impl BitReader {
    pub fn new() -> Self {
        todo!("构造回读器")
    }

    pub fn unpack(&mut self, src: &[u8], width: u32, count: usize, out: &mut [u64]) -> usize {
        todo!("从 src 连读 count 个 width 位值写入 out，返回读出的值个数")
    }

    pub fn pending(&self) -> u32 {
        todo!("返回尚未消费的位数")
    }
}
