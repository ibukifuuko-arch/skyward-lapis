#!/usr/bin/env bash
# 采集 Skyward 移植所需的真机信息。全部为只读命令，不写任何分区。
# 用法：bash tools/collect-device-info.sh
# 依赖：adb、已开启 USB 调试；有 root 时结果更完整。

set -uo pipefail

ADB=${ADB:-adb}
OUT="dump-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT"

if ! $ADB get-state >/dev/null 2>&1; then
  echo "未检测到 adb 设备：请开启 USB 调试并授权本机。" >&2
  exit 1
fi

SU=""
if $ADB shell su -c id 2>/dev/null | grep -q 'uid=0'; then
  SU=1
  echo "root: 可用"
else
  echo "root: 不可用（设备可能未 root，或 superuser 未授权 adb）"
fi

# run <文件名> <命令...>
run() {
  local name=$1; shift
  { echo "\$ $*"; $ADB shell "$@" 2>&1; } > "$OUT/$name.txt"
}

# runroot <文件名> <shell 命令串>：有 root 就用 root 跑，否则退回普通权限
runroot() {
  local name=$1; shift
  if [ -n "$SU" ]; then
    { echo "\$ su -c \"$*\""; $ADB shell su -c "$*" 2>&1; } > "$OUT/$name.txt"
  else
    run "$name" "$@"
  fi
}

echo "采集到 $OUT/ ..."

# 1. 全部属性（后面所有 getprop 都能在这里复查）
run props getprop
# 2. 身份与系统版本
runroot ident 'getprop ro.product.device; getprop ro.product.model; getprop ro.product.name; getprop ro.build.version.release; getprop ro.build.version.security_patch; getprop ro.vendor.build.security_patch; getprop ro.mi.os.version.incremental; getprop ro.mi.os.version.name'
# 3. 平台（判断高通/联发科、内核分支）
runroot platform 'getprop ro.soc.manufacturer; getprop ro.soc.model; getprop ro.board.platform; getprop ro.hardware; getprop ro.boot.hardware; getprop ro.boot.hardware.platform; uname -a; cat /proc/cmdline'
# 4. 槽位与动态分区（决定 toml 的 ab、以及 recovery 分区名）
runroot slots 'getprop ro.build.ab_update; getprop ro.boot.slot_suffix; getprop ro.boot.dynamic_partitions; getprop ro.virtual_ab.enabled; getprop ro.boot.verifiedbootstate'
# 5. 分区表（关键：确认有没有 recovery / recovery_a）
runroot partitions 'ls -l /dev/block/by-name'
# 6. 原厂 fstab（决定 partitions.mounted、firmware 目录）
runroot fstab 'for f in /vendor/etc/fstab.* /odm/etc/fstab.*; do [ -f "$f" ] && { echo "== $f"; cat "$f"; }; done'
# 7. 挂载点
runroot mounts 'mount'
# 8. 内核模块（modules.load / blocklist 是 [modules] 与 [wlan] 的直接来源）
runroot modules 'lsmod; echo "== modules.load"; cat /vendor/lib/modules/modules.load 2>/dev/null; echo "== blocklist"; cat /vendor/lib/modules/modules.blocklist 2>/dev/null; echo "== dir"; ls /vendor/lib/modules'
# 9. 显示（width/height/density 的权威值）
runroot display 'wm size; wm density; getprop persist.sys.miui_default_resolution; getprop persist.sys.miui_resolution; getprop ro.sf.lcd_density; dumpsys display | head -60'
# 10. 显示后端（DRM 还是 fbdev，MTK 机型重点看这里）
runroot drm 'ls -l /sys/class/drm 2>/dev/null; ls -l /dev/graphics 2>/dev/null; for m in /sys/class/drm/card*/card*-*/modes; do [ -f "$m" ] && { echo "== $m"; head -5 "$m"; }; done'
# 11. 触摸（驱动名、输入设备、sysfs 节点）
runroot touch 'ls -l /sys/class/touch 2>/dev/null; ls -l /sys/class/touch/touch_dev 2>/dev/null; ls -l /sys/class/input 2>/dev/null; getevent -pl'
# 12. VINTF manifest（密钥/安全元件/触摸 HAL 是否 AIDL，决定解密走哪条后端）
runroot vintf 'for f in /vendor/etc/vintf/manifest.xml /odm/etc/vintf/manifest.xml /system/etc/vintf/manifest.xml; do [ -f "$f" ] && { echo "== $f"; cat "$f"; }; done'
# 13. HAL 服务列表
runroot hal 'service list; echo "== /vendor/bin/hw"; ls /vendor/bin/hw; echo "== /vendor/lib64/hw"; ls /vendor/lib64/hw'
# 14. init rc（[service] 段、owners 的 chown/chmod、原厂 post_boot 脚本）
runroot initrc 'ls /vendor/etc/init /vendor/etc/init/hw 2>/dev/null; echo "== rc 摘要"; grep -hE "^(service|    exec_start|    write|    chown|    chmod|    user|    group|    oneshot)" /vendor/etc/init/hw/*.rc /vendor/etc/init/*.rc 2>/dev/null | head -400'
# 15. WLAN（MTK 与骁龙的差异都在这里暴露）
runroot wlan 'ls /vendor/etc/wifi 2>/dev/null; echo "== firmware"; ls /vendor/firmware 2>/dev/null | head -80; echo "== modules"; ls /vendor/lib/modules | grep -iE "wlan|connac|wmt|cnss|qca"'
# 16. 振动
runroot haptics 'ls -l /sys/class/qcom-haptics 2>/dev/null; ls -l /sys/class/leds 2>/dev/null; ls /dev | grep -iE "haptic|vibr|aw8|cs40"'
# 17. 备份相关分区与日志目录（[backup] / [wipe]）
runroot backup 'ls /dev/block/by-name | grep -E "nvdata|nvcfg|nvram|persist|fsg|fsc|modemst|protect|md1img"; echo "== /data/vendor"; ls /data/vendor 2>/dev/null | head -50'

echo
echo "===== 摘要 ====="
printf '代号     : %s\n' "$($ADB shell getprop ro.product.device | tr -d '\r')"
printf '机型     : %s\n' "$($ADB shell getprop ro.product.model | tr -d '\r')"
printf '系统版本 : %s\n' "$($ADB shell getprop ro.mi.os.version.incremental | tr -d '\r')"
printf 'A/B      : %s\n' "$($ADB shell getprop ro.build.ab_update | tr -d '\r')"
printf 'SoC      : %s %s\n' "$($ADB shell getprop ro.soc.manufacturer | tr -d '\r')" "$($ADB shell getprop ro.soc.model | tr -d '\r')"
if grep -q 'recovery' "$OUT/partitions.txt" 2>/dev/null; then
  printf 'recovery : 有（%s）\n' "$(grep 'recovery' "$OUT/partitions.txt" | head -2 | tr '\n' ' ')"
else
  printf 'recovery : 未发现独立分区 —— 移植前需要先解决 recovery-as-boot\n'
fi
echo
echo "把整个 $OUT/ 目录打包发我，我据此把 devices/lapis.toml 填成可构建版本。"
