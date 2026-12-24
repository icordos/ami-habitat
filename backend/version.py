from pathlib import Path
import sys


def version():
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return (root / "VERSION").read_text(encoding="utf-8").strip()
