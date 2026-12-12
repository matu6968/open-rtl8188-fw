"""Constants of the RTL8188E family firmware, read by the shared tools.

chip.mk repeats CODE_BASE for the linker rules. The USB NIC image is 16 KB
at 0x4000. I-cut parts accept a 32 KB download; that limit is not used here.
"""

# CODE address where the ROM expects the downloaded payload.
CODE_BASE = 0x4000
# T-cut download budget. The vendor NIC payload ends well below this.
STATION_RAM_END = 0x8000
# Static internal RAM through register bank zero and the compiler frame pointer.
STATIC_IRAM_LIMIT = 9
# Largest payload the T-cut download window accepts.
MAX_PAYLOAD = 0x4000

# Download header fields of the vendor USB NIC image.
SIGNATURE = 0x88e1
CATEGORY = 0x10
WOWLAN_CATEGORY = 0x30
VERSION = 28

# XDATA bytes the heartbeat diagnostic writes A5, 5A and A5 to.
HEARTBEAT_ADDRESSES = (0x01f0, 0x01f1, 0x01f5)
