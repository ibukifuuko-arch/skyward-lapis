#!/usr/bin/env bash
# 在 Skyward 仓库根目录外运行：bash skyward-port-kit/tools/build.sh
# 需要：rustup 工具链 1.100.0、ANDROID_NDK_HOME 指向 NDK r29、cargo-ndk。
# 用法：
#   bash tools/build.sh            只编译（skyward / system-init / pack）
#   bash tools/build.sh --image    额外打包出 target/skyward-<代号>.img

set -euo pipefail

CODENAME=${CODENAME:-lapis}
REPO=${REPO:-$(pwd)}
NDK=${ANDROID_NDK_HOME:-$HOME/android-ndk-r29}

cd "$REPO"

[ -f Cargo.toml ] || { echo "请在 Skyward 仓库根目录运行（当前 $REPO）" >&2; exit 1; }
[ -d "$NDK" ] || { echo "找不到 NDK：$NDK（设置 ANDROID_NDK_HOME）" >&2; exit 1; }
export ANDROID_NDK_HOME="$NDK"

echo "== 1/4 编译 recovery 服务（aarch64-linux-android）"
cargo ndk -t arm64-v8a --platform 30 build --release -p skyward

echo "== 2/4 编译打包工具（宿主机）"
cargo build --release -p skyward-pack

echo "== 3/4 编译第二系统的首程序（静态链接）"
RUSTFLAGS="-C target-feature=+crt-static" \
  cargo ndk -t arm64-v8a --platform 30 build --release -p skyward-system-init \
  --target-dir target/system-init

if [ "${1:-}" != "--image" ]; then
  echo "完成（未打包镜像；加 --image 生成 .img）"
  exit 0
fi

echo "== 4/4 取原厂 recovery 并打包镜像"
mkdir -p "target/stock/$CODENAME"
target/release/skyward-pack stock \
  --config "devices/$CODENAME.toml" \
  --out "target/stock/$CODENAME/recovery.img"

target/release/skyward-pack recovery \
  --stock "target/stock/$CODENAME/recovery.img" \
  --binary target/aarch64-linux-android/release/skyward \
  --system-init target/system-init/aarch64-linux-android/release/system-init \
  --config "devices/$CODENAME.toml" \
  --font resources/fonts/MiSansVF.ttf \
  --mono resources/fonts/KirkMono-Regular.ttf \
  --mono-license resources/fonts/KirkMono-OFL.txt \
  --out "target/skyward-$CODENAME.img"

echo
echo "刷入："
echo "  fastboot flash recovery target/skyward-$CODENAME.img"
echo "  fastboot reboot recovery"
echo "回滚（先备份过原厂 recovery 的话）："
echo "  fastboot flash recovery target/stock/$CODENAME/recovery.img"
