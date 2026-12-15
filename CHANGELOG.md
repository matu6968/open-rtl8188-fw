# Changelog

## 1.0.0

The first stable release, for two chipsets: the RTL8188F family (RTL8188FU, RTL8189FS)
and the RTL8188EUS.

RTL8188F family:

| Image | Header revision | Bytes | For |
| --- | --- | --- | --- |
| `rtl8xxxu/rtl8188fufw.bin` | 5.1 | 23,270 | Linux `rtl8xxxu` |
| `vendor-driver/rtl8188fufw.bin` | 5.2 | 23,280 | Patched vendor driver: station and power saving |
| `vendor-driver/rtl8188fufw_wowlan.bin` | 5.3 | 15,606 | Patched vendor driver: loaded to suspend |

RTL8188EUS:

| Image | Header revision | Bytes | For |
| --- | --- | --- | --- |
| `rtl8188eufw.bin` | 28.1 | 16,410 | Linux `rtl8xxxu`; also the station image of the patched vendor driver |
| `wake-usb.bin` | 28.2 | 3,576 | Patched vendor `8188eu` driver: loaded to suspend |

### Added

- RTL8188F family: Wake on WLAN. The radio wakes the host for a magic packet,
  answers ARP requests while it sleeps, and keeps up with group key renewals, over
  USB and SDIO.
- RTL8188F family: `fw_wowlan` in the SDIO driver patch, to load the new image.
- RTL8188EUS: the station image, and Wake on WLAN. The radio wakes the host for a
  magic packet, and for a group or pairwise key renewal, over USB.
- `make release`.

### Unchanged

- RTL8188F images 5.1 and 5.2 are the same, byte for byte, as in the first source
  upload.

### Known limits

- Wake on WLAN needs a patched Realtek driver. Linux `rtl8xxxu` does not support it.
- RTL8188F family: Wake on WLAN was tested on WPA2 with CCMP. A network that uses
  TKIP, or that protects management frames, wakes the host at each group key
  renewal. On TKIP networks the radio does not answer ARP requests while the host
  sleeps.
- RTL8188EUS: the wake image does not answer ARP requests while the host sleeps,
  and was tested on WPA2 with CCMP only. `rtl8xxxu` has no access point mode for
  this chip.
- If the access point restarts during the sleep, the radio turns off and cannot be
  woken, as with Realtek's firmware. The host reconnects when it next resumes.
- Testing covered one adapter of each USB chip, one robot and one router. WPA3 and
  AP mode with more than one client are untested. The
  [qualification status](QUALIFICATION.md) lists what else was not covered.
