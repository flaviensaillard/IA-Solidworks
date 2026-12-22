# Extracteur natif SolidWorks en lecture seule

L'interface de collecte prise en charge est [`solidworks_extractor.py`](solidworks_extractor.py), version **1.0.0**. Elle lit les mises en plan SolidWorks 2023 via COM, conserve les cotes, annotations, entités attachées, feuilles/vues, configurations et provenance API, et écrit des JSON plus un manifeste local à empreintes SHA-256. `solidworks_probe.py` reste le module d'implémentation et l'alias historique; les nouvelles exécutions doivent appeler `solidworks_extractor.py`.

## Exécuter le lot des 19 paires CAO de cette branche

Prérequis : Windows, SOLIDWORKS 2023 installé, Python 3.11 64 bits et `pywin32`. Depuis la racine du dépôt, ferme les 19 dessins ciblés dans SOLIDWORKS, puis lance :

```powershell
.\tools\Invoke-SolidWorksExtractorUploaded19.ps1
```

Le script vérifie avant toute ouverture que les 19 fichiers `.SLDDRW` et leurs `.SLDPRT` homonymes sont présents et non vides à la racine du dépôt. La cohorte est explicite; le fichier supplémentaire `24-019-5298` n'est pas inclus dans le lot des 19. Les rapports sont écrits dans un nouveau sous-dossier horodaté sous `%TEMP%`; aucune sortie existante ni aucun fichier CAO n'est écrasé. Le manifeste `solidworks-extractor-batch-manifest.json` garde les chemins locaux absolus des dessins, empreintes des sources/rapports, statuts et compteurs de provenance; garde-le localement.

Collecte d'un seul dessin :

```powershell
py -3.11 .\tools\solidworks_extractor.py .\24-019-4111.SLDDRW --out "$env:TEMP\24-019-4111-native.json"
```

Pour une autre liste, place un chemin absolu de `.SLDDRW` par ligne dans un fichier UTF-8, puis utilise `--batch-list <liste> --batch-out-dir <nouveau-dossier>`. `--version` doit afficher `solidworks_extractor 1.0.0`.

## Contrat d'identité, liens et inconnues

- Chaque JSON natif inclut l'empreinte et la taille du dessin source, vérifie que son SHA-256 est inchangé pendant la lecture, et associe chaque vue/cote à son nom de modèle, configuration, empreinte de chemin opaque et SHA-256 du modèle référencé quand le fichier est lisible. L'état `IModelDoc2.GetSaveFlag` est conservé; si le modèle a des changements non enregistrés, le statut de provenance est incomplet.
- L'extracteur refuse de réutiliser un dessin déjà ouvert : il l'ouvre lui-même avec `swOpenDocOptions_Silent | swOpenDocOptions_ReadOnly`, puis le ferme à son nettoyage. Il n'appelle aucune méthode de modification ou de sauvegarde.
- `annotation_feature_links` ne contient que les liens API directs établis par `IAnnotation.GetAttachedEntities3` → face attachée → `IFace2.GetFeature`. Le nom/type et la référence persistante sérialisée de `IFeature` sont conservés avec l'annotation, la vue, le modèle/configuration, les empreintes du dessin/modèle et l'indice d'entité source. Cela prouve la relation à la face attachée et au feature retourné par SOLIDWORKS, pas que ce feature est la caractéristique fonctionnelle voulue. Aucun `physical_feature_ref` n'est injecté dans le digest et aucune détection de doublons n'en dépend automatiquement.
- Une cote angulaire porte `angular_shorter_side_length: null` et une justification `unresolved` tant qu'une mesure nominale traçable du côté court n'est pas établie. L'angle, les longueurs complètes d'entités attachées, les noms ou la proximité géométrique ne sont pas utilisés comme substituts.
- La lecture est un inventaire et une collecte de preuves, pas une validation de conformité géométrique. Les règles ISO 2768-2 classe K viennent du CSV fourni par l'utilisateur; elles ne sont pas validées ici contre une copie officielle. L'extraction seule n'établit ni l'applicabilité complète ni la conformité mesurée.

## Validation de cette version

Les tests locaux utilisent des faux objets COM et vérifient les contrats de sortie, l'intégrité des empreintes, les liens directs quand `GetFeature` est renvoyé, les refus d'écrasement, les inconnues angulaires et le mode lot. **La version 1.0.0 et ses nouveaux liens n'ont pas encore été exécutés dans SOLIDWORKS sur les 19 dessins.** La validation native antérieure de la sonde 0.4.7 ne valide pas ces nouveaux champs. Le sandbox de développement est Linux et ne peut pas exécuter COM/SOLIDWORKS; le script PowerShell ci-dessus est le lancement natif reproductible prévu sur Windows.

Les sections ci-dessous décrivent les lectures API historiques et les limites des versions précédentes; elles ne remplacent pas le contrat 1.0.0 ci-dessus.

## Lectures spécifiques d'annotations (v0.4.5)

Les résultats figurent dans `annotation_view_evidence[].annotations[].specific_annotation_text_evidence`. Chaque retour garde son code d'enum et son statut; les chaînes ne sont ni normalisées ni assemblées en un affichage supposé.

- **Code 4 — cote (`IDisplayDimension`)** : `GetText` est appelé avec les valeurs 1–8 de `swDimensionTextParts_e`, y compris les quatre fragments « definition ». La valeur 0 (`swDimensionTextAll`) n'est pas appelée : elle est documentée pour `SetText` seulement. Pour les dimensions, la même preuve spécifique est aussi jointe à `callout_text_evidence.api_evidence`; elle ne reconstitue pas le texte complet.
- **Code 5 — tolérance géométrique (`IGtol`)** : `GetText` lit les valeurs 1–4 de `swGTolTextParts_e`; `GetTextCount`/`GetTextAtIndex` conserve les éléments indexés à partir de 0 et `GetBelowFrameTextLineCount`/`GetBelowFrameTextAt` les lignes sous cadre à partir de 1. `GetFormat` choisit la lecture de cadre : le format 2022 lit les `IGtolFrame` par `GetFrame` (index 1-based) et conserve leur XML via `GetSymbolXml`; le format antérieur lit les tableaux documentés `GetFrameSymbols3` et `GetFrameValues`. Le XML n'est pas demandé pour le format ancien.
- **Code 7 — symbole d'état de surface (`ISFSymbol`)** : après `GetTextCount`, `GetText` lit les dix valeurs de `swSurfaceFinishSymbolText_e` et `GetTextAtIndex` garde les chaînes à index 0-based.

Toutes ces opérations n'utilisent que des getters. Les lectures restent des fragments ou des retours API distincts; elles ne changent ni les annotations ni le dessin. Elles ne résolvent pas le texte complet formaté d'un hole callout et n'en déduisent aucune limite numérique.

Références officielles SolidWorks 2023 :

