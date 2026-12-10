#!/usr/bin/env python3
"""Extract the pinned USB 15.2 comparison images from the vendor C arrays."""

import argparse
import hashlib
import re
import tempfile
from pathlib import Path

import _shared  # noqa: F401
from firmware_image import unpack
from paths import FIXTURES


def extract(source, mode, digest):
    symbol = f'array_mp_8188f_fw_{mode}'
    match = re.search(rf'\b{symbol}\s*\[\s*\]\s*=\s*\{{([^}}]*)\}}', source)
    if not match:
        raise ValueError(f'{symbol} is missing from the vendor source')
    data = bytes(int(byte, 16) for byte in re.findall(r'0x[0-9a-fA-F]{2}\b', match[1]))
    unpack(data)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f'{symbol} does not match the USB 15.2 reference')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='vendor hal/rtl8188f/hal8188f_fw.c')
    parser.add_argument('--output-dir', type=Path, default=FIXTURES / 'hal8188f_fw-files')
    args = parser.parse_args()
    try:
        source = args.source.read_text()
        references = (
            ('nic', 'ac0bb7ff18693b85ffbe7bdc03dde04595e9c0456f5f962b5f25a8d7580705ae'),
            ('wowlan', '8d21b2f69b70bc4bd698d92e6652138e9c52fd25c067e93da1f481e6b3a8d60c'),
        )
        images = [(args.output_dir / f'mp_8188f_fw_{mode}.bin', extract(source, mode, digest))
                  for mode, digest in references]
        for path, data in images:
            if path.exists() and path.read_bytes() != data:
                raise ValueError(f'{path} already contains a different image')
        args.output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.output_dir) as temporary:
            for path, data in images:
                staged = Path(temporary) / path.name
                staged.write_bytes(data)
                try:
                    path.hardlink_to(staged)
                except FileExistsError:
                    if path.read_bytes() != data:
                        raise
                print(f'{path} ({len(data)} bytes)')
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
