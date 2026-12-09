"""Lançador usado pelo PyInstaller (e alternativa a ``python -m gravatrabalho``)."""
import sys

from gravatrabalho.main import main

if __name__ == "__main__":
    sys.exit(main())
