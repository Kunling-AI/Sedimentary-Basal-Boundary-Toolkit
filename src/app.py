"""Compatibility launch entrypoint for the sediment profile toolkit.

Start: python src/app.py --port 8892
HTTP routing, task use cases and extraction are implemented in their own modules.
State and Handler remain exported for existing local integrations.
"""
from pathlib import Path
import sys

SOURCE_ROOT = Path(__file__).resolve().parent
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from toolkit_config import APP_BUILD, ENGINE_VERSION, PROJECT_ROOT
from services.state import State
from server.handler import Handler
from server.bootstrap import main

__all__ = ["State", "Handler", "APP_BUILD", "ENGINE_VERSION", "PROJECT_ROOT", "main"]

if __name__ == "__main__":
    main()