- Code d'annotation : [`swAnnotationType_e`](https://help.solidworks.com/2023/english/api/swconst/SOLIDWORKS.Interop.swconst~SOLIDWORKS.Interop.swconst.swAnnotationType_e.html).
- Cotes : [`IDisplayDimension.GetText`](https://help.solidworks.com/2023/English/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IDisplayDimension~GetText.html) et [`swDimensionTextParts_e`](https://help.solidworks.com/2023/english/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swDimensionTextParts_e.html).
- GTol : [`IGtol.GetText`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IGtol~GetText.html), [`swGTolTextParts_e`](https://help.solidworks.com/2023/english/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swGTolTextParts_e.html), [`IGtol.GetTextCount`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IGtol~GetTextCount.html), [`IGtol.GetTextAtIndex`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IGtol~GetTextAtIndex.html), [`IGtol.GetBelowFrameTextLineCount`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IGtol~GetBelowFrameTextLineCount.html), [`IGtol.GetBelowFrameTextAt`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IGtol~GetBelowFrameTextAt.html), [`IGtol.GetFormat`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IGtol~GetFormat.html), [`swGtolFormatType_e`](https://help.solidworks.com/2023/english/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swGtolFormatType_e.html), [`IGtol.GetFrameCount`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IGtol~GetFrameCount.html), [`IGtol.GetFrame`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IGtol~GetFrame.html), [`IGtol.GetFrameSymbols3`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IGtol~GetFrameSymbols3.html), [`IGtol.GetFrameValues`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IGtol~GetFrameValues.html) et [`IGtolFrame.GetSymbolXml`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IGtolFrame~GetSymbolXml.html).
- État de surface : [`ISFSymbol.GetTextCount`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISFSymbol~GetTextCount.html), [`ISFSymbol.GetText`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISFSymbol~GetText.html), [`ISFSymbol.GetTextAtIndex`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISFSymbol~GetTextAtIndex.html) et [`swSurfaceFinishSymbolText_e`](https://help.solidworks.com/2023/english/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swSurfaceFinishSymbolText_e.html).

## Types d'entités et ajustements (v0.4.7)

Pour les tableaux de sélection d'entités SolidWorks, les codes 10 (`swSelSKETCHSEGS`) et 24 (`swSelEXTSKETCHSEGS`) sont nommés respectivement `sketch_segment` et `external_sketch_segment` (interface candidate `ISketchSegment`); le code 39 (`swSelCTHREADS`) est `cosmetic_thread` (interfaces candidates `ICThread` ou `IFeature`); le code 103 (`swSelCENTERLINES`) est `centerline` (`ICenterLine`). Les objets et les codes restent à leurs indices d'origine. Ce mapping documentaire ne prouve ni l'identité d'une caractéristique ni une correspondance avec une face. Un objet nul de type 0 est libellé `nothing` et son `resolution_status: ambiguous_null_entity` conserve l'ambiguïté entre référence détachée et entité non exposée.

Pour les types FIT/METRIC, `dimension_tolerance_evidence.fit_designation_evidence` garde séparément les retours textuels de `GetHoleFitValue` et `GetShaftFitValue`. Au niveau sonde, `numeric_limits_inferred` reste `false` : les bornes invalides et leurs zéros bruts ne deviennent pas une tolérance nulle, et le rapport natif n'est jamais modifié. Le post-traitement Python peut résoudre uniquement les désignations observées `E8`, `H7` et `g6`, si un seul getter retourne une désignation non vide, que les deux bornes API sont explicitement invalides et que le nominal est dans les plages des CSV ISO 286 fournis. Les valeurs sont accompagnées de leur provenance et de l'empreinte des tables; elles n'ont pas été vérifiées indépendamment contre le texte officiel ISO. Pour `swTolMIN` de code 5, le zéro invalide reste une preuve brute : seule l'annotation exacte `Feuille1/Vue en coupe G-G/RD2` de `24-019-4122.SLDDRW` reçoit, par confirmation explicite de l'utilisateur, la limite minimale inclusive de 7 mm; la borne opposée reste non spécifiée et aucune autre tolérance MIN n'est interprétée.

Références officielles SolidWorks : [`swSelectType_e`](https://help.solidworks.com/2021/English/api/swconst/SOLIDWORKS.Interop.swconst~SOLIDWORKS.Interop.swconst.swSelectType_e.html), [`ICenterLine` members](https://help.solidworks.com/2023/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ICenterLine_members.html), [`ICThread` members](https://help.solidworks.com/2023/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ICThread_members.html), [`ISketchSegment` members](https://help.solidworks.com/2023/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISketchSegment_members.html), [`IDimensionTolerance.GetHoleFitValue`](https://help.solidworks.com/2023/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDimensionTolerance~GetHoleFitValue.html) et [`IDimensionTolerance.GetShaftFitValue`](https://help.solidworks.com/2023/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDimensionTolerance~GetShaftFitValue.html).

Les fixtures anonymisées et synthétiques correspondantes sont dans `tests/fixtures/probe-edge-cases-anonymized.json`; elles valident les états bruts et les garde-fous, pas le comportement COM natif de SolidWorks.

## Unités du document (v0.4.6)

La sonde lit `IModelDoc2.GetUnits` une fois par document et enregistre les cinq valeurs renvoyées dans `document_units_evidence`, avec leur ordre, leur statut et le code d'unité de longueur. L'énumération `swLengthUnit_e` est mappée aux codes connus 0–10. Cette lecture décrit les unités/règles d'affichage du document; elle n'est pas substituée aux unités système déjà utilisées pour normaliser les valeurs de cote et ne prouve pas l'unité des nombres textuels dans le XML GTol. Le XML demeure brut et n'est pas converti ni comparé numériquement à une tolérance K; le post-traitement joint les symboles aux règles K fournies, mais garde la conformité indéterminée faute de liens de caractéristiques et de mesures.

Références officielles SolidWorks : [`IModelDoc2.GetUnits` (2023)](https://help.solidworks.com/2023/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IModelDoc2~GetUnits.html) et [`swLengthUnit_e` (2018)](https://help.solidworks.com/2018/English/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swLengthUnit_e.html).

## Prérequis

- Windows avec SOLIDWORKS **2023** installé ; la sonde cible la bibliothèque de types COM 31.0.
- Python 64 bits compatible avec l'installation SolidWorks.
- `pywin32` dans cet environnement Python.

Installation de la dépendance, si nécessaire :

```powershell
py -3.11 -m pip install pywin32
```

## Audit de référence : les 19 derniers plans

La cible d'audit enregistrée est composée des dix plans du dossier SE4 et des neuf plans du lot précédent :

- SE4 — dossier confirmé : `R:\2024\2024 Affaires\M24-019 SCHNEIDER Aubenas VI\Technique\Mecanique\3D\24-019-4000 Ampoules\24-019-4100 SE4` ; plans `24-019-4111`, `4112`, `4116`, `4121`, `4122`, `4123`, `4126`, `4151`, `4152` et `4155`.
- Lot précédent — noms `24-019-4501`, `4502`, `4512`, `4522`, `4523`, `4527`, `4531`, `4532` et `4541`. Les JSON archivés ne contiennent pas leur chemin source en clair; le script de lot les résout par nom sous `R:\2024\2024 Affaires\M24-019 SCHNEIDER Aubenas VI\Technique\Mecanique\3D` et s'arrête si un nom manque ou apparaît plusieurs fois.

`Invoke-SolidWorksProbeLast19.ps1` est le wrapper historique du lot stocké sur le chemin réseau `R:`; il vérifie Python/pywin32, résout les noms avant l'ouverture et appelle maintenant `solidworks_extractor.py`. Le nouveau wrapper recommandé pour les fichiers téléversés avec cette branche est `Invoke-SolidWorksExtractorUploaded19.ps1` (section d'ouverture ci-dessus); il ne dépend pas de ce lecteur réseau. Le manifeste v1.0.0 `solidworks-extractor-batch-manifest.json` inclut les chemins locaux des dessins, leurs empreintes, le statut, les compteurs modèle/liens et l'empreinte de chaque rapport. Le manifeste contient des chemins locaux sensibles : conserve-le localement et ne le transmets pas sans autorisation.

Exécution, après mise à jour de l'extracteur et du script de lot :

```powershell
& "$env:USERPROFILE\IA-Solidworks\tools\Invoke-SolidWorksProbeLast19.ps1"
```

Les anciens résultats v0.4.7 sur les 19 plans indiquent 19/19 terminés, zéro échec et la révision SolidWorks `31.5.0`; ils contiennent 377 cotes et 54 cadres GTol. Ils ne valident pas l'extracteur 1.0.0 ni son nouveau contrat d'identité/liens. Le post-traitement des rapports historiques ne statue pas sur la conformité géométrique : les liens fonctionnels et mesures manquent. Voir [`docs/VALIDATION-SOLIDWORKS-2023-SP5.md`](../docs/VALIDATION-SOLIDWORKS-2023-SP5.md) pour les comptages historiques et leurs réserves.

## Retour des rapports natifs v0.4.0

Neuf mises en plan (`24-019-4501`, `4502`, `4512`, `4522`, `4523`, `4527`, `4531`, `4532` et `4541`) ont été extraites sous SOLIDWORKS revision `31.5.0` avec la v0.4.0. Les neuf rapports indiquent une ouverture en lecture seule, un scan de notes et d'annotations retourné, sans avertissement au niveau supérieur. Ils contiennent 138 cotes, 41 notes et 313 annotations. « Non-valable pour exécution » est conservé dans les notes.

Ces JSON ont aussi montré une différence COM importante : `IDisplayDimension.GetHoleCallout` était indisponible pour les 138 cotes; `IAnnotation.GetSpecificAnnotation` retournait un objet, mais son `GetText` sans argument échouait avec le code COM `-2147352561` sur les cotes. Sur 41 objets d'annotation, l'appel de `GetText` produisait `TypeError: 'str' object is not callable`, indice que le membre est exposé comme propriété texte. La v0.4.1 conserve ce texte via un repli de propriété et signale explicitement les méthodes exigeant des arguments. La v0.4.2 relève aussi le nom du type `IDispatch` de l'objet spécifique pour guider une validation ultérieure de sa signature. Ces ajouts sont couverts par des fakes; une nouvelle exécution native ciblée reste nécessaire pour confirmer les textes et types récupérés.

Les fragments `IDisplayDimension.GetText` de ces rapports portent trois indices littéraux de filetage (M3/M4), dix marqueurs de profondeur et neuf marqueurs de multiplicité; un fragment `3×` isolé était manqué en bordure et est maintenant conservé comme indice. Aucun texte H7/FIT n'a été trouvé. Sept cotes portent le code de type FIT/METRIC aliasé `7`; aucune limite numérique n'en est inférée. Les références `IsReferenceDim`, `IsReference` et `ShowParenthesis` restent des signaux distincts.

## Instructions d'installation historiques — v0.4.6

Le code v0.4.7 historique est disponible au commit `a19071bfd373047dcb7e2c619651b5cc519b6bac`; les étapes d'installation ci-dessous restent épinglées à v0.4.6 et sont conservées uniquement pour reproduire une ancienne installation. Elles n'installent pas l'extracteur 1.0.0. Le lot natif v0.4.7 a été validé, mais ni l'extracteur 1.0.0 ni la chaîne Python actuelle n'ont encore été validés end-to-end sous Windows/SOLIDWORKS.

Le code v0.4.6 est publié sur la branche `arena/2e00f5b8-ia-solidworks`, commit `7011b6eb485e065a60103c91880640cb8c992414`. L'archive Codeload épinglée ci-dessous a été téléchargée et vérifiée : son SHA-256 est `e245e8462a5dd8a81e54622d5f88fd2c601edb31a18d631e46183bd1bdeed768`; elle contient bien l'extracteur et le lanceur v0.4.6. Ouvre un seul PowerShell et exécute les étapes dans l'ordre, en attendant et vérifiant la sortie à chaque fois. Arrête-toi à la première erreur. Si la console affiche `>>`, appuie sur Ctrl+C et ne relance pas la ligne incomplète. La séquence sauvegarde les anciens scripts, installe la sonde et le lanceur, vérifie Python/pywin32, teste d'abord un plan puis lance le lot de 19. Ferme les plans concernés dans SolidWorks avant chaque extraction afin que la sonde les ouvre en lecture seule. Le manifeste de lot contient des chemins locaux absolus : conserve-le localement.

1. **Téléchargement et empreinte** — le résultat doit afficher `Archive v0.4.6 vérifiée` et une taille non nulle.

```powershell
$ErrorActionPreference='Stop'; $revision='7011b6eb485e065a60103c91880640cb8c992414'; $runId=[guid]::NewGuid().ToString('N'); $zip=Join-Path $env:TEMP ("sw-probe-v046-$runId.zip"); $work=Join-Path $env:TEMP ("sw-probe-v046-$runId"); [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; $url="https://codeload.github.com/flaviensaillard/IA-Solidworks/zip/$revision"; Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $zip -TimeoutSec 60; $actualHash=(Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant(); if ($actualHash -ne 'e245e8462a5dd8a81e54622d5f88fd2c601edb31a18d631e46183bd1bdeed768') { throw "SHA-256 inattendu : $actualHash" }; Write-Host 'Archive v0.4.6 vérifiée'; Get-Item -LiteralPath $zip | Select-Object FullName,Length
```

2. **Extraction et précontrôles** — la sortie attendue inclut `Archive vérifiée : solidworks_probe 0.4.6` et `Python 64 bits avec pywin32 : OK`.

```powershell
New-Item -ItemType Directory -Path $work -ErrorAction Stop | Out-Null; Expand-Archive -LiteralPath $zip -DestinationPath $work; $root=Join-Path $work ("IA-Solidworks-"+$revision); $probe=Join-Path $root 'tools\solidworks_probe.py'; $batch=Join-Path $root 'tools\Invoke-SolidWorksProbeLast19.ps1'; if (-not (Test-Path -LiteralPath $probe -PathType Leaf) -or -not (Test-Path -LiteralPath $batch -PathType Leaf)) { throw 'Fichiers v0.4.6 absents de l’archive.' }; $versionOutput=& py -3.11 $probe --version 2>&1; $versionExitCode=$LASTEXITCODE; $version=($versionOutput | Out-String).Trim(); if ($versionExitCode -ne 0 -or $version -ne 'solidworks_probe 0.4.6') { throw "Extracteur invalide : $version" }; if (-not (Select-String -LiteralPath $batch -Pattern 'solidworks_probe 0\.4\.6' -Quiet)) { throw 'Lanceur invalide.' }; $runtimeOutput=& py -3.11 -c 'import struct, pythoncom, win32com.client; print(struct.calcsize(chr(80))*8)' 2>&1; $runtimeExitCode=$LASTEXITCODE; if ($runtimeExitCode -ne 0 -or (($runtimeOutput | Out-String).Trim() -ne '64')) { throw "Python 3.11 64 bits ou pywin32 indisponible : $runtimeOutput" }; Write-Host "Archive vérifiée : $version"; Write-Host 'Python 64 bits avec pywin32 : OK'
```

3. **Installation avec sauvegarde** — les fichiers existants reçoivent un suffixe `.bak-` horodaté. La sortie doit afficher `Installé : solidworks_probe 0.4.6`.

```powershell
$dest=Join-Path $env:USERPROFILE 'IA-Solidworks\tools'; New-Item -ItemType Directory -Force -Path $dest | Out-Null; $destProbe=Join-Path $dest 'solidworks_probe.py'; $destBatch=Join-Path $dest 'Invoke-SolidWorksProbeLast19.ps1'; $suffix='.bak-'+(Get-Date -Format 'yyyyMMdd-HHmmss'); if (Test-Path -LiteralPath $destProbe) { Copy-Item -LiteralPath $destProbe -Destination ($destProbe+$suffix) }; if (Test-Path -LiteralPath $destBatch) { Copy-Item -LiteralPath $destBatch -Destination ($destBatch+$suffix) }; Copy-Item -LiteralPath $probe -Destination $destProbe -Force; Copy-Item -LiteralPath $batch -Destination $destBatch -Force; Unblock-File -LiteralPath $destBatch -ErrorAction SilentlyContinue; $installedOutput=& py -3.11 $destProbe --version 2>&1; $installedExitCode=$LASTEXITCODE; $installed=($installedOutput | Out-String).Trim(); if ($installedExitCode -ne 0 -or $installed -ne 'solidworks_probe 0.4.6') { throw "Installation non valide : $installed" }; if (-not (Select-String -LiteralPath $destBatch -Pattern 'solidworks_probe 0\.4\.6' -Quiet)) { throw 'Lanceur installé invalide.' }; Write-Host "Installé : $installed"; Write-Host "Lanceur : $destBatch"
```

4. **Essai d'un seul plan** — vérifie l'unité retournée par `GetUnits` avant de lancer le lot. Ferme ce plan dans SolidWorks au préalable; l'unité réelle affichée dépend du document et n'est pas supposée ici.

```powershell
$smokeDrawing='R:\2024\2024 Affaires\M24-019 SCHNEIDER Aubenas VI\Technique\Mecanique\3D\24-019-4000 Ampoules\24-019-4100 SE4\24-019-4111.SLDDRW'; if (-not (Test-Path -LiteralPath $smokeDrawing -PathType Leaf)) { throw "Plan d'essai introuvable : $smokeDrawing" }; $smokeOut=Join-Path $env:TEMP ('solidworks-probe-v046-smoke-'+[guid]::NewGuid().ToString('N')+'.json'); & py -3.11 $destProbe $smokeDrawing --out $smokeOut; if ($LASTEXITCODE -ne 0) { throw "Échec de la sonde (code $LASTEXITCODE)." }; $report=Get-Content -LiteralPath $smokeOut -Raw | ConvertFrom-Json; $units=$report.document_units_evidence; $units | Select-Object status,length_unit_code,length_unit_name,length_unit_symbol,raw_values | Format-List; if ($units.status -ne 'returned') { throw "GetUnits n'a pas été confirmé; consulte $smokeOut" }; Write-Host "Rapport d'essai : $smokeOut"
```

5. **Lot complet des 19 plans** — ferme aussi les 18 autres plans ciblés. Le lanceur résout et contrôle tous les chemins avant d'en ouvrir un; il arrête si un nom manque ou est ambigu. Les rapports et le manifeste sont écrits dans un nouveau dossier horodaté sous `%TEMP%`.

```powershell
& $destBatch
```

Les anciennes instructions d'installation v0.4.5, épinglées à leur commit d'origine, restent ci-dessous pour référence historique; elles n'installent pas l'extracteur courant 1.0.0.

## Installation PowerShell historique — v0.4.5

La séquence historique est épinglée au commit `1a2fdedae4dde75e2c3d61208deb30866fc13cd8`. Elle avait installé les deux scripts sans lancer l'audit SolidWorks. Pour une ancienne installation uniquement, exécute les commandes une par une, dans l'ordre; arrête-toi à la première erreur. La version 0.4.5 ne consigne pas les unités du document.

1. **Téléchargement** — le résultat doit afficher un chemin sous `%TEMP%` et une taille non nulle.

```powershell
$ErrorActionPreference='Stop'; $revision='1a2fdedae4dde75e2c3d61208deb30866fc13cd8'; $dot=[char]46; $url='https'+[char]58+[char]47+[char]47+'codeload'+$dot+'github'+$dot+'com/flaviensaillard/IA-Solidworks/zip/'+$revision; $zip=Join-Path $env:TEMP 'sw-probe-v045.zip'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $zip -TimeoutSec 60; Get-Item -LiteralPath $zip | Select-Object FullName,Length
```

2. **Extraction et contrôle** — la sortie attendue est `Archive vérifiée : solidworks_probe 0.4.5`.

```powershell
$work=Join-Path $env:TEMP ('sw-probe-v045-'+[guid]::NewGuid().ToString('N')); New-Item -ItemType Directory -Force -Path $work | Out-Null; Expand-Archive -LiteralPath $zip -DestinationPath $work -Force; $tools=Join-Path (Join-Path $work 'IA-Solidworks-1a2fdedae4dde75e2c3d61208deb30866fc13cd8') 'tools'; $probe=Join-Path $tools ('solidworks_probe'+$dot+'py'); $batch=Join-Path $tools ('Invoke-SolidWorksProbeLast19'+$dot+'ps1'); $version=(& py -3.11 $probe --version | Out-String).Trim(); if ($LASTEXITCODE -ne 0 -or $version -ne 'solidworks_probe 0.4.5') { throw "Extracteur invalide : $version" }; if (-not (Select-String -LiteralPath $batch -Pattern 'solidworks_probe 0\.4\.5' -Quiet)) { throw 'Lanceur invalide.' }; Write-Host "Archive vérifiée : $version"
```

3. **Installation** — la sortie attendue est `Installé : solidworks_probe 0.4.5` et le chemin du lanceur. Les scripts actuels sont sauvegardés avec un suffixe horodaté avant leur remplacement.

```powershell
$dest=Join-Path $env:USERPROFILE 'IA-Solidworks\tools'; New-Item -ItemType Directory -Force -Path $dest | Out-Null; $destProbe=Join-Path $dest ('solidworks_probe'+$dot+'py'); $destBatch=Join-Path $dest ('Invoke-SolidWorksProbeLast19'+$dot+'ps1'); $suffix=$dot+'bak-'+(Get-Date -Format 'yyyyMMdd-HHmmss'); if (Test-Path -LiteralPath $destProbe) { Copy-Item -LiteralPath $destProbe -Destination ($destProbe+$suffix) }; if (Test-Path -LiteralPath $destBatch) { Copy-Item -LiteralPath $destBatch -Destination ($destBatch+$suffix) }; Copy-Item -LiteralPath $probe -Destination $destProbe -Force; Copy-Item -LiteralPath $batch -Destination $destBatch -Force; Unblock-File -LiteralPath $destBatch -ErrorAction SilentlyContinue; $installed=(& py -3.11 $destProbe --version | Out-String).Trim(); if ($LASTEXITCODE -ne 0 -or $installed -ne 'solidworks_probe 0.4.5') { throw "Installation non valide : $installed" }; if (-not (Select-String -LiteralPath $destBatch -Pattern 'solidworks_probe 0\.4\.5' -Quiet)) { throw 'Lanceur installé invalide.' }; Write-Host "Installé : $installed"; Write-Host "Lanceur : $destBatch"; Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue; Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
```

La séquence n'a pas encore été exécutée sur le PC Windows cible. Après la ligne 3, vérifie `--version` puis envoie-moi la sortie avant de lancer l'audit.

Exécution standard dans PowerShell :

```powershell
py -3.11 "$env:USERPROFILE\IA-Solidworks\tools\solidworks_probe.py" --version
py -3.11 "$env:USERPROFILE\IA-Solidworks\tools\solidworks_probe.py" "R:\2024\2024 Affaires\M24-019 SCHNEIDER Aubenas VI\Technique\Mecanique\3D\24-019-4000 Ampoules\24-019-4100 SE4\24-019-4111.SLDDRW" --out "$env:TEMP\solidworks-probe-24-019-4111.json"
```

Le fichier `--out` ne peut ni remplacer le dessin d'entrée ni utiliser une extension `.SLDDRW`, `.SLDPRT` ou `.SLDASM`. Pour que la sonde ouvre elle-même le dessin en lecture seule, ferme-le d'abord dans SolidWorks; si le dessin est déjà ouvert, la sonde le réutilise sans le modifier.

Pour extraire également les polylignes projetées et les styles de lignes de chaque vue modèle :

```powershell
py -3.11 "C:\Users\flavien.saillard\IA-Solidworks\tools\solidworks_probe.py" "C:\Users\flavien.saillard\IA-Solidworks\24-019-5298.SLDDRW" --include-view-lines --out "$env:TEMP\solidworks-probe-lines.json"
```

Pour la comparaison exploratoire ciblée des arêtes de vue, sans extraire de dimensions ni les autres catégories de lignes :

```powershell
py -3.11 "C:\Users\flavien.saillard\IA-Solidworks\tools\solidworks_probe.py" "C:\Users\flavien.saillard\IA-Solidworks\24-019-5298.SLDDRW" --view-edge-visibility-only --out "$env:TEMP\solidworks-hlv-edge-silhouette-direct-association.json"
```

Cette commande compare uniquement en HLV les entités sources de `GetPolylines7` aux arêtes de `GetVisibleEntities2`. Elle conserve aussi l'association directe par indice entre le tableau source retourné et les enregistrements de polylignes décodés, lit le getter `IView.HiddenEdges` sans l'affecter et relève en lecture seule les préférences de style système et les styles par défaut du document. En vue de pièce, les listes d'arêtes sont mappées vers le modèle avec `IModelDocExtension.GetCorrespondingEntity2`, puis les références persistantes sont comparées dans la même extension du modèle référencé. Le JSON précise le contexte et deux contrôles positifs. Le rapport natif ciblé confirme les contrôles dans les trois vues HLV : les 38 sources mappables (10, 13, 15) s'apparient et aucune candidate absente n'est produite. Pour les 12 sources non mappées des vues 3 et 4, `GetView` correspond à la vue source ; `GetFace` retourne une face et son mapping au modèle réussit dans les 12 cas. `GetCurve` et `ICurve.Identity` retournent aussi dans les 12 cas (code brut `3001`). Le mapping de face ne change pas `source_model_entity_unavailable` pour l'arête et les résultats natifs existants ne concluent pas sur les pointillés. Le mode ciblé ajoute maintenant un diagnostic en lecture seule des arêtes de tout le corps de cette face (`IFace2.GetBody` puis `IBody2.GetEdges`) pour rechercher des candidates géométriques au-delà des seules arêtes de bord de face. Lorsque les références sont disponibles, la sonde tente de comparer chaque candidate géométrique avec `IsSamePersistentID` aux arêtes du contour de la face afin de distinguer une arête de contour d'une arête topologiquement différente ; en cas d'erreur, cette relation reste non résolue, et cela ne relie toujours pas la silhouette à l'arête candidate. Le repère brut et le seuil de `1e-6 m` restent provisoires, le parcours est limité à 5 000 arêtes par source, et aucune classification, visibilité ou rendu n'est modifié. Le rapport natif après le commit `5f91a78` a parcouru 47/47 arêtes du corps pour chacune des six sources non mappées des vues 3 et 4 (282 comparaisons par vue), sans erreur ni troncature, mais sans candidate sous l'hypothèse de repère brut et le seuil provisoire. Aucune comparaison d'identité candidate→contour n'a donc eu lieu ; les classifications restent non résolues. Le même rapport contient la calibration de repère sur les arêtes visibles connues : aucune variante ne passe sur tous les contrôles des vues 3 et 4. Selon la règle d'arrêt convenue, il n'y aura pas de rescan dans un repère non validé ; l'identité topologique précise est consignée comme non démontrable par cette voie. `source_silhouette_body_edge_candidate_scan` rapporte l'essai géométrique sans preuve d'identité silhouette→`IEdge`; les détails natifs sont dans `docs/VALIDATION-SOLIDWORKS-2023-SP5.md`.

La documentation API 2023 de [`IView.GetPolylines7`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetPolylines7.html) définit une correspondance par indice entre les références source et les polylignes; certaines entrées peuvent être nulles pour des polylignes de silhouette. Dans les rapports natifs précédents, les 12 sources non mappées ont pu être interrogées comme `ISilhouetteEdge` et `GetView` renvoie la vue source attendue. La sonde rapporte maintenant la relation d'indice et le code `IEntity.GetType` lorsqu'il est lisible, sans l'exiger pour établir le lien au buffer. C'est une association source/polyligne indépendante des distances. Elle ne transforme pas l'objet `ISilhouetteEdge` en `IEdge` topologique du modèle et ne prouve pas son identité persistante ; les 12 classifications restent `source_model_entity_unavailable`.

Les anciennes comparaisons échantillonnées courbe/polyligne sont conservées comme diagnostics de géométrie seulement. Le fait que les trois exceptions au même indice aient une autre polyligne à proximité échantillonnée nulle ne permet plus d'envisager une réassociation : l'indice du tableau API est la relation directe à examiner. Les proximités aux arêtes de bord des faces n'acceptent toujours aucune candidate ; elles ne changent ni classification ni identité topologique.

Le rapport `090564d` confirme que réappliquer directement `ModelToViewTransform.ArrayData` aux échantillons bruts reproduit les points calculés pour les 15 contrôles de calibration de la vue 4. Ce résultat vérifie le calcul ciblé, pas le repère général : les écarts contrôle/polyligne montent à 31,82 mm en vue 2, 150 mm en vue 3 et 31,82 mm en vue 4. Le code applique l'affine `scale × R × point + translation` et conserve un repli COM si `ArrayData` manque ou est inutilisable. Les valeurs transformées des candidates de face sont maintenant recalculées sous cette voie directe dans le rapport natif, mais aucune des 24 comparaisons n'accepte de candidate.

Le nouveau rapport natif `solidworks-hlv-edge-silhouette-face-frame-proximity.json` montre que les échantillons bruts de `GetCurve` sont sur la face mappée dans les 54/54 points de la vue 4 et 46/54 de la vue 3 ; l'unique courbe avec écarts non nuls atteint 1,414 mm. Les deux hypothèses transformées sont à au moins 184,511 mm de la face en vue 3 et 420,306 mm en vue 4, voire davantage après l'inverse de `GetXform`. Cela soutient le repère modèle brut pour ces échantillons, sans valider le repère global ni une identité. La répétition des getters et des neuf échantillons est identique dans le même ordre pour les 12 sources. Les 24 candidates d'arêtes de face restent non acceptées, les 12 classifications restent inchangées et les polylignes sont toujours de police API `Visible`; aucun résultat ne conclut sur l'identité topologique ou le rendu des pointillés. Les détails, valeurs par variante et limites sont dans `docs/VALIDATION-SOLIDWORKS-2023-SP5.md`.

La sonde convertit explicitement les objets COM `IUnknown` en `IDispatch` avant d'appeler les interfaces typées SolidWorks. Si une ancienne copie renvoie `AttributeError: 'PyIUnknown' object has no attribute 'InvokeTypes'`, mettez à jour le dépôt sur la branche de travail et relancez la commande.

Le fichier d'entrée est un paramètre ; aucun nom de pièce, de cote, de fonction ou de vue n'est intégré aux règles.

## Note générale non extraite du cartouche

`note_view_evidence.status: no_title_block` signifie que `ISheet.TitleBlock` a retourné `None`; cela ne prouve pas l'absence d'une mention visible au cartouche. Pour les rapports natifs de ce projet, si aucune déclaration ISO exploitable n'est extraite, le moteur utilise la valeur par défaut confirmée `ISO 2768 mK` et marque `standard_note_source: project_default`, avec provenance explicite; cette valeur n'est pas présentée comme extraite par SolidWorks. Une déclaration ISO explicite mais contradictoire ou ambiguë, ou une autre note qui annonce explicitement une tolérance générale, bloque le repli. Si un dessin comporte une autre désignation confirmée, la fournir avec provenance dans un sidecar conforme à [`schemas/provided-standard-note-0.1.schema.json`](../schemas/provided-standard-note-0.1.schema.json), puis le passer au CLI avec `--standard-note-input`; le digest la marquera `provided`.

## Interprétation visuelle du rôle (exception explicite par dessin)

La règle générique ne transforme pas un consensus API positif en rôle `reference` sans preuve positive au dessin. Si une revue autorise expressément une interprétation depuis un PDF pour un dessin précis, le CLI accepte un sidecar conforme à [`schemas/provided-dimension-roles-0.1.schema.json`](../schemas/provided-dimension-roles-0.1.schema.json) via `--dimension-role-input`. Le sidecar doit nommer le dessin et chaque `annotation_id`; il ne remplace que les rôles `unknown`, enregistre source et provenance dans `role_interpretation_evidence` et garde les preuves API d'origine dans `role_evidence`. Il n'altère ni le fichier `.SLDDRW` ni la règle appliquée aux autres plans. L'exemple [`examples/24-019-5233-dimension-roles.json`](../examples/24-019-5233-dimension-roles.json) est limité au plan 24-019-5233 et documente l'interprétation visuelle explicitement autorisée depuis son PDF.

## Liens manuels cotes/cadres GTol → caractéristiques CAO

Pour les liens qu'un réviseur a vérifiés dans le modèle, le CLI accepte un sidecar conforme à [`schemas/provided-feature-links-0.1.schema.json`](../schemas/provided-feature-links-0.1.schema.json) via `--feature-link-input`. Chaque entrée doit nommer le dessin, la cote par son `annotation_id` exact ou le cadre GTol par son `source_locator` exact, le fichier modèle, sa configuration, l'identifiant de caractéristique et la source de la confirmation. Un même `feature_id` peut être réutilisé sur plusieurs annotations pour documenter une relation multi-vue. Le modèle/configuration est comparé aux preuves natives quand elles sont disponibles; une association non vérifiable par le rapport reste marquée comme assertion manuelle.

```json
{
  "schema_version": "0.1.0",
  "drawing_file_name": "dessin.SLDDRW",
  "links": [
    {
      "target": "dimension",
      "annotation_id": "Feuille1/Vue de face/D1",
      "feature_id": "piece.SLDPRT@Default::HoleWizard1",
      "model_file_name": "piece.SLDPRT",
      "configuration": "Default",
      "source": "Lien vérifié par le BE dans l'arbre CAO."
    },
    {
      "target": "geometric_tolerance_frame",
      "source_locator": {
        "sheet": "Feuille1",
        "view": "Vue de face",
        "view_kind": "model_view",
        "view_evidence_index": 1,
        "annotation_name": "GTol1",
        "annotation_index": 4,
        "frame_index": 1
      },
      "feature_id": "piece.SLDPRT@Default::HoleWizard1",
      "model_file_name": "piece.SLDPRT",
      "configuration": "Default",
      "source": "Lien vérifié par le BE dans l'arbre CAO."
    }
  ]
}
```

Les noms de vue/annotation et indices ci-dessus sont illustratifs : copier le localisateur du rapport analysé; le code refuse un dessin, un modèle/configuration, une cible ou un cadre absent, non unique ou déjà lié. Ce sidecar résout une **association déclarée par un humain**, pas une mesure géométrique; un lien exact ne rend donc pas la conformité géométrique évaluée. Le modèle nominal CAO ne certifie pas une pièce fabriquée. La conformité demeure indéterminée tant qu'un calcul géométrique adapté n'est pas implémenté et validé; aucun verdict n'est inventé.

## Côté court des cotes angulaires

L'extracteur natif 1.0.0 enregistre explicitement `angular_shorter_side_length: null` et `angular_shorter_side_measurement_evidence.status: unresolved` pour une cote angulaire si aucune mesure exacte n'est établie. Les retours de `IDisplayDimension` et les entités attachées ne désignent pas à eux seuls le côté nominal le plus court; aucune longueur n'est calculée à partir de l'angle, d'une arête entière voisine ou d'une empreinte d'entité.

Pour résoudre une cote angulaire, garder le JSON brut intact et fournir un sidecar indépendant conforme à [`schemas/angular-shorter-side-input-0.1.schema.json`](../schemas/angular-shorter-side-input-0.1.schema.json) :

```json
{
  "schema_version": "0.1.0",
  "angular_shorter_side_lengths": [
    {
      "annotation_id": "ID_EXISTANT_DE_LA_COTE",
      "value": 40.0,
      "unit": "mm",
      "source": "mesure vérifiée sur feuille 1, vue A"
    }
  ]
}
```

Remplacer l'identifiant d'exemple par l'`annotation_id` exact du rapport. Passer le sidecar au CLI avec `--angular-shorter-side-lengths chemin/vers/sidecar.json`; l'entrée et le sidecar restent en lecture seule. Le rattachement est exact, par identifiant, et les doublons, cotes absentes/non angulaires, collisions et valeurs invalides sont refusés. `source` doit être un texte non vide décrivant l'origine ou la méthode de vérification. L'import conserve la mesure, sa provenance et l'indication `external_sidecar` dans le digest et le rapport; il ne vérifie pas la justesse de la mesure ni le contenu de `source`, qui doivent être contrôlés par le BE. Une longueur absente ou sans provenance reste non résolue; l'angle nominal n'est jamais utilisé comme substitut.

## Garanties et limites

- L'extracteur ne possède aucune fonction de modification, de recalcul forcé ou d'enregistrement. Il refuse de réutiliser un plan déjà ouvert, ouvre le dessin avec les options `Silent | ReadOnly`, vérifie sa fermeture après extraction et compare le SHA-256 du fichier avant/après. En lot, il réutilise l'instance SOLIDWORKS et ferme chaque dessin qu'il a ouvert.
- Elle rapporte les textes de cotes par fragments sans appeler `GetText(swDimensionTextAll)` ni reconstituer le texte complet ; les erreurs par fragment sont explicites. Elle lit aussi les notes de chaque `IView` via `GetNotes()` (avec repli `GetFirstNote`/`GetNext`) et les notes des blocs-titres via `IDrawingDoc.Sheet` → `ISheet.TitleBlock.GetNotes()`, avec un repli lié sur `ITitleBlock.GetFirstNote` si la collection n'est pas lisible. La v0.4 ajoute des preuves de `IView.GetAnnotations` ou `GetFirstAnnotation3` et tente `IDisplayDimension.GetHoleCallout`/`IAnnotation.GetSpecificAnnotation` en lecture seule; les membres absents, retours nuls et erreurs restent explicitement tracés. Les mentions textuelles « Non-valable pour exécution » restent dans les notes quand l'API les retourne; elles ne sont pas filtrées, et aucun état de visibilité/export n'est supposé. L'importeur ne déduit jamais une cote informative de `IDimension.DrivenState = 1` seul. Pour le rôle, `IDisplayDimension.IsReferenceDim` et `IDimension.IsReference` sont conservés comme preuves indépendantes : une valeur `false` sans marqueur positif contraire peut établir `driving`. Les PDF natifs de plusieurs plans ont confirmé le motif des deux API sémantiques à `true`, `ShowParenthesis=false` et aucun affichage parenthésé; cette combinaison générique est maintenant classée `driving` et tracée par `reference_consensus_with_parentheses_disabled`. Une valeur sémantique `true` avec `ShowParenthesis=true` ou des parenthèses détectées peut établir `reference`. Hors du motif validé, les signaux insuffisants restent `unknown`; un désaccord entre API ou entre un `false` sémantique et un marqueur positif reste `unknown`. `IDisplayDimension.ShowParenthesis` décrit la mise en forme : `false` seul ne détermine pas le rôle. Le digest conserve cet écart dans `semantic_flags_differ_from_parenthesis_setting`. `ShowParenthesis=true` ou un texte parenthésé positif peut établir `reference` si les indicateurs sémantiques sont indisponibles. Les fragments `GetText` vides, nuls ou indisponibles sont `unavailable` et ne prouvent pas l'absence de parenthèses. La sonde conserve le texte brut; le résolveur de l'importeur reconnaît ensuite uniquement le profil pris en charge `ISO 2768-mK:1989`, avec un état de couverture explicite.
- Pour chaque cote, elle lit `IDimension.Tolerance`, `Type`, `GetMinValue2` et `GetMaxValue2`, en conservant codes, statuts de validité et valeurs système. La validation native SOLIDWORKS 2023 SP5, comparée au texte affiché, confirme les écarts signés d'un cas `swTolBILAT` et la magnitude positive retournée par `GetMaxValue2` pour un cas `swTolSYMMETRIC`, tandis que `GetMinValue2` y est déclaré invalide. L'import ne reflète cette magnitude en borne basse que pour `swTolSYMMETRIC` (code 4) avec cette combinaison exacte de statuts (`GetMinValue2`: code 1 invalide; `GetMaxValue2`: code 0 valide) ; `normalization_method` en garde la trace. Pour les autres types pris en charge, les deux bornes doivent être valides. Cette calibration ne confirme pas les autres types ni versions de SolidWorks ; l'alias FIT/METRIC reste ambigu. En v0.4, le code FIT/METRIC 7 n'est pas classé comme cote linéaire pour la tolérance générale; les limites invalides restent uniquement en preuve brute et ne sont pas normalisées. La sonde ne calcule pas elle-même les tolérances générales : l'importeur applique séparément les règles ISO 2768-1:1989 classe m documentées dans le README, seulement si le type, l'absence de tolérance individuelle et les autres données requises sont établis.
- Les dimensions restent accompagnées de leur nom SolidWorks, valeur système (mètres pour les longueurs, radians pour les angles), vue, position, types d'entités attachées et faces adjacentes cylindriques.
- `--include-view-lines` appelle plusieurs API de lecture sans changer le mode d'affichage : `IView.GetPolylines7` pour la géométrie projetée, le **getter seulement** de `IView.HiddenEdges`, `GetCenterLines` et `GetCenterMarks` avec `IAnnotation.GetDisplayData`/`IDisplayData.GetLineAtIndex3` pour les axes/repères annotés, puis `GetLines4`/`GetArcs4` pour les éléments esquissés par l'utilisateur dans la vue. Ces sources restent dans des champs JSON distincts. Le JSON expose l'association documentée par indice entre le tableau source de `GetPolylines7` et les polylignes, les entrées nulles et, si `IEntity.GetType` les fournit, les types source. Les préférences `swEdgesHiddenEdgeDisplay` (système) et `swLineFontHiddenEdgesStyle`/`swLineFontVisibleEdgesStyle` (valeurs par défaut du document) sont lues sans setter ; les styles/font par polyligne restent rapportés séparément. Pour les polylignes, les champs de style/font sont résolus par l'API documentée (`GetLineFontName` pour `LineStyle` autre que `-1`; `GetLineFontName2` avec `LineFont` quand `LineStyle == -1`), sans assimiler `LineStyle` à `swLineStyles_e`. Les lignes et arcs esquissés donnent les codes et noms reconnus de `swLineStyles_e`/`swLineWeights_e`, la couleur, le calque et les coordonnées de vue ; la couleur par défaut `0`/`-1` n'est pas devinée. Cette extraction peut augmenter la taille du JSON.
- `--view-edge-visibility-only` limite les collecteurs de géométrie à `GetPolylines7` / `GetVisibleComponents` / `GetVisibleEntities2` et au getter **en lecture seule** de `IView.HiddenEdges`. Il lit aussi les métadonnées de vue, les styles/fonts, les préférences système/document et les références persistantes nécessaires à l'appariement. Il n'appelle pas `SetDisplayMode3`, `GetCenterLines`, `GetCenterMarks`, `GetLines4` ou `GetArcs4`, ne parcourt pas les dimensions, ne zoome pas, ne sélectionne pas d'entités et n'enregistre pas le dessin. La comparaison ne s'exécute qu'en HLV ; les entités source non retournées dans l'inventaire visible ne deviennent des candidates que si le contrôle positif cross-liste trouve au moins une arête visible également présente parmi les entités source. Sinon elles restent non résolues, et même les candidates ne sont pas des arêtes cachées confirmées. Les correspondances par composant ou référence non résolues sont signalées comme telles. Dans une vue de pièce, le comparateur évite `IEntity.GetComponent` et utilise le composant retourné par `GetVisibleComponents` uniquement si l'inventaire contient une entrée unique ; dans une vue d'assemblage, il conserve l'identification via le propriétaire de l'entité.
- `GetPolylines7` décrit la géométrie projetée exposée dans le mode courant et ne renvoie pas les segments d'esquisse ajoutés à la vue ; il peut aussi ne renvoyer aucune donnée pour certains modes (notamment Shaded, Shaded with Edges, Draft Quality ou Fast HLR/HLV). La documentation précise que le tableau d'entités source et les polylignes de son buffer correspondent par indice ; certaines polylignes de silhouette peuvent avoir une entrée source nulle. Si les comptes diffèrent ou si le buffer est tronqué, la sonde ne considère pas l'association comme confirmée. Cette relation directe prime sur la recherche d'une polyligne géométriquement proche : elle n'est toutefois ni une identité persistante de `IEdge` modèle ni une preuve de rendu. La documentation signale aussi qu'après modification des pièces/assemblages, les polylignes peuvent être limitées à la zone visible au moment où le dessin a été ouvert. La sonde ne passe pas une vue en mode « hidden lines visible » et ne force pas `ViewZoomtofit2`. `IView.GetVisibleEntities2` ne retourne que les entités qui ne sont pas complètement obscurcies et ne remplace donc pas un inventaire des arêtes cachées. `IView.HiddenEdges` est une autre API ; une liste nulle ou vide ne permet pas de conclure à l'absence d'arêtes cachées dessinées en HLR/HLV. Les préférences document/system décrivent des valeurs de style, pas la géométrie cachée effectivement présente ni ce qui a été rendu. Aucune de ces lectures, prise seule, ne classe définitivement un trait graphique ni ne prouve l'identité d'une caractéristique physique.
- Les comparaisons utilisent `IModelDocExtension.IsSamePersistentID` et restent dans le modèle/configuration de la vue. Pour l'appariement exploratoire, l'empreinte SHA-256 sert uniquement à ordonner les essais ; chaque identité est décidée par `IsSamePersistentID`, jamais par les octets du hash. Un plafond d'appels par vue laisse le dépassement non résolu.
- `same_persistent_face` signifie que SOLIDWORKS reconnaît la même face cylindrique persistante attachée aux deux cotes. Un ingénieur doit encore vérifier que cette face correspond bien à la caractéristique fonctionnelle concernée. À l'inverse, `different_persistent_faces` ne prouve pas que deux cotes concernent des caractéristiques distinctes : une caractéristique peut comporter plusieurs faces.
- Une entité absente, une silhouette, un modèle/configuration indisponible ou une comparaison non prise en charge reste non résolue. La sonde n'utilise pas une valeur répétée pour conclure à un doublon.
- Le JSON local peut contenir des noms de cotes, de configuration et des mesures de CAO. Ne pas le publier ni le transmettre à un service distant sans autorisation.

Les tests unitaires sur objets COM simulés couvrent aussi la lecture des notes de vues et de blocs-titres, les replis `ITitleBlock.GetFirstNote` et `IView.GetFirstAnnotation3`, la collecte des textes d'annotations et les interfaces/enums de texte spécifiques aux codes 4, 5 et 7 (y compris indices et formats de cadre GTol), la lecture et la validation prudente des cinq valeurs `IModelDoc2.GetUnits`, leur propagation à l'importeur, et la résolution des règles K qui maintient la conformité géométrique indéterminée, la conservation du contexte de vue et des coordonnées brutes `IAnnotation.GetPosition` sans inférence de repère, les erreurs/retours absents des méthodes callout optionnelles, les marqueurs M/H7/FIT/profondeur/multiplicité, le refus de limites numériques invalides, les statuts de validité des bornes de tolérance, la préservation des fragments valides de `GetText` et l'absence d'appel à `swDimensionTextAll`. Ils vérifient aussi la conservation du texte « Non-valable pour exécution » sans lecture ou filtre de visibilité/export. Ils couvrent notamment les retours `PyIUnknown`, la conversion en interfaces typées, l'accès aux entités, les erreurs d'API, l'extraction optionnelle des polylignes, de `HiddenEdges` en lecture seule, des annotations d'axe/repère et des lignes/arcs d'esquisse, ainsi que le mode CLI ciblé, son filtrage HLV et l'étiquetage prudent des candidates absentes de `GetVisibleEntities2`. Ils vérifient que ces catégories restent séparées et couvrent aussi le mapping des deux listes d'arêtes vers le même contexte modèle, le contrôle positif croisé, le blocage des candidates si aucun appariement positif n'est trouvé, le maintien de `source_model_entity_unavailable` même lorsque le type d'une source indique une silhouette, la lecture simulée des faces adjacentes et des métadonnées `IDispatch` après un échec de mapping sans reclassification, puis les lectures de `ISilhouetteEdge.GetView`, `GetFace` et `GetCurve`, le mapping nul/erroné de la face, les erreurs de `ICurve.Identity` et la conservation de la classification non résolue. Ils couvrent aussi les cas `face partagée malgré des valeurs différentes`, `faces distinctes de même rayon`, `comparaison non prise en charge`, `configuration différente ou absente`, `face non cylindrique` et `référence manquante`, ainsi que les candidates de courbe silhouette uniques, ambiguës ou incomplètes sans acceptation automatique. Ils couvrent également les distances `IFace2.GetClosestPointOn` sous des hypothèses de repère non validées et la répétabilité d'échantillons `ISilhouetteEdge.GetCurve`, en vérifiant que ces diagnostics n'ont aucun effet sur les classifications. Ils **ne remplacent pas** une exécution avec SOLIDWORKS 2023 SP5.0.

Quatre exécutions réelles antérieures ont été faites sur le plan fourni. La première, avant correction, n'a extrait aucune entité et n'était pas concluante. Après typage explicite des interfaces COM, la seconde a parcouru 31 dimensions : 30 ont des entités retournées, 10 candidats cylindriques ont été décrits et 44 comparaisons ont toutes retourné `different_persistent_faces`. Aucune face persistante commune n'est confirmée. Le BE confirme néanmoins que `RD19` et `RD4` désignent le même alésage en deux vues ; les axes cylindriques extraits coïncident à la précision consignée. `RD3`, de même valeur, a un axe distinct et ne doit pas être fusionnée sur la valeur seule. La troisième exécution a renvoyé 98 polylignes sur cinq vues, toutes de style/police `Visible`. La quatrième, avec la sonde étendue, a de nouveau renvoyé ces 98 polylignes et capturé cinq annotations `ICenterLine` (type 15), mais le getter `IView.HiddenEdges` a retourné `None` dans les cinq vues ; `GetCenterMarks` a aussi retourné `None`, et les comptes de lignes/arcs d'esquisse sont nuls. Chaque segment centerline rapporte `swLF_CENTER`, poids mince et couleur par défaut, pas un RGB bleu explicite. La légende confirmée distingue les axes bleus des arêtes cachées pointillées noires ; le v4 ne démontre toujours pas si les pointillés sont présents ou absents. Les cercles projetés associés aux axes de `RD19`/`RD4` concordent avec leurs projections attendues, sans fournir à eux seuls une preuve d'identité. Les rapports v3 et v4 ont réutilisé un dessin déjà ouvert (`opened_by_probe: false`) ; `read_only: true` décrit le comportement de la sonde, mais aucun des deux ne dit qu'il a ouvert le document en lecture seule. Une cinquième exécution, avec le mode ciblé après `f796645`, a ignoré les deux vues HLR. En HLV, 10, 13 et 15 références disponibles n'ont trouvé aucune correspondance parmi les arêtes visibles de leurs vues (100 comparaisons dans la première vue) ; les deux dernières vues conservent chacune six erreurs `GetPersistReference3` (`-2147417851`). Les 12 mêmes appels à `IEntity.GetComponent` ont renvoyé `Membre introuvable` dans le rapport. Les 38 non-correspondances restent des candidates non confirmées, d'autant que toutes les polylignes étaient de police `Visible`. Une sixième exécution, après `23ac7e0`, a supprimé les erreurs `GetComponent` et conservé le mapping vers l'unique composant, y compris pour les références source illisibles. Elle n'a changé ni les 12 erreurs `GetPersistReference3`, ni les 38 non-correspondances, ni le compte de correspondances positives (zéro). La sixième exécution a donc validé la résolution du composant, mais pas l'appariement des arêtes. Une septième exécution, après `3d94a03`, a validé les deux contrôles positifs dans les trois vues HLV : les 38 sources mappées (10, 13 et 15 selon la vue) sont toutes appariées, sans candidate absente ; six autres sources dans chacune des vues 3 et 4 restent `source_model_entity_unavailable` après un retour `None` de `GetCorrespondingEntity2`. Ce résultat ne prouve ni la présence ni l'absence des pointillés cachés. Le rapport natif après `f6b71a1` conserve les deux contrôles positifs et les 38 appariements ; `IEntity.GetType` renvoie code 1 (`edge`) pour ces 38 sources, mais « Membre introuvable » pour les 12 autres. Ce message ne prouve pas qu'elles sont des silhouettes. Le rapport post-`ed2b73d` montre aussi l'erreur « Membre introuvable » sur les appels aux faces adjacentes. Le rapport fourni après `65bfd62` indique `source_entity_available: true` pour les 12 objets mais `GetTypeInfoCount == 0`, sans nom d'interface. Le rapport ciblé v4 confirme que `ISilhouetteEdge.GetView` retourne la vue source attendue pour ces 12 enregistrements ; `GetCorrespondingEntity2` ne retrouve toujours pas d'entité modèle, donc aucune classification ni candidate n'est modifiée. Le JSON téléversé n'est pas archivé dans le dépôt. Le compte rendu est dans [`docs/VALIDATION-SOLIDWORKS-2023-SP5.md`](../docs/VALIDATION-SOLIDWORKS-2023-SP5.md) ; seuls les quatre premiers JSON sont dans `reports/`.

Depuis la racine du dépôt, les tests sont lancés avec :

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
