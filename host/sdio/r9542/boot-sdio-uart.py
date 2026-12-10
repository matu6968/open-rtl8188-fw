"""Start the SRAM DDR loader over FEL and transfer the Linux image over UART."""
import argparse
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import termios
import time
import zlib

from usb.core import USBError

from fel import Fel

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("fes", type=Path)
parser.add_argument("--work-dir", type=Path, required=True, help="directory with the prepared RAM boot files")
parser.add_argument("--serial", default="/dev/ttyACM0")
options = parser.parse_args()
options.fes = options.fes.resolve()

data = options.work_dir.resolve(strict=True)


def baud(rate):
    subprocess.run(
        ["stty", "-F", options.serial, str(rate), "raw", "-echo", "-hupcl",
         "-crtscts", "-ixon", "-ixoff"], check=True,
    )


def receive(fd, marker, timeout, log=None):
    payload = bytearray()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not select.select([fd], [], [], 0.25)[0]:
            continue
        chunk = os.read(fd, 4096)
        payload.extend(chunk)
        if log is not None:
            log.write(chunk)
            log.flush()
            sys.stdout.buffer.write(chunk)
            sys.stdout.buffer.flush()
        if b"!" in payload and marker in (b">", b"+"):
            raise RuntimeError(f"Target rejected transfer: {payload!r}")
        if marker in payload:
            return
    raise RuntimeError(f"UART did not report {marker!r}, received {payload[-100:]!r}")


def send(fd, blob):
    while blob:
        size = os.write(fd, blob)
        blob = blob[size:]
    termios.tcdrain(fd)


baud(115200)
fd = os.open(options.serial, os.O_RDWR | os.O_NOCTTY)
try:
    termios.tcflush(fd, termios.TCIOFLUSH)
    with Fel() as fel:
        if fel.version()[:12] != b"AWUSBFEX" + struct.pack("<I", 0x00175500):
            raise RuntimeError("Unexpected FEL target")
        for address, payload in (
            (0x28000, options.fes.read_bytes()),
            (0x33000, (data / "uart-loader.bin").read_bytes()),
            (0x3f210, bytes(136)),
        ):
            fel.write(address, payload)
            if fel.read(address, len(payload)) != payload:
                raise RuntimeError(f"Failed SRAM readback at {address:#x}")
        print("Verified FES1 and the UART loader in SRAM", flush=True)
        try:
            fel.execute(0x33000)
        except USBError as error:
            print(f"FEL ended during handoff ({error})", flush=True)
    with (data / "boot-sdio-serial.uart.log").open("wb") as log:
        receive(fd, b"Send U at 115200.", 20, log)
        send(fd, b"U")
        baud(500000)
        time.sleep(0.15)
        send(fd, b"?")
        receive(fd, b"R", 5)
        for image in (
            data / "zImage", data / "diagnostic.dtb",
            data / "diagnostic.cpio.gz",
        ):
            payload = image.read_bytes()
            send(fd, struct.pack("<II", len(payload), zlib.crc32(payload)))
            receive(fd, b">", 3)
            for offset in range(0, len(payload), 512):
                chunk = payload[offset:offset + 512]
                send(fd, chunk)
                last = offset + len(chunk) == len(payload)
                receive(fd, b"+" if last else b"~", 4)
                if offset and offset % (512 * 512) == 0:
                    print(f"{image.name}: transferred {offset}/{len(payload)} bytes", flush=True)
            print(f"UART verified {image.name} ({len(payload)} bytes)", flush=True)
        send(fd, b"B")
        baud(115200)
        receive(fd, b"sdio> ", 60, log)
finally:
    baud(115200)
    os.close(fd)
