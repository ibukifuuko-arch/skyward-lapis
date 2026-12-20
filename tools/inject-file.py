#!/usr/bin/env python3
"""往 recovery 分片的 cpio 里放文件，再压回 lz4 legacy。

分片格式与 repack-frag.py 相同：魔数 0x184C2102 + 每 8 MiB 一块
（4 字节小端压缩长度 + 数据），解开是 newc 格式的 cpio。

做法是**字节级**的：新增文件就在排序位置上插一段新条目，替换只允许等长覆盖。
原有条目一个字节都不碰，所以不会碰坏硬链接（nlink/ino 成对）之类的细节。

用法：
    # 放一个文件
    python3 inject-file.py --fragment frag.bin \
        --add /system/etc/vintf/manifest/phone.xml:./phone.xml --out frag_new.bin

    # 只看里面有什么
    python3 inject-file.py --fragment frag.bin --list

只需要 lz4（`pip install lz4`）。
"""
import argparse
import struct
import sys

import lz4.block

BLOCK = 8 * 1024 * 1024
MAGIC = 0x184C2102
TRAILER = "TRAILER!!!"


def decode(frag):
    assert struct.unpack("<I", frag[:4])[0] == MAGIC, "不是 lz4 legacy 分片"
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
    out = bytearray(struct.pack("<I", MAGIC))
    for k in range(0, len(cpio), BLOCK):
        comp = lz4.block.compress(bytes(cpio[k:k + BLOCK]), mode="high_compression", store_size=False)
        out += struct.pack("<I", len(comp)) + comp
    return out


def scan(cpio):
    """[(name, start, data_off, filesize, mode)]，按 cpio 里的先后。"""
    out, i = [], 0
    while i + 110 <= len(cpio) and cpio[i:i + 6] == b"070701":
        def f(o):
            return int(cpio[i + o:i + o + 8], 16)

        mode = f(14)
        filesize, namesize = f(54), f(94)
        name = cpio[i + 110:i + 110 + namesize - 1].decode("utf8", "replace")
        off = (i + 110 + namesize + 3) & ~3
        if name == TRAILER:
            break
        out.append((name, i, off, filesize, mode))
        i = (off + filesize + 3) & ~3
    return out, i


def entry(name, mode, data):
    raw = name.encode() + b"\0"
    header = b"070701" + b"".join(
        b"%08X" % v for v in (0o12345, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(raw), 0)
    )
    assert len(header) == 110
    body = header + raw
    body += b"\0" * ((-len(body)) % 4)
    body += data
    body += b"\0" * ((-len(body)) % 4)
    return body


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--fragment", required=True)
    p.add_argument("--add", action="append", default=[], metavar="路径:本地文件")
    p.add_argument("--out")
    p.add_argument("--list", action="store_true")
    a = p.parse_args()

    cpio = decode(open(a.fragment, "rb").read())
    items, trailer_at = scan(cpio)

    if a.list:
        for name, _, _, size, mode in items:
            print(f"{mode:07o} {size:>9} {name}")
        print(f"{len(items)} 条，TRAILER 在 {trailer_at}")
        return

    if not a.add:
        raise SystemExit("没有 --add 也没有 --list")
    if not a.out:
        raise SystemExit("要写到哪里：--out")

    for spec in a.add:
        inside, _, outside = spec.partition(":")
        if not outside:
            raise SystemExit(f"--add 要写成 路径:本地文件，收到 {spec!r}")
        inside = inside.lstrip("/")
        data = open(outside, "rb").read()
        for name, start, off, size, mode in items:
            if name == inside:
                if len(data) != size:
                    raise SystemExit(f"{inside} 已在里面且大小不同（{size} vs {len(data)}），只能等长覆盖")
                cpio[off:off + size] = data
                print(f"覆盖 {inside}（{len(data)} 字节）")
                break
        else:
            # 放在同一个目录里已经有的条目之后：cpio 要父目录先出现，
            # 解包时才能把文件落进去。按名字排序会插到别的目录中间。
            parent = inside.rsplit("/", 1)[0] if "/" in inside else ""
            prefix = parent + "/" if parent else ""
            at = None
            for name, start, _, _, _ in items:
                if name.startswith(prefix) and name != parent:
                    at = start
            if at is None:
                at = trailer_at
                for name, start, _, _, _ in items:
                    if name > inside:
                        at = start
                        break
            body = entry(inside, 0o100644, data)
            cpio[at:at] = body
            items, trailer_at = scan(cpio)
            print(f"新增 {inside}（{len(data)} 字节，条目 {len(body)} 字节）")

    packed = encode(cpio)
    open(a.out, "wb").write(packed)
    print(f"写出 {a.out}（{len(packed)} 字节）")


if __name__ == "__main__":
    sys.exit(main())
