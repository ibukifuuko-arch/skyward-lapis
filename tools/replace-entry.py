#!/usr/bin/env python3
"""把分片里的任意一个文件换成另一份内容，写回 recovery 分片（cpio newc + lz4 legacy）。

replace-binary.py 是它针对 system/bin/recovery 的专用版；这个工具的目标文件由参数给，
长度可变（整体重排 cpio，其余条目的头字节原样保留）。

用法：

    python3 replace-entry.py <分片.bin> <新文件> <cpio 里的路径> [输出分片]

例：

    python3 replace-entry.py frag.bin MiSansVF-subset.ttf skyward/MiSansVF.ttf frag2.bin

只需要 lz4（pip install lz4）。
"""
import struct
import sys

import lz4.block

BLOCK = 8 * 1024 * 1024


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
    return bytes(out)


def encode(cpio):
    out = bytearray(struct.pack("<I", 0x184C2102))
    for k in range(0, len(cpio), BLOCK):
        comp = lz4.block.compress(bytes(cpio[k:k + BLOCK]), mode="high_compression", store_size=False)
        out += struct.pack("<I", len(comp)) + comp
    out += struct.pack("<I", 0)
    return bytes(out)


def replace(cpio, target, new):
    out = bytearray()
    i = 0
    done = False
    while i + 110 <= len(cpio) and cpio[i:i + 6] == b"070701":
        def f(o):
            return int(cpio[i + o:i + o + 8], 16)

        namesize, filesize = f(94), f(54)
        name = cpio[i + 110:i + 110 + namesize - 1].decode("utf8", "replace")
        body = (i + 110 + namesize + 3) & ~3
        if name == target:
            header = bytearray(cpio[i:i + 110])
            header[54:62] = ("%08X" % len(new)).encode()
            out += header + cpio[i + 110:i + 110 + namesize]
            out += b"\0" * (((len(out) + 3) & ~3) - len(out))
            out += new
            out += b"\0" * (((len(out) + 3) & ~3) - len(out))
            done = True
            print(f"替换 {name}：{filesize} → {len(new)} 字节", file=sys.stderr)
        else:
            nxt = (body + filesize + 3) & ~3
            out += cpio[i:nxt]
        i = (body + filesize + 3) & ~3
    if not done:
        raise SystemExit(f"分片里没有 {target}")
    out += cpio[i:]
    return bytes(out)


def main():
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    frag, new, target = sys.argv[1], sys.argv[2], sys.argv[3]
    dst = sys.argv[4] if len(sys.argv) > 4 else frag.replace(".bin", "_new.bin")
    cpio = decode(open(frag, "rb").read())
    out = replace(cpio, target, open(new, "rb").read())
    open(dst, "wb").write(encode(out))
    print(f"写出 {dst}", file=sys.stderr)


if __name__ == "__main__":
    main()
