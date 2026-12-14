#!/usr/bin/env python3
"""把上游完整的 MiSansVF.ttf 子集化成 ramdisk 放得下的那一份。

完整字体 20 MB，直接打进 vendor_boot 会把 ramdisk 撑过分区能装的上限（v16 那次
就是：63.5 MB 的 vendor_ramdisk，开机卡在 bootlogo，内核一行日志都没有）。
子集版 4 MB 左右，只留界面真用到的字。

用法：

    python3 subset-font.py <完整字体> <输出字体>

字符表在 tools/font-unicodes.txt（逗号分隔的 U+ 码点），是当前界面用到的那一套。
界面加了新的特殊符号之后，先确认它在这个表里，不在就加进去再跑一遍：

    python3 subset-font.py resources/fonts/MiSansVF.ttf /tmp/MiSansVF-subset.ttf

然后换进 recovery 分片：

    python3 replace-entry.py frag.bin /tmp/MiSansVF-subset.ttf skyward/MiSansVF.ttf frag2.bin

只需要 fonttools（pip install fonttools）。
"""
import pathlib
import subprocess
import sys

UNICODES = pathlib.Path(__file__).with_name("font-unicodes.txt")

# 界面里真用到的几个符号，缺了会显示成空白。漏在字符表外面的话这里会报出来。
MUST_HAVE = "©（）·—…「」@"


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    full, out = sys.argv[1], sys.argv[2]
    unicodes = UNICODES.read_text().strip()
    subprocess.run(
        [
            "pyftsubset", full,
            f"--unicodes={unicodes}",
            "--layout-features=*",
            f"--output-file={out}",
        ],
        check=True,
    )

    from fontTools.ttLib import TTFont

    cmap = TTFont(out).getBestCmap()
    missing = [c for c in MUST_HAVE if ord(c) not in cmap]
    size = pathlib.Path(out).stat().st_size
    print(f"写出 {out}：{size} 字节，{len(cmap)} 个字")
    if missing:
        raise SystemExit(f"缺字：{''.join(missing)}（补进 tools/font-unicodes.txt 再跑）")
    if size > 6 * 1024 * 1024:
        raise SystemExit(f"{size} 字节太肥了，ramdisk 装不下；检查字符表是不是被整段加进去了")


if __name__ == "__main__":
    main()
