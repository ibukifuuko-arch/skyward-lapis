#!/usr/bin/env python3
"""
重建 Android vendor_boot v4 镜像，替换其中名为 recovery 的分片（ramdisk）。

用途：recovery-as-boot 机型（无独立 recovery 分区，recovery ramdisk 藏在
vendor_boot 的分片表里）无法用 `fastboot flash recovery`，只能改 vendor_boot。

  # 只看结构
  python3 vbrepack.py --stock vendor_boot_a.img --list

  # 抽出 recovery 分片（lz4 legacy 压缩的 cpio）
  python3 vbrepack.py --stock vendor_boot_a.img --extract recovery --out frag.bin

  # 用新 ramdisk 替换，重建镜像（其余分片/dtb/bootconfig 原样保留）
  python3 vbrepack.py --stock vendor_boot_a.img --replace recovery \
      --ramdisk new_frag.bin --out vendor_boot_new.img

  # 自检：不替换时重建结果应与原镜像逐字节一致
  python3 vbrepack.py --stock vendor_boot_a.img --selftest

注意：重建后 AVB footer 原样保留，其哈希已失效。解锁 BL 的机器通常仍可启动，
但这是"已解锁才敢用"的操作，务必先整分区备份。
"""
import argparse, hashlib, struct, sys

PAGE = 4096
FT_MAGIC = b"AVBf"
FOOTER = 64


def align(x, p=PAGE):
    return (x + p - 1) // p * p


