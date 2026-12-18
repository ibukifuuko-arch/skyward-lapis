# 只在本机成立的七个补丁

这几个是让本机镜像能跑起来、或者只对本机有意义的东西，但**不要原样提交给上游**。原因和正确做法都写在下面。

## 0001-binder-mark-syst.patch

skyward-binder/src/parcel.rs 的 HEADER 从 RECO 改成 SYST。

这台机器的 /system/lib64/libbinder.so 是 **system 副本**（反汇编确认三处常量都是
SYST），上游填的 RECO 必然触发 Mixing copies of libbinder + SIGABRT。

**为什么不能提**：现有 23 个骁龙机型的 recovery 副本还在等 RECO，硬改会把它们全部
弄坏。

**正确做法**：[device] 加字段（默认 reco，这台写 syst），或者启动时从实际加载的
libbinder.so 里读那 4 个字节。

有了配置项之后，tools/patch-libbinder.py（二进制改原厂库）也可以删——那是绕开问题。

## 0002-metadata-encryption-fallback.patch

skyward-crypto/src/encryption.rs::whole() 末尾加兜底：fstab 里没有
metadata_encryption、但同时有 keydirectory 和 latemount 的，按 aes-xts-plain64
算整盘加密。

这台机器的 fstab 就是这样：整盘加密交给 vold，fstab 只留 key 目录和 latemount。
key 目录里 encrypted_key(92) / keymaster_key_blob(219) / secdiscardable(16384) /
version(1) 四件齐全，正是 StoredKey::load() 认的布局。

**为什么不能提**：纯 FBE 设备的 fstab 里 keydirectory 也是常客（FBE 的 keymaster key
就存那儿），这个判据会把它们全部误判成整盘加密，然后挂不上。

**正确做法**：加运行期证据——key 目录里真的存在 encrypted_key 才算。上游 issue #70
（未加密 data 被误判）的结论出来之后再定形态。

## 0003-haptics-fall-back-when-the-motor-is-not-played.patch

两件事：

- skyward-ui/src/ui.rs 里 Haptics::open 的 Err 降级为 None（kmsg 记一行），不中断
  启动。这台机器的 si_haptic 驱动在 EVIOCGBIT 里声明支持 FF_PERIODIC，EVIOCSFF
  却返回 ENOTTY，Haptics::open 遍历设备时会报"no input device takes
  force-feedback effects"，? 把错误抛出去 → recovery 退出 → init 重启 → 看起来
  像"点重启就回到 recovery"。
- skyward-sys/src/usb.rs 的 set()：sys.usb.config=none 之后要等
  /config/usb_gadget/g1/UDC 为空、configs/b.1 下的 f* 链接全部消失，再切下一个
  配置；init 拆 configfs 是异步的，不等就会切到一半失败。

**为什么不能提**：降级是这台机器的驱动缺陷的绕法；上游没有"打开振动失败就放弃启动"
的理由。

## 0004-lock-screen-over-the-pages.patch

熄屏后先出锁屏（时间、日期、触摸解锁），再进主页；充电线插上时充电界面盖在锁屏
之上。locked 在 wake()/wake_for() 里置位，compose() 在 charge < 1.0 分支
里画锁屏，tick 在锁屏时不调暗。新增 skyward-ui/src/lock.rs，15 个语言的文案一起进。

交互上定死了三条，都有测试守着：

- **只有用户自己的手才上锁**。wake() 用于触摸/按键唤醒；充电线插上、安装器需要
  用户选择、擦除结束等由程序点亮屏幕的场合一律走 wake_for(now, false)，不锁屏，
  否则用户得先解锁才能看到结果。
- **锁屏只吃触摸和非电源键**。第一下触摸只解锁、不触发按钮；电源键照常熄屏（带
  振动 tick）；音量键、返回键什么也不做，也不解锁。
- **锁屏下没有点亮任何控件**（lit_on() 直接返回 None），所以电源键不会误触
  锁屏底下的按钮。

**为什么不能提**：这是给这台机器加的功能，上游 recovery 没有锁屏这个概念，交互
约定（第一下触摸只解锁、不触发按钮）与上游的"点亮即用"不同。

## 0005-wallpaper-behind-the-home-page.patch

主页背后铺一张 /skyward/wallpaper.png，滚动时**壁纸不动**，卡片半透明透出图片。

