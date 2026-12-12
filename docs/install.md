# Installing the firmware

The paths below are those of a release archive. The images are also built from
[source](https://github.com/matu6968/open-rtl8188-fw). The firmware runs from the
adapter's RAM, so unplugging it brings the original back.

## Linux rtl8xxxu

For ordinary Wi-Fi, and for using the adapter as an access point. This driver does
not support Wake on WLAN.

```sh
sudo install -Dm 0644 rtl8xxxu/rtl8188fufw.bin /lib/firmware/updates/rtlwifi/rtl8188fufw.bin
```

Unplug the adapter and plug it back in. `sudo dmesg` then shows
`Firmware revision 5.1`. To return to the firmware from your distribution, delete
that file and replug.

## Wake on WLAN and power saving over USB

These need the Realtek vendor driver, with a patch that loads firmware from files.

1. Build it from a checkout of the
   [driver](https://github.com/libc0607/rtl8188fu-20230217) and of this project's
   source, with the headers of your running kernel installed:

   ```sh
   chips/rtl8188f/tools/build-vendor-module.sh /path/to/rtl8188fu-20230217
   ```

   It prints the path of the module, `8188fu.ko`. It was tested on Linux
   `7.0.0-44-generic`.

2. Install the images:

   ```sh
   sudo install -Dm 0644 -t /lib/firmware/updates/open-rtl8188 vendor-driver/*.bin
   ```

3. Unplug the adapter, load the module in place of `rtl8xxxu`, and plug it back in:

   ```sh
   echo 'install rtl8xxxu /bin/false' | sudo tee /run/modprobe.d/open-rtl8188.conf
   sudo modprobe -r rtl8xxxu
   sudo modprobe cfg80211
   sudo insmod 8188fu.ko fw_nic=open-rtl8188/rtl8188fufw.bin \
       fw_wowlan=open-rtl8188/rtl8188fufw_wowlan.bin
   ```

   This lasts until the next boot.

4. Connect to the network. Then let the radio and its USB port wake the computer,
   replacing `PHY`, `PORT` and `CONNECTION` with yours from `iw dev`, `lsusb -t`
   and `nmcli connection`:

   ```sh
   sudo iw phy PHY wowlan enable any
   echo enabled | sudo tee /sys/bus/usb/devices/PORT/power/wakeup
   sudo nmcli connection modify CONNECTION 802-11-wireless.wake-on-wlan any
   ```

   Some computers also need this for the hubs and the USB controller above the
   port.

Suspend the computer, then send a magic packet with the adapter's MAC address
from another device on the same network. Afterwards,
`/proc/net/rtl8188fu/INTERFACE/wowlan_last_wake_reason` shows `0x21`.

Although Linux calls the trigger `any`, the module only wakes the computer for
magic packets. NetworkManager reconnects after every resume.

## Dreame R9542 over SDIO

See the [R9542 guide](https://github.com/matu6968/open-rtl8188-fw/tree/main/host/sdio/r9542).

On another system with an RTL8189FS, the points to watch are:

- Build the driver with `CONFIG_GTK_OL`. Realtek's SDK leaves it out, and then the
  host wakes each time the access point renews its group key.
- On kernels that do not read files while suspending, Linux 4.9 among them, the
  driver must request the Wake on WLAN image once beforehand.
  [The patch](https://github.com/matu6968/open-rtl8188-fw/blob/main/host/sdio/rtl8189fs-r9542-qualification.patch)
  does this.
