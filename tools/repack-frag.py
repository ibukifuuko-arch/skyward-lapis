#!/usr/bin/env python3
"""把改过的 libbinder.so 写回 recovery 分片的 cpio，再压回 lz4 legacy 分片。

用法：
    python3 repack-frag.py <recovery 分片.bin> <新 libbinder.so> [输出分片]

分片是 `python3 vbrepack.py --extract recovery` 抽出来的那种：魔数
0x184C2102 + 每 8 MiB 一块（4 字节小端压缩长度 + 数据）。cpio 是 newc。
只需要 lz4（`pip install lz4`）。
"""
import struct
import sys

import lz4.block

BLOCK = 8 * 1024 * 1024
TARGET = "system/lib64/libbinder.so"


def decode(frag):
    assert struct.unpack("<I", frag[:4])[0] == 0x184C2102, "不是 lz4 legacy 分片"
    out, i = bytearray(), 4
    while i + 4 <= len(frag):
        n = struct.unpack("<I", frag[i:i + 4])[0]
        i += 4
        if n == 0 or i + n > len(frag):
            break
        out += lz4.block.decompress(frag[i:i + n], uncompressed_size=BLOCK)
        i += n
    return out


def encode(cpio):
    out = bytearray(struct.pack("<I", 0x184C2102))
    for k in range(0, len(cpio), BLOCK):
        comp = lz4.block.compress(bytes(cpio[k:k + BLOCK]), mode="high_compression", store_size=False)
        out += struct.pack("<I", len(comp)) + comp
    return out


def find(cpio):
    i = 0
    while i + 110 <= len(cpio) and cpio[i:i + 6] == b"070701":
        def f(o):
            return int(cpio[i + o:i + o + 8], 16)

        namesize, filesize = f(94), f(54)
        name = cpio[i + 110:i + 110 + namesize - 1].decode("utf8", "replace")
        off = (i + 110 + namesize + 3) & ~3
        if name == TARGET:
            return off, filesize
        i = (off + filesize + 3) & ~3
    raise SystemExit(f"分片里没有 {TARGET}")


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    frag, lib = sys.argv[1], sys.argv[2]
    dst = sys.argv[3] if len(sys.argv) > 3 else frag.replace(".bin", "_patched.bin")

    cpio = decode(open(frag, "rb").read())
    off, size = find(cpio)
    new = open(lib, "rb").read()
    if len(new) != size:
        raise SystemExit(f"大小不一致：cpio {size} vs {len(new)}")
    cpio[off:off + size] = new

    packed = encode(cpio)
    open(dst, "wb").write(packed)
    was = len(open(frag, "rb").read())
    print(f"写出 {dst}（{len(packed)} 字节，原 {was}，差 {len(packed) - was:+d}）")


if __name__ == "__main__":
    main()
