"""Load the selected chip's chip.py as `chip`."""

import importlib.util

from paths import CHIP_DIR

_spec = importlib.util.spec_from_file_location('chip', CHIP_DIR / 'chip.py')
chip = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chip)
