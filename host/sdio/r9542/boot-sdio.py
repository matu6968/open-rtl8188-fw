"""Upload the SDIO test image into validated R9542 DDR and log the boot."""
import argparse
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import time

from fel import Fel
from usb.core import USBError

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("handoff", type=Path)
parser.add_argument("--work-dir", type=Path, required=True, help="directory with the prepared RAM boot files")
parser.add_argument("--serial", default="/dev/ttyACM0")
options = parser.parse_args()
options.handoff = options.handoff.resolve()

data = options.work_dir.resolve(strict=True)
pieces = (
    (data / "zImage", 0x42000000, 0x49200000),
    (data / "diagnostic.dtb", 0x49200000, 0x49400000),
    (data / "diagnostic.cpio.gz", 0x49400000, 0x5fff0000),
    (options.handoff, 0x28000, 0x29000),
)
subprocess.run(["stty", "-F", options.serial, "115200", "raw", "-echo", "-hupcl"], check=True)
fd = os.open(options.serial, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
try:
    with Fel() as fel:
        if fel.version()[:12] != b"AWUSBFEX" + struct.pack("<I", 0x00175500):
            raise RuntimeError("Unexpected FEL target")
        for image, address, limit in pieces:
            payload = image.read_bytes()
            if not payload or address + len(payload) > limit:
                raise RuntimeError(f"{image.name} exceeds its RAM range")
            for offset in range(0, len(payload), 65536):
                chunk = payload[offset:offset + 65536]
                fel.write(address + offset, chunk)
                if fel.read(address + offset, len(chunk)) != chunk:
                    raise RuntimeError(f"{image.name} failed readback at offset {offset:#x}")
            print(f"Verified {image.name} at {address:#x} ({len(payload)} bytes)", flush=True)
        print("Starting the RAM-only SDIO diagnostic", flush=True)
        try:
            fel.execute(0x28000)
        except USBError as error:
            print(f"FEL ended during handoff ({error})", flush=True)
    deadline = time.monotonic() + 55
    uart = bytearray()
    with (data / "boot-sdio.uart.log").open("wb") as log:
        while time.monotonic() < deadline:
            if select.select([fd], [], [], 0.25)[0]:
                chunk = os.read(fd, 4096)
                uart.extend(chunk)
                log.write(chunk)
                log.flush()
                sys.stdout.buffer.write(chunk)
                sys.stdout.flush()
                if b"sdio> " in uart:
                    break
    sys.exit(0 if b"sdio> " in uart else 1)
finally:
    os.close(fd)