关键点：壁纸**不能**画进页面画布——draw_rows() 是按不同滚动位置分段懒绘制并缓存
的，壁纸按页面坐标烘进去必然跟着滚。正确做法是 pages::walled() 返回全透明画布，
draw.rs::paint_page() 里先用 Wallpaper::paint() 铺整屏，再用 Canvas::lay_rows()
把页面按 alpha 叠上去。Canvas::veil() 只在壁纸平均亮度不够（浅色主题 <150、深色
主题 >105）时蒙一层主题色，保证文字可读。

lay_rows() 的合成做了同色段批量处理（卡片整行同色），整屏 1280×2772 一帧约
10.5ms，比逐像素 blend_px 快 40%。

**为什么不能提**：壁纸是设备级素材，上游不该带图；set_wallpaper() 是通用 API，
但 ramdisk::WALLPAPER 和打包进 ramdisk 的 PNG 属于本机配置。

## 0006-credit-the-build-to-its-porter.patch

关于页的版本行下面加一行署名：@Ibuki_Fuko（伊吹风子），版权行仍是上游的
© 2026 Kirk Lin。HeroArt 多一个 credit 精灵，author 行下移一格。

**为什么不能提**：纯本机 branding。

## 0007-wallpaper-behind-every-page.patch

壁纸从"只铺主页"扩到所有页面，卡片透明度统一。

- page() / long_page() 在壁纸存在时底色改成全透明，空白的部分露出图片
- draw.rs 里壁纸的过滤条件从"只画主页"改成"除 fastbootd 外都画"；关于页走的是
  hero 分支，本来就自己画渐变场，不受影响
- 半透明卡片原来只在 home_with_active 里处理，现在挪到 pages::render 和 pages::row
  的入口，所有页面的卡片一起透
- CARD_ALPHA 165 → 140

**为什么不能提**：依赖 0005 的壁纸和 0006 的署名，是这套本机 UI 的一部分。

## 0008-backup-verify-and-reuse.patch

备份的两件事，都只在本机验过、也可以提给上游：

**校验**。恢复页每个能读的备份下面多一项「校验」，把每个 part 读回来重算
SHA-256，和 backup.toml 里记的比。不写任何东西，一个按钮就走，不等确认。
以前只有恢复前会自动校验一次，平时想确认一份备份完不完整没有入口。

**复用**。备份页多一个「复用上次备份」开关（默认开）。写入时每个 part 照常
算摘要，如果和同位置上一份备份里同名的 part 摘要一模一样，就把刚写的文件删掉，
改成对旧文件建硬链接——两份备份共用同一份数据，不占额外空间。

实机查过：内部存储的备份目录在 /data（f2fs），硬链接可用；
recovery 里写的路径是 /data/media/0/... 而不是 FUSE 的 /storage/emulated，
所以同一挂载点，链接必定成功。U 盘如果是 FAT32/exFAT 不支持硬链接，
会自动退回重新写一份，只是不省空间，不报错。

判定只看 SHA-256，不看 mtime：时间戳可能被改，摘要不会骗人。

**代价**：增量不省时间。每个 part 还是要完整读一遍才算得出摘要，
省的是写和空间。对 data/media 这种几十 GB 的归档，空间收益明显。

顺带修了 skyward-programs 里两个早就和 upstream/0005 不同步的测试
（offering 的签名变了，测试没跟），不修的话 cargo test --workspace 跑不起来。

## 应用顺序

upstream/0002 的内容已经包含在 local/0003 里（同一个 backlight 改动），
**两个不能都打**。另外 upstream/0008 与 local/0004 有依赖：两者的 locale 新增段
挨在一起，0008 必须排在 0004 之后；local/0007 又依赖 0005 的壁纸入口。

按下面的顺序，全部干净应用：

```bash
U=patches/upstream; L=patches/local

git apply $U/0001-*.patch
git apply $U/000[3-7]-*.patch      # 跳过 0002
git apply $L/0001-*.patch
git apply $L/0002-*.patch
git apply $L/0003-*.patch
git apply $L/0004-*.patch          # 先把 [lock] 段加上
git apply $L/0005-*.patch
git apply $U/0008-*.patch          # 依赖上面的 0004
git apply $L/0006-*.patch          # 依赖 0005 的壁纸
git apply $L/0007-*.patch
git apply $L/0008-*.patch          # 备份校验与复用，基于以上全部
```

这个顺序已在干净的 v0.5.2 (f1a8297) 上验证：全部干净应用，
cargo test --workspace 47 组全过，结果与出镜像用的源码树一致。

**注意**：`cargo test --workspace` 在本机跑得动（约 20 秒），内存不紧张；
早前记的「skyward-ui 测试 5GB 会 OOM」只在并行跑多份 target 时成立，
清掉多余的 target 目录后正常。
