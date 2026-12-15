# RTL8188EUS USB Wake on WLAN

The RTL8188EUS T-series vendor driver downloads a separate wake image
while suspending a linked station. It configures the wake filter and
reserved TX pages, then changes RX DMA ownership so the MCU can consume
receive descriptors during sleep. The v28.2 source image polls the
mailboxes and RX DMA, uses the hardware magic-packet match flag, and
publishes reason `0x21` before signaling USB wake. The driver reads the
reason, disarms the wake image and reloads the NIC image on resume.

This implementation covers USB station magic-packet wake. It stores
the vendor keep-alive and cipher parameters and prepares the wake
report. Extended standby, periodic keep-alive transmission, renewing
the group key during sleep, ARP/neighbor offloads, custom wake patterns,
GPIO/SDIO wake and AP wake are not implemented.

## Key renewal wakes the host

The image cannot renew a key itself. As the stock v28 image does, it reads
each received data frame addressed to the station and wakes the host for an
EAPOL key message: reason `0x01` for a pairwise key, and reason `0x02` for
a group key when the driver sets the rekey wake flag, which it does when
built without GTK offload. The frame stays in the FIFO for the driver.

Without this, the host slept through the renewal, lost the connection and
no longer woke for a broadcast magic packet. On a network that renews the
group key, the host now wakes at each renewal instead.

## Build and verification

```sh
make CHIP=rtl8188e station-qualification-image wake-usb-image
make CHIP=rtl8188e check check-wowlan
```

`build/rtl8188e/wowlan/wake-usb.bin` is the source wake image. It builds
without the stock firmware files and assumes the factory ROM in the
chip. The 3,576-byte image produced by SDCC 4.5.0 has SHA-256
`c4e7744c96ab4ea7c0060fcf71752aef9cd3df60b00f1469afecf3243ccfbb05`.
`make CHIP=rtl8188e check-hashes` verifies it.

The boot ROM routes interrupts with internal RAM byte `0x20`. SDCC placed
temporaries of an earlier 3,092-byte image there, which `check-wowlan`
now rejects. The trials below ran that earlier image, not this one.

`check-wowlan` uses `rtl8188e-bootrom.bin` and
`mp_8188e_t_fw_wowlan.bin` from the directory set by `RTL8188E_FIXTURES`
or `fixtures/local`. In the research checkout the script can also find
the wake fixture under `fw/blobs/rtl8188/hal8188e_t_fw-files/`.
The S-series wake image uses a different layout. The T-series stock
inventory has 15,517 reachable code bytes, 104 bytes of data and checksum,
240 bytes of vector padding, and 495 unresolved bytes.

The differential tests compare six host commands, the USB fields used
by command `0x80` and `0x81`, receive descriptor match flags, receive
ring alignment and wrap, and the EAPOL key message check. The source boot test exercises the mailbox
sequence and reports a simulated magic-packet match through the factory
ROM. `wake-rx-diagnostic` is a separate bench image used to isolate the
receive classifier in the local stock fixture. It contains vendor bytes
and is unnecessary for building or using `wake-usb-image`.

## Vendor driver trial

[build-vendor-module.sh](../../chips/rtl8188e/tools/build-vendor-module.sh) now
builds the control and source modules for the
[qualification series](../../chips/rtl8188e/README.md#hardware-qualification),
with power saving enabled. The steps below are the ones used for these trials.

Build the vendor checkout in a temporary directory. The test module
used vendor commit `491f34d` with
[`vendor-kernel-compat.patch`](../../chips/rtl8188e/tools/vendor-kernel-compat.patch)
to widen the PHY packet history, restrict group MIC extraction to TKIP
and set device addresses through the network-device API on Linux 7.0.
Apply that patch to the test copy before building. Build the baseline
from the original firmware arrays. To build the source wake trial,
replace the wake array and then rebuild the module.

```sh
python3 chips/rtl8188e/tools/embed_wowlan_test_image.py \
  build/rtl8188e/wowlan/wake-usb.bin "$vendor_copy"
make -C "$vendor_copy" CONFIG_WOWLAN=y CONFIG_WAKEUP_TYPE=0x1 CONFIG_RTW_DEBUG=y
```

Pass `--station-image build/rtl8188e/qualification/rtlwifi/rtl8188eufw.bin`
to the embed script to test the v28.1 source NIC image with v28.2 wake.
The [qualifier](../../chips/rtl8188e/tools/qualify_wowlan.py) takes the
module path, a WPA-Personal profile saved in NetworkManager, a waker
SSH destination and the LAN broadcast address. It uses the invoking
user's SSH credentials through `sudo`; preserve `SSH_AUTH_SOCK` when
authentication uses an agent. The waker runs `wakeonlan`. The host's
primary adapter should use a separate interface. The qualifier runs
s2idle with an RTC fallback and restores the original USB binding and
wake setting at the end of each run.

```sh
sudo --preserve-env=SSH_AUTH_SOCK python3 chips/rtl8188e/tools/qualify_wowlan.py \
  --module "$vendor_copy/8188eu.ko" --profile "$profile" \
  --waker "$waker" --broadcast "$broadcast" --waker-delay 28
```

Add `--wrong-mac` to verify that the host stays asleep until the RTC
alarm. The JSON result reports the wake trigger and link retention
separately.

| NIC | Wake image | Packet | Result |
| --- | --- | --- | --- |
| Stock v28.0 | Stock v28.0 | Matching MAC | Early resume, reason `0x21`, stock NIC reloaded |
| Stock v28.0 | Stock v28.0 | Wrong MAC | 43.11 s asleep, RTC fallback, reason `0x00` |
| Stock v28.0 | Source v28.2 | Matching MAC | 24.94 s asleep, reason `0x21`, stock NIC reloaded |
| Stock v28.0 | Source v28.2 | Wrong MAC | 54.11 s asleep, RTC fallback, reason `0x00` |
| Source v28.1 | Source v28.2 | Matching MAC | 25.04 s asleep, reason `0x21`, source NIC reloaded |

The test device was RTL8188EUS `0bda:8179` rev D with ROM version 0,
connected directly to the host's xHCI root hub. The station associated
before suspend on each trial. The dongle reported USB `-EPROTO` and
disconnected shortly after resume with both stock and source wake
images, including after RTC wake. It enumerated again and rebound to
`rtl8xxxu` during cleanup. Wake triggering passed. Post-resume link
retention was unresolved on that host and kernel (7.0.0-44). The
[qualification series](../../QUALIFICATION.md#rtl8188eus-wake-on-wlan) ran
on 7.0.0-48 and did not see the disconnect, with stock and source images.
