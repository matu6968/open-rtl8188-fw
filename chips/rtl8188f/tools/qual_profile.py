"""What tools/usb_qualify.py needs to know about the RTL8188F."""

import shutil
from collections import namedtuple
from pathlib import Path

from paths import BUILD, PROJECT

LABEL = 'RTL8188F'
USB_ID = ('0bda', 'f179')
FIRMWARE_NAME = 'rtl8188fufw.bin'
SERIES = ('station', 'ap', 'power', 'usbsuspend', 'pm', 'wow', 'overnight')

# Images that make builds, relative to the chip's build directory.
BUILT = {
    'open': 'rtlwifi/rtl8188fufw.bin',
    'power': 'usb-power/rtlwifi/rtl8188fufw.bin',
    'wow': 'wowlan/rtlwifi/rtl8188fufw_wowlan.bin',
}
BUILD_COMMAND = 'make station-image station-power-image station-wowlan-image'
# Reference images: name -> (path below a fixtures directory, SHA-256).
REFERENCES = {
    'stock': ('rtl8188fufw.bin',
              'e6189d6d7032b83f0ed4284629c43db66262449a866f33fd329e611239f62e1f'),
    'vendor': ('hal8188f_fw-files/mp_8188f_fw_nic.bin',
               'ac0bb7ff18693b85ffbe7bdc03dde04595e9c0456f5f962b5f25a8d7580705ae'),
    'vendor-wow': ('hal8188f_fw-files/mp_8188f_fw_wowlan.bin',
                   '8d21b2f69b70bc4bd698d92e6652138e9c52fd25c067e93da1f481e6b3a8d60c'),
}

CANDIDATES = ['open', 'power', 'stock']       # rtl8xxxu series
POWER_IMAGES = ['power', 'vendor']            # vendor-driver power-saving series
WOW_PAIRS = [('power', 'wow')]                # (running image, image loaded for suspend)
WOW_SKIP = {}                                 # pair -> tests left out by default
SMOKE_IMAGE = 'open'
SMOKE_POWER_IMAGE = 'power'

VENDOR_MODULE = '8188fu'                      # module name, as rmmod takes it
VENDOR_PROC = 'rtl8188fu'                     # directory in /proc/net
VENDOR_BUILD_SCRIPT = 'chips/rtl8188f/tools/build-vendor-module.sh'
VENDOR_FIRMWARE_DIR = Path('/lib/firmware/updates/rtl8188f-qual')

# MAC registers that show power saving.
ASLEEP = {'cr': 0x3f, 'txpause': 0xff}
AWAKE = {'cr': 0xff, 'txpause': 0x00}
IPS_ASLEEP = {'cr': 0x3f, 'txpause': 0xff, 'mcufwdl': 0xc6, 'hmetfr': 0}
# Idle power saving must neither disable the card nor download the image again.
IPS_KEEPS_FIRMWARE = True
# What the driver logs on resume when the firmware renewed the group key.
REKEY_MARKER = '[AOAC-RPT] rekey_ok - 1'

DIAGNOSTIC_REGISTERS = (
    ('mcutst_01c0', 0x01c0, 4),     # bit 1: mailbox counters out of step; bit 8: queue full
    ('trace_01c4', 0x01c4, 4),      # last function the firmware marked
    ('pending_mailboxes', 0x01cc, 1),
    ('expected_mailbox', 0x008a, 1),
    ('mcu_download', 0x0080, 1),
    ('interrupt_mask', 0x0130, 4),
    ('interrupt_status', 0x0134, 4),
)

# The router's timed actions, in seconds from just before the suspend:
#   magic_at  send magic packets. Without it the computer must sleep until the alarm.
#   unicast   first drop the adapter from the router's ARP cache, so that it must answer
#             while asleep, and send the magic packets to its own address only.
#   reboot    reboot the access point, which loses the link during the sleep.
# rekey is the interval at which the access point renews the group key.
WOW_TESTS = {
    'magic': {'cycles': 10, 'magic_at': 30, 'alarm': 70},
    'stay': {'cycles': 3, 'alarm': 45},
    'arp': {'cycles': 3, 'magic_at': 30, 'alarm': 70, 'unicast': True},
    'rekey': {'cycles': 3, 'magic_at': 90, 'alarm': 130, 'rekey': 30},
    'reboot': {'cycles': 1, 'alarm': 150, 'reboot': True},
    'long': {'cycles': 1, 'magic_at': 7200, 'alarm': 7290, 'rekey': 600},
}

VendorStart = namedtuple('VendorStart', 'ko parameters name report nic_marker wow_marker')


def vendor_module(images, nic, wow, directory):
    """The patched driver loads images by name, so one module serves them all."""
    return directory / f'{VENDOR_MODULE}.ko'


def vendor_start(images, nic, wow, directory):
    """Stage the images and return how to load the driver with them."""
    VENDOR_FIRMWARE_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(images[nic], VENDOR_FIRMWARE_DIR / f'{nic}.bin')
    firmware = f'{VENDOR_FIRMWARE_DIR.name}/{nic}.bin'
    parameters = [f'fw_nic={firmware}']
    report = {}
    if wow:
        shutil.copyfile(images[wow], VENDOR_FIRMWARE_DIR / f'{wow}.bin')
        report['wowlan_firmware'] = f'{VENDOR_FIRMWARE_DIR.name}/{wow}.bin'
        parameters.append(f'fw_wowlan={report["wowlan_firmware"]}')
    return VendorStart(vendor_module(images, nic, wow, directory), parameters, firmware, report,
                       f'Selected RTL8188F NIC image', 'Selected RTL8188F WoWLAN image')
