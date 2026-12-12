#!/bin/sh
# Build the patched RTL8188EUS vendor driver used by the power-saving and Wake on
# WLAN tests, from a clean revision of a local checkout. The checkout itself is
# not modified.
#
# The driver has its firmware built in, so there is one module per set of images:
#   8188eu-stock.ko   the vendor arrays, the control
#   8188eu-source.ko  the source NIC and wake images
# Beside each, a .json file records the images it holds. Build the source images
# first: make CHIP=rtl8188e station-qualification-image wake-usb-image
set -eu

if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
    echo "Usage: $0 RTL8188EUS_GIT_CHECKOUT [OUTPUT_DIRECTORY]" >&2
    exit 2
fi

project=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
tools="$project/chips/rtl8188e/tools"
source=$(CDPATH= cd -- "$1" && pwd)
output=${2:-"$project/build/qual/rtl8188e"}
kdir=${KDIR:-"/lib/modules/$(uname -r)/build"}
revision=${VENDOR_REF:-491f34d}
nic="$project/build/rtl8188e/qualification/rtlwifi/rtl8188eufw.bin"
wow="$project/build/rtl8188e/wowlan/wake-usb.bin"

for image in "$nic" "$wow"; do
    [ -f "$image" ] || { echo "missing $image; build the images first" >&2; exit 1; }
done
mkdir -p -- "$output"
output=$(CDPATH= cd -- "$output" && pwd)
stage=$(mktemp -d "$output/.module.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
trap 'exit 1' HUP INT TERM

git -C "$source" archive --output="$stage/source.tar" "$revision"
for variant in stock source; do
    driver="$stage/$variant"
    log="$output/vendor-build-$variant.log"
    mkdir "$driver"
    tar -xf "$stage/source.tar" -C "$driver"
    git -C "$driver" init -q
    git -C "$driver" apply "$tools/vendor-kernel-compat.patch"
    git -C "$driver" apply "$tools/vendor-power-control.patch"
    # Without it a scan with no SSID list, such as a passive one, is a host oops.
    git -C "$driver" apply "$tools/vendor-passive-scan.patch"
    if [ "$variant" = source ]; then
        python3 -B "$tools/embed_wowlan_test_image.py" "$wow" "$driver" --station-image "$nic"
    fi
    # Power saving is off by default in this tree; the driver messages that the
    # tests read need CONFIG_RTW_DEBUG.
    make -C "$driver" -j"$(nproc)" KSRC="$kdir" \
        CONFIG_POWER_SAVING=y CONFIG_WOWLAN=y CONFIG_WAKEUP_TYPE=0x1 CONFIG_RTW_DEBUG=y \
        > "$log" 2>&1 || { tail -30 "$log" >&2; exit 1; }
    install -m 0644 "$driver/8188eu.ko" "$output/8188eu-$variant.ko"
    python3 -I - "$driver/hal/rtl8188e/hal8188e_t_fw.c" "$output/8188eu-$variant.json" <<'PY'
import hashlib, json, re, sys

text = open(sys.argv[1]).read()
held = {}
for key, suffix in (('nic', 'nic'), ('wow', 'wowlan')):
    body = re.search(rf'u8 array_mp_8188e_t_fw_{suffix}\[\] = \{{(.*?)\}};', text, re.S)[1]
    held[key] = hashlib.sha256(bytes(int(x, 16) for x in
                                     re.findall(r'0x[0-9a-fA-F]{2}', body))).hexdigest()
with open(sys.argv[2], 'w') as handle:
    json.dump(held, handle, indent=1)
PY
    printf '%s\n' "$output/8188eu-$variant.ko"
done
