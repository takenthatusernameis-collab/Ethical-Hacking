#!/usr/bin/env python
"""Entry point for the ethscan CLI."""

import os
import sys

_script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path = [p for p in sys.path if os.path.abspath(p) != _script_dir]
sys.path.insert(0, os.path.dirname(_script_dir))

from ethscan.cli import cli

if __name__ == "__main__":
    cli()
