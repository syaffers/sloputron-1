#!/usr/bin/env bash
# The Teensy 4.1 test instrument's tools (T2 experiment 4, teensy/): arduino-cli and PJRC's
# Teensy package, pinned, into tools/arduino; then (Linux, with sudo) PJRC's udev rule and
# Debian's teensy-loader-cli. On a Mac: `brew install teensy_loader_cli` instead.
# usage: scripts/fetch_teensy.sh [Linux_64bit|Linux_ARM64|macOS_ARM64|macOS_64bit]
set -euo pipefail
CLI=1.6.0                       # arduino-cli
CORE=1.62.0                     # teensy:avr (PJRC)
case "$(uname -s)-$(uname -m)" in
    Linux-aarch64) def=Linux_ARM64 ;; Linux-*) def=Linux_64bit ;;
    Darwin-arm64) def=macOS_ARM64 ;; *) def=macOS_64bit ;;
esac
PLAT=${1:-$def}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
D="$ROOT/tools/arduino"
mkdir -p "$D" && cd "$D"
curl -fSL -o cli.tgz "https://github.com/arduino/arduino-cli/releases/download/v$CLI/arduino-cli_${CLI}_$PLAT.tar.gz"
tar xzf cli.tgz arduino-cli && rm cli.tgz
export ARDUINO_DIRECTORIES_DATA="$D/data" ARDUINO_DIRECTORIES_DOWNLOADS="$D/dl" ARDUINO_DIRECTORIES_USER="$D/user"
export ARDUINO_BOARD_MANAGER_ADDITIONAL_URLS=https://www.pjrc.com/teensy/package_teensy_index.json
./arduino-cli core update-index
./arduino-cli core install "teensy:avr@$CORE"
if [ "$(uname -s)" = Linux ]; then
    sudo cp "$D/data/packages/teensy/tools/teensy-tools/$CORE/00-teensy.rules" /etc/udev/rules.d/
    sudo udevadm control --reload-rules && sudo udevadm trigger
    sudo apt-get install -y teensy-loader-cli
fi
echo "Teensy tools ready: scripts/t2_i2c.py teensy compiles and loads teensy/i2c_dev"
