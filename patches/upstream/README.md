# 可以提给上游的 8 个 patch

基于 kirklin/skyward **v0.5.2**（f1a8297）。互相独立，顺序无关，每个都能单独
git apply。

| patch | 动什么 | 为什么是通用的 |
|---|---|---|
| 0001-block-read-the-fstab-the-hardware-names | skyward-block/src/fstab.rs | 只认 fstab.qcom；改成按 ro.hardware 追加 /vendor/etc/fstab.{hw} 与 /odm/etc/fstab.{hw}，qcom 的仍然先试 |
| 0002-ui-find-the-backlight-among-the-leds | skyward/src/ui.rs | 没有 /sys/class/backlight 时回退 /sys/class/leds/*backlight；只有骁龙面板有 panel0-backlight 与 normal_max()，别家整个范围就是滑块的 |
| 0003-vintf-name-the-version-and-skip-absent-partitions | keys.rs main.rs phone.rs description.rs secure.rs | 两件事：①清单里的 〈hal〉 补 〈version〉（没有版本的整条被 sm 当作不存在），②缺某个分区就跳过它的脚本，而不是整条密钥链不做 |
| 0004-relabel-skip-a-slot-the-table-does-not-mount | skyward/src/relabel.rs | super 列了某分区、fstab 却没有它的挂载点（odm 并进 vendor 之后很常见），不要因此报错 |
| 0005-services-keep-what-a-program-says | skyward/src/services.rs | 子进程 stderr 从 Stdio::null() 改成 /skyward/run/〈程序名〉.log。服务一启动就死的时候，理由只在它自己的 stderr 上 |
| 0006-pack-dress-a-vendor-boot-fragment | skyward-pack/src/main.rs | 抽出 dress_ramdisk()，新增 fragment 子命令（吃裸分片，出裸分片）；装扮时"存在即替换、不存在即新增"，因为 MTK 把原厂 recovery 放在 platform 分片里 |
| 0007-haptics-let-the-ticks-be-a-kept-waveform | skyward-config/src/lib.rs、haptics.rs | [haptics] 增加可选的 ticks（预置波形号）：配了和 click 一样走芯片预置波形，不配则行为和原来完全一致 |
| 0008-root-modules-managed-from-recovery | 新增 skyward-modules/src/root.rs、app/root_modules.rs，接进页面/导航/语言文件 | 在「高级 → Root 模块」里列出 /data/adb/modules 下的目录式模块，改 disable/remove 标记；不执行模块里的任何代码，符号链接不跟随。移植自上游 PR #86（作者 Dingtaiqi），为 0.5.2 补了 act.rs 的分发和 split.rs 的分区归属 |

0003 严格说是两件事，代码上有耦合（Found.described 从 Vec〈String〉 变成
Vec〈Described〉，main.rs、secure.rs 的签名跟着变）。要拆的话，先让
offering() 自己去读版本，再单独立一个"缺分区跳过"的 patch 更干净。

## 验证方式

```bash
git worktree add --detach /tmp/clean v0.5.2
for f in patches/upstream/*.patch; do git -C /tmp/clean apply --check "$f"; done
for f in patches/upstream/*.patch; do git -C /tmp/clean apply "$f"; done
cd /tmp/clean && cargo check --workspace
```

八个都应用、cargo check --workspace 通过（干净树，38 s）。**不含** patches/local/
里的五个——那套改动自成体系，不依赖本地补丁。
