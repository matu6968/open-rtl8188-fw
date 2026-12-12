"""Run an RTC control or a directed magic-packet GPIO wake trial."""
import argparse
import os
from pathlib import Path
import re
import select
import socket
import sys
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("mode", choices=("rtc", "magic", "wrong-mac"))
parser.add_argument("--mac")
parser.add_argument("--source")
parser.add_argument("--broadcast")
parser.add_argument("--delay", type=int, default=15, help="seconds asleep before the packet")
parser.add_argument("--rtc", type=int, default=45, help="seconds before the fallback alarm")
parser.add_argument("--log", type=Path, required=True)
parser.add_argument("--serial", default="/dev/ttyACM0")
a = parser.parse_args()
rtc = 12 if a.mode == "rtc" else a.rtc
if a.mode != "rtc":
    if not a.source or not a.broadcast:
        parser.error("Provide --source and --broadcast for a packet trial")
    if not a.mac or not re.fullmatch(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}", a.mac):
        parser.error("Provide the live DUT MAC for a packet trial")
    mac = bytes.fromhex(a.mac.replace(":", ""))
    if a.mode == "wrong-mac":
        mac = bytes((mac[0] ^ 0x02,)) + mac[1:]
    packet = b"\xff" * 6 + mac * 16

fd = os.open(a.serial, os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
command = (
    "r=/sys/class/rtc/rtc0/wakealarm; echo 0 > \"$r\"; "
    f"echo +{rtc} > \"$r\" && cat \"$r\" && "
    "printf '\\nR9542-suspend-begin\\n' && "
    "echo freeze > /sys/power/state; x=$?; "
    "printf '\\nR9542-suspend-exit=%s\\n' \"$x\"; echo 0 > \"$r\"; "
    "cat /sys/power/pm_wakeup_irq 2>/dev/null; "
    "cat /sys/kernel/debug/wakeup_sources 2>/dev/null | grep -E '^wlan|^rtc'; "
    "grep -E 'r_pio|wlan|rtc' /proc/interrupts; "
    "iw dev wlan0 link; printf '\\nR9542-suspend-evidence-end\\n'\n"
).encode()
begin = finish = sent = None
output = bytearray()
try:
    if os.write(fd, command) != len(command):
        raise RuntimeError("Short serial write")
    with a.log.open("wb") as log:
        stop = time.monotonic() + rtc + 25
        while time.monotonic() < stop:
            if select.select([fd], [], [], 0.2)[0]:
                part = os.read(fd, 4096)
                output.extend(part)
                log.write(part)
                log.flush()
                sys.stdout.buffer.write(part)
                sys.stdout.buffer.flush()
                if begin is None and b"\nR9542-suspend-begin\r\n" in output:
                    begin = time.monotonic()
                if finish is None and re.search(rb"\nR9542-suspend-exit=\d+\r?\n", output):
                    finish = time.monotonic()
                if b"\nR9542-suspend-evidence-end\r\n" in output:
                    break
            if (a.mode != "rtc" and sent is None and begin is not None
                    and finish is None and time.monotonic() - begin >= a.delay):
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
                    sender.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    sender.bind((a.source, 0))
                    sender.sendto(packet, (a.broadcast, 9))
                sent = time.monotonic()
                print(f"Sent {a.mode} packet at +{sent - begin:.2f} s", flush=True)
    if begin is None or finish is None:
        raise RuntimeError("The target did not complete the suspend transaction")
    elapsed = finish - begin
    print(f"{a.mode} suspend elapsed {elapsed:.2f} s (RTC {rtc} s)")
    if b"\nR9542-suspend-exit=0\r\n" not in output:
        raise RuntimeError("The target rejected suspend")
    if a.mode == "magic":
        if sent is None or not sent <= finish < begin + rtc - 3:
            raise RuntimeError("The magic trial did not resume before the RTC fallback")
    elif elapsed < rtc - 3:
        raise RuntimeError("The control resumed before its RTC alarm")
finally:
    os.close(fd)
