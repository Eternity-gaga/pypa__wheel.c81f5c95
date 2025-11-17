"""
Wheel command line tool (enable python -m wheel syntax)
"""

from __future__ import annotations

import sys


def main():  # needed for console script
    import wheel.cli

    sys.exit(wheel.cli.main())


if __name__ == "__main__":
    sys.exit(main())
