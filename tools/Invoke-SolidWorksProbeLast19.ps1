#Requires -Version 5.1
$ErrorActionPreference = 'Stop'

$expectedVersion = 'solidworks_probe 0.4.5'
$searchRoot = 'R:\2024\2024 Affaires\M24-019 SCHNEIDER Aubenas VI\Technique\Mecanique\3D'
$se4Folder = Join-Path $searchRoot '24-019-4000 Ampoules\24-019-4100 SE4'
$probe = Join-Path $PSScriptRoot 'solidworks_probe.py'

$se4Names = @(
    '24-019-4111', '24-019-4112', '24-019-4116', '24-019-4121', '24-019-4122',
    '24-019-4123', '24-019-4126', '24-019-4151', '24-019-4152', '24-019-4155'
)
$previousNames = @(
    '24-019-4501', '24-019-4502', '24-019-4512', '24-019-4522', '24-019-4523',
    '24-019-4527', '24-019-4531', '24-019-4532', '24-019-4541'
)
if (-not (Test-Path -LiteralPath $searchRoot -PathType Container)) {
    throw "Dossier de recherche inaccessible : $searchRoot"
}
if (-not (Test-Path -LiteralPath $se4Folder -PathType Container)) {
    throw "Dossier SE4 introuvable : $se4Folder"
}
if (-not (Test-Path -LiteralPath $probe -PathType Leaf)) {
    throw "Extracteur absent : $probe. Exécute d'abord la commande de mise à jour v0.4.5."
}

$reportedVersion = (& py -3.11 $probe --version | Out-String).Trim()
$versionExitCode = $LASTEXITCODE
if ($versionExitCode -ne 0 -or $reportedVersion -ne $expectedVersion) {
    throw "Version de l'extracteur inattendue : '$reportedVersion'; attendu '$expectedVersion'."
}
& py -3.11 -c "import pythoncom, win32com.client"
if ($LASTEXITCODE -ne 0) {
    throw 'pywin32 est absent de Python 3.11. Installe-le avec : py -3.11 -m pip install pywin32'
}

# Les dix plans SE4 ont un chemin direct confirmé. Le chemin historique SE7
# n'est pas présent dans les JSON archivés; le script le résout par nom sous 3D.
$resolvedPaths = [System.Collections.Generic.List[string]]::new()
foreach ($name in $se4Names) {
    $path = Join-Path $se4Folder ($name + '.SLDDRW')
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Plan SE4 introuvable : $path"
    }
    $resolvedPaths.Add((Resolve-Path -LiteralPath $path).Path)
}

$historicalCandidates = @(
    Get-ChildItem -LiteralPath $searchRoot -Filter '*.SLDDRW' -File -Recurse -ErrorAction Stop |
        Where-Object { $previousNames -contains $_.BaseName }
)
foreach ($name in $previousNames) {
    $nameMatches = @($historicalCandidates | Where-Object { $_.BaseName -ieq $name })
    if ($nameMatches.Count -ne 1) {
        $foundPaths = if ($nameMatches.Count -gt 0) { ($nameMatches.FullName -join '; ') } else { 'aucun' }
        throw "Résolution non unique pour $name.SLDDRW : $($nameMatches.Count) résultat(s) : $foundPaths"
    }
    $resolvedPaths.Add($nameMatches[0].FullName)
}

if ($resolvedPaths.Count -ne 19) {
    throw "Contrôle interne : 19 chemins attendus, $($resolvedPaths.Count) résolus. Aucun plan n'a été extrait."
}

$timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$runId = [guid]::NewGuid().ToString('N')
$outputDirectory = Join-Path $env:TEMP "solidworks-probe-audit-19-$timestamp-$runId"
New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null
$batchList = Join-Path $outputDirectory 'drawing-paths.txt'
$resolvedPaths | Set-Content -LiteralPath $batchList -Encoding UTF8

Write-Host "19 plans résolus; chemins complets consignés dans le manifeste du lot."
for ($i = 0; $i -lt $resolvedPaths.Count; $i++) {
    Write-Host ("{0,2}. {1}" -f ($i + 1), $resolvedPaths[$i])
}
Write-Host "Dossier de sortie : $outputDirectory"
Write-Host 'Ferme d’abord ces mises en plan dans SolidWorks; l’extracteur les ouvrira en lecture seule.'
Write-Host 'Une instance SolidWorks lancée par la sonde restera ouverte à la fin pour éviter de la redémarrer 19 fois.'

& py -3.11 $probe --batch-list $batchList --batch-out-dir $outputDirectory
$batchExitCode = $LASTEXITCODE
if ($batchExitCode -ne 0) {
    throw "Le lot a signalé des erreurs (code $batchExitCode). Consulte le manifeste : $(Join-Path $outputDirectory 'solidworks-probe-batch-manifest.json')"
}

Write-Host "Lot terminé. Rapports et manifeste : $outputDirectory"
