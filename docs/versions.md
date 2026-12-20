# 两个系统版本，两份镜像

这台机器（lapis / REDMI Note 15 Pro 5G / MT6878）升级过系统，前后两代
vendor 分区的内容不一样，所以 Skyward 的镜像也跟着分成了两份。

**选哪份只看一件事：手机现在跑的是哪个系统。**

| 系统 | 镜像 | 壁纸 | sha256 |
|---|---|---|---|
| HyperOS 3.0（Android 16） | skyward-v0.5.2-lapis-OS3.0.307.0.WPPCNXM.img | 伊吹风子 | a460dff9c3742ddedef9c6ce09ec6612c25cdabfe9562dbde42d4a08ce36f0aa |
| HyperOS 4.0（Android 17） | skyward-v0.5.2-lapis-OS4.0.2.0.XPPCNXM.img | 冈崎汐 | f240f61e9c9bde5fdb5ebb0f83d598d2dba419219c9e6ca9b3c8e0bef1f96e91 |

两份都是 67,108,864 字节，都含全部功能（壁纸、锁屏、卡片半透明、Root
模块管理、备份校验、增量复用）。功能上没有取舍，区别只在底部 vendor 的差异。

壁纸是两位《CLANNAD》的角色，一眼就能分清自己在哪个系统上：3.0 是伊吹风子
（暖米色，提海星），4.0 是冈崎汐（蓝白水手服，白色帽子和蓝菱形）。两张
构图出自同一套模板，人物都在菜单卡片区域，上方留白给标题和搜索框。

## 两份为什么不能通用

recovery 分片里的东西是照着当时那份 vendor 分区配的。系统换代时这几处变了：

### HyperOS 4.0（Android 17）相对 3.0 的变化

- VINTF 清单：66 个文件（3.0 是 68）。去掉了
  vendor.mediatek.hardware.mbrain，新增 vendor.xiaomi.hardware.uniperf。
  合成后仍是 64 个 hal / 88 条声明 / 11,644 字节——体积一样，内容不同。
- 模块名：原来的 miev 改成了 mi_mem_engine。
  另外 nt38771 多了一个依赖 xiaomi_touch_common，不一起加载触摸不出来。
- fstab：/data 那行多了 latemount 和 checkpoint=fs。
- 内核 binder 标记：recovery 分片里那份 libbinder.so 仍是 RECO 版，
  尺寸和 3.0 一模一样（859,064 字节），照旧要打 SYST 补丁。
- keymint 仍是 AIDL v3，gatekeeper 仍是 v1，TEE 节点和 tee-supplicant
  路径都没动。

把 3.0 的镜像刷到 4.0 上，大概率能进界面但 /data 解不开——清单里少了
uniperf 不至于致命，模块名对不上会让触摸和振动失效，而 keymint 那条链
一旦断，data partition stays closed。反过来同理。

## 怎么确认自己该用哪份

在正常系统里：

```bash
adb shell getprop ro.build.version.release
```

16 用 hyperos3，17 用 hyperos4。

槽位也要看一眼，OTA 会换槽：

```bash
adb shell getprop ro.boot.slot_suffix
```

镜像要刷进**当前活动槽**的 vendor_boot。比如输出 _b 就刷
vendor_boot_b，不要刷成 _a。

## 从对应系统重做一份

前提：手上有一份当前系统的原厂 vendor_boot。最稳的是直接从手机活动槽
dd 出来，这样底下的 platform 分片一定和系统对得上。

