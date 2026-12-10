"""Locations shared by the standalone build and qualification tools."""

import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
CHIP = os.environ.get('CHIP', 'rtl8188f')
CHIP_DIR = PROJECT / 'chips' / CHIP
BUILD = PROJECT / 'build' / CHIP
FIXTURES = Path(os.environ.get(f'{CHIP.upper()}_FIXTURES', PROJECT / 'fixtures' / 'local'))
