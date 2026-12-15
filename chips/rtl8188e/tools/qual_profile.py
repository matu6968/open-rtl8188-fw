"""What tools/usb_qualify.py needs to know about the RTL8188EUS."""

import hashlib
import json
from collections import namedtuple
from pathlib import Path

LABEL = 'RTL8188EUS'
USB_ID = ('0bda', '8179')
FIRMWARE_NAME = 'rtl8188eufw.bin'
# rtl8xxxu offers no AP mode on this chip.
SERIES = ('station', 'power', 'usbsuspend', 'pm', 'wow', 'overnight')

# Images that make builds, relative to the chip's build directory.
BUILT = {
    'open': 'qualification/rtlwifi/rtl8188eufw.bin',
    'wow': 'wowlan/wake-usb.bin',
}
BUILD_COMMAND = 'make CHIP=rtl8188e station-qualification-image wake-usb-image'
# Reference images: name -> (path below a fixtures directory, SHA-256). The vendor
# driver's NIC image is the same file as the one linux-firmware ships.
REFERENCES = {
    'stock': ('rtl8188eufw.bin',
              '2ff74315287529dec2e50eb57d6e0c97d2116f28ae166773ccdf93b6360000c4'),
    'vendor': ('hal8188e_t_fw-files/mp_8188e_t_fw_nic.bin',
               '2ff74315287529dec2e50eb57d6e0c97d2116f28ae166773ccdf93b6360000c4'),
    'vendor-wow': ('hal8188e_t_fw-files/mp_8188e_t_fw_wowlan.bin',
                   'ba4fc048be39d0e7027024e0bc2c0d03e8a0d8a1c5fbc25dc1a153c21aacabf6'),
}

CANDIDATES = ['open', 'stock']                # rtl8xxxu series
POWER_IMAGES = ['vendor', 'open']             # control first
WOW_PAIRS = [('vendor', 'vendor-wow'), ('open', 'wow')]   # control first
# The control does not repeat the two hour sleep.
WOW_SKIP = {('vendor', 'vendor-wow'): ('long',)}
SMOKE_IMAGE = 'open'
SMOKE_POWER_IMAGE = 'open'

VENDOR_MODULE = '8188eu'                      # module name, as rmmod takes it
VENDOR_PROC = '8188eu'                        # directory in /proc/net
VENDOR_BUILD_SCRIPT = 'chips/rtl8188e/tools/build-vendor-module.sh'
VENDOR_FIRMWARE_DIR = Path('/lib/firmware/updates/rtl8188e-qual')     # unused: images are built in

# How this chip's MAC registers look in power saving is not assumed. The harness
# records them and compares the source image with the control.
ASLEEP = AWAKE = IPS_ASLEEP = None
# This driver keeps the firmware running when idle, as the RTL8188F's does.
IPS_KEEPS_FIRMWARE = True
# This driver does not log whether the firmware renewed the group key.
REKEY_MARKER = None

DIAGNOSTIC_REGISTERS = (
    ('mcutst_01c0', 0x01c0, 4),
    ('trace_01c4', 0x01c4, 4),
    ('pending_mailboxes', 0x01cc, 1),
    ('mcu_download', 0x0080, 1),
    ('interrupt_mask', 0x00b0, 4),
    ('interrupt_status', 0x00b4, 4),
)

# As for the RTL8188F (see its profile), with two differences. Neither image renews
# the group key itself: both wake the host for it (wake_on_rekey), and so the long
# sleep runs without renewals. The source wake image does not answer ARP, so that
# test only records what each image does.
WOW_TESTS = {
    'magic': {'cycles': 10, 'magic_at': 30, 'alarm': 70},
    'stay': {'cycles': 3, 'alarm': 45},
    'arp': {'cycles': 3, 'magic_at': 30, 'alarm': 70, 'unicast': True, 'info': True},
    'rekey': {'cycles': 3, 'alarm': 70, 'rekey': 30, 'wake_on_rekey': True},
    'reboot': {'cycles': 1, 'alarm': 150, 'reboot': True},
    'long': {'cycles': 1, 'magic_at': 7200, 'alarm': 7290},
}

VendorStart = namedtuple('VendorStart', 'ko parameters name report nic_marker wow_marker')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def vendor_module(images, nic, wow, directory):
    """The driver has its images built in: find the module that holds these.

    build-vendor-module.sh writes each module's image hashes beside it.
    """
    wanted = {'nic': digest(images[nic])}
    if wow:
        wanted['wow'] = digest(images[wow])
    for manifest in sorted(directory.glob(f'{VENDOR_MODULE}-*.json')):
        held = json.loads(manifest.read_text())
        if all(held.get(key) == value for key, value in wanted.items()):
            return manifest.with_suffix('.ko')
    raise ValueError(f'no module in {directory} holds {nic}'
                     f'{" and " + wow if wow else ""}; build them with {VENDOR_BUILD_SCRIPT}')


def vendor_start(images, nic, wow, directory):
    ko = vendor_module(images, nic, wow, directory)
    size = images[nic].stat().st_size
    report = {'module': ko.name}
    wow_marker = None
    if wow:
        report['wowlan_firmware'] = f'{ko.name}: {wow}'
        wow_marker = f'rtl8188e_FirmwareDownload fw:WoWLAN, size: {images[wow].stat().st_size}'
    # The driver's Makefile sets the log level to none. The tests read its messages:
    # which image it loaded, commands the firmware missed, and lost connections.
    return VendorStart(ko, ['rtw_drv_log_level=4'], f'{ko.name}: {nic}', report,
                       f'rtl8188e_FirmwareDownload fw:NIC, size: {size}', wow_marker)
