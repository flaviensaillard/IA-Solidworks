"""Supported command-line entrypoint for the native SOLIDWORKS extractor.

The implementation remains in ``solidworks_probe`` to preserve the Python API
used by existing review tooling. New collection runs should call this module.
"""

from __future__ import annotations

import sys
from typing import Sequence

if __package__:
    from .solidworks_probe import main as _implementation_main
else:  # Executed directly with ``py -3.11 tools/solidworks_extractor.py``.
    from solidworks_probe import main as _implementation_main


def main(argv: Sequence[str] | None = None) -> int:
    """Run the production extractor CLI."""
    return _implementation_main(list(argv) if argv is not None else None, tool_name="solidworks_extractor")


if __name__ == "__main__":
    raise SystemExit(main())
