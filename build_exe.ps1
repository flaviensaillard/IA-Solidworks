# Alice — construction de l'executable Windows (equivalent PowerShell de build_exe.bat)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== Alice - construction de l'executable Windows ==="
Write-Host "Installation/mise a jour des outils (pyinstaller, customtkinter, pillow, pywin32)..."
py -3.11 -m pip install --upgrade pyinstaller pillow customtkinter pywin32
if ($LASTEXITCODE -ne 0) { throw "Echec de l'installation pip. Verifie que Python 3.11 est installe (py -3.11)." }

Write-Host ""
Write-Host "Construction de Alice.exe (quelques minutes la premiere fois)..."
py -3.11 -m PyInstaller --clean --noconfirm alice.spec
if ($LASTEXITCODE -ne 0) { throw "Echec du build PyInstaller." }

if (Test-Path "dist\Alice.exe") { Remove-Item -Force "dist\Alice.exe"; Write-Host "Ancien fichier unique dist\Alice.exe supprime (remplace par le dossier dist\Alice)." }

Write-Host ""
Write-Host "OK : lance dist\Alice\Alice.exe"
Write-Host "(Ollama + modele doivent etre installes separement, comme aujourd'hui.)"