```bash
# 1. 取当前槽的 vendor_boot（按实际槽位改 _b / _a）
adb shell su -c "dd if=/dev/block/by-name/vendor_boot_b of=/data/local/tmp/vb.img bs=4M"
adb shell su -c "chmod 644 /data/local/tmp/vb.img"
adb pull /data/local/tmp/vb.img ./vendor_boot_stock.img

# 2. 抽出原厂的 recovery 分片
python3 tools/vbrepack.py --stock vendor_boot_stock.img \
  --extract recovery --out frag_stock.bin

# 3. 抄 vendor 的 HAL 声明（清单要跟着系统走）
python3 tools/pull-vintf.py          # 写出 /tmp/vintf/vendor-services.xml

# 4. 装扮分片（编译产物和字体见 README）
target/release/skyward-pack fragment \
  --stock frag_stock.bin \
  --binary target/aarch64-linux-android/release/skyward \
  --system-init target/system-init/aarch64-linux-android/release/system-init \
  --config devices/lapis.toml \
  --font resources/fonts/MiSansVF.ttf \
  --mono resources/fonts/KirkMono-Regular.ttf \
  --mono-license resources/fonts/KirkMono-OFL.txt \
  --out frag_skyward.bin

# 5. 放进 VINTF 清单和壁纸
python3 tools/inject-file.py --fragment frag_skyward.bin \
  --add /system/etc/vintf/manifest/android.hardware.vendor-services-service.example.xml:/tmp/vintf/vendor-services.xml \
  --add /skyward/wallpaper.png:./wallpaper.png \
  --out frag_skyward_2.bin

# 6. 换掉 libbinder（换成打过 SYST 的那份）
python3 tools/patch-libbinder.py <原厂的 system/lib64/libbinder.so> \
  --out libbinder_syst.so
python3 tools/repack-frag.py frag_skyward_2.bin libbinder_syst.so frag_skyward_3.bin

# 7. 装回 vendor_boot
python3 tools/vbrepack.py --stock vendor_boot_stock.img \
  --replace recovery --ramdisk frag_skyward_3.bin \
  --out vendor_boot_skyward.img
```

**第 4、5 步的顺序不能换**，也不能把壁纸和清单塞进第 6 步一起做——
inject-file.py 在加入新条目时要保证父目录先出现，而 repack-frag.py 是
按字节替换 libbinder，两者混着用会让新增文件的父目录顺序乱掉。

## 刷之前一定要先验内容

镜像做完别直接刷。先解开分片、逐条走一遍 cpio，确认这几样都在且字节数对：

- system/lib64/libbinder.so —— 0x7e874 处应是 816a8a52（SYST）
- system/etc/vintf/manifest/android.hardware.vendor-services-service.example.xml —— 11,644
- skyward/MiSansVF.ttf —— 4,083,812（子集版，不是 20MB 全量）
- skyward/KirkMono-Regular.ttf —— 270,456
- skyward/KirkMono-OFL.txt —— 4,483
- skyward/wallpaper.png —— 875,477，且条目要排在同目录的 skyward 之后
- skyward/device.toml —— 不能含 post_boot

条目总数应为 662。少一个都会出问题，最典型的是缺 vendor-services.xml
导致 /data 解不开、缺 KirkMono 导致界面起不来。

## 刷入

```bash
adb push vendor_boot_skyward.img /data/local/tmp/v.img
adb shell su -c "sha256sum /data/local/tmp/v.img"     # 和本地对
adb shell su -c "dd if=/data/local/tmp/v.img of=/dev/block/by-name/vendor_boot_b bs=4M conv=fsync"
adb shell su -c "dd if=/dev/block/by-name/vendor_boot_b bs=4M count=16 2>/dev/null | sha256sum"
adb reboot recovery
```

刷完回读一次，哈希和本地一致再重启。

## 回滚

动手之前先把自己的原厂 vendor_boot 备一份，从当前活动槽 dd 出来：

```bash
adb shell su -c "dd if=/dev/block/by-name/vendor_boot_b of=/data/local/tmp/stock.img bs=4M"
adb shell su -c "chmod 644 /data/local/tmp/stock.img"
adb pull /data/local/tmp/stock.img
```

出问题时刷回去：

```bash
fastboot flash vendor_boot_<a 或 b> <原厂 vendor_boot.img>
```

备份必须来自**与手机当前系统同版本**的槽。3.0 的原厂镜像刷到 4.0 上起不来，
反过来也一样——分片布局和 platform 里的内容都跟着系统变。
