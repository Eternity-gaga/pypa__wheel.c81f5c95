"""
Wheel command line tool (enable python -m wheel syntax)
"""

from __future__ import annotations

import sys


def main():
    """TODO: Implement this function"""
    from wheel.cli import main as wheel_main
    return wheel_main()


if __name__ == "__main__":
    sys.exit(main())
