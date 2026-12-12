#!/bin/bash
set -euo pipefail
if [[ $# < 2 || $# > 3 ]]; then
    echo "Usage: $0 STOCK_DTB WORK_DIR [station|gpio-wake]" >&2
    exit 2
fi
profile=${3:-station}
case "$profile" in
    station|gpio-wake) ;;
    *) echo "Unknown profile: $profile" >&2; exit 2 ;;
esac
scripts=$(cd -- "$(dirname -- "$0")" && pwd)
firmware=$(cd -- "$scripts/../../.." && pwd)
top=$(realpath -e -- "$2")
stock=$(realpath -e -- "$1")
fixtures=${RTL8188F_FIXTURES:-"$firmware/fixtures/local"}
stock_nic=$(realpath -e -- "$fixtures/hal8188f_fw-files/mp_8188f_fw_nic.bin")
source_wowlan=$(realpath -e -- "$firmware/build/rtl8188f/wowlan/rtlwifi/rtl8188fufw_wowlan.bin")
source_nic=$(realpath -e -- "$firmware/build/rtl8188f/usb-power/rtlwifi/rtl8188fufw.bin")
soc=/soc@03000000
dtb="$top/diagnostic.dtb"
cp "$stock" "$dtb"
for node in $(fdtget -l "$dtb" /); do
    case "$node" in
        clocks|soc@03000000|chosen|cpus|memory@40000000|interrupt-controller@03020000|timer_arch) ;;
        *) fdtput -r "$dtb" "/$node" ;;
    esac
done
for node in $(fdtget -l "$dtb" /cpus); do
    [[ "$node" == cpu@0 ]] || fdtput -r "$dtb" "/cpus/$node"
done
for node in $(fdtget -l "$dtb" "$soc"); do
    case "$node" in
        pinctrl@07022000|pinctrl@0300b000|uart@05000000|sdmmc@04021000|wlan|sysctl@03000000) ;;
        rtc@07000000)
            if [[ "$profile" == station ]]; then
                fdtput -r "$dtb" "$soc/$node"
            fi ;;
        *) fdtput -r "$dtb" "$soc/$node" ;;
    esac
done
fdtput -c "$dtb" /aliases
fdtput -t s "$dtb" /aliases serial0 "$soc/uart@05000000"
if [[ "$profile" == gpio-wake ]]; then
    fdtput -t s "$dtb" / compatible dreame,r9542-fel allwinner,sun8iw15p1
    fdtput "$dtb" "$soc/rtc@07000000" wakeup-source
fi
fdtput -t s "$dtb" / model "Dreame R9542 SDIO diagnostic"
fdtput -t s "$dtb" /chosen bootargs "debug earlyprintk=sunxi-uart,0x05000000 console=ttyS0,115200 maxcpus=1 clk_ignore_unused loglevel=8 log_buf_len=4M rdinit=/init"
fdtput -t s "$dtb" /chosen stdout-path "serial0:115200n8"
fdtput -t s "$dtb" "$soc/uart@05000000" uart0_regulator ''
fdtput -t x "$dtb" "$soc/sdmmc@04021000" max-frequency 17d7840
{
    printf '%s\n' 'dir /bin 0755 0 0' 'dir /lib 0755 0 0' 'dir /lib/modules 0755 0 0' 'dir /lib/firmware 0755 0 0' 'dir /dev 0755 0 0' 'dir /proc 0755 0 0' 'dir /sys 0755 0 0' 'dir /usr 0755 0 0' 'dir /usr/sbin 0755 0 0' 'nod /dev/console 0600 0 0 c 5 1'
    printf 'file /init %s/init 0755 0 0\n' "$scripts"
    printf 'file /bin/busybox %s/busybox-armel/bin/busybox 0755 0 0\n' "$top"
    printf 'file /lib/modules/8189fs.ko %s 0644 0 0\n' "$top/stripped/8189fs.ko"
    printf 'file /lib/modules/r9542_wifi_rail.ko %s 0644 0 0\n' "$top/stripped/r9542_wifi_rail.ko"
    printf 'file /lib/firmware/rtl8189fs-stock.bin %s 0644 0 0\n' "$stock_nic"
    printf 'file /lib/firmware/rtl8189fs-source.bin %s 0644 0 0\n' "$source_nic"
    printf 'file /lib/firmware/rtl8189fs-source-wowlan.bin %s 0644 0 0\n' "$source_wowlan"
    printf 'file /usr/sbin/iw %s/armel/sbin/iw 0755 0 0\n' "$top"
    if [[ "$profile" == gpio-wake ]]; then
        for binary in wpa_supplicant wpa_cli; do
            printf 'file /usr/sbin/%s %s/wpa_supplicant/%s 0755 0 0\n' "$binary" "$top" "$binary"
        done
    fi
    for lib in ld-linux.so.3 libc.so.6 libm.so.6 libpthread.so.0 libdl.so.2 libnl-3.so.200 libnl-genl-3.so.200; do
        source=$(find -L "$top/armel" -path "*/arm-linux-gnueabi/$lib" -print -quit)
        if [[ -z "$source" ]]; then
            echo "Missing armel runtime library: $lib" >&2
            exit 1
        fi
        printf 'file /lib/%s %s 0755 0 0\n' "$lib" "$(realpath "$source")"
    done
} > "$top/cpio.list"
"$top/kbuild/usr/gen_init_cpio" "$top/cpio.list" | gzip -9n > "$top/diagnostic.cpio.gz"
fdtput -t x "$dtb" /chosen linux,initrd-start 49400000
fdtput -t x "$dtb" /chosen linux,initrd-end "$(printf '%x' "$((0x49400000 + $(stat -c %s "$top/diagnostic.cpio.gz")))")"
