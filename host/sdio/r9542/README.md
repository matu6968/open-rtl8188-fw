# Dreame R9542 SDIO diagnostic

These sources were used to boot a RAM-only diagnostic on the R9542 and
exercise its RTL8189FS radio. See the [SDIO qualification results](../../../docs/rtl8188f/power-qualification.md#dreame-r9542-sdio).

## Build inputs

- Use the Lindenis V536 Linux 4.9 tree at the revision recorded in
  [bsp-commit](bsp-commit). Apply the
  [8189FS firmware-selection patch](../rtl8189fs-r9542-qualification.patch)
  before building. Use [station.config](station.config) for scanning
  and station bring-up. The first-boot config captures the earlier
  FPGA-platform trial. The [download-trace patch](firmware-download-trace.patch)
  is optional for diagnosing downloads.
- For GPIO wake, also apply the [FEL GPIO-wake patch](../r9542-fel-gpio-wake.patch)
  and use [gpio-wake.config](gpio-wake.config). The power qualification
  notes list the driver options for each profile.
- Use the DTS data from your own R9542. Provide the original DTB to the
  packer and supply the matching board DDR initialization image (FES1)
  separately to the boot tool.
- Build the SDIO driver and the [Wi-Fi rail helper](r9542_wifi_rail.c)
  against the same kernel build. For the rail helper, put the source
  and [Kbuild Makefile](wifi-rail.Makefile) in an external module
  directory as `r9542_wifi_rail.c` and `Makefile`, and build it with
  `make -C "$KERNEL_OUT" ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- M="$MODULE_DIR" modules`.
- Build the firmware with `make station-power-image` from the project
  root and supply the stock 15.2 NIC comparison input using
  [the fixture instructions](../../../docs/rtl8188f/power-qualification.md#comparison-inputs).

## Pack the RAM image

Stage the following in a local work directory. The kernel's
`gen_init_cpio` consumes a text manifest, so use paths without whitespace
for the diagnostic pack.

| Path in the work directory | Input |
| --- | --- |
| `zImage` | Matched R9542 kernel build |
| `kbuild/usr/gen_init_cpio` | Initramfs tool from that kernel build |
| `stripped/8189fs.ko`, `stripped/r9542_wifi_rail.ko` | Matched SDIO and power-rail modules |
| `busybox-armel/bin/busybox` | Static ARM EABI BusyBox |
| `armel/sbin/iw`, `armel/**/arm-linux-gnueabi/` | ARM EABI `iw` and its runtime libraries |
| `wpa_supplicant/wpa_supplicant`, `wpa_supplicant/wpa_cli` | ARM EABI WPA tools for the GPIO-wake profile |

From the project root, substitute your stock DTB and work directory:

```sh
bash host/sdio/r9542/pack-diagnostic.sh "$STOCK_DTB" "$WORK_DIR" station
```

Use `gpio-wake` as the last argument to include the RTC and GPIO wake
device-tree changes. The packer writes `diagnostic.dtb` and
`diagnostic.cpio.gz` in the work directory. Each pack uses the
built image as `rtl8189fs-source.bin`. The two test files in the
initramfs are selected with `fw_nic=rtl8189fs-source.bin` or
`fw_nic=rtl8189fs-stock.bin` when loading `8189fs.ko` in the
diagnostic shell.

## Boot and qualify

Build the UART loader from the project root with an ARM EABI cross
compiler. The SRAM loader entry is at `0x33000`.

```sh
arm-linux-gnueabi-gcc -march=armv7-a -marm -Os -ffreestanding \
    -fno-stack-protector -nostdlib -static -Wl,-Ttext=0x33000,-e,_start,--build-id=none \
    -o "$WORK_DIR/uart-loader.elf" host/sdio/r9542/uart-loader.S host/sdio/r9542/uart-loader.c
arm-linux-gnueabi-objcopy -O binary "$WORK_DIR/uart-loader.elf" "$WORK_DIR/uart-loader.bin"
python3 host/sdio/r9542/boot-sdio-uart.py "$FES1" --work-dir "$WORK_DIR" --serial "$SERIAL_PORT"
```

The boot tool uses PyUSB for FEL and `stty` for the serial console.
It verifies the SRAM transfer and uses the UART loader to verify the
kernel, device tree, and initramfs before booting Linux. The
`boot-sdio.py` helper preserves the older route for a prevalidated DDR
handoff. Use `uart-command.py --help` and `wake-trial.py --help` for
serial console and wake trial arguments. The wake tests require a
configured RTC fallback and the local sender address, broadcast address,
and radio MAC for packet trials.
