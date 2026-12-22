# Sonde SolidWorks en lecture seule

`solidworks_probe.py` version **0.4.4** est une sonde en lecture seule pour les mises en plan SolidWorks 2023. Elle parcourt toutes les feuilles et cotes, conserve les signaux API de rôle et les données brutes de tolérance, puis consigne les entités attachées. Le JSON individuel porte `extractor_version: 0.4.4`; `--version` permet de vérifier le script téléchargé. La version 0.4.0 a ajouté des lectures optionnelles de `IDisplayDimension.GetHoleCallout`, `IAnnotation.GetSpecificAnnotation`, `IView.GetAnnotations` et `IView.GetFirstAnnotation3`, ainsi qu'un repli lié pour les notes accessibles du bloc-titre. La version 0.4.1 traite le comportement COM constaté où `GetSpecificAnnotation.GetText` peut être une propriété texte et classe séparément les getters qui exigent des arguments. La version 0.4.2 ajoute la lecture en mode diagnostic du nom de type `IDispatch` retourné, et conserve un marqueur de multiplicité tel que `3×` lorsqu'il termine un fragment `GetText`. La version 0.4.3 reconnaît aussi le marqueur littéral qui précède le nombre, tel que `×3`; il reste une preuve textuelle brute et n'est pas converti en compte de motif. La version 0.4.4 traite séquentiellement des listes de plans, réutilise une seule instance SolidWorks et la laisse ouverte si la sonde l'a démarrée; son manifeste de lot local consigne les chemins absolus, les statuts et les empreintes des JSON produits, tandis que les rapports individuels conservent leur empreinte de chemin plutôt que le chemin source brut. Les fragments et les textes trouvés restent bruts; les marqueurs M, H7, FIT, profondeur et multiplicité sont seulement caractérisés comme indices littéraux. Aucun affichage complet n'est reconstruit; une limite de filetage/ajustement n'est pas déduite de la valeur nominale et une borne API invalide n'est pas normalisée. Le code de type de tolérance brut est séparé du code FIT; l'alias FIT/METRIC ne déclenche pas le résolveur linéaire général. Les positions de cote et leurs transformations ne sont pas modifiées; les indicateurs de visibilité/export ne sont pas émis sans lecture API fiable validée. La classification et la revue restent réalisées ensuite par le moteur Python du dépôt. Les analyses exploratoires d'arêtes de vue sont facultatives.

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

`Invoke-SolidWorksProbeLast19.ps1` vérifie ces 19 fichiers avant d'en ouvrir un, crée une liste UTF-8, puis appelle `solidworks_probe.py --batch-list`. Le lot s'exécute séquentiellement en réutilisant une seule instance SolidWorks; si la sonde doit la démarrer, elle la laisse ouverte à la fin pour éviter 19 démarrages. Une erreur sur un plan est enregistrée et n'empêche pas les suivants. Aucun rapport de sortie existant n'est écrasé. `solidworks-probe-batch-manifest.json` consigne le chemin source absolu, le chemin du JSON, le statut, `opened_by_probe`, `opened_readonly_by_probe`, l'erreur éventuelle et le SHA-256 de chaque rapport. Les JSON individuels gardent leur empreinte de chemin et ne publient pas le chemin source brut. Le manifeste contient toutefois des chemins locaux sensibles : le conserver localement et ne pas le transmettre sans autorisation.

Exécution, après mise à jour de l'extracteur et du script de lot :

```powershell
& "$env:USERPROFILE\IA-Solidworks\tools\Invoke-SolidWorksProbeLast19.ps1"
```

Les rapports et le manifeste sont écrits dans un nouveau dossier horodaté sous `%TEMP%`. Fermer les plans ciblés dans SolidWorks avant l'exécution afin que la sonde les ouvre elle-même en lecture seule. Ce script PowerShell n'a pas été exécuté sur Windows dans l'environnement de développement.

## Retour des rapports natifs v0.4.0

