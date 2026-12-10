"""The Realtek firmware download container: header, payload and XOR checksum."""

from chip_config import chip

CODE_BASE = chip.CODE_BASE
HEADER_SIZE = 32
CHECKSUM_SIZE = 2
MAX_PAYLOAD = chip.MAX_PAYLOAD


def word_xor(data):
    if len(data) % 2:
        raise ValueError('word checksum requires an even payload length')
    checksum = 0
    for offset in range(0, len(data), 2):
        checksum ^= data[offset] | (data[offset + 1] << 8)
    return checksum


def pack(header, code):
    if len(header) != HEADER_SIZE:
        raise ValueError('invalid firmware header length')
    payload = bytes(code)
    if len(payload) % 2:
        payload += b'\x00'
    size = len(payload) + CHECKSUM_SIZE
    if size > MAX_PAYLOAD:
        raise ValueError('firmware exceeds the download window')
    header = bytearray(header)
    header[12:14] = size.to_bytes(2, 'little')
    return bytes(header) + payload + word_xor(payload).to_bytes(2, 'little')


def unpack(image):
    header = image[:HEADER_SIZE]
    payload = image[HEADER_SIZE:]
    if len(header) != HEADER_SIZE or int.from_bytes(header[:2], 'little') & 0xFFF0 != chip.SIGNATURE & 0xFFF0:
        raise ValueError('invalid firmware signature')
    if not CHECKSUM_SIZE < len(payload) <= MAX_PAYLOAD:
        raise ValueError('invalid firmware payload size')
    if len(payload) != int.from_bytes(header[12:14], 'little'):
        raise ValueError('firmware payload length differs from the header')
    if word_xor(payload):
        raise ValueError('firmware payload checksum mismatch')
    return header, payload
