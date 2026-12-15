# Changelog

## Unreleased

### Added

- RTL8188EUS (`CHIP=rtl8188e`): source NIC image 28.1 for Linux `rtl8xxxu` and Wake
  on WLAN image 28.2 for a patched Realtek `8188eu` driver. They passed the
  [hardware series](QUALIFICATION.md#rtl8188eus-series-2026-12-12-to-2026-12-15).
  They are not in `make release` yet.

### Known limits

- The RTL8188EUS wake image does not answer ARP while asleep. It wakes the host at
  each group or pairwise key renewal, as the vendor image does.
- `rtl8xxxu` has no AP mode on the RTL8188EUS. One adapter, one router and one
  computer were tested.

## 1.0.0

The first stable release.

| Image | Header revision | Bytes | For |
| --- | --- | --- | --- |
| `rtl8xxxu/rtl8188fufw.bin` | 5.1 | 23,270 | Linux `rtl8xxxu` |
| `vendor-driver/rtl8188fufw.bin` | 5.2 | 23,280 | Patched vendor driver: station and power saving |
| `vendor-driver/rtl8188fufw_wowlan.bin` | 5.3 | 15,606 | Patched vendor driver: loaded to suspend |

### Added

- Wake on WLAN. The radio wakes the host for a magic packet, answers ARP requests
  while it sleeps, and keeps up with group key renewals, over USB and SDIO.
- `fw_wowlan` in the SDIO driver patch, to load the new image.
- `make release`.

### Unchanged

- Images 5.1 and 5.2 are the same, byte for byte, as in the first source upload.

### Known limits

- Wake on WLAN needs a patched Realtek driver. Linux `rtl8xxxu` does not support it.
- Wake on WLAN was tested on WPA2 with CCMP. A network that uses TKIP, or that
  protects management frames, wakes the host at each group key renewal. On TKIP
  networks the radio does not answer ARP requests while the host sleeps.
- If the access point restarts during the sleep, the radio turns off and cannot be
  woken, as with Realtek's firmware. The host reconnects when it next resumes.
- Testing covered one adapter, one robot and one router. WPA3 and AP mode with
  more than one client are untested.
