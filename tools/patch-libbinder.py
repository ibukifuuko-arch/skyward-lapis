#!/usr/bin/env python3
"""把 recovery 版 libbinder 的接口头标记从 "RECO" 改成 "SYST"。

背景：AOSP 给 recovery 副本 libbinder 编进了 parcel 头校验，写 "RECO"；
而 vendor 分区里按 VNDK 编的 AIDL HAL（MTK 的 KeyMint 就是）写 "SYST"。
servicemanager 是 recovery 副本，见到 SYST 就打回 "Mixing copies of libbinder?"，
keymint 注册失败直接 SIGABRT。

用法：
    python3 patch-libbinder.py <原始 libbinder.so> [输出路径]

需要：pyelftools、capstone（只用于最后反汇编自检，缺了会跳过自检）。
改动是 4 字节立即数替换，文件大小不变，可直接塞回 cpio。
"""
import sys

from elftools.elf.elffile import ELFFile

# 三处常量：(指令地址, 旧编码, 新编码)。地址是这台机器 recovery
# libbinder.so（859064 字节）里的，换机型要重新定位。
def movz(rd, imm):
    return 0x52800000 | (imm << 5) | rd


def movk(rd, imm, hw=1):
    return 0x72800000 | (hw << 21) | (imm << 5) | rd


# "RECO" = 0x5245434f；"SYST" = 0x53595354
PATCHES = [
    (0x7E874, movz(1, 0x434F), movz(1, 0x5354)),    # writeInterfaceToken: 写头
    (0x7E87C, movk(1, 0x5245), movk(1, 0x5359)),
    (0x7ECD8, movz(23, 0x434F), movz(23, 0x5354)),  # enforceInterface: 比头
    (0x7ECE0, movk(23, 0x5245), movk(23, 0x5359)),
    (0x7EDBC, movz(3, 0x434F), movz(3, 0x5354)),    # 出错日志里打印的值
    (0x7EDD4, movk(3, 0x5245), movk(3, 0x5359)),
]


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else src.replace(".so", ".syst.so")

    data = bytearray(open(src, "rb").read())
    elf = ELFFile(open(src, "rb"))
    text = [s for s in elf.iter_sections() if s.name == ".text"][0]
    base, off = text["sh_addr"], text["sh_offset"]

    for va, old, new in PATCHES:
        at = off + (va - base)
        got = int.from_bytes(data[at:at + 4], "little")
        if got != old:
            raise SystemExit(f"0x{va:x}: 期望 0x{old:08x}，实际 0x{got:08x}（不是这份 libbinder？）")
        data[at:at + 4] = new.to_bytes(4, "little")

    open(dst, "wb").write(bytes(data))
    print(f"写出 {dst}（{len(data)} 字节，改了 {len(PATCHES)} 条指令）")

    try:
        from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
        blob = bytes(data[off:off + text["sh_size"]])
        shown = {i.address: i for i in md.disasm(blob, base)}
        for va, _, _ in PATCHES:
            i = shown[va]
            print(f"  0x{va:x}  {i.mnemonic} {i.op_str}")
    except ImportError:
        print("  （没装 capstone，跳过反汇编自检）")


if __name__ == "__main__":
    main()
