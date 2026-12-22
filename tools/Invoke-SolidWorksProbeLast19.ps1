#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateNotNullOrEmpty()]
    [string]$SearchRoot = 'R:\2024\2024 Affaires\M24-019 SCHNEIDER Aubenas VI\Technique\Mecanique\3D',

    [ValidateNotNullOrEmpty()]
    [string]$Se4RelativePath = '24-019-4000 Ampoules\24-019-4100 SE4',

    [string]$HistoricalSearchRoot = '',

    [string[]]$Se4DrawingNames = @(
        '24-019-4111', '24-019-4112', '24-019-4116', '24-019-4121', '24-019-4122',
        '24-019-4123', '24-019-4126', '24-019-4151', '24-019-4152', '24-019-4155'
    ),

    [string[]]$PreviousDrawingNames = @(
        '24-019-4501', '24-019-4502', '24-019-4512', '24-019-4522', '24-019-4523',
        '24-019-4527', '24-019-4531', '24-019-4532', '24-019-4541'
    ),

    [ValidateRange(1, 1000)]
    [int]$ExpectedDrawingCount = 19,

    [ValidateNotNullOrEmpty()]
    [string]$ExpectedProbeVersion = 'solidworks_extractor 1.0.0',

    [ValidateNotNullOrEmpty()]
    [string]$PythonLauncher = 'py',

    [ValidatePattern('^\d+\.\d+$')]
    [string]$PythonVersion = '3.11',

    [ValidateNotNullOrEmpty()]
    [string]$OutputRoot = $env:TEMP
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($HistoricalSearchRoot)) {
    $HistoricalSearchRoot = $SearchRoot
}
if ([string]::IsNullOrWhiteSpace($OutputRoot)) {
    throw 'Dossier de sortie absent : renseigne -OutputRoot ou vérifie la variable TEMP.'
}

$se4Folder = Join-Path $SearchRoot $Se4RelativePath
$probe = Join-Path $PSScriptRoot 'solidworks_extractor.py'
if (-not (Test-Path -LiteralPath $SearchRoot -PathType Container)) {
    throw "Dossier de recherche inaccessible : $SearchRoot"
}
if (-not (Test-Path -LiteralPath $HistoricalSearchRoot -PathType Container)) {
    throw "Dossier de recherche historique inaccessible : $HistoricalSearchRoot"
}
if (-not (Test-Path -LiteralPath $se4Folder -PathType Container)) {
    throw "Dossier SE4 introuvable : $se4Folder"
}
if (-not (Test-Path -LiteralPath $probe -PathType Leaf)) {
    throw "Extracteur absent : $probe. Installe le script solidworks_extractor.py de la version $ExpectedProbeVersion."
}

$targetNames = @($Se4DrawingNames) + @($PreviousDrawingNames)
if ($targetNames.Count -ne $ExpectedDrawingCount) {
    throw "Configuration invalide : $ExpectedDrawingCount noms attendus, $($targetNames.Count) fournis."
}
foreach ($name in $targetNames) {
    if ([string]::IsNullOrWhiteSpace($name) -or $name -match '[\\/:*?"<>|]' -or $name -match '\.SLDDRW$') {
        throw "Nom de plan invalide (un nom de base sans extension est attendu) : '$name'"
    }
}
$uniqueNameCount = @($targetNames | Sort-Object -Unique).Count
if ($uniqueNameCount -ne $targetNames.Count) {
    throw 'Configuration invalide : les listes de plans contiennent des noms en double.'
}

$pythonApplication = Get-Command -Name $PythonLauncher -CommandType Application -ErrorAction SilentlyContinue
if ($null -eq $pythonApplication) {
    throw "Lanceur Python introuvable : $PythonLauncher"
}
$pythonExecutable = $pythonApplication.Source

$versionOutput = & $pythonExecutable "-$PythonVersion" $probe --version 2>&1
$versionExitCode = $LASTEXITCODE
$reportedVersion = ($versionOutput | Out-String).Trim()
if ($versionExitCode -ne 0 -or $reportedVersion -ne $ExpectedProbeVersion) {
    throw "Version de l'extracteur inattendue : '$reportedVersion'; attendu '$ExpectedProbeVersion'."
}

