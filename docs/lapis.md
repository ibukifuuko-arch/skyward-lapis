# `lapis` 移植记录

记的是 2026-12-08 这一天的实机过程：从"这台机器连 recovery 分区都没有"到 `/data` 打开，
中间每一版失败的原因。所有结论都有真机日志或反汇编依据，推断的地方会写明是推断。

底包：HyperOS `OS3.0.307.0.WPPCNXM`（Android 16），`ro.board.platform=mt6878`，
A/B，当前槽 `_a`。已解锁 BL，原有 KernelSU 提供 root。

---

## 1. 机器的形状

```
/dev/block/by-name/
  boot_a  boot_b          bootimg v4, kernel 16.5 MB, ramdisk 0     GKI
  init_boot_a  init_boot_b  v4, kernel 0, ramdisk 3.5 MB            一阶段 init
  vendor_boot_a  vendor_boot_b  v4, 64 MB, 分片表 2 项
  rescue(128 MB, 全零)  dtbo  vbmeta  super  userdata  metadata  persist ...
  —— 没有 recovery
```

`vendor_boot_a` 里：

```
分片 0  platform   29.8 MB
分片 1  recovery   13.87 MB   13870220 字节，解压 21942016，646 条目
```

压缩是 **lz4 legacy**，magic `02 21 4C 18`。不是 lz4 frame（`04 22 4D 18`），
所以 `lz4` 命令行直接解不动，得按 legacy 的块头自己拼。

> 上游的 `skyward-pack` 只吃「带 AVB footer 的整分区镜像」，也就是 `recovery.img`。
> 这台机器没有这个文件，也没有这个分区。

## 2. 路径：改 vendor_boot 的 recovery 分片

正常开机时 bootloader 走 `platform` 分片，不进 `recovery` 分片。所以把 Skyward 装进
`recovery` 分片，**开机链完全没碰**——这比动 `boot` 或 `init_boot` 安全得多，也比
"没有 recovery 分区就放弃"要合理。

为此写了 `tools/vbrepack.py`，它做四件事：

1. 重排分片表（`vendor_ramdisk_table_entry_v4`：每项 108 字节）
2. 重算 `vendor_ramdisk_size`（= 所有分片长度之和，页对齐）
3. 按 4096 对齐 dtb、table、bootconfig
4. 改 AVB footer（大端，`original_image_size` 与 `vbmeta_offset` 必须相等）

`--selftest` 在原厂镜像上拆了再装回去，逐字节比对通过——这是后面所有版本能刷得进去的
前提。footer 的哈希在替换后必然失效，解锁机器照常启动，和 Magisk 改 boot 同理。

## 3. 一个没预料到的坑：原厂 recovery 在 platform 里

`dress_ramdisk()` 原本的逻辑是"在 cpio 里替换 `system/bin/recovery`"。跑第一次就发现
`recovery` 分片里**根本没有这个文件**——646 条目只有 fastbootd、图片资源和
`init.recovery.*.rc`；真正的 `system/bin/recovery` 和 init、adbd、整套库都在 `platform`
分片里。

内核解压是两个分片叠加（先 platform，后 recovery，后者覆盖前者）。所以正确做法是
**新增**一条 `system/bin/recovery` 到 recovery 分片里，它解压时正好覆盖 platform 里
那份原厂的。

于是 `dress_ramdisk()` 改成"存在即替换，不存在即新增"。这对上游骁龙机也成立（它们两种
布局都有），只是从来没人踩到。

## 4. 启动链：五轮

每一版只改一处，刷完等它自己起，不手动重启 servicemanager。

| 版本 | 界面/日志上的话 | 原因 | 改法 |
|---|---|---|---|
| v1 | `no backlight device` | MTK 的面板背光在 `/sys/class/leds/lcd-backlight`，不在 `/sys/class/backlight` | `ui.rs` 找不到 class 节点时回退 leds |
| v2 | `table does not mount persist` | fstab 路径写死 `/vendor/etc/fstab.qcom`，这台是 `fstab.mt6878` | 按 `ro.hardware` 拼 `/vendor/etc/fstab.{hw}` |
| v3 | 触摸"没加载" | 误判。`head` 截断了 fd 列表 | （无代码改动） |
| v4 | `no account named secure_element` | 抄了骁龙机的服务表，这台没这个账号 | 服务改 root，去掉 `ready_property` |
| v5 | `libhardware.so not found` | 库搜索路径缺 VNDK | `[libraries]` 补 `/apex/com.android.vndk.v34/lib64`，且**系统路径在前** |
| v6 | keymint `SIGABRT` | binder 副本标记不一致（下面单说） | v6 先注释掉密钥服务，留作稳定回滚版 |
| v7 | `Mixing copies` 消失，但 `TEEC ... oresult=0x4` | TEE 里找不到 key，因为 `/data` 还没解——**以为是循环依赖，其实是误判** | 见第 7 节 |

