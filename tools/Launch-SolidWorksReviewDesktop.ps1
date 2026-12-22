#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateNotNullOrEmpty()]
    [string]$PythonLauncher = 'py',
    [ValidatePattern('^\d+\.\d+$')]
    [string]$PythonVersion = '3.11'
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$pythonApplication = Get-Command -Name $PythonLauncher -CommandType Application -ErrorAction SilentlyContinue
if ($null -eq $pythonApplication) {
    throw "Lanceur Python introuvable : $PythonLauncher"
}

$env:PYTHONPATH = Join-Path $ProjectRoot 'src'
& $pythonApplication.Source "-$PythonVersion" '-m' 'solidworks_review.desktop'
$applicationExitCode = $LASTEXITCODE
if ($applicationExitCode -ne 0) {
    throw "SolidWorks Review Desktop s'est arrêté avec le code $applicationExitCode. Vérifie Python $PythonVersion et Tcl/Tk."
}
