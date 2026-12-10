#!/bin/sh
# Build the patched RTL8188FU vendor driver used by the power-saving tests, from
# a clean revision of a local checkout. The checkout itself is not modified.
set -eu

if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
    echo "Usage: $0 RTL8188FU_GIT_CHECKOUT [OUTPUT_DIRECTORY]" >&2
    exit 2
fi

project=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
source=$(CDPATH= cd -- "$1" && pwd)
output=${2:-"$project/build/qual/rtl8188f"}
kdir=${KDIR:-"/lib/modules/$(uname -r)/build"}
revision=${VENDOR_REF:-752b5fa05040b3f8a5271082a270224df19fb42d}

mkdir -p -- "$output"
output=$(CDPATH= cd -- "$output" && pwd)
stage=$(mktemp -d "$output/.module.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
trap 'exit 1' HUP INT TERM

git -C "$source" archive --output="$stage/source.tar" "$revision"
mkdir "$stage/driver"
tar -xf "$stage/source.tar" -C "$stage/driver"
git -C "$stage/driver" init -q
git -C "$stage/driver" apply "$project/host/usb/rtl8188fu-power-qualification.patch"
make -C "$stage/driver" -j"$(nproc)" KSRC="$kdir" \
    CONFIG_WOWLAN=y CONFIG_WAKEUP_TYPE=0x1 CONFIG_IPS_MODE=2 CONFIG_LPS_MODE=1 \
    USER_EXTRA_CFLAGS='-DCONFIG_RTL8188F_TEST_FIRMWARE -DCONFIG_FWLPS_IN_IPS' \
    > "$output/vendor-build.log" 2>&1 || { tail -30 "$output/vendor-build.log" >&2; exit 1; }
install -m 0644 "$stage/driver/8188fu.ko" "$output/8188fu.ko"
printf '%s\n' "$output/8188fu.ko"
