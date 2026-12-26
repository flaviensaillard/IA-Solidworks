@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo === Alice - construction de l'executable Windows ===
echo Installation/mise a jour des outils (pyinstaller, customtkinter, pillow, pywin32)...
py -3.11 -m pip install --upgrade pyinstaller pillow customtkinter pywin32
if errorlevel 1 (
    echo.
    echo ECHEC de l'installation pip. Verifie que Python 3.11 est installe (py -3.11).
    pause
    exit /b 1
)

echo.
echo Construction de Alice.exe ^(quelques minutes la premiere fois^)...
py -3.11 -m PyInstaller --clean --noconfirm alice.spec
if errorlevel 1 (
    echo.
    echo ECHEC du build PyInstaller.
    pause
    exit /b 1
)

echo.
echo OK : lance dist\Alice.exe
echo ^(Ollama + modele doivent etre installes separement, comme aujourd'hui.^)
pause
