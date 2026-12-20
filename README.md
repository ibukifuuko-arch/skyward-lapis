# Skyward for the REDMI Note 15 Pro 5G (lapis)

Skyward is an Android recovery written in Rust by [kirklin](https://github.com/kirklin/skyward).
This repository is how it was brought to the REDMI Note 15 Pro 5G — codename lapis,
MediaTek MT6878 (Dimensity 7400-Ultra). 起手时是 Android 16 / HyperOS
OS3.0.307.0.WPPCNXM，升级到 Android 17 / HyperOS OS4.0.2.0.XPPCNXM 之后两代各留了一份镜像。

The phone has no recovery partition. Its recovery ramdisk is a fragment named recovery
inside vendor_boot (boot image header v4), so Skyward is packed into that fragment and
vendor_boot is flashed instead — the boot chain itself is never touched. **/data
decrypts**: the partition is dm-default-key-encrypted with a key the TEE's key service
unwraps, and the phone's own files read back. Wi-Fi is deliberately left out; on this
platform it is said to need a change to lk, where the boot chain lives.

Everything below is Chinese; the patches and devices/lapis.toml are written in the
upstream's own style and language.

---

## 下载

在真机上验证过的整块 vendor_boot 镜像在 [Releases](https://github.com/ibukifuuko-arch/skyward-lapis/releases/tag/v0.5.2-lapis)，附 SHA256SUMS。

**系统升过级，镜像分成了两份。** HyperOS 3.0（Android 16）和 HyperOS 4.0
（Android 17）的 vendor 分区不一样，混用会让 /data 解不开。选哪份只看手机现在
跑的系统版本，两份功能完全相同，差异和处理办法见 [docs/versions.md](docs/versions.md)。

| 系统 | 文件名 | 壁纸 |
|---|---|---|
| HyperOS 3.0（Android 16） | skyward-v0.5.2-lapis-OS3.0.307.0.WPPCNXM.img | 伊吹风子 |
| HyperOS 4.0（Android 17） | skyward-v0.5.2-lapis-OS4.0.2.0.XPPCNXM.img | 冈崎汐 |

这台是 Virtual A/B（ro.virtual_ab.enabled=true，vendor_boot_a / vendor_boot_b 各一份），
系统这次跑在 a、下次可能在 b，槽位要现读，不能写死：

```
fastboot getvar current-slot
fastboot flash vendor_boot_<a 或 b> skyward-v0.5.2-lapis-OS<系统版本>.img
fastboot reboot recovery
```

OS 后面接的是手机当前系统的版本号：3.0 用 OS3.0.307.0.WPPCNXM，
4.0 用 OS4.0.2.0.XPPCNXM。刷错了版本，系统版本不对、/data 解不开。

- 有没有待合并的 OTA，只有 fastbootd 问得出来：fastboot reboot fastboot，再
  fastboot getvar snapshot-update-status（none / snapshot / merging）。bootloader 里同一个
  变量回空值。真有的话重启会切槽，刷当前槽等于白刷。fastbootd 里也能直接刷 vendor_boot。
- 两个槽都刷只在一个前提下成立：两边的系统版本一样。镜像的 platform 分片是
  原厂的（system/bin/recovery、init.rc），配另一版系统会解不开 /data。
- OTA 切槽之后 Skyward 就不在新槽里了，得重刷。刷之前重新读一次
  ro.build.version.release，确认用的是对应那份镜像。

**不要**刷 recovery，这台机器没有那个分区。回滚要自备**与手机系统同版本**的原厂
vendor_boot.img（3.0 配 OS3.0.307.0.WPPCNXM，4.0 配 OS4.0.2.0.XPPCNXM），发布里不含
原厂镜像。最省事的办法是刷之前先备一份，从当前活动槽 dd 出来：

```
adb shell su -c "dd if=/dev/block/by-name/vendor_boot_b of=/data/local/tmp/stock.img bs=4M"
adb shell su -c "chmod 644 /data/local/tmp/stock.img"
adb pull /data/local/tmp/stock.img
```

## 状态

在真机上跑过，每一项的实际状态如下（首次验证 2026-12-08，之后有更新）：

| 项 | 状态 |
|---|---|
| 启动 / 显示 / 触摸 | 可用。背光走 /sys/class/leds/lcd-backlight，触摸是 Novatek NT38771 |
| /data 解密 | **可用**。dm-default-key + TEE 解出的 key，用户 0 的文件也打开 |
| adb root / MTP / 文件管理 | 可用 |
| 刷包（img 到分区）/ 分区备份与恢复 | 未验证。写分区这条路是通的——开发时一直用 dd 刷 vendor_boot，备份/恢复的页面没有在这台机器上完整走过一遍 |
| 卡刷 zip 包 | 未验证 |
| fastbootd | 可用。fastboot reboot fastboot 进得去，snapshot-update-status 在那边才有值 |
| 格式化 data | 未验证。/metadata 在 recovery 里是只读的，重写 key 那一步会失败 |
| Wi-Fi | 未做，也不打算做 |
| 振动 | **可用**。si_haptic 说内核 force-feedback 接口（/dev/input/event3），点击播芯片预置的 4 号波形 |
| Skyward 自更新 | 不可用。上游写 recovery 分区，这台没有 |
| 锁屏 | 可用。熄屏后点亮先出时间/日期，触摸解锁；电源键照常熄屏 |
| 壁纸 | 可用。/skyward/wallpaper.png |
| 备份校验 | 可用。恢复页点「校验」，把每个分片读回来对 SHA-256，不写任何东西 |
| 增量备份 | 可用。备份时自动比对上一份，摘要相同的分片用硬链接共用，不占额外空间 |

## 这台机器的形状

| 分区 | 情况 |
|---|---|
| recovery | **不存在** |
| boot_a | v4，kernel 16.5 MB，ramdisk 为 0（GKI） |
| init_boot_a | v4，kernel 0，ramdisk 3.5 MB（一阶段 init，不是 recovery） |
| vendor_boot_a | v4，64 MB；分片表两项：platform 29.8 MB + recovery 13.87 MB |
| 分片压缩 | lz4 legacy（02 21 4C 18），不是 lz4 frame |
| rescue | 128 MB，全零 |

两个分片的关系是这次移植的关键：内核按 platform → recovery 的顺序解压，后者覆盖
前者。而**原厂的 system/bin/recovery 在 platform 分片里**，recovery 分片只有
fastbootd 和图片资源。所以装扮时不能只做替换，得允许新增（见 0006 号 patch）。

## 目录

```
devices/lapis.toml     设备配置，注释里写了每个值的来源
docs/lapis.md          移植全过程：七轮启动修复、binder 副本、密钥链、解密
docs/upstream.md       给维护者：哪些改动是通用的、哪些只属于这台机器
patches/upstream/      8 个可以提给上游的 patch，互相独立
patches/local/         7 个只在本机成立的补丁，不要原样提交（原因见目录内 README）
tools/                 vendor_boot 拆包/重打包、ramdisk 注入、VINTF 收集
out/SHA256SUMS         验证过的镜像校验和
```

tools/vbrepack.py 是这套东西的地基：它重排分片表、重算 vendor_ramdisk_size、按页
对齐 dtb 与 table、同步更新 vbmeta 与 AVB footer 里的偏移量，并有 --selftest 做逐字节
自检（在原厂镜像上通过）。

## 复现

前置：解锁 BL、Rust 1.100.0、NDK r29、cargo-ndk、一份原厂 vendor_boot.img。

```bash
git clone https://github.com/kirklin/skyward.git && cd skyward
git apply /path/to/skyward-lapis/patches/upstream/*.patch
cp /path/to/skyward-lapis/devices/lapis.toml devices/

# 1. 编译（recovery 服务 + 打包器 + 静态的 system-init）
bash /path/to/skyward-lapis/tools/build.sh

# 2. 抽出原厂的 recovery 分片
python3 tools/vbrepack.py --stock vendor_boot_a.img --extract recovery --out frag.bin

# 3. 装扮这个分片
target/release/skyward-pack fragment \
  --stock frag.bin \
  --binary target/aarch64-linux-android/release/skyward \
  --system-init target/system-init/aarch64-linux-android/release/system-init \
  --config devices/lapis.toml \
  --font resources/fonts/MiSansVF.ttf \
  --mono resources/fonts/KirkMono-Regular.ttf \
  --mono-license resources/fonts/KirkMono-OFL.txt \
  --out frag_skyward.bin

# 4. 装回 vendor_boot
python3 tools/vbrepack.py --stock vendor_boot_a.img \
  --replace recovery --ramdisk frag_skyward.bin --out vendor_boot_skyward.img

# 5. 刷入当前槽位
fastboot flash vendor_boot_a vendor_boot_skyward.img
fastboot reboot recovery
```

原厂字体 20 MB，必须子集化，否则装扮后的分片放不进 64 MB 的 vendor_boot。

## 已知问题

1. **安装页、备份与恢复没有完整验证**。写分区的底层能力在（dd 刷过很多次），
   但 Skyward 的安装页、备份与恢复流程在这台机器上只跑过一部分，结果不确定。
2. **/metadata 在 recovery 里只读**。读 key 没问题，但「格式化 data」要往
   /metadata/vold/metadata_encryption/ 重写 key，那条路会失败。要做 factory reset
   得先重挂 rw，或让 Skyward 按 formattable 自己走一遍。
3. **不要在 recovery 里连续折腾 USB**。这台机器上，连着跑 adb shell 里会创建 TEE
   会话的命令（比如手动敲 skyward keymint），USB gadget 会消失到 lsusb 都看不见，
   只能长按电源。一次做一件事，做完等它自己稳。
4. 第一次进 recovery 时 keymint 会先崩几次再稳住，那是 tee-supplicant 还没起完成；
   /skyward/run/ 下有每个程序自己的 stderr。

## 与上游的关系

基于 kirklin/skyward 的 **v0.5.2**（2026-12-06）。8 个 patch 是通用的，对现有 23 个
机型也成立；7 个是本机专用的绕法，说明和正确做法都写在 patches/local/README.md。
逐条：见 docs/upstream.md。

## 许可

GPL-3.0-or-later，与上游一致。devices/lapis.toml 与 patches/ 两个目录都是上游代码的
衍生作品。镜像一旦分发，对应源码也要能拿到——就是本仓库加上游那棵树。

## 风险

改 vendor_boot 会让那个分区的 AVB footer 失配。解锁的机器照常启动，但这属于
「解锁才敢用」的操作，且**没有原作者或本仓库的任何担保**。刷之前先把原厂
vendor_boot.img 存好，回滚就是把它刷回去。
