"""Compatibility entry point for the previous command-line helper."""
from pathlib import Path
import runpy

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).with_name("buildseal.py")), run_name="__main__")
