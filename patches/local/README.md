# 只在本机成立的两个补丁

这两个是让 v15 镜像能跑起来的东西，但**不要原样提交给上游**。原因和正确做法都写在下面。

## `0001-binder-mark-syst.patch`

`skyward-binder/src/parcel.rs` 的 `HEADER` 从 `RECO` 改成 `SYST`。

这台机器的 `/system/lib64/libbinder.so` 是 **system 副本**（反汇编确认三处常量都是
`SYST`），上游填的 `RECO` 必然触发 `Mixing copies of libbinder` + `SIGABRT`。

**为什么不能提**：现有 23 个骁龙机型的 recovery 副本还在等 `RECO`，硬改会把它们全部
弄坏。

**正确做法**：`[device]` 加字段（默认 `reco`，这台写 `syst`），或者启动时从实际加载的
`libbinder.so` 里读那 4 个字节。

有了配置项之后，`tools/patch-libbinder.py`（二进制改原厂库）也可以删——那是绕开问题。

## `0002-metadata-encryption-fallback.patch`

`skyward-crypto/src/encryption.rs::whole()` 末尾加兜底：fstab 里没有
`metadata_encryption`、但同时有 `keydirectory` 和 `latemount` 的，按 `aes-xts-plain64`
算整盘加密。

这台机器的 fstab 就是这样：整盘加密交给 vold，fstab 只留 key 目录和 `latemount`。
key 目录里 `encrypted_key`(92) / `keymaster_key_blob`(219) / `secdiscardable`(16384) /
`version`(1) 四件齐全，正是 `StoredKey::load()` 认的布局。

**为什么不能提**：纯 FBE 设备的 fstab 里 `keydirectory` 也是常客（FBE 的 keymaster key
就存那儿），这个判据会把它们全部误判成整盘加密，然后挂不上。

**正确做法**：加运行期证据——key 目录里真的存在 `encrypted_key` 才算。上游 issue #70
（未加密 data 被误判）的结论出来之后再定形态。
