"""Constants of the RTL8188F family firmware, read by the shared tools.

chip.mk repeats CODE_BASE for the linker rules.
"""

# CODE address where the ROM expects the downloaded payload.
CODE_BASE = 0x8000
# RTL8188FTV rev B, ROM 0 reads firmware RAM only through CODE 0xdfff.
STATION_RAM_END = 0xe000
# Static internal RAM the compiler may claim (see tools/size_report.py).
STATIC_IRAM_LIMIT = 9
# Largest payload the download window accepts.
MAX_PAYLOAD = 0x8000

# Download header fields written into station images.
SIGNATURE = 0x88f1
CATEGORY = 0x10
WOWLAN_CATEGORY = 0x30
VERSION = 5

# XDATA bytes the heartbeat diagnostic writes A5, 5A and A5 to.
HEARTBEAT_ADDRESSES = (0x01f0, 0x01f1, 0x01f5)
