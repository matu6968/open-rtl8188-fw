"""Make the chip-independent tools importable and select this chip.

Import this first in every script in this directory.
"""
import os
import sys
from pathlib import Path

_CHIP_DIR = Path(__file__).resolve().parents[1]
os.environ['CHIP'] = _CHIP_DIR.name
sys.path.insert(0, str(_CHIP_DIR.parents[1] / 'tools'))
