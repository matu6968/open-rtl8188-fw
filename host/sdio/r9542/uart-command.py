"""Run one command in the R9542 diagnostic console and capture its output."""
import argparse
import os
import select
import subprocess
import sys
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("command")
parser.add_argument("--timeout", type=int, default=15)
parser.add_argument("--serial", default="/dev/ttyACM0")
options = parser.parse_args()
subprocess.run(
    ["stty", "-F", options.serial, "115200", "raw", "-echo", "-hupcl",
     "-crtscts", "-ixon", "-ixoff"], check=True,
)
fd = os.open(options.serial, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
try:
    command = options.command.encode()
    if any(char in command for char in (b"\r", b"\n")) or len(command) > 1024:
        raise ValueError("Expected a single short shell command")
    os.write(fd, command + b"; printf '\\nR9542-command-rc=%s\\n' \"$?\"\n")
    output = bytearray()
    deadline = time.monotonic() + options.timeout
    while time.monotonic() < deadline:
        if select.select([fd], [], [], 0.25)[0]:
            data = os.read(fd, 4096)
            output.extend(data)
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
            marker = b"\nR9542-command-rc="
            if marker in output:
                result = output.split(marker)[-1]
                if b"\n" in result:
                    sys.exit(int(result.splitlines()[0]))
    raise RuntimeError("The diagnostic shell did not return")
finally:
    os.close(fd)