Neuf mises en plan (`24-019-4501`, `4502`, `4512`, `4522`, `4523`, `4527`, `4531`, `4532` et `4541`) ont été extraites sous SOLIDWORKS revision `31.5.0` avec la v0.4.0. Les neuf rapports indiquent une ouverture en lecture seule, un scan de notes et d'annotations retourné, sans avertissement au niveau supérieur. Ils contiennent 138 cotes, 41 notes et 313 annotations. « Non-valable pour exécution » est conservé dans les notes.

Ces JSON ont aussi montré une différence COM importante : `IDisplayDimension.GetHoleCallout` était indisponible pour les 138 cotes; `IAnnotation.GetSpecificAnnotation` retournait un objet, mais son `GetText` sans argument échouait avec le code COM `-2147352561` sur les cotes. Sur 41 objets d'annotation, l'appel de `GetText` produisait `TypeError: 'str' object is not callable`, indice que le membre est exposé comme propriété texte. La v0.4.1 conserve ce texte via un repli de propriété et signale explicitement les méthodes exigeant des arguments. La v0.4.2 relève aussi le nom du type `IDispatch` de l'objet spécifique pour guider une validation ultérieure de sa signature. Ces ajouts sont couverts par des fakes; une nouvelle exécution native ciblée reste nécessaire pour confirmer les textes et types récupérés.

Les fragments `IDisplayDimension.GetText` de ces rapports portent trois indices littéraux de filetage (M3/M4), dix marqueurs de profondeur et neuf marqueurs de multiplicité; un fragment `3×` isolé était manqué en bordure et est maintenant conservé comme indice. Aucun texte H7/FIT n'a été trouvé. Sept cotes portent le code de type FIT/METRIC aliasé `7`; aucune limite numérique n'en est inférée. Les références `IsReferenceDim`, `IsReference` et `ShowParenthesis` restent des signaux distincts.

## Mise à jour directe depuis PowerShell

