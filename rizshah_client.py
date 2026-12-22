"""RIZSHAH Windows client entry point (PyInstaller target).

Run from source:  python rizshah_client.py
Frozen build:     RIZSHAH.exe  (see packaging/RIZSHAH.spec)
"""
import sys

from rizshah.client.hud import main

if __name__ == "__main__":
    sys.exit(main())