class VendorBoot:
    def __init__(self, data: bytes):
        if data[:8] != b"VNDRBOOT":
            raise SystemExit("不是 vendor_boot 镜像（magic 不符）")
        self.raw = data
        self.ver = struct.unpack_from("<I", data, 8)[0]
        self.page = struct.unpack_from("<I", data, 12)[0]
        self.ramdisk_size = struct.unpack_from("<I", data, 24)[0]
        self.header_size = struct.unpack_from("<I", data, 2096)[0]
        self.dtb_size = struct.unpack_from("<I", data, 2100)[0]
        self.tbl_size, self.tbl_num, self.tbl_entry = struct.unpack_from("<III", data, 2112)
        self.bootconfig_size = struct.unpack_from("<I", data, 2124)[0]
        if self.ver < 4:
            raise SystemExit(f"仅支持 header v4（此镜像 v{self.ver}）")

        p = self.page
        self.off_ramdisk = align(self.header_size, p)
        self.off_dtb = align(self.off_ramdisk + self.ramdisk_size, p)
        self.off_table = align(self.off_dtb + self.dtb_size, p)
        self.off_bootconfig = align(self.off_table + self.tbl_size, p)
        self.content_end = self.off_bootconfig + self.bootconfig_size

        self.ramdisk = data[self.off_ramdisk:self.off_ramdisk + self.ramdisk_size]
        self.dtb = data[self.off_dtb:self.off_dtb + self.dtb_size]
        self.table = data[self.off_table:self.off_table + self.tbl_size]
        self.bootconfig = data[self.off_bootconfig:self.off_bootconfig + self.bootconfig_size]
        # AVB footer：magic 在最后 64 字节的开头，多字节字段为大端
        if data[-FOOTER:-FOOTER + 4] == FT_MAGIC:
            self.footer = data[-FOOTER:]
            self.orig_size, = struct.unpack_from(">Q", self.footer, 12)
            vb_off, = struct.unpack_from(">Q", self.footer, 20)
            vb_size, = struct.unpack_from(">Q", self.footer, 28)
            self.vbmeta = data[vb_off:vb_off + vb_size]
        else:
            self.footer, self.vbmeta = b"", b""
        self.partition_size = len(data)

    def entries(self):
        out = []
        for k in range(self.tbl_num):
            e = self.table[k * self.tbl_entry:(k + 1) * self.tbl_entry]
            size, off, typ = struct.unpack_from("<III", e, 0)
            name = e[12:44].split(b"\x00")[0].decode(errors="replace")
            out.append({"idx": k, "name": name, "type": typ, "size": size, "offset": off, "raw": e})
        return out

    def fragment(self, name):
        for e in self.entries():
            if e["name"] == name:
                return self.ramdisk[e["offset"]:e["offset"] + e["size"]]
        raise SystemExit(f"没有名为 {name} 的分片；现有：{[e['name'] for e in self.entries()]}")

    def rebuild(self, replacements: dict) -> bytes:
        """replacements: {分片名: 新字节}；未列出的分片原样保留。"""
        pieces, new_entries, cursor = [], [], 0
        for e in self.entries():
            data = replacements.get(e["name"], self.ramdisk[e["offset"]:e["offset"] + e["size"]])
            new = bytearray(e["raw"])
            struct.pack_into("<II", new, 0, len(data), cursor)
            new_entries.append(bytes(new))
            pieces.append(data)
            cursor += len(data)

        new_ramdisk = b"".join(pieces)
        new_table = b"".join(new_entries)
        if len(new_table) != self.tbl_size:
            raise SystemExit("分片数量变化会改变表大小，本工具只做原位替换")

        header = bytearray(self.raw[:self.header_size])
        struct.pack_into("<I", header, 24, len(new_ramdisk))
        # dtb 与 bootconfig 偏移在 v4 头部里没有显式字段，由顺序决定，无需改

        out = bytearray()
        out += bytes(header)
        out += b"\x00" * (self.off_ramdisk - len(out))
        out += new_ramdisk
        out += b"\x00" * (align(len(out), self.page) - len(out))
        out += self.dtb
        out += b"\x00" * (align(len(out), self.page) - len(out))
        out += new_table
        out += b"\x00" * (align(len(out), self.page) - len(out))
        out += self.bootconfig

        # vbmeta 紧跟内容之后、按页对齐；footer 在分区末尾
        vm_off = align(len(out), self.page)
        out += b"\x00" * (vm_off - len(out))
        out += self.vbmeta

        body_len = self.partition_size - (FOOTER if self.footer else 0)
        if len(out) > body_len:
            raise SystemExit(f"新内容 {len(out)} 超过可用空间 {body_len}，分片太大"
                             f"（可用 {body_len - vm_off - len(self.vbmeta)} 字节的 ramdisk 增长空间）")
        out += b"\x00" * (body_len - len(out))
        if self.footer:
            f = bytearray(self.footer)
            struct.pack_into(">Q", f, 12, vm_off)   # original_image_size
            struct.pack_into(">Q", f, 20, vm_off)   # vbmeta_offset
            out += bytes(f)
        return bytes(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stock", required=True)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--extract")
    ap.add_argument("--replace")
    ap.add_argument("--ramdisk")
    ap.add_argument("--out")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    data = open(a.stock, "rb").read()
    vb = VendorBoot(data)
    print(f"vendor_boot v{vb.ver} page={vb.page} 分区 {vb.partition_size} 字节")
    print(f"  header={vb.header_size} ramdisk={vb.ramdisk_size} dtb={vb.dtb_size} "
          f"table={vb.tbl_size} bootconfig={vb.bootconfig_size} footer={'有' if vb.footer else '无'}")
    for e in vb.entries():
        print(f"  #{e['idx']} {e['name'] or '(platform)':<10} type={e['type']} size={e['size']} off={e['offset']}")

    if a.list:
        return
    if a.extract:
        frag = vb.fragment(a.extract)
        out = a.out or f"{a.extract}.bin"
        open(out, "wb").write(frag)
        print(f"写出 {out}（{len(frag)} 字节，头部 {frag[:8].hex()}）")
        return
    if a.selftest:
        rebuilt = vb.rebuild({})
        same = rebuilt == data
        print("自检：逐字节一致" if same else "自检失败：重建结果与原镜像不同")
        if not same:
            for i in range(min(len(rebuilt), len(data))):
                if rebuilt[i] != data[i]:
                    print(f"  首个差异 @ {i}: {data[i]:02x} -> {rebuilt[i]:02x}")
                    break
        sys.exit(0 if same else 1)
    if a.replace:
        if not a.ramdisk or not a.out:
            raise SystemExit("--replace 需要 --ramdisk 和 --out")
        new = open(a.ramdisk, "rb").read()
        rebuilt = vb.rebuild({a.replace: new})
        open(a.out, "wb").write(rebuilt)
        print(f"写出 {a.out}（{len(rebuilt)} 字节，sha256={hashlib.sha256(rebuilt).hexdigest()[:16]}…）")
        return
    print("没有指定操作，见 --help")


if __name__ == "__main__":
    main()
