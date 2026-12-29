"""Build the Windows one-file executable for automatic part dimensioning.

The executable is intentionally limited to the Tkinter part workflow.  Drawing
previews use the Python scripts `guided_dimension_cli.py` and
`guided_dimension.py`; they are not hidden behind an automatic-save executable.

Run this script with the 64-bit Python used for development on that PC:
    python -m pip install pywin32 pyinstaller
    python build_auto_dimension_exe.py

No executable is produced by the Linux development container.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_NAME = "CotationAutoSolidWorks2023"


def main() -> int:
    if os.name != "nt":
        raise SystemExit(
            "La construction de l’.exe doit être faite sous Windows, avec Python 64 bits, "
            "pywin32 et PyInstaller. Aucun .exe n’a été généré dans le conteneur Linux."
        )
    try:
        import pythoncom  # noqa: F401
        import PyInstaller  # noqa: F401
    except ImportError as exc:
        raise SystemExit(
            "Installez les outils de build dans le Python 64 bits utilisé : "
            "python -m pip install pywin32 pyinstaller"
        ) from exc

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        APP_NAME,
        "--collect-all",
        "pywin32",
        "auto_dimension_app.py",
    ]
    print("Construction de", APP_NAME + ".exe", file=sys.stderr)
    subprocess.run(command, cwd=ROOT, check=True)
    executable = ROOT / "dist" / f"{APP_NAME}.exe"
    if not executable.is_file():
        raise SystemExit(f"PyInstaller a terminé sans produire {executable}")
    print(executable)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
