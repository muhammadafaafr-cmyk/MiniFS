"""Pytest configuration for GUI tests ensuring deterministic offscreen Qt rendering."""

from __future__ import annotations

import os

if os.environ.get("MINIFS_GUI_LIVE_DISPLAY") != "1":
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