v5 那条值得展开：`[libraries]` 的顺序必须是

```
/mnt/system/system/lib64
/mnt/system/system/lib64/bootstrap
/apex/com.android.vndk.v34/lib64
/vendor/lib64
```

系统在前。反过来会让 `libbinder_ndk.so` 缺 `get_trace_enabled_tags`——它要的是系统那份
`liblog`，vendor 那份没有这个符号。

## 5. binder 副本：那个魔数

AOSP 的 libbinder 在每次调用的头 4 字节里写一个标记，用来分辨手机上的几份副本：

| 标记 | 值 | 谁写 |
|---|---|---|
| `RECO` | `0x5245434F` | recovery 副本 |
| `VNDR` | `0x564E4452` | vendor 副本 |
| `SYST` | `0x53595354` | system 副本 |

`enforceInterface` 会严格比对，不一致就是 `Mixing copies of libbinder` 加 `SIGABRT`。
Skyward 的 binder 协议是 Rust 重写的，头部的标记得自己填，上游填的是 `RECO`。

这台机器给的报错一路走过三态：

```
Expecting header 0x5245434f but found 0x564e4452     # 对方是 vendor 副本
Expecting header 0x564e4452 but found 0x53595354     # 改成 VNDR 后，对方是 system 副本
```

三种都对不上，说明 **`/system/bin/recovery` 不是用 recovery 副本的 libbinder 编的**。
反汇编确认：原厂 `system/lib64/libbinder.so` 里三处常量都不是 `RECO`——

```
0x7e874 / 0x7e87c
0x7ecd8 / 0x7ece0
0x7edbc / 0x7edd4
```

两两成对，一个是写入值、一个是比对值，取出来的字面量是 `SYST`。也就是说小米这颗
MTK 的 recovery 是拿普通 system 库编的，跟 AOSP 的 recovery 构建不一样。

v7 把 `skyward-binder/src/parcel.rs` 的 `HEADER` 改成 `SYST`，`Mixing copies` 从此
不再出现。

> **这个改法不能进上游**。它只对"ramdisk 里塞的是 system 库"的机器成立，现有 23 个
> 骁龙机型的 recovery 副本还在等 `RECO`，硬改会把它们全弄坏。正确做法是给
> `device.toml` 加一个字段（默认 `RECO`），或者从实际加载的库里去读那 4 个字节。
> 见 `patches/local/README.md`。

## 6. 密钥链：三个分区、一份清单、一个权限

`/data` 打开之前，`keymint` 必须先常驻。这一段花了 v8 到 v14，其中 v8~v10 全是误判。

### 6.1 真正的起点：缺一个分区就整链不做

v7 之后以为 TEE 的问题是"密钥在 data 里、data 又要密钥"的循环依赖。不对。v11 的日志
给了真正的第一句话：

```
make out from the phone's partitions how its keys are used: odm_a is not mounted
```

上游 `keys.rs` 会把已装系统的 `system_ext` / `vendor` / `odm` 三个分区的 init 脚本和
VINTF 描述读一遍，自己推出：谁提供 `IKeyMintDevice`、谁提供 `IGatekeeper`、各自的库
目录、`ready` 条件、还要额外注册什么、按什么顺序起。**三个分区缺一个就直接放弃整条链**。

这台机器没有 `odm` 分区——super 里列了 `odm_a`，内容并入 `vendor`，fstab 也不挂它。
init 在真机上的行为是"有几个读几个"，所以改成一样：缺就跳过，并留一行 kmsg。

### 6.2 VINTF：清单在 servicemanager 启动时就定了

跳过 odm 之后，下一个报错是

```
Could not find android.hardware.security.keymint.IKeyMintDevice/default in the VINTF manifest
```

于是补 `<version>`。这一步暴露了两件事：

1. 上游 `description.rs` 写 `<hal>` 时**没有输出 `<version>`**。而 servicemanager 读
   清单时，`<version>` 是必填——没有版本的 `<hal>` 整条被当作不存在。这是上游的真 bug，
   不是这台机器的问题。
2. 运行时往 `/system/etc/vintf/manifest/` 写 `phone.xml` 没用。时间线是：sm 在 **2.79 s**
   读清单，`phone.xml` 在 **3.0 s** 才被写出来。它只读一次。