Colle **ce bloc entier une seule fois** dans Windows PowerShell 5.1 ou ultérieur. Il télécharge lui-même une archive immuable du commit `ab31bbe61413901d91ace7f2c392cae647f70d50` depuis Codeload dans `%TEMP%` : il ne cherche pas un ZIP dans ton profil, n'utilise pas l'API Contents et ne dépend pas d'un fichier téléchargé séparément depuis le volet. Il contrôle l'extracteur et le lanceur avant de toucher à l'installation, conserve une sauvegarde datée de chaque fichier remplacé, puis supprime son répertoire temporaire. Le bloc s'exécute comme une seule unité (`& { ... }`) et s'arrête à la première erreur. Le `}` qui ferme `try` et `finally` sont sur la même ligne : en console interactive, ne les sépare pas, sinon PowerShell valide prématurément le `try`.

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $revision = 'ab31bbe61413901d91ace7f2c392cae647f70d50'
    $expectedVersion = 'solidworks_probe 0.4.4'
    $dot = [char]46
    $probeName = 'solidworks_probe' + $dot + 'py'
    $batchName = 'Invoke-SolidWorksProbeLast19' + $dot + 'ps1'
    $zipName = 'source' + $dot + 'zip'
    $downloadSuffix = $dot + 'download'
    $scheme = 'https' + [char]58 + [char]47 + [char]47
    $hostName = 'codeload' + $dot + 'github' + $dot + 'com'
    $archiveUri = $scheme + $hostName + '/flaviensaillard/IA-Solidworks/zip/' + $revision
    $workRoot = Join-Path $env:TEMP ('IA-Solidworks-update-' + [guid]::NewGuid().ToString('N'))
    $expandedPath = Join-Path $workRoot 'expanded'
    $archivePath = Join-Path $workRoot $zipName
    $targetDirectory = Join-Path $env:USERPROFILE 'IA-Solidworks\tools'
    $probePath = Join-Path $targetDirectory $probeName
    $batchPath = Join-Path $targetDirectory $batchName
    $tempProbe = $probePath + $downloadSuffix
    $tempBatch = $batchPath + $downloadSuffix
    $oldSecurityProtocol = [Net.ServicePointManager]::SecurityProtocol

    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        New-Item -ItemType Directory -Force -Path $expandedPath | Out-Null
        Write-Host 'Téléchargement et contrôle de l’archive...'
        Invoke-WebRequest -UseBasicParsing -Uri $archiveUri -OutFile $archivePath -TimeoutSec 60
        Expand-Archive -LiteralPath $archivePath -DestinationPath $expandedPath -Force

        $repositoryFolders = @(Get-ChildItem -LiteralPath $expandedPath -Directory)
        if ($repositoryFolders.Count -ne 1) {
            throw "Archive inattendue : $($repositoryFolders.Count) dossier(s) racine trouvé(s)."
        }
        $toolsFolder = Join-Path $repositoryFolders[0].FullName 'tools'
        $sourceProbe = Join-Path $toolsFolder $probeName
        $sourceBatch = Join-Path $toolsFolder $batchName
        if (-not (Test-Path -LiteralPath $sourceProbe -PathType Leaf) -or
            -not (Test-Path -LiteralPath $sourceBatch -PathType Leaf)) {
            throw 'Les deux fichiers attendus sont absents de l’archive.'
        }

        $downloadedVersion = (& py -3.11 $sourceProbe --version | Out-String).Trim()
        $pythonExitCode = $LASTEXITCODE
        if ($pythonExitCode -ne 0 -or $downloadedVersion -ne $expectedVersion) {
            throw "Version téléchargée inattendue : '$downloadedVersion'."
        }
        $batchText = [IO.File]::ReadAllText($sourceBatch, [Text.Encoding]::UTF8)
        $versionMarker = '$expectedVersion = ''solidworks_probe 0.4.4'''
        if (-not $batchText.Contains($versionMarker)) {
            throw 'Le lanceur téléchargé ne correspond pas à la version 0.4.4.'
        }

        New-Item -ItemType Directory -Force -Path $targetDirectory | Out-Null
        Copy-Item -LiteralPath $sourceProbe -Destination $tempProbe -Force
        Copy-Item -LiteralPath $sourceBatch -Destination $tempBatch -Force
        $backupSuffix = $dot + 'bak-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
        if (Test-Path -LiteralPath $probePath) {
            $probeBackup = $probePath + $backupSuffix
            Copy-Item -LiteralPath $probePath -Destination $probeBackup
            Write-Host "Sauvegarde : $probeBackup"
        }
        if (Test-Path -LiteralPath $batchPath) {
            $batchBackup = $batchPath + $backupSuffix
            Copy-Item -LiteralPath $batchPath -Destination $batchBackup
            Write-Host "Sauvegarde : $batchBackup"
        }
        Move-Item -LiteralPath $tempProbe -Destination $probePath -Force
        Move-Item -LiteralPath $tempBatch -Destination $batchPath -Force
        Unblock-File -LiteralPath $batchPath -ErrorAction SilentlyContinue

        $installedVersion = (& py -3.11 $probePath --version | Out-String).Trim()
        $pythonExitCode = $LASTEXITCODE
        if ($pythonExitCode -ne 0 -or $installedVersion -ne $expectedVersion) {
            throw "Vérification après installation échouée : '$installedVersion'."
        }
        Write-Host "Installé : $installedVersion"
        Write-Host "Lanceur : $batchPath"
    } finally {
        [Net.ServicePointManager]::SecurityProtocol = $oldSecurityProtocol
        Remove-Item -LiteralPath $tempProbe -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $tempBatch -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $workRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
```

Pendant le collage, l'invite `>>` est normale tant que le bloc n'est pas complet. N'envoie pas d'autres commandes avant la fermeture finale `}`. En cas d'erreur, le bloc s'arrête et nettoie son dossier temporaire; il ne lance ni SolidWorks ni l'extraction des plans. Après succès, vérifie que PowerShell affiche `Installé : solidworks_probe 0.4.4` et envoie cette sortie avant de lancer l'audit. La commande et l'installation n'ont pas été exécutées sur le PC Windows cible; l'archive Codeload et la présence des deux fichiers ont été vérifiées depuis l'environnement de développement.

Après fusion de la PR, mettre à jour `$revision` avec le commit voulu sur `main`.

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

## Côté court des cotes angulaires

La sonde ne fournit pas de longueur du côté le plus court : les données de `IDisplayDimension` et les entités attachées qu'elle lit ne constituent pas, dans cette implémentation, une mesure certifiée du segment à utiliser dans la table ISO. Aucun calcul à partir de l'angle, d'une arête voisine ou d'une empreinte d'entité n'est tenté.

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

- La sonde ne possède aucune fonction de modification, de recalcul forcé ou d'enregistrement. Si elle ouvre le plan, elle demande à SolidWorks de l'ouvrir silencieusement en lecture seule, puis ferme uniquement ce document qu'elle a ouvert. Si le plan était déjà ouvert, elle le réutilise et le laisse ouvert.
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

Les tests unitaires sur objets COM simulés couvrent aussi la lecture des notes de vues et de blocs-titres, les replis `ITitleBlock.GetFirstNote` et `IView.GetFirstAnnotation3`, la collecte des textes d'annotations, la conservation du contexte de vue et des coordonnées brutes `IAnnotation.GetPosition` sans inférence de repère, les erreurs/retours absents des méthodes callout optionnelles, les marqueurs M/H7/FIT/profondeur/multiplicité, le refus de limites numériques invalides, les statuts de validité des bornes de tolérance, la préservation des fragments valides de `GetText` et l'absence d'appel à `swDimensionTextAll`. Ils vérifient aussi la conservation du texte « Non-valable pour exécution » sans lecture ou filtre de visibilité/export. Ils couvrent notamment les retours `PyIUnknown`, la conversion en interfaces typées, l'accès aux entités, les erreurs d'API, l'extraction optionnelle des polylignes, de `HiddenEdges` en lecture seule, des annotations d'axe/repère et des lignes/arcs d'esquisse, ainsi que le mode CLI ciblé, son filtrage HLV et l'étiquetage prudent des candidates absentes de `GetVisibleEntities2`. Ils vérifient que ces catégories restent séparées et couvrent aussi le mapping des deux listes d'arêtes vers le même contexte modèle, le contrôle positif croisé, le blocage des candidates si aucun appariement positif n'est trouvé, le maintien de `source_model_entity_unavailable` même lorsque le type d'une source indique une silhouette, la lecture simulée des faces adjacentes et des métadonnées `IDispatch` après un échec de mapping sans reclassification, puis les lectures de `ISilhouetteEdge.GetView`, `GetFace` et `GetCurve`, le mapping nul/erroné de la face, les erreurs de `ICurve.Identity` et la conservation de la classification non résolue. Ils couvrent aussi les cas `face partagée malgré des valeurs différentes`, `faces distinctes de même rayon`, `comparaison non prise en charge`, `configuration différente ou absente`, `face non cylindrique` et `référence manquante`, ainsi que les candidates de courbe silhouette uniques, ambiguës ou incomplètes sans acceptation automatique. Ils couvrent également les distances `IFace2.GetClosestPointOn` sous des hypothèses de repère non validées et la répétabilité d'échantillons `ISilhouetteEdge.GetCurve`, en vérifiant que ces diagnostics n'ont aucun effet sur les classifications. Ils **ne remplacent pas** une exécution avec SOLIDWORKS 2023 SP5.0.

Quatre exécutions réelles antérieures ont été faites sur le plan fourni. La première, avant correction, n'a extrait aucune entité et n'était pas concluante. Après typage explicite des interfaces COM, la seconde a parcouru 31 dimensions : 30 ont des entités retournées, 10 candidats cylindriques ont été décrits et 44 comparaisons ont toutes retourné `different_persistent_faces`. Aucune face persistante commune n'est confirmée. Le BE confirme néanmoins que `RD19` et `RD4` désignent le même alésage en deux vues ; les axes cylindriques extraits coïncident à la précision consignée. `RD3`, de même valeur, a un axe distinct et ne doit pas être fusionnée sur la valeur seule. La troisième exécution a renvoyé 98 polylignes sur cinq vues, toutes de style/police `Visible`. La quatrième, avec la sonde étendue, a de nouveau renvoyé ces 98 polylignes et capturé cinq annotations `ICenterLine` (type 15), mais le getter `IView.HiddenEdges` a retourné `None` dans les cinq vues ; `GetCenterMarks` a aussi retourné `None`, et les comptes de lignes/arcs d'esquisse sont nuls. Chaque segment centerline rapporte `swLF_CENTER`, poids mince et couleur par défaut, pas un RGB bleu explicite. La légende confirmée distingue les axes bleus des arêtes cachées pointillées noires ; le v4 ne démontre toujours pas si les pointillés sont présents ou absents. Les cercles projetés associés aux axes de `RD19`/`RD4` concordent avec leurs projections attendues, sans fournir à eux seuls une preuve d'identité. Les rapports v3 et v4 ont réutilisé un dessin déjà ouvert (`opened_by_probe: false`) ; `read_only: true` décrit le comportement de la sonde, mais aucun des deux ne dit qu'il a ouvert le document en lecture seule. Une cinquième exécution, avec le mode ciblé après `f796645`, a ignoré les deux vues HLR. En HLV, 10, 13 et 15 références disponibles n'ont trouvé aucune correspondance parmi les arêtes visibles de leurs vues (100 comparaisons dans la première vue) ; les deux dernières vues conservent chacune six erreurs `GetPersistReference3` (`-2147417851`). Les 12 mêmes appels à `IEntity.GetComponent` ont renvoyé `Membre introuvable` dans le rapport. Les 38 non-correspondances restent des candidates non confirmées, d'autant que toutes les polylignes étaient de police `Visible`. Une sixième exécution, après `23ac7e0`, a supprimé les erreurs `GetComponent` et conservé le mapping vers l'unique composant, y compris pour les références source illisibles. Elle n'a changé ni les 12 erreurs `GetPersistReference3`, ni les 38 non-correspondances, ni le compte de correspondances positives (zéro). La sixième exécution a donc validé la résolution du composant, mais pas l'appariement des arêtes. Une septième exécution, après `3d94a03`, a validé les deux contrôles positifs dans les trois vues HLV : les 38 sources mappées (10, 13 et 15 selon la vue) sont toutes appariées, sans candidate absente ; six autres sources dans chacune des vues 3 et 4 restent `source_model_entity_unavailable` après un retour `None` de `GetCorrespondingEntity2`. Ce résultat ne prouve ni la présence ni l'absence des pointillés cachés. Le rapport natif après `f6b71a1` conserve les deux contrôles positifs et les 38 appariements ; `IEntity.GetType` renvoie code 1 (`edge`) pour ces 38 sources, mais « Membre introuvable » pour les 12 autres. Ce message ne prouve pas qu'elles sont des silhouettes. Le rapport post-`ed2b73d` montre aussi l'erreur « Membre introuvable » sur les appels aux faces adjacentes. Le rapport fourni après `65bfd62` indique `source_entity_available: true` pour les 12 objets mais `GetTypeInfoCount == 0`, sans nom d'interface. Le rapport ciblé v4 confirme que `ISilhouetteEdge.GetView` retourne la vue source attendue pour ces 12 enregistrements ; `GetCorrespondingEntity2` ne retrouve toujours pas d'entité modèle, donc aucune classification ni candidate n'est modifiée. Le JSON téléversé n'est pas archivé dans le dépôt. Le compte rendu est dans [`docs/VALIDATION-SOLIDWORKS-2023-SP5.md`](../docs/VALIDATION-SOLIDWORKS-2023-SP5.md) ; seuls les quatre premiers JSON sont dans `reports/`.

Depuis la racine du dépôt, les tests sont lancés avec :

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
