# 工具

Python 3 + lz4（pip install lz4）。vbrepack.py 是唯一碰 vendor_boot 外层的工具，
其余都在分片内部工作（cpio newc + lz4 legacy）。

## vbrepack.py — 拆/装 vendor_boot

```bash
python3 vbrepack.py --stock vendor_boot_a.img --list
python3 vbrepack.py --stock vendor_boot_a.img --extract recovery --out frag.bin
python3 vbrepack.py --stock vendor_boot_a.img --replace recovery --ramdisk new.bin --out out.img
python3 vbrepack.py --stock vendor_boot_a.img --selftest
```

拆了再装回去逐字节一致（--selftest）。替换时会重排分片表、重算
vendor_ramdisk_size、按页对齐 dtb/table/bootconfig、同步 AVB footer 里的
original_image_size 与 vbmeta_offset。footer 的哈希替换后必然失效，解锁机器照常启动。

--extract 给的是**未解压**的 lz4 legacy 分片，跟 skyward-pack fragment --stock 要的
是同一个东西。

## pull-vintf.py — 把 vendor 的 VINTF 声明抄进 ramdisk

```bash
python3 pull-vintf.py            # 需要设备已 adb 连上、/vendor 可读
```

servicemanager 是 recovery 专用构建，只读 /system/etc/vintf/，/vendor 下的不读。
这个脚本把 /vendor/etc/vintf/manifest/ 下所有文件按 package+version 合并成一份
android.hardware.vendor-services.xml（lapis：68 文件 → 64 〈hal〉 / 88 〈fqname〉），
再用 inject-file.py 放进 ramdisk。放在打包时做，因为 sm 只在启动那一刻读一次清单。

## inject-file.py — 往分片里加文件

```bash
python3 inject-file.py --fragment frag.bin --add /system/etc/vintf/manifest/vendor.xml:vendor.xml --out frag2.bin
python3 inject-file.py --fragment frag.bin --list
```

字节级插入，不重排原有条目。用来放 VINTF 声明、子集化后的字体。

## replace-entry.py — 换分片里任意一个文件

```bash
python3 replace-entry.py frag.bin MiSansVF-subset.ttf skyward/MiSansVF.ttf frag2.bin
```

和 replace-binary.py 一样重排 cpio，只是目标路径由参数给，不写死成 system/bin/recovery。

## subset-font.py — 把完整字体子集化

```bash
python3 subset-font.py <完整 MiSansVF.ttf> <输出字体>
```

完整字体 20 MB，直接进 ramdisk 会把 vendor_boot 撑过分区上限（v16 就是这么卡在
bootlogo 的）。子集版 4 MB 左右。字符表在 tools/font-unicodes.txt，界面加了新符号
要先补进去。脚本跑完会检查 ©（）·—…「」@ 这些符号在不在，缺了直接报错。

## replace-binary.py — 换分片里的单个文件

```bash
python3 replace-binary.py frag.bin target/aarch64-linux-android/release/skyward frag2.bin
```

只换 system/bin/recovery，长度可变（整体重排 cpio，其余条目的 mode/uid/gid/mtime 原样）。
改一行 Rust 重打镜像时用它，比走整条 skyward-pack 快，且不动其他条目。

## 历史遗留

| 脚本 | 现在还要不要 |
|---|---|
| patch-libbinder.py | 不要把原厂 libbinder.so 的 RECO 改成 SYST 了；上游一旦支持配置 binder 标记就该删。应急时仍可用 |
| repack-frag.py | 被 replace-binary.py 取代（前者只能等长替换，所以只适用于 libbinder） |
| collect-device-info.sh | 采设备信息填 device.toml 用，仍然有用 |
| build.sh | 编译三个产物（recovery 服务 / packer / 静态 system-init）。--image 那条路是给有独立 recovery 分区的机型的，lapis 用不上 |

## 注意

改 vendor_boot 会让那个分区的 AVB footer 失配。解锁的机器照常启动，但这属于"解锁才敢用"
的操作。刷之前把原厂 vendor_boot.img 存好。
