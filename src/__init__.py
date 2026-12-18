"""Semantic Architecture Context (SAC) engine package."""

from __future__ import annotations

import os as _os
import sys as _sys

_SRC_DIR = _os.path.dirname(_os.path.abspath(__file__))
if _SRC_DIR not in _sys.path:
    _sys.path.insert(0, _SRC_DIR)