所以 v13 改成**打包时**就把 vendor 的声明塞进 ramdisk：`tools/pull-vintf.py` 抄
`/vendor/etc/vintf/manifest/` 下 68 个文件，按 package+version 合并成
64 个 `<hal>` / 88 个 `<fqname>`，输出一个 `android.hardware.vendor-services.xml`。
sm 第一次启动就能看见。

### 6.3 权限：`/dev/tee0` 是 0600 root

v13 之后声明可见了，`keymint` 仍然每秒退出一次，`exit status: 255`，三个流全是空的。
手动在 adb shell 里跑，它活了整整 6 秒——说明不是库、不是清单、不是库路径，是**身份**。

```
$ ls -l /dev/tee0 /dev/teepriv0
crw------- 1 root root 497, 0  /dev/tee0
crw------- 1 root root 497, 16 /dev/teepriv0
```

optee 驱动建节点时给的是 `root:root 0600`，而 `keymint` 按原厂 rc 是**以 system 身份**
跑的。打不开 TEE 就 `return -1`，一个字节都不打。

`tee-supplicant` 是 root，所以看起来"supplicant 好好的，就 keymint 崩"。v14 在
`lapis.toml` 里加：

```toml
[[owners]]
user = "system"
group = "system"
mode = 0o660
paths = ["/dev/tee0", "/dev/teepriv0"]
```

三个服务（`keymint` system、`tee-supplicant` root、`gatekeeper` system）从此常驻，
`ended: exit status` 计数为 0。

> 顺带一个调试教训：上游 `services.rs` 把子进程的 stderr 全丢进 `Stdio::null()`，
> 所以"255 退出、三个流全空"。改成落 `/skyward/run/<程序名>.log` 之后，第一句话
> 就读出来了。

## 7. `/data`：errno 22

v14 之后解密流程能走了，界面停在一句没写完的话上：

```
mount /dev/block/by-name/userdata on /data as f2fs ...
```

真实格式是 `mount <设备> on /data as f2fs with <选项>: <errno>`，这里是 **22 (EINVAL)**。
22 很有误导性——既可能是选项不认，也可能是超级块读不出来。

排掉两个"看起来很像"的：

| 怀疑 | 一查就否 |
|---|---|
| f2fs 是模块、recovery 没加载 | `/proc/filesystems` 里**有** f2fs；而且模块缺失时 `mount(2)` 返回 `ENODEV`(19)，不是 22 |
| 选项里有 f2fs 不认的新词（`atgc`、`gc_merge`、`age_extent_cache`） | 原厂 fstab 就是这些词，原厂内核认 |

直接只读试挂，看内核为什么拒绝：

```
$ mount -t f2fs -o ro,norecovery /dev/block/by-name/userdata /mnt/t
F2FS-fs (sdc92): Magic Mismatch, valid(0xf2f52010) - read(0x64557bd7)
F2FS-fs (sdc92): Can't find valid F2FS filesystem in 1th superblock
F2FS-fs (sdc92): Magic Mismatch, valid(0xf2f52010) - read(0xa4ed4f9d)
F2FS-fs (sdc92): Can't find valid F2FS filesystem in 2th superblock
mount: '/dev/block/by-name/userdata'->'/mnt/t': Invalid argument
```

**分区里是密文**。`userdata` 由 `dm-default-key` 整盘加密，明文 f2fs 在 dm 下面。

### 7.1 为什么 Skyward 没去解密

`/vendor/etc/fstab.mt6878` 的 data 行：

```
/dev/block/by-name/userdata /data f2fs gc_merge,atgc,age_extent_cache,...,inlinecrypt
  wait,check,formattable,quota,latemount,resize,reservedsize=128m,checkpoint=fs,
  fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized,
  keydirectory=/metadata/vold/metadata_encryption,fsverity
```

**没有 `metadata_encryption=`**。上游 `encryption::whole()` 只认这一个字段，看不到就
当"这机器不加密"，于是把裸分区直接交给 `mount()`。

但这台机器的 key 目录明明白白：

| 文件 | 大小 | 是什么 |
|---|---|---|
| `encrypted_key` | 92 | 64 字节 XTS key + 12 nonce + 16 tag |
| `keymaster_key_blob` | 219 | 硬件包的 key |
| `secdiscardable` | 16384 | |
| `version` | 1 | |

这四个文件名和上游 `StoredKey::load()` 找的**一模一样**。能力是有的，只是没被告知要解。
MTK 这一代把整盘加密交给 vold，fstab 里只留 key 目录和 `latemount`。

### 7.2 结果

