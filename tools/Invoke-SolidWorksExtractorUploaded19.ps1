#Requires -Version 5.1
[CmdletBinding()]
param(
    [string]$ProjectRoot = '',
    [ValidateNotNullOrEmpty()]
    [string]$PythonLauncher = 'py',
    [ValidatePattern('^\d+\.\d+$')]
    [string]$PythonVersion = '3.11',
    [string]$OutputRoot = $env:TEMP,
    [ValidateRange(19, 19)]
    [int]$ExpectedDrawingCount = 19
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = Split-Path -Parent $PSScriptRoot
}
$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
if ([string]::IsNullOrWhiteSpace($OutputRoot)) {
    throw 'Dossier de sortie absent : renseigne -OutputRoot ou vérifie la variable TEMP.'
}

$extractor = Join-Path $PSScriptRoot 'solidworks_extractor.py'
if (-not (Test-Path -LiteralPath $extractor -PathType Leaf)) {
    throw "Extracteur absent : $extractor"
}

# Exact audited 19-file cohort. An additional CAD pair in the repository is
# intentionally not included unless the cohort is explicitly changed here.
$targetNames = @(
    '24-019-4111', '24-019-4112', '24-019-4116', '24-019-4121', '24-019-4122',
    '24-019-4123', '24-019-4126', '24-019-4151', '24-019-4152', '24-019-4155',
    '24-019-4501', '24-019-4502', '24-019-4512', '24-019-4522', '24-019-4523',
    '24-019-4527', '24-019-4531', '24-019-4532', '24-019-4541'
)
if ($targetNames.Count -ne $ExpectedDrawingCount) {
    throw "Configuration invalide : $ExpectedDrawingCount noms attendus, $($targetNames.Count) fournis."
}

$resolvedDrawings = [System.Collections.Generic.List[string]]::new()
$sourcePairNames = [System.Collections.Generic.List[string]]::new()
foreach ($name in $targetNames) {
    $drawingPath = Join-Path $ProjectRoot ($name + '.SLDDRW')
    $modelPath = Join-Path $ProjectRoot ($name + '.SLDPRT')
    foreach ($inputPath in @($drawingPath, $modelPath)) {
        if (-not (Test-Path -LiteralPath $inputPath -PathType Leaf)) {
            throw "Fichier CAO attendu introuvable : $inputPath. Aucun plan n'a été ouvert."
        }
        if ((Get-Item -LiteralPath $inputPath).Length -le 0) {
            throw "Fichier CAO vide : $inputPath. Aucun plan n'a été ouvert."
        }
    }
    $resolvedDrawings.Add((Resolve-Path -LiteralPath $drawingPath).Path)
    $sourcePairNames.Add($name)
}
if ($resolvedDrawings.Count -ne $ExpectedDrawingCount) {
    throw "Contrôle interne : $ExpectedDrawingCount plans attendus, $($resolvedDrawings.Count) résolus."
}

$pythonApplication = Get-Command -Name $PythonLauncher -CommandType Application -ErrorAction SilentlyContinue
if ($null -eq $pythonApplication) {
    throw "Lanceur Python introuvable : $PythonLauncher"
}
$pythonExecutable = $pythonApplication.Source
$previousErrorActionPreference = $ErrorActionPreference
try {
    # Prevent Windows PowerShell 5.1 from terminating on redirected native stderr;
    # the exit code and captured details are checked explicitly below.
    $ErrorActionPreference = 'Continue'
    $versionOutput = & $pythonExecutable "-$PythonVersion" $extractor --version 2>&1
    $versionExitCode = $LASTEXITCODE
    $reportedVersion = ($versionOutput | Out-String).Trim()
    if ($versionExitCode -ne 0 -or $reportedVersion -ne 'solidworks_extractor 1.0.0') {
        throw "Version de l'extracteur inattendue : '$reportedVersion'; attendu 'solidworks_extractor 1.0.0'."
    }

    # Avoid nested quotes in the -c argument: Windows PowerShell 5.1 strips them
    # when invoking py.exe, which otherwise turns this preflight into invalid Python.
    $runtimeOutput = & $pythonExecutable "-$PythonVersion" -c 'import struct, pythoncom, win32com.client; print(64 if struct.calcsize(chr(80)) == 8 else 32)' 2>&1
    $runtimeExitCode = $LASTEXITCODE
    if ($runtimeExitCode -ne 0 -or (($runtimeOutput | Out-String).Trim() -ne '64')) {
        $runtimeDetail = ($runtimeOutput | Out-String).Trim()
        throw "Python $PythonVersion 64 bits avec pywin32 requis. Installation: $PythonLauncher -$PythonVersion -m pip install pywin32. $runtimeDetail"
    }
}
finally {
    $ErrorActionPreference = $previousErrorActionPreference
}

if (-not (Test-Path -LiteralPath $OutputRoot -PathType Container)) {
    New-Item -ItemType Directory -Path $OutputRoot -Force | Out-Null
}
$outputRootFull = (Resolve-Path -LiteralPath $OutputRoot).Path
$timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$runId = [guid]::NewGuid().ToString('N')
$outputDirectory = Join-Path $outputRootFull "solidworks-native-extraction-19-$timestamp-$runId"
New-Item -ItemType Directory -Path $outputDirectory -ErrorAction Stop | Out-Null
$batchList = Join-Path $outputDirectory 'drawing-paths.txt'
[System.IO.File]::WriteAllLines(
    $batchList,
    $resolvedDrawings.ToArray(),
    [System.Text.UTF8Encoding]::new($false)
)

Write-Host ("{0} dessins et {0} pièces sources vérifiés dans : {1}" -f $ExpectedDrawingCount, $ProjectRoot)
Write-Host ("Cohorte : {0}" -f ($sourcePairNames -join ', '))
Write-Host "Sorties locales : $outputDirectory"
Write-Host 'Ferme les 19 dessins ciblés dans SOLIDWORKS avant de lancer l’extraction.'
Write-Host 'Le collecteur n’écrit pas dans les fichiers CAO; les JSON et le manifeste sont créés dans le dossier de sortie.'

& $pythonExecutable "-$PythonVersion" $extractor '--batch-list' $batchList '--batch-out-dir' $outputDirectory
$batchExitCode = $LASTEXITCODE
if ($batchExitCode -ne 0) {
    $manifestPath = Join-Path $outputDirectory 'solidworks-extractor-batch-manifest.json'
    throw "Le lot a signalé des erreurs (code $batchExitCode). Consulte le manifeste local : $manifestPath"
}
Write-Host "Extraction terminée : $outputDirectory"