$pythonCheckOutput = & $pythonExecutable "-$PythonVersion" -c 'import pythoncom, win32com.client' 2>&1
$pythonCheckExitCode = $LASTEXITCODE
if ($pythonCheckExitCode -ne 0) {
    $pythonCheckDetail = ($pythonCheckOutput | Out-String).Trim()
    throw "pywin32 est absent ou incomplet dans Python $PythonVersion. Installe-le avec : $PythonLauncher -$PythonVersion -m pip install pywin32. $pythonCheckDetail"
}

$resolvedPaths = [System.Collections.Generic.List[string]]::new()
$resolvedPathSet = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
foreach ($name in $Se4DrawingNames) {
    $candidate = Join-Path $se4Folder ($name + '.SLDDRW')
    if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) {
        throw "Plan SE4 introuvable : $candidate"
    }
    $resolved = (Resolve-Path -LiteralPath $candidate).Path
    if (-not $resolvedPathSet.Add($resolved)) {
        throw "Le même fichier est résolu plusieurs fois : $name.SLDDRW"
    }
    $resolvedPaths.Add($resolved)
}

$historicalNameSet = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
foreach ($name in $PreviousDrawingNames) {
    [void]$historicalNameSet.Add($name)
}
$historicalCandidates = @(
    Get-ChildItem -LiteralPath $HistoricalSearchRoot -Filter '*.SLDDRW' -File -Recurse -ErrorAction Stop |
        Where-Object { $historicalNameSet.Contains($_.BaseName) }
)
foreach ($name in $PreviousDrawingNames) {
    $nameMatches = @($historicalCandidates | Where-Object { $_.BaseName -ieq $name })
    if ($nameMatches.Count -ne 1) {
        throw "Résolution non unique pour $name.SLDDRW : $($nameMatches.Count) résultat(s). Réduis -HistoricalSearchRoot ou corrige les fichiers."
    }
    $resolved = $nameMatches[0].FullName
    if (-not $resolvedPathSet.Add($resolved)) {
        throw "Le même fichier est résolu plusieurs fois : $name.SLDDRW"
    }
    $resolvedPaths.Add($resolved)
}

if ($resolvedPaths.Count -ne $ExpectedDrawingCount) {
    throw "Contrôle interne : $ExpectedDrawingCount chemins attendus, $($resolvedPaths.Count) résolus. Aucun plan n'a été extrait."
}

$outputRootFull = [System.IO.Path]::GetFullPath($OutputRoot)
if (-not (Test-Path -LiteralPath $outputRootFull -PathType Container)) {
    New-Item -ItemType Directory -Path $outputRootFull -Force | Out-Null
}
$timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$runId = [guid]::NewGuid().ToString('N')
$outputDirectory = Join-Path $outputRootFull "solidworks-extractor-audit-$($resolvedPaths.Count)-$timestamp-$runId"
New-Item -ItemType Directory -Path $outputDirectory -ErrorAction Stop | Out-Null
$batchList = Join-Path $outputDirectory 'drawing-paths.txt'
[System.IO.File]::WriteAllLines(
    $batchList,
    $resolvedPaths.ToArray(),
    [System.Text.UTF8Encoding]::new($false)
)

$resolvedNames = @($resolvedPaths | ForEach-Object { [System.IO.Path]::GetFileName($_) })
Write-Host ("{0} plans résolus : {1}" -f $resolvedPaths.Count, ($resolvedNames -join ', '))
Write-Host "Dossier de sortie : $outputDirectory"
Write-Host 'Ferme d’abord ces mises en plan dans SolidWorks; l’extracteur les ouvrira en lecture seule.'
Write-Host 'Une instance SolidWorks lancée par l’extracteur restera ouverte à la fin pour éviter de la redémarrer pour chaque plan.'

& $pythonExecutable "-$PythonVersion" $probe '--batch-list' $batchList '--batch-out-dir' $outputDirectory
$batchExitCode = $LASTEXITCODE
if ($batchExitCode -ne 0) {
    $manifestPath = Join-Path $outputDirectory 'solidworks-extractor-batch-manifest.json'
    throw "Le lot a signalé des erreurs (code $batchExitCode). Consulte le manifeste local : $manifestPath"
}

Write-Host "Lot terminé. Rapports et manifeste : $outputDirectory"
