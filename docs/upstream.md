# 给维护者：这台机器逼出来的平台差异

写给 `kirklin/skyward` 的维护者。下面按"问题 → 证据 → 改法"排，每条都标了是不是只属于
这台机器。第 6 节是明确不建议收的两个补丁，原因也写了。

现有的 23 个机型全是骁龙、全有独立 recovery 分区。这台 MT6878 一条都不占，所以撞出来的
东西比预想的多。

---

## 1. 没有 recovery 分区，ramdisk 在 vendor_boot 的分片里

`vendor_boot` 是 boot image header **v4**，分片表两项：`platform` 29.8 MB + `recovery`
13.87 MB，lz4 legacy 压缩。`skyward-pack recovery` 的入参是带 AVB footer 的整分区镜像，
这里没有这个文件。

**改法**（`0006-pack-dress-a-vendor-boot-fragment.patch`，171 行）：把"装扮 ramdisk"抽成
`dress_ramdisk()`，新增 `fragment` 子命令，只做 `Ramdisk::decode` → 装扮 → `encode`。
装回 vendor_boot 由仓库里的 `tools/vbrepack.py` 做（重排分片表、重算
`vendor_ramdisk_size`、页对齐、改 AVB footer）。

这一条对上游没有副作用，是纯增量。但它只是半个答案：上层的 `vendor_boot` 拆/装还没有
进 `skyward-pack`，目前靠仓库里的 Python 工具。要做完整，得让 packer 直接吃
`vendor_boot.img`。

## 2. 原厂的 `system/bin/recovery` 在 platform 分片里

`recovery` 分片只有 fastbootd、图片资源和 `init.recovery.*.rc`，646 条目里没有
`system/bin/recovery`。内核按 platform → recovery 顺序解压，后者覆盖前者。

原来 `dress_ramdisk()` 是"在 cpio 里替换"，这里会直接失败。改成"存在即替换、不存在即
新增"之后，放进去的 Skyward 解压时正好覆盖 platform 里的原厂那份。

这一条对骁龙机也成立（两种布局都有），只是没人踩到。

## 3. 没有 odm 分区

super 里列了 `odm_a`，内容并入 `vendor`，`fstab.mt6878` 也不挂它。`keys.rs` 要求
system_ext / vendor / odm 三件齐，缺一个就整条密钥链不做：

```
make out from the phone's partitions how its keys are used: odm_a is not mounted
```

init 在真机上是"有几个读几个"，所以改成一样：缺就跳过，留一行 kmsg。同一条路还有
`relabel.rs`——super 列了 odm 但表里没有它的挂载点，按槽位要求"必须挂载"会失败，改成
"表里没有这个分区就跳过"。

**`0003` 和 `0004`** 两个 patch。随着 odm 并进 vendor 成为惯例，这两条会越来越常见。

## 4. VINTF 清单缺 `<version>`

`description.rs::offering()` 写 `<hal>` 时没有输出 `<version>`。而 servicemanager 把
没有版本的 `<hal>` 整条当作不存在，于是 keymint 被"没人声明的服务"挡在门外。

这是上游的真 bug，跟机型无关。**`0003`** 里一并修了：`Phone::described()` 返回
`Described`（带版本），清单里输出 `<version>`，缺省填 `"1"`。

顺便记一个时间线：运行时往 `/system/etc/vintf/manifest/` 写 `phone.xml` 是无效的。
sm 在 2.79 s 读清单，文件在 3.0 s 才写出来。它只读一次。

## 5. 三个只跟平台有关的

| 现象 | 原因 | patch |
|---|---|---|
| `no backlight device` | 背光在 `/sys/class/leds/lcd-backlight`，没有 `/sys/class/backlight`；`normal_max()` 也只有骁龙的 `panel0-backlight` 有 | `0002` |
| `table does not mount persist` | fstab 路径写死 `/vendor/etc/fstab.qcom` | `0001`（按 `ro.hardware` 拼） |
| keymint 255 退出、三个流全空 | `/dev/tee0` 是 `root:root 0600`（optee 驱动建的），keymint 按原厂 rc 以 system 跑 | 配置里加 `[[owners]]`，**不需改代码** |

`0001` 和 `0002` 都是"多认一种平台"，不动现有行为。`0005`（子进程 stderr 落
`/skyward/run/<程序名>.log`）是调试体验，不是修 bug，但它就是让第 5 条那个"255 退出、
日志全空"变得可读的原因，建议一起收。

---

## 6. 不建议收的两个

### 6.1 `parcel.rs` 把 `HEADER` 改成 `SYST`

这台机器的 `/system/lib64/libbinder.so` 是 **system 副本**，三处常量都是 `SYST`
（反汇编定位：`0x7e874/0x7e87c`、`0x7ecd8/0x7ece0`、`0x7edbc/0x7edd4`）。上游填的
`RECO` 在这里必然 `Mixing copies` 加 `SIGABRT`。

但**硬改成 `SYST` 会把现有 23 个机型全弄坏**——它们的 recovery 副本还在等 `RECO`。
建议的接口是二选一：

- `[device]` 加一个字段（`binder_mark = "syst"`，默认 `reco`），或
- 启动时从实际加载的 `libbinder.so` 里读那 4 个字节（比配置准，但要在设备上扫文件）。

我倾向第一个：改一行配置，不动任何人。有了它，仓库里的 `patch-libbinder.py`
（二进制改原厂库）也可以删掉——那是绕开问题，不是解决问题。

### 6.2 `encryption.rs` 的兜底

这台机的 fstab `data` 行**没有 `metadata_encryption=`**，只有
`keydirectory=/metadata/vold/metadata_encryption` 和 `latemount`。而 key 目录里
`encrypted_key` / `keymaster_key_blob` / `secdiscardable` / `version` 四件齐全，正是
`StoredKey::load()` 认的布局。所以加了兜底：有 `keydirectory` + `latemount` 就按
`aes-xts-plain64` 算整盘加密。

**这会把纯 FBE 设备全部误判**——纯 FBE 的 fstab 里 `keydirectory` 也是常客（FBE 的
keymaster key 就存那儿）。误判的后果比"不解密"更糟：会去建一个 `dm-default-key`，用
FBE 的 key 去解 data，挂不上。

正确的判据是运行期证据：key 目录里**真的存在 `encrypted_key`** 才算整盘加密。这个改动
不大，但需要看一眼 issue #70 的结论再定，所以我没把它写成 PR。

### 6.3 `haptics.rs` 的 ticks 波形

`[haptics]` 的 click 本来就有「播放驱动预置波形」和「合成采样」两条路，ticks 却
写死走合成——而合成的数据布局是高通 `custom_fifo_data` 专属的，别的驱动读不懂
（sih 会把它当成 0 号波形放出来）。0007 给 `[haptics]` 加可选的 `ticks` 波形号：
配了就同样走预置波形，不配行为不变。23 台骁龙机不受影响，但 MTK 这类 sih 驱动的
机器不用再忍受错放的息屏振动。

这个补丁的起因和调研记录在 `docs/lapis.md` 第 9 节。

---

## 7. 我验证到哪一步

- 七个 patch 逐个 `git apply --check` 通过；全部应用后 `cargo check --workspace` 通过
  （干净树上，38 s）。
- 实机：`vendor_boot_a` 刷入后，显示、触摸、adb、MTP、刷包、备份恢复、`/data` 解密
  （dm-default-key + TEE）、振动反馈（si_haptic 预置波形）全部跑通。
- 未做：Wi-Fi（这个平台要动 `lk`，放弃）、格式化 data（`/metadata` 在 recovery 里只读）。

完整的排查过程在 `docs/lapis.md`。
