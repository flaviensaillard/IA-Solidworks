# -*- mode: python ; coding: utf-8 -*-
"""Packaging PyInstaller — « vrai logiciel » Alice.exe.

Build (sur le PC Windows) :
    py -3.11 -m PyInstaller --clean --noconfirm alice.spec
ou double-clic sur build_exe.bat.

ONEFILE = False -> dist\Alice\Alice.exe + _internal (defaut : demarrage direct,
                    sans extraction temporaire — fiable face aux antivirus)
ONEFILE = True  -> dist\Alice.exe (fichier unique ; extraction dans
                    %TEMP%\_MEI a chaque lancement — sensible aux antivirus)
"""

import os

ONEFILE = False

SPECDIR = os.path.dirname(os.path.abspath(SPEC))

_datas = [
    (os.path.join(SPECDIR, "regles_matiere_traitement.csv"), "."),
    (os.path.join(SPECDIR, "logo_application_round.png"), "."),
    (os.path.join(SPECDIR, "alice.ico"), "."),
]
_binaries = []
_hidden = [
    "win32com.client",
    "pythoncom",
    "pywintypes",
    "solidworks_probe",
    "solidworks_model_geometry",
    "analyze_drawing",
    "cotation_plan",
    "schema_dimxpert",  # §123 : schéma DimXpert maison (import paresseux dans cotation_plan)
    "cotation_pose",
    "cotation_extraction",
    "customtkinter",
    "PIL.Image",
    "darkdetect",
]
try:
    from PyInstaller.utils.hooks import collect_all

    _ct_datas, _ct_binaries, _ct_hidden = collect_all("customtkinter")
    _datas += _ct_datas
    _binaries += _ct_binaries
    _hidden += _ct_hidden
except Exception:
    pass

a = Analysis(
    [os.path.join(SPECDIR, "alice_app.py")],
    pathex=[SPECDIR],
    binaries=_binaries,
    datas=_datas,
    hiddenimports=_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["matplotlib", "numpy", "pandas", "PyQt5", "PyQt6", "PySide2", "PySide6"],
    noarchive=False,
)
pyz = PYZ(a.pure)

_icon = os.path.join(SPECDIR, "alice.ico")
if ONEFILE:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="Alice",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        icon=_icon,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="Alice",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        icon=_icon,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="Alice",
    )
