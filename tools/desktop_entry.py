"""PyInstaller entry point (absolute imports also work outside a package)."""
from backend.desktop import main

if __name__ == "__main__":
    raise SystemExit(main())
