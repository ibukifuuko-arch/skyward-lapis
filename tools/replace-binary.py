#!/usr/bin/env python3
"""把单个文件换成另一份内容，写回 recovery 分片（cpio newc + lz4 legacy）。

与 repack-frag.py 的差别：这里换的是 `system/bin/recovery`（Skyward 自己），
长度会变，所以整个 cpio 要重排；其余条目原样拷贝，头字节不改（mode/uid/gid/
mtime 全留着），只改 filesize 字段。

用法：
    python3 replace-binary.py <分片.bin> <新二进制> [输出分片]
"""
import struct
import sys

import lz4.block

BLOCK = 8 * 1024 * 1024
TARGET = "system/bin/recovery"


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
    return bytes(out)


def replace(cpio, new):
    out = bytearray()
    i = 0
    done = False
    while i + 110 <= len(cpio) and cpio[i:i + 6] == b"070701":
        def f(o):
            return int(cpio[i + o:i + o + 8], 16)

        namesize, filesize = f(94), f(54)
        name = cpio[i + 110:i + 110 + namesize - 1].decode("utf8", "replace")
        body = (i + 110 + namesize + 3) & ~3
        if name == TARGET:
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
        raise SystemExit(f"分片里没有 {TARGET}")
    # 末尾的 TRAILER 与可能的填充
    out += cpio[i:]
    return bytes(out)


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    frag, binary = sys.argv[1], sys.argv[2]
    dst = sys.argv[3] if len(sys.argv) > 3 else frag.replace(".bin", "_new.bin")
    cpio = decode(open(frag, "rb").read())
    out = replace(cpio, open(binary, "rb").read())
    open(dst, "wb").write(encode(out))
    print(f"写出 {dst}（{len(out)} 字节 cpio）", file=sys.stderr)


if __name__ == "__main__":
    main()