v15 在 `whole()` 末尾加兜底：没有 `metadata_encryption`、但同时有 `keydirectory` 和
`latemount` 的，按 `aes-256-xts`（dm 名 `aes-xts-plain64`）算整盘加密，key 解出后以
明文交给 `dm-default-key`。fstab 没有 `wrappedkey_v0`，所以不走 ephemeral storage key。

```
skyward: the check of /dev/block/dm-10 ended with 0
skyward: /dev/block/dm-10 holds f2fs at /data
skyward: the users whose own files are still closed: [0]
skyward: the users whose own files are still closed: []      ← 22.6 s，FBE 也开了
```

```
/dev/block/dm-10 236050400 119814768 116235632  51% /data
$ ls /data/media/0
202609涵酱的ZL2键位.json
AddedSeriesHome By 愛君の名は 7.0.0ENH.apk
...
```

`/data` 从 Closed 走到 Open，用户 0 的文件也开了。

> 这个兜底**不能原样提交**：纯 FBE 设备的 fstab 里也常有 `keydirectory`（那是 FBE 的
> keymaster key 存放处），按"有 keydirectory + latemount 就是整盘加密"会全部误判，
> 反而挂不上。得加运行期证据——比如 key 目录里真的存在 `encrypted_key` 才算。上游
> issue #70 正好在讨论未加密 data 被误判，那个 PR 要写仔细。

## 8. 遗留

1. `/metadata` 在 recovery 里是 `ro`。读 key 够用，写 key 不够（格式化 data）。
2. USB gadget 在这个平台很脆：连着跑会创建 TEE 会话的 adb 命令，gadget 会消失到
   `lsusb` 都看不见。规律是"别在 recovery 里连续折腾 USB"。
3. `devices/lapis.toml` 里 `corner_radius = 0`。真实值在系统的 overlay 里，recovery
   不挂 system，取不到。只影响翻页动画的圆角。
4. ~~上游 0.5.x 的 `[haptics]` 只认 qcom-hv-haptics，这台是 `si_haptic`，没有振动反馈。~~
   已解决（2026-12-10），见第 9 节。

## 9. 振动：si_haptic 会说内核的 force-feedback

上游 `[haptics]` 那套看着是高通专属，其实它走的是内核标准 force-feedback 接口：
找第一个带 `FF_PERIODIC` 的 `/dev/input` 设备，用 `EVIOCSFF` 上传效果、写 `EV_FF`
事件播放。高通专属的只有合成波形的数据布局（`custom_fifo_data`）。sih 驱动的
`sih_upload_effect` 只从 `custom_data` 读 3 个短整数：波形号、秒、毫秒——正是上游
「播放芯片预置波形」那条路（`Click::Kept`）的格式。所以这台机器的振动**一行上游代码
都不用改**，纯配置就能通。

实机查明（root + adb，全部只读或短促播放）：

| 事实 | 值 | 出处 |
|---|---|---|
| 驱动 | `si_haptic`（sih_haptic_688X，I2C 2-006b 的 LRA 芯片） | `getevent -pl`、sysfs |
| FF 设备 | `/dev/input/event3`，全机唯一带 `FF_PERIODIC` | `getevent -pl` |
| 共振频率 | `f0` 文件 = 1715（十分之一赫兹，即 171.5 Hz） | 芯片 sysfs |
| 预置波形 | RAM 里 0~13 号，小米 HAL 的 `sys.haptic.*` 属性给着映射 | `getprop` |
| 点击手感 | 4 号 = 系统的 `button_small`，28 ms，实机试放确认 | 自写探针 |
| 模块依赖 | `si_haptic.ko` + `haptic.ko` 在 vendor_dlkm，用 `miev` 的符号，但 `modules.dep` 没记 | `lsmod`、`modules.dep` |

探针是个 30 行的 C 程序（zig 交叉编译，静态链接）：上传 3 短整数的 `FF_CUSTOM`
效果、写一次 `EV_FF`、200 ms 后 `EVIOCRMFF` 擦除。驱动回复 `kept=[4,0,28]`，和
反汇编预期一致。力度从 25% 到 100% 都可感（驱动把幅度过自己的增益表）。

改动两处：

1. `devices/lapis.toml`：`[modules].load` 前面加 `miev`、`haptic`、`si_haptic`；
   新增 `[haptics]` 段（`click = 4`、`ticks = 4`、`resonance` 指到芯片的 `f0`）。
2. 上游补一个 `0007`：`[haptics]` 加可选的 `ticks` 波形号。不配的话 ticks 仍走
   合成波形（高通专属布局），sih 会把它读成 0 号波形——不崩，但不对。

遗留一条：recovery 里振动只用于触摸反馈，强度端点（0.25/1.0）是手感估的，之后
在 recovery 里用 `skyward haptic --position` 校一轮更准。
