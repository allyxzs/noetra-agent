"""Permite executar o Noetra com ``python -m noetra``."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
