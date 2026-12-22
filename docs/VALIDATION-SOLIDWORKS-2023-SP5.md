# Validation de la sonde — SolidWorks 2023 SP5.0

**Limite de version au 20 décembre 2026 :** le lot natif de 19 plans décrit ci-dessous a été produit avec la sonde v0.4.7. L'extracteur natif courant 1.0.0 ajoute des empreintes des sources, les identités modèle/configuration et les liens API directs `IFace2.GetFeature`; il n'a pas encore été exécuté sous SOLIDWORKS. Les comptes ci-dessous valident les anciens rapports v0.4.7, pas les nouveaux champs ni l'exécution end-to-end du post-traitement courant.

**État : le sondage natif ciblé face/courbe et l'unique comparaison échantillonnée approuvée ont été exécutés sous SolidWorks 2023 SP5.0.** Les contrôles positifs passent toujours dans les trois vues HLV et les 38 sources mappables s'apparient, sans candidate absente. Pour les 12 sources non mappées (indices 0–5 des vues 3 et 4), `ISilhouetteEdge.GetView` correspond à la vue source, `GetFace` retourne une face et `GetCorrespondingEntity2` mappe cette face dans les 12 cas ; `GetCurve` et `ICurve.Identity` retournent également dans les 12 cas, avec le code brut `3001`. La comparaison échantillonnée n'a produit **aucune candidate brute** sur les 12 cas ; les 12 enregistrements demeurent `source_model_entity_unavailable`. Le repère et le seuil de comparaison restent non validés ; ce résultat ne démontre ni une correspondance ni l'absence d'une relation topologique, et ne prouve ni la présence ni l'absence des pointillés noirs. Le code `3001` est conservé sans interprétation. Le BE confirme que `RD19` et `RD4` cotent le même alésage ; la légende confirmée distingue les axes (traits mixtes fins bleus) des arêtes cachées (pointillés noirs fins).

**Essais :** 20 décembre 2026, plan `24-019-5298.SLDDRW` et pièce référencée `24-019-5298.SLDPRT`.

## Lot natif v0.4.7 — 19 plans ciblés

Le lot de 19 rapports natifs de la sonde v0.4.7 a été reçu et rapproché de son manifeste par noms de dessins et SHA-256. Les 19 empreintes de rapport concordent; les 19 entrées sont `completed`, `opened_by_probe: true` et `opened_readonly_by_probe: true`, avec `failed_count: 0`. Les rapports portent tous `extractor_version: 0.4.7`, `read_only: true` et la révision SolidWorks `31.5.0`. Les fichiers natifs et le manifeste contenant les chemins absolus ne sont pas archivés dans le dépôt.

- **Cotes et tolérances :** 377 dimensions. Codes de tolérance : 0 = 233; 1 = 74; 2 = 15; 4 = 26; 5 = 1; 7 (alias FIT/METRIC) = 24; 8 = 4. Les 19 rapports indiquent aussi `document_units_evidence` retourné, unité de longueur `swMM` (code 0); cette preuve décrit l'unité du document, pas l'unité des chaînes XML GTol.
- **FIT/METRIC — preuves natives :** les deux getters `GetHoleFitValue` et `GetShaftFitValue` sont retournés pour les 24 cotes. Les désignations brutes comprennent 19 `H7`, 4 `E8` et un `g6` côté arbre. `numeric_limits_inferred` reste `false` dans chacun des rapports natifs; leurs bornes numériques sont invalides et les zéros bruts ne sont pas interprétés comme tolérances nulles.
- **FIT/METRIC — post-traitement actuel :** le résolveur Python a associé les 24 désignations uniques et leurs getters (trou/arbre) aux deux CSV ISO 286 fournis, vérifiés par SHA-256; il résout 24/24 cotes sans utiliser les bornes API invalides. Périmètre observé seulement : `H7` sur 19 alésages donne `0/+0,012 mm` pour 11 cotes et `0/+0,014 mm` pour 8; `E8` sur 4 alésages de 4 mm donne `+0,020/+0,038 mm`; `g6` sur l'arbre de 7 mm donne `−0,014/−0,005 mm`. Ces valeurs sont calculées à partir des CSV fournis et n'ont pas été vérifiées indépendamment contre le texte ISO officiel.
- **MIN :** l'unique cote de type 5 conserve les bornes API brutes `0.0` avec le statut `invalid`; elles ne sont pas interprétées comme une tolérance nulle et ne sont pas utilisées pour calculer la limite confirmée. Pour le cas exact `24-019-4122.SLDDRW` / `Feuille1/Vue en coupe G-G/RD2`, nominal 7 mm, la confirmation explicite de l'utilisateur est conservée comme limite minimale inclusive de 7 mm. La borne opposée reste `not_specified`; cette confirmation est strictement liée au dessin et à l'annotation et n'est pas généralisée.
- **Entités attachées :** 620 références au total : code 1 = 434; 24 = 93; 10 = 47; 39 = 18; 46 = 14; 0 = 7; 103 = 4; 3 = 3. Les sept objets nuls de code 0 restent `ambiguous_null_entity`; aucun `physical_feature_ref` exact n'est inféré à partir des autres types.
- **Cadres géométriques/K :** 54 annotations GTol ont une preuve de cadre; 54/54 cadres ont un XML retourné et analysable. Les règles K du CSV fourni sont chargées et résolues (20 règles : 15 à seuil numérique, 5 conditionnelles, indirectes ou non chiffrées), avec références, applicabilité et provenance. Sur les 54 cadres, 7 symboles ont un lien direct à une règle K, 1 est seulement un candidat lexical pour la rondeur, et 46 n'ont pas de règle K correspondante dans le CSV. Les valeurs primaires et unités des XML restent brutes. Aucun lien non ambigu aux caractéristiques physiques ni aucune mesure géométrique ne sont disponibles; le statut de résolution de règles est `evaluated`, mais la conformité du modèle demeure `indeterminate` et aucun verdict n'est émis. Le post-traitement actuel conserve 321 avertissements d'extraction/import à travers les 19 digests.

Le post-traitement Python des 19 rapports a été réexécuté hors SOLIDWORKS dans l'environnement du dépôt; cela ne constitue pas une nouvelle session native ni une validation end-to-end Windows. À cette date, la suite comportait 206 tests et les vérifications `compileall`, parsing des schémas JSON et `git diff --check` passaient. Dans la branche actuelle, la suite compte maintenant 216 tests après les tests COM simulés de l'extracteur 1.0.0 et le test statique du précontrôle PowerShell 5.1; ni ces tests ni les essais natifs v0.4.7 ne valident l'exécution native 1.0.0.

Le décompte est réconcilié : avec le même lot de 19 rapports, l'importeur du code de base `544d9fb` produit **369** entrées `extraction_warnings`, contre **321** avec le post-traitement actuel. La baisse de 48 correspond exactement aux 24 cotes FIT/METRIC résolues depuis les CSV fournis : pour chacune, deux avertissements anciens signalaient les bornes API invalides et l'absence de limite déduite. Ces bornes invalides restent conservées comme preuves brutes; les limites calculées proviennent des désignations et tables, pas de l'API. Les autres différences de texte (portée du résolveur, résumé des tolérances et résumé des notes) se remplacent une pour une et ne changent pas le total.

## Autorisation et traçabilité

L'utilisateur, technicien de bureau d'études et chargé du développement du projet, déclare disposer des autorisations nécessaires et donne son accord explicite pour analyser les fichiers fournis et consigner les résultats avec le projet. Il confirme aussi que `RD19` et `RD4` désignent le même alésage dans deux vues différentes et constituent la cotation redondante qu'il souhaitait voir détecter. Cette confirmation est une déclaration du BE, pas une vérification indépendante de notre part.

- Version SolidWorks rapportée par l'API : `31.5.0` ; la cible du poste est SolidWorks 2023 SP5.0.
- Les rapports initial et v2 indiquent `read_only: true`, `opened_by_probe: true` et `opened_readonly_by_probe: true`. Les rapports v3 et v4 indiquent `read_only: true`, mais `opened_by_probe: false` et `opened_readonly_by_probe: false` : ils ont réutilisé le dessin déjà ouvert et ne prétendent pas l'avoir ouvert eux-mêmes en lecture seule. Le dernier rapport ciblé face/courbe indique de nouveau `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true` et `warnings: []`.
- Rapport initial (avant correction du typage COM) : [`reports/solidworks-probe-24-019-5298-2026-12-20-initial.json`](../reports/solidworks-probe-24-019-5298-2026-12-20-initial.json), SHA-256 `10898cbe290074f11528a25c1afc69db6d2cb3ca15ebdf0c309e8a4ce51747af`.
- Rapport après correction : [`reports/solidworks-probe-24-019-5298-2026-12-20-v2.json`](../reports/solidworks-probe-24-019-5298-2026-12-20-v2.json), SHA-256 `7bcf68c417c09fb6734183b5f3bef4fe47ca690b40cb798473c5702233fefc45`.
- Rapport avec polylignes : [`reports/solidworks-probe-24-019-5298-2026-12-20-v3-lines.json`](../reports/solidworks-probe-24-019-5298-2026-12-20-v3-lines.json), SHA-256 `bb3e2181c01a2f975df3ca4fb1f33441fef3b8f09dc0de98ca3de05c5b9c7727`.
- Rapport étendu natif : [`reports/solidworks-probe-24-019-5298-2026-12-20-v4-line-sources-extended.json`](../reports/solidworks-probe-24-019-5298-2026-12-20-v4-line-sources-extended.json), SHA-256 `d2a43a9ebd657f38494f89fb580f6f4421f6fed24e4eedd7a8afc9b003d46e34`.

## Première exécution — diagnostic de l'ancienne version

La sonde avait parcouru 31 dimensions, mais toutes les listes `attached_entities` étaient vides ; les noms d'annotation et positions étaient également absents. Ce résultat n'était pas concluant. La conversion explicite des interfaces retournées par COM a ensuite été ajoutée, avec une distinction entre erreur de lecture, retour `None` et tableau vide.

## Seconde exécution — résultat de la version corrigée

- 31 dimensions parcourues dans cinq vues. `annotation_name` et `position_mm` sont désormais présents.
- 30 dimensions ont `attachment_status: entities_returned`. Une seule, `Vue de mise en plan2/D1`, a `null_return` : son lien reste non résolu.
- Dix faces cylindriques candidates ont été décrites. Le rapport contient 44 comparaisons entre annotations ; les 44 renvoient `different_persistent_faces` (`api_result_code: 0`). Il n'y a **aucun** résultat `same_persistent_face`.
- Cinq arêtes silhouette restent non résolues. Les codes d'entité bruts `24`, `39` et `103` correspondent respectivement à des segments d'esquisse externes, des filetages cosmétiques et des lignes d'axe ; ils sont conservés sans les traiter comme des faces BREP.

### Occurrences `Ø 8.1` et géométrie extraite

Le second rapport montre quatre indications correspondant à `8.1 mm` :

| Annotation | Vue | Valeur/texte | Axe cylindrique extrait | Rayon |
|---|---|---|---|---:|
| `RD19` | Vue de mise en plan1 | `Ø 8.1` | `[22, 5, 5] mm`, direction `[0, 0, 1]` | 4.05 mm |
| `RD3` | Vue de mise en plan3 | `Ø 8.1` | `[-50, 5, 5] mm`, direction `[0, 0, 1]` | 4.05 mm |
| `RD4` | Vue de mise en plan3 | `Ø 8.1` | `[22, 5, 5] mm`, direction `[0, 0, 1]` | 4.05 mm |
| `RD2` | Vue en coupe A-A | préfixe `Ø`, valeur système 8.1 mm ; indicateur `diametric` faux | `[-8, 5, 5] mm`, direction `[0, 0, 1]` | 4.05 mm |

La confirmation BE établit le lien fonctionnel attendu pour le cas de validation : `RD19` et `RD4` cotent le même alésage et forment une cotation redondante entre deux vues. Indépendamment de cette confirmation, les deux surfaces cylindriques extraites ont le même point d'axe et la même direction au niveau de précision consigné ; leurs axes sont donc coaxiaux dans les données de la sonde. En revanche, `IsSamePersistentID` indique toujours deux faces persistantes distinctes : cela décrit la topologie, pas l'identité fonctionnelle de l'alésage.

`RD3` a un axe distinct malgré la même valeur `Ø 8.1` : cette cote ne doit pas être fusionnée avec `RD19`/`RD4` sur la seule valeur. `RD2` en coupe a également un axe distinct et deux arêtes attachées donnant des candidats cylindriques au même axe ; son préfixe affiché `Ø` et son indicateur `diametric: false` imposent de conserver l'incertitude.

## Troisième exécution — polylignes projetées (rapport v3)

Le rapport v3 a été produit sous SolidWorks 2023 SP5.0 avec `--include-view-lines`. Il contient cinq vues, 98 polylignes décodées, 98 emplacements d'entités source, aucun avertissement d'extraction et aucune erreur de résolution de police. Deux entrées de polyligne n'ont pas d'entité source disponible. Les 98 polylignes ont toutes `line_style_code: 0` et `line_font_name: "Visible"` ; aucune n'est étiquetée `Hidden` ou pointillée.

`IView.GetPolylines7` renvoie la géométrie projetée et les données de style/font ; le code applique la résolution de nom documentée (`GetLineFontName` si `LineStyle != -1`, `GetLineFontName2(LineFont)` si `LineStyle == -1`), sans assimiler `LineStyle` à `swLineStyles_e`. Le JSON v3 enregistre aussi le mode de chaque vue et les transformations vue-feuille/modèle-vue.

| Vue | `display_mode_code` | Mode SolidWorks | Polylignes | Polices retournées |
|---|---:|---|---:|---|
| Vue de mise en plan1 | 2 | `swHIDDEN` — lignes cachées supprimées (HLR) | 28 | 28 `Visible` |
| Vue de mise en plan2 | 1 | `swHIDDEN_GREYED` — lignes cachées visibles (HLV) | 10 | 10 `Visible` |
| Vue de mise en plan3 | 1 | `swHIDDEN_GREYED` — lignes cachées visibles (HLV) | 19 | 19 `Visible` |
| Vue de mise en plan4 | 1 | `swHIDDEN_GREYED` — lignes cachées visibles (HLV) | 21 | 21 `Visible` |
| Vue en coupe A-A | 2 | `swHIDDEN` — lignes cachées supprimées (HLR) | 20 | 20 `Visible` |

Les codes sont définis par [`swDisplayMode_e`](https://help.solidworks.com/2023/english/api/swconst/SOLIDWORKS.Interop.swconst~SOLIDWORKS.Interop.swconst.swDisplayMode_e.html) ; l'exemple SolidWorks 2023 de [`GetDisplayMode2`](https://help.solidworks.com/2023/english/api/sldworksapi/get_number_of_polylines_in_shaded_mode_drawing_view_example_vb.htm) donne les valeurs 1 (`swHIDDEN_GREYED`) et 2 (`swHIDDEN`). Trois vues sont donc en HLV, mais le JSON ne contient malgré tout aucun nom de police `Hidden` ni aucun code autre que `0`. **Conclusion limitée : les traits pointillés ne sont pas présents dans les polylignes retournées par cette exécution ; cela ne prouve pas qu'ils sont absents du dessin.** `GetPolylines7` collecte la géométrie projetée du modèle, pas nécessairement les traits d'esquisse/axes ajoutés à la vue. L'aide signale aussi des limites selon le mode et l'état de génération. La sonde ne force pas l'affichage des traits cachés, ne modifie pas le mode et n'appelle pas `ViewZoomtofit2`.

Les 98 enregistrements v3 ont tous `line_style_code: 0`. Pour chacun, la sonde a résolu le champ `LineStyle` par `GetLineFontName` et SolidWorks a renvoyé le nom de police `Visible` : c'est l'origine de cette valeur dans le JSON. Dans `GetPolylines7`, ce champ API n'est pas l'énumération `swLineStyles_e`; `Visible` décrit donc uniquement le résultat de résolution de ces polylignes, pas toutes les sources de traits du dessin ni une preuve que les pointillés sont absents. L'extraction v3 ne parcourait pas les annotations de centreline/repère ni les lignes/arcs esquissés par l'utilisateur dans les vues. Pour vérifier les catégories confirmées sans les confondre, la nouvelle version de `--include-view-lines` enregistre séparément :

- le getter `IView.HiddenEdges` et les références d'arêtes disponibles, sans jamais écrire dans cette propriété. L'API décrit une liste d'arêtes de la vue ; elle doit rester distincte des arêtes occultées rendues en HLR/HLV, et son absence ne prouve pas l'absence de pointillés ;
- `IView.GetCenterLines` et `IView.GetCenterMarks`, en suivant chaque objet vers `IAnnotation.GetDisplayData` puis `IDisplayData.GetLineCount`/`GetLineAtIndex3`, pour garder séparément les styles, couleurs et segments des axes/repères ;
- `IView.GetLines4` et `IView.GetArcs4`, qui ne renvoient que la géométrie esquissée par l'utilisateur dans la vue, avec codes/noms de style et d'épaisseur, couleur, calque et coordonnées en espace de vue.

Ces chemins sont couverts par les tests simulés et leur première exécution native est consignée dans la section v4 ci-dessous. Ils ne sélectionnent rien, ne changent pas les modes et ne forcent pas `ViewZoomtofit2`.

Commande utilisée sous Windows avec SolidWorks 2023 pour produire le rapport v3 :

```powershell
py -3.11 .\tools\solidworks_probe.py ".\24-019-5298.SLDDRW" --include-view-lines --out "$env:TEMP\solidworks-probe-v3-lines.json"
```

### Quatrième exécution — sources de traits séparées (rapport v4)

Le clone Windows a récupéré le commit `c8292a6` puis exécuté la sonde étendue sous SolidWorks `31.5.0` (2023 SP5.0). Le rapport v4 couvre les cinq vues, contient 31 dimensions et 44 comparaisons cylindriques, et n'a aucun avertissement au niveau supérieur. Les 98 polylignes restent identiques en nombre et toutes ont `line_font_name: "Visible"` ; deux n'ont pas d'entité source disponible (une en vue 1, une en coupe A-A). Les vues 1 et la coupe A-A sont en mode 2 (HLR), les vues 2 à 4 en mode 1 (HLV).

La nouvelle extraction rapporte ces résultats par vue :

| Vue | Mode | Polylignes `Visible` | `HiddenEdges` | `GetCenterLines` (annotations / segments) | `GetCenterMarks` | `GetLines4` (lignes) | `GetArcs4` (arcs) |
|---|---|---:|---|---|---|---:|---:|
| Vue de mise en plan1 | HLR | 28 | `null_return` | 1 / 1 | `null_return` | 0 (`empty`) | 0 (`empty`) |
| Vue de mise en plan2 | HLV | 10 | `null_return` | `null_return` | `null_return` | 0 (`empty`) | 0 (`empty`) |
| Vue de mise en plan3 | HLV | 19 | `null_return` | 1 / 1 | `null_return` | 0 (`empty`) | 0 (`empty`) |
| Vue de mise en plan4 | HLV | 21 | `null_return` | 1 / 1 | `null_return` | 0 (`empty`) | 0 (`empty`) |
| Vue en coupe A-A | HLR | 20 | `null_return` | 2 / 2 | `null_return` | 0 (`empty`) | 0 (`empty`) |

`IView.HiddenEdges` a retourné `None` dans les cinq vues, donc aucune référence d'arête n'a été énumérée. Le statut `null_return` n'est pas un constat d'absence d'arêtes cachées : cette propriété n'est pas assimilée à l'ensemble des arêtes que SolidWorks rend en HLV. `GetCenterMarks` a également retourné `None` partout ; ce retour ne permet pas à lui seul de conclure que le dessin n'a aucun center mark. En revanche, `GetLineCount2(1)` et `GetArcCount()` ont tous deux rapporté 0 dans chaque vue, et `GetLines4`/`GetArcs4` ont retourné des tableaux vides : ces méthodes n'ont exposé aucune ligne ni aucun arc esquissé par l'utilisateur dans les vues.

`GetCenterLines` a exposé cinq annotations au total : une dans chacune des vues 1, 3 et 4, et deux dans la coupe A-A ; il a retourné `None` en vue 2. Les cinq objets ont `annotation_type_code: 15` ([`swAnnotationType_e.swCenterLine`](https://help.solidworks.com/2023/english/api/swconst/SOLIDWORKS.Interop.swconst~SOLIDWORKS.Interop.swconst.swAnnotationType_e.html)) et chacun fournit un segment via `GetLineAtIndex3`. Pour ces cinq segments, `line_type_code: 6` correspond à [`swLineTypes_e.swLF_CENTER`](https://help.solidworks.com/2023/english/api/swconst/SOLIDWORKS.Interop.swconst~SOLIDWORKS.Interop.swconst.swLineTypes_e.html), `line_style_code: 0` à [`swLineStyles_e.swLineCONTINUOUS`](https://help.solidworks.com/2023/english/api/swconst/SOLIDWORKS.Interop.swconst~SOLIDWORKS.Interop.swconst.swLineStyles_e.html), et `line_weight_code: 0` à [`swLineWeights_e.swLW_THIN`](https://help.solidworks.com/2023/english/api/swconst/SOLIDWORKS.Interop.swconst~SOLIDWORKS.Interop.swconst.swLineWeights_e.html). Ne pas comparer directement ces codes à ceux de `GetPolylines7` : son `LineStyle: 0` a été résolu par `GetLineFontName` en `Visible` et n'est pas cette énumération. Le `colorref: -1` est une couleur par défaut, pas un RGB bleu explicite. Ainsi, l'API identifie bien des annotations de centerline, compatibles avec la catégorie d'axes de la légende confirmée, mais ces champs ne démontrent pas à eux seuls le rendu bleu et mixte fin observé sur le plan. Les noms renvoyés (`Objet de détail...`) ne servent pas d'identifiants métier.

Le format des segments d'annotation est cohérent avec l'API : les cinq appels retournent chacun les 10 valeurs documentées (couleur, type, style, épaisseur, points XYZ début/fin). Le rapport conserve les coordonnées brutes en mètres et leur conversion en millimètres ; sur les 30 composantes XYZ de début/fin, `mm = 1000 × m` concorde à l'arrondi de six décimales. Empiriquement, les XY bruts se comportent comme des coordonnées feuille : avec `view_to_sheet_transform` (échelle 1), soustraire l'origine de la vue redonne des XY locaux plausibles, par exemple `[152.760359, 197.217704] - [117.760359, 233.217704] = [35, -36]` en vue 1. La page API décrit la forme des 10 valeurs mais ne précise pas explicitement leur repère ; cette lecture de repère reste donc une inférence propre à ce rapport, et la sonde conserve les coordonnées brutes sans les transformer. Les `GetLines4`/`GetArcs4` étant vides, leur format et leurs unités ne sont pas observés sur ce dessin.

Les 11 avertissements des sources imbriquées correspondent aux retours `None` (cinq `HiddenEdges`, cinq `GetCenterMarks`, un `GetCenterLines` en vue 2) ; les avertissements globaux et ceux des polylignes sont à zéro. `read_only: true` décrit le comportement de la sonde, mais le dessin était déjà ouvert (`opened_by_probe: false`, `opened_readonly_by_probe: false`). La sonde n'a ni écrit dans `HiddenEdges`, ni changé les modes, ni enregistré le dessin.

- Rapport natif v4 archivé : [`reports/solidworks-probe-24-019-5298-2026-12-20-v4-line-sources-extended.json`](../reports/solidworks-probe-24-019-5298-2026-12-20-v4-line-sources-extended.json), 264059 octets, SHA-256 `d2a43a9ebd657f38494f89fb580f6f4421f6fed24e4eedd7a8afc9b003d46e34`.
- Commande exécutée depuis le clone Windows :

```powershell
py -3.11 .\tools\solidworks_probe.py ".\24-019-5298.SLDDRW" --include-view-lines --out "$env:TEMP\solidworks-probe-v4-line-sources-extended.json"
```

**Conclusion v4 :** la source centerline est désormais observée et les esquisses de lignes/arcs ne sont pas retournées par leurs getters. En revanche, les pointillés noirs d'arêtes cachées ne sont toujours pas extraits : `HiddenEdges` renvoie `None` et les 98 polylignes restent `Visible`, y compris en HLV. Cela ne prouve toujours pas que les arêtes cachées sont absentes du dessin.

### Vérification documentaire — `GetPolylines7` en HLV

La documentation officielle 2023 confirme les codes de mode utilisés par le rapport : `swDisplayMode_e.swHIDDEN_GREYED = 1` signifie HLV et `swDisplayMode_e.swHIDDEN = 2` signifie HLR ([énumération](https://help.solidworks.com/2023/english/api/swconst/SOLIDWORKS.Interop.swconst~SolidWorks.Interop.swconst.swDisplayMode_e.html)). La page détaillée de [`IView.GetPolylines7`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IView~GetPolylines7.html) indique que l'appel ne renvoie pas de valeur en modes Shaded, Shaded with Edges, Draft Quality ou Fast HLR/HLV, et recommande les modes Wireframe, HLR ou HLV. Or le v4 renvoie des polylignes pour les trois vues en mode `1` ; son résultat n'est donc pas un simple échec de getter lié à un mode non pris en charge.

Il reste une ambiguïté de portée dans l'aide : le guide *Drawing Views and Model Entities* dit que `GetPolylines7` retourne les polylignes visibles, partiellement obscurcies et complètement obscurcies, tandis que la page détaillée dit que la méthode retourne les données de toutes les arêtes solides **visibles** de la vue. Le guide précise aussi que les polylignes ne sont pas nécessairement liées à la topologie du modèle. La page détaillée documente le style de ligne (`LineStyle`/`LineFont`) et l'association à des arêtes ou arêtes silhouette, mais ne garantit pas explicitement que chaque polyligne d'arête cachée effectivement rendue en HLV sera incluse ni qu'elle sera étiquetée `Hidden`. Le v4 montre bien le comportement observé sur ce plan : 10, 19 et 21 polylignes dans les vues HLV, toutes résolues en police `Visible`.

[`IView.GetVisibleEntities2`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetVisibleEntities2.html) ne constitue pas un getter d'arêtes occultées : la documentation le limite aux entités qui ne sont pas complètement obscurcies par d'autres entités de la vue. Une comparaison en lecture seule entre ses arêtes et les entités associées aux polylignes peut produire des candidates non retournées comme visibles ; elle ne classifiera pas les portions partiellement masquées et ne prouvera pas, à elle seule, que le moteur HLV a rendu ces segments. **Cette piste n'est pas une méthode validée pour extraire les pointillés réellement rendus.** Les résultats d'exécution qui suivent sont historiques, issus des essais antérieurs à `3d94a03` et supersédés par la section [« Résultat natif du contrôle de contexte »](#résultat-natif-du-contrôle-de-contexte-commit-3d94a03) plus bas. Le mode exploratoire `--view-edge-visibility-only` a été exécuté nativement sous SolidWorks 2023 SP5.0 après `f796645`, sans modifier le dessin : les vues 1 et 5, en HLR, ont été ignorées ; les trois vues HLV ont fourni 10, 19 et 21 polylignes, toutes de police `Visible`. Dans la vue 2, les 10 références source disponibles n'ont correspondu à aucune des 10 arêtes renvoyées par `GetVisibleEntities2` (100 comparaisons d'identité). Dans les vues 3 et 4, 13 et 15 références source disponibles n'ont pas correspondu aux listes respectives de 13 et 15 arêtes visibles ; chaque vue conserve en plus six références source indisponibles, avec `GetPersistReference3` renvoyant `com_error -2147417851`. Ces 38 non-correspondances sont des candidates au sens du comparateur seulement, pas des traits cachés confirmés : toutes les polylignes sont pourtant de style/police `Visible`, et l'essai ne valide pas que deux listes entièrement non correspondantes décrivent des états d'occultation. Sur les douze mêmes entrées à référence manquante, `IEntity.GetComponent` a aussi renvoyé `Membre introuvable` (`-2147352573`). L'aide indique que cette méthode ne fonctionne que pour une entité obtenue d'un assemblage ou pour une entité d'assemblage affichée dans un dessin ([référence `IEntity.GetComponent`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IEntity~GetComponent.html)). L'essai natif suivant, après `23ac7e0`, confirme que l'appel `IEntity.GetComponent` est supprimé en vue de pièce : aucun enregistrement ne porte désormais d'erreur `owner_component_read_error`, et le mapping vers l'unique composant est renseigné même sur les six entités en erreur de référence. Les six échecs `GetPersistReference3` par vue 3/4, les 38 non-correspondances et l'absence de tout appariement restent inchangés. Le correctif est donc validé pour l'accès au propriétaire, pas pour l'appariement ou la détection d'arêtes cachées. Le JSON ciblé fourni par l'utilisateur n'est pas archivé dans le dépôt. Ne pas relancer la sonde v4 générale, ne pas écrire dans `HiddenEdges`, changer le mode, forcer `ViewZoomtofit2` ou enregistrer le dessin.

Le type passé à `GetVisibleEntities2` est [`swViewEntityType_e.swViewEntityType_Edge`](https://help.solidworks.com/2023/english/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swViewEntityType_e.html), code `1`. Le guide *Drawing Views and Model Entities* indique que `GetVisibleComponents` et `GetVisibleEntities2` renvoient des composants/entités non complètement obscurcis. Le JSON distingue donc `not_returned_by_GetVisibleEntities2` des candidates dont le composant propriétaire n'apparaît pas dans `GetVisibleComponents`; les références/composants ambigus restent non résolus. Cette distinction évite de présenter l'absence dans une liste de composants comme une comparaison d'arête confirmée.

### Corroboration des projections circulaires

Un ajustement circulaire des points v3 donne les résultats suivants. Les centres sur feuille sont calculés avec `view_to_sheet_transform`; ces polylignes sont des cercles projetés de style `Visible`, pas des traits cachés pointillés.

| Cote / entité désambiguïsée | Vue | Index de polyligne | Centre ajusté en repère vue (mm) | Rayon ajusté (mm) | Centre sur feuille (mm) |
|---|---|---:|---|---:|---|
| `Feuille1/Vue de mise en plan1/RD19` | Vue de mise en plan1 | 18 | `[-22, 3, 5]` | 4.050 | `[95.760359, 236.217704]` |
| `Feuille1/Vue de mise en plan3/RD4` | Vue de mise en plan3 | 11 | `[-22, -3, 5]` | 4.050 | `[95.760359, 58.598168]` |
| `Feuille1/Vue de mise en plan3/RD3` (contrôle distinct) | Vue de mise en plan3 | 9 | `[50, -3, 5]` | 4.050 | `[167.760359, 58.598168]` |

Les axes de `RD19` et de `RD4` (chemins complets ci-dessus) sont tous deux `[22, 5, 5] mm`, direction `[0, 0, 1]`, rayon `4.05 mm`. Leur projection par `GetViewXform` donne les centres sur feuille indiqués, concordant avec les cercles ajustés aux polylignes. Le contrôle `RD3`, d'axe `[-50, 5, 5] mm`, se projette sur un autre cercle de même rayon, décalé dans la vue 3. Cela corrobore la cohérence des projections et distingue une géométrie de même diamètre à un emplacement différent ; l'identité fonctionnelle de `RD19`/`RD4` provient de la confirmation du BE, pas de la ressemblance de ces cercles.

Le rapport v3 contient aussi `Feuille1/Vue de mise en plan1/RD4`, avec une valeur système `0.067` et sans face cylindrique candidate. Ne pas confondre cette annotation avec `Feuille1/Vue de mise en plan3/RD4` (`Ø 8.1`) : le nom seul n'est pas unique.

**Conclusion historique, antérieure au commit `3d94a03` :** le rapport v4 a observé les centerlines, mais n'a exposé aucune référence par `IView.HiddenEdges`, aucun center mark non nul et aucune ligne/arc d'esquisse par les getters examinés. Les essais ciblés antérieurs n'avaient pas validé l'appariement parce qu'ils comparaient les références sans mapper les entités des deux listes dans un même contexte modèle. Ils ne permettent pas de conclure ni à la présence ni à l'absence des pointillés réellement rendus. Le résultat natif du contrôle d'identité après `3d94a03` et la prochaine étape de diagnostic des 12 sources non mappées sont consignés dans les sections plus bas ; seuls ces résultats plus récents décrivent le code courant.

## Interprétation et limites

La correction COM a rétabli l'accès aux annotations, positions, entités et surfaces cylindriques. La comparaison persistante ne trouve aucune paire de faces partagées, mais la confirmation BE montre pourquoi `different_persistent_faces` ne suffit pas à écarter un doublon fonctionnel. Les empreintes `reference_fingerprint_sha256` se répètent pour des entités que `IsSamePersistentID` classe pourtant comme différentes ; elles ne sont pas discriminantes dans cette exécution et ne doivent servir ni d'identifiant ni de preuve.

Le cas de validation à conserver pour le futur rapprochement est donc :

1. reconnaître `RD19` et `RD4` comme deux cotations du même alésage, donc comme une redondance à signaler ;
2. ne pas fusionner `RD3` à cause de sa seule valeur `Ø 8.1`, puisque son axe extrait est distinct ;
3. garder `RD2` en coupe prudent tant que sa sémantique et son rattachement physique ne sont pas éclaircis.

La règle de détection doit s'appuyer sur un lien de caractéristique physique démontré ou validé, pas uniquement sur une valeur, une empreinte répétée ou un axe/rayon similaire. Les 64 tests automatisés actuels (16 cas de l'analyseur et 48 cas de sonde simulés) passent. Le contrôle positif natif d'identité est maintenant validé après `3d94a03`, mais les tests et ce contrôle ne remplacent pas l'examen visuel des pointillés ni la validation d'ingénierie.

## Résultat natif du contrôle de contexte (commit `3d94a03`)

Dans une vue de pièce, [`IModelDocExtension.GetCorrespondingEntity2`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IModelDocExtension~GetCorrespondingEntity2.html) mappe maintenant **les deux côtés** (`GetPolylines7` et `GetVisibleEntities2`) vers la pièce référencée ; `GetPersistReference3` et [`IsSamePersistentID`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IModelDocExtension~IsSamePersistentID.html) sont ensuite utilisés dans cette même extension. Le comparateur garde le contexte composant pour les vues d'assemblage.

Le rapport natif suivant a été généré après vérification de `HEAD = 3d94a03`. Il indique SolidWorks `31.5.0`, `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true` et `warnings: []`. Les deux sous-contrôles positifs (`reference_api_check` et `known_visible_edge_match`) passent dans les trois vues HLV.

| Vue | Mode | Polylignes | Sources mappées / arêtes visibles mappées | Sources appariées visibles | Mapping source `None` | Candidates `not_returned` | Comparaisons d'identité | Statut |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Vue de mise en plan2 | HLV | 10 | 10 / 10 | 10 | 0 | 0 | 11 | `compared` |
| Vue de mise en plan3 | HLV | 19 | 13 / 13 | 13 | 6 | 0 | 14 | `partial` |
| Vue de mise en plan4 | HLV | 21 | 15 / 15 | 15 | 6 | 0 | 16 | `partial` |

Les comptes de comparaison incluent un appel pour le contrôle des références persistantes et un appariement par entité source mappée. Au total, **38 sources topologiques mappées sur 38 sont appariées** à une arête renvoyée par `GetVisibleEntities2`. Les 38 non-correspondances de l'ancien comparateur disparaissent. Dans les vues 3 et 4, six entités source par vue (12 au total, indices 0–5) ont reçu `None` de `GetCorrespondingEntity2` ; elles sont `source_model_entity_unavailable`, et non des candidates cachées. `GetPersistReference3` n'est donc pas appelé sur ces entités. Le rapport généré après `3bfc0ab` a tenté d'enregistrer `source_entity_type_code`/`source_entity_type_name`, mais la lecture a échoué sur l'interface `IEdge` ; les types restent inconnus (détail ci-dessous). Le correctif local appelle maintenant `IEntity.GetType`. Même si un type silhouette est finalement indiqué, le statut de mapping restera `not_found` et la classification non résolue ; aucune absence ne sera transformée en arête cachée.

Les 50 polylignes HLV gardent `line_style_code: 0` et `line_font_name: Visible`. Les vues HLR 1 et coupe A-A sont ignorées. Le comparateur d'identité est maintenant validé pour les 38 entités mappables ; le résultat n'est **pas** une extraction des pointillés et ne permet pas de conclure à leur absence, notamment pour les 12 sources non mappées et les occultations partielles. Le rapport téléversé `solidworks-hlv-edge-context-control-2.json` n'est pas archivé dans le dépôt.

### Rapport de diagnostic exécuté après `3bfc0ab`

Le fichier `solidworks-hlv-edge-source-types.json` confirme de nouveau `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true` et `warnings: []`. Les deux contrôles positifs passent dans les trois vues HLV. Les résultats de mapping sont inchangés : 10/10 appariées dans la vue 2 ; 13/13 mappées et appariées, plus six `None`, dans la vue 3 ; 15/15 mappées et appariées, plus six `None`, dans la vue 4. Aucune candidate absente n'est produite.

La collecte des types, elle, a échoué pour les **50** enregistrements source HLV : `source_entity_type_code` est `null`, le nom vaut `other_or_unknown`, et chaque `source_entity_type_read_error` signale que le wrapper généré `IEdge` n'a pas d'attribut `GetType`. C'est une erreur d'interface utilisée par la sonde, pas un type absent retourné par SOLIDWORKS ; le rapport ne révèle donc rien sur la nature des 12 sources non mappées. Le correctif local appelle maintenant `GetType` via `IEntity`, l'interface qui porte cette méthode. Le fichier JSON téléversé n'est pas archivé dans le dépôt.

### Rapport de diagnostic après `f6b71a1`

Le rapport `solidworks-hlv-edge-source-types-ientity.json` indique `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true` et `warnings: []`. Les deux contrôles positifs passent dans les trois vues HLV. Les comptes restent inchangés : 10 sources appariées en vue 2 ; 13 sources appariées et six non mappées en vue 3 ; 15 sources appariées et six non mappées en vue 4. Aucune candidate absente n'est produite.

`IEntity.GetType` renvoie code `1` / `edge` pour les 38 sources mappées. Pour les 12 sources non mappées (indices 0–5 des vues 3 et 4), l'appel échoue avec `com_error: (-2147352573, 'Membre introuvable.')`. Ce résultat confirme que la méthode n'est pas disponible sur ces objets source, mais ne distingue pas une silhouette d'une autre proxy COM ou d'une entité dégradée ; leur classification reste `source_model_entity_unavailable`. Le JSON téléversé n'est pas archivé dans le dépôt.

Cette lecture des faces adjacentes a été exécutée dans le rapport postérieur à `ed2b73d` ; les résultats détaillés figurent ci-dessous. Elle ne permet pas, à elle seule, de reclassifier les sources.

### Rapport d'adjacence exécuté après `ed2b73d`

Le rapport téléversé `solidworks-hlv-edge-unmapped-adjacency.json` indique `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true` et `warnings: []`. Les contrôles positifs passent dans les trois vues HLV. Les résultats restent : vue 2, 10/10 mappées et appariées ; vue 3, 13/13 mappées et appariées plus six sources non mappées ; vue 4, 15/15 mappées et appariées plus six sources non mappées. Aucune candidate absente n'est produite.

Pour les 12 indices 0–5 des vues 3 et 4, `GetCorrespondingEntity2` renvoie `None`; `IEntity.GetType` et `IEdge.GetTwoAdjacentFaces2` renvoient tous deux `com_error (-2147352573, « Membre introuvable »)`. Aucun nombre de faces ne peut donc être établi (`source_adjacent_face_count: null`, statut `error`). Ces objets n'exposent pas ces méthodes via le dispatch COM utilisé. C'est compatible avec un objet proxy ou non topologique, mais ce n'est pas une preuve de silhouette : les 12 enregistrements restent `source_model_entity_unavailable`. Le fait que `warnings` soit vide n'annule pas les erreurs détaillées au niveau des enregistrements. Les 50 polylignes HLV restent en style `0` et police `Visible`; cela ne prouve ni l'absence ni la présence de pointillés. Le JSON n'est pas archivé dans le dépôt.

### Rapport téléversé avant publication du patch

Le fichier précédent, `solidworks-hlv-edge-context-control.json`, provenait de l'ancienne sonde : pas de champs `entity_mapping_method`, `identity_reference_context` ou `positive_control`, 494 comparaisons, zéro appariement, 38 candidates et 12 erreurs `GetPersistReference3`. Il ne testait donc pas le correctif ; la différence de version avait été corrigée en poussant `3d94a03` sur la branche active avant le nouvel essai.

### Rapport natif d'introspection `IDispatch` après `65bfd62`

Le rapport fourni `solidworks-hlv-edge-dispatch-info.json` conserve `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true` et `warnings: []`. Les deux contrôles positifs passent dans les trois vues HLV ; les 38 sources mappables restent appariées et aucune candidate absente n'est créée. Dans la vue 3, 19 polylignes correspondent à 19 entrées source, dont six disponibles (indices 0–5) non mappées ; dans la vue 4, le compte est 21/21, avec six entrées disponibles non mappées. Pour ces 12 sources, `GetCorrespondingEntity2` retourne toujours `None`, `source_dispatch_typeinfo_status` vaut `no_type_info`, `source_dispatch_typeinfo_count` vaut `0` et aucun nom d'interface n'est disponible. Les erreurs précédentes de `IEntity.GetType` et `IEdge.GetTwoAdjacentFaces2` restent inchangées. Ce résultat ne révèle pas la nature des objets ; ils restent `source_model_entity_unavailable`. Le JSON fourni n'est pas archivé dans le dépôt.

### Rapport fourni sous le nom `solidworks-hlv-edge-silhouette-view.json`

Le fichier indique `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true`, `warnings: []` et SOLIDWORKS `31.5.0`. La vue HLV 2 apparie 10/10 sources ; la vue 3 apparie 13 sources et garde six `source_model_entity_unavailable` ; la vue 4 apparie 15 sources et garde six de ces mêmes cas. Dans ces trois vues, les contrôles positifs passent et le compte de candidates absentes reste zéro. Les vues HLR sont ignorées. Pour les 12 indices 0–5 des vues 3 et 4, les erreurs précédentes persistent (`GetCorrespondingEntity2` retourne `None`, `GetTypeInfoCount == 0`, `GetType`/`GetTwoAdjacentFaces2` renvoient « Membre introuvable »). Surtout, les clés `source_silhouette_view_probe_status`, `source_silhouette_view_name` et `source_silhouette_view_name_matches_source` sont absentes de chacun des 50 enregistrements source HLV — elles ne sont pas présentes avec un statut d'erreur. Ce fichier ne montre donc pas que `ISilhouetteEdge.GetView` a été appelé ; la cause la plus probable est que l'exécution a utilisé une copie du script antérieure au patch local, mais le rapport ne contient pas de révision de code permettant de le confirmer. Il n'apporte aucun élément nouveau sur la nature des 12 objets, qui restent non résolus. Le fichier téléversé n'est pas archivé dans le dépôt.

Le rapport v2 joint ensuite, `solidworks-hlv-edge-silhouette-view-v2.json`, conserve les mêmes résultats et omet lui aussi les trois champs `source_silhouette_view_*` dans les 50 enregistrements HLV. Comme le code de la branche au commit `6b76fc2` émet ces champs (y compris un statut explicite pour les sources concernées), le rapport v2 ne provient pas de cette version telle quelle, ou ces données ont été filtrées après génération. Le JSON ne précise pas le chemin du script ni son commit ; impossible de trancher entre ces causes. Il ne teste donc toujours pas `ISilhouetteEdge.GetView` et ne modifie aucune classification.

### Rapport ciblé `silhouette-view-v4` — accès `ISilhouetteEdge.GetView`

Le rapport `solidworks-hlv-edge-silhouette-view-v4.json` indique `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true`, `warnings: []` et SOLIDWORKS `31.5.0`. Les vues HLR sont ignorées. Les contrôles positifs passent dans les trois vues HLV : 10/10 sources appariées en vue 2, 13 appariées et six non mappées en vue 3, 15 appariées et six non mappées en vue 4 ; zéro candidate absente.

Pour les 12 indices 0–5 des vues 3 et 4, l'appel via le wrapper typé `ISilhouetteEdge.GetView` réussit sans erreur. Il retourne à chaque fois le nom de la vue source (`Vue de mise en plan3` ou `Vue de mise en plan4`), et `source_silhouette_view_name_matches_source` vaut `true` pour les 12. C'est un indice positif fort que ces objets exposent la voie d'accès silhouette et sont associés aux vues attendues. Toutefois, `GetCorrespondingEntity2` renvoie toujours `None`, `GetTypeInfoCount` vaut toujours 0 et les méthodes `IEntity.GetType` / `IEdge.GetTwoAdjacentFaces2` restent indisponibles. Le code conserve donc `source_model_entity_unavailable` : l'entité modèle sous-jacente n'est toujours pas retrouvée.

Les 12 polylignes gardent le code de style 0 et la police `Visible`. Ni cette police ni le succès de `GetView` ne prouvent la présence ou l'absence de pointillés noirs. Le fichier JSON fourni n'est pas archivé dans le dépôt.

### Pièce jointe `solidworks-hlv-edge-silhouette-face-curve.json` — aucun nouveau sondage

Le fichier reçu fait 237 131 octets et son SHA-256 est `e7439162bac7cc4186966c14361877a3499ff6935e2ed76a1cbed026096df030`, exactement comme le rapport `silhouette-view-v4` ; les deux fichiers sont identiques octet pour octet. Aucun des 50 enregistrements HLV ne contient de champ `source_silhouette_face_*` ou `source_silhouette_curve_*`. Les seuls résultats présents sont donc ceux de `GetView` déjà décrits ci-dessus : cette pièce jointe n'apporte pas de résultat de `GetFace`, `GetCurve`, mapping de face ou `ICurve.Identity`. Le JSON ne permet pas de savoir si l'ancien rapport a été réutilisé ou si la machine a exécuté une copie antérieure du script. Il n'est pas archivé dans le dépôt.

## Rapport natif ciblé — face et courbe silhouette

Le rapport `solidworks-hlv-edge-silhouette-face-curve-24-019-5298.json` (254 317 octets, SHA-256 `ea6570efc3b68215bc3600912ed840aef642d16de87d022262df8d20dfa76041`) indique SolidWorks `31.5.0`, `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true`, `warnings: []` et `view_edge_visibility_only: true`. Le dessin fourni a bien pour nom `24-019-5298.SLDDRW`. Le JSON reçu n'est pas archivé dans le dépôt.

Les deux vues HLR sont ignorées. Les contrôles positifs passent dans les trois vues HLV : 10/10 sources appariées en vue 2 ; en vue 3, 13 appariées et six `source_model_entity_unavailable` ; en vue 4, 15 appariées et six `source_model_entity_unavailable`. Aucune candidate absente n'est produite.

Pour les 12 indices 0–5 des vues 3 et 4, `GetView` correspond à la vue source. `ISilhouetteEdge.GetFace` retourne une face dans les 12 cas et `GetCorrespondingEntity2` mappe cette face vers le modèle dans les 12 cas (`source_silhouette_face_model_mapping_status: mapped`). `GetCurve` retourne aussi une courbe pour chacune, et `ICurve.Identity` retourne le code `3001` pour les 12. Aucune erreur de lecture ou de mapping n'est rapportée pour ces champs.

Le mapping de la face n'est pas un mapping de l'arête : le statut `model_entity_mapping_status` de ces 12 sources reste `not_found` et leur classification demeure `source_model_entity_unavailable`. Le code `3001` est conservé comme valeur brute, sans interprétation d'énumération. Le sondage précédent n'ajoutait aucune preuve sur les pointillés ; le plan accepté a depuis été mené à son terme par une seule comparaison échantillonnée silhouette/arêtes de face. Aucun second essai de correspondance n'est engagé.

## Résultat natif de l'unique comparaison échantillonnée

Le rapport reçu (`solidworks-hlv-edge-silhouette-face-curve-match.json`, 309 637 octets, SHA-256 `58b4cc508065469e378c9d61cfc842b51d1cedd4ad17abb32b676073fd2eceb7`) indique SOLIDWORKS `31.5.0`, le dessin `24-019-5298.SLDDRW`, `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true`, `view_edge_visibility_only: true` et `warnings: []`. Le JSON n'est pas archivé dans le dépôt.

Les vues HLR sont ignorées. En HLV, les contrôles positifs passent et les appariements précédents restent inchangés : vue 2, 10/10 ; vue 3, 13 appariées et six `source_model_entity_unavailable` ; vue 4, 15 appariées et six `source_model_entity_unavailable`. Pour les 12 indices 0–5 des vues 3 et 4, `GetView` correspond à la vue source, la face de `GetFace` se mappe au modèle et `GetCurve` retourne une courbe. `IFace2.GetEdges` retourne deux arêtes non nulles pour chaque face mappée ; les courbes d'arête et leurs paramètres sont lisibles dans les 24 comparaisons.

**Résultat : 0 candidate brute sur les 12 silhouettes.** Chaque enregistrement porte `no_raw_sample_candidate_unverified_frame_tolerance`, avec zéro indice candidat et `source_silhouette_curve_face_edge_match_accepted: false`. Les déviations maximales échantillonnées rapportées dans les coordonnées brutes vont de `0.004242640687 m` à `0.014142135624 m` (environ 4,24 à 14,14 mm), contre le seuil exploratoire configuré de `1e-6 m` (0,001 mm). Ces écarts ne sont pas interprétables comme une différence géométrique concluante : la documentation de [`IView.ModelToViewTransform`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IView~ModelToViewTransform.html) définit une conversion modèle-vers-vue, mais les pages de [`ISilhouetteEdge.GetCurve`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.ISilhouetteEdge~GetCurve.html), [`GetStartPoint`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.ISilhouetteEdge~GetStartPoint.html) et [`GetEndPoint`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.ISilhouetteEdge~GetEndPoint.html) ne garantissent pas que leurs valeurs utilisent le même repère que les courbes des arêtes du modèle. Le seuil est provisoire et n'a pas été calibré sur le modèle. Les codes bruts `ICurve.Identity` (`3001` pour les silhouettes, `3002` pour les courbes d'arête) ne sont pas utilisés pour établir une identité et ne sont pas interprétés ici.

La comparaison n'a donc démontré aucun lien courbe-arête unique ; elle ne prouve pas non plus l'absence d'une telle relation dans un repère correctement converti. À la demande de poursuivre jusqu'à un résultat fiable, l'investigation continue avec un diagnostic supplémentaire du repère de vue ; le résultat brut seul ne clôt pas la question. Les 12 sources restent `source_model_entity_unavailable`. Le résultat ne modifie aucune conclusion sur les trous, les coaxialités ou le lien BE confirmé `RD19`/`RD4` face au contrôle négatif `RD3` ; il ne donne aucune preuve sur les pointillés noirs. Les axes (traits mixtes fins bleus) et les arêtes cachées (pointillés noirs fins) restent deux catégories distinctes.

## Poursuite de l'investigation — hypothèse espace de vue

La version `713a895` ajoute un second comparateur diagnostique qui transforme les courbes d'arête modèle avec `IView.ModelToViewTransform` (et les échantillons de la courbe silhouette avec son inverse), via [`ISldWorks.GetMathUtility`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.ISldWorks~GetMathUtility.html), [`IMathUtility.CreatePoint`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IMathUtility~CreatePoint.html), [`IMathPoint.MultiplyTransform`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IMathPoint~MultiplyTransform.html) et [`IMathTransform.Inverse`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IMathTransform~Inverse.html). Il conserve les comparaisons brutes séparées et n'accepte aucune candidate. Les pages API consultées ne confirment toujours pas le repère de `GetCurve`, `GetStartPoint` ni `GetEndPoint`; le seuil de `1e-6 m` reste provisoire.

Le rapport natif `solidworks-hlv-edge-silhouette-face-curve-transform-root.json` (356 443 octets, SHA-256 `c49ce1e84cb2ec34107cfb3ca91066f170b7419623182b2fa910331141192b24`, non archivé) confirme le bon chemin du dessin par `drawing_path_scope_sha256: 2ad94340930eb9c66c74b2f6c46da305f22f9243bc80f2b15b66d37199cee430`. Il indique SOLIDWORKS `31.5.0`, `read_only: true`, `view_edge_visibility_only: true`, `warnings: []` et `math_utility_probe.status: available`. Les 12 sources restent `source_model_entity_unavailable`; aucune candidate n'est trouvée en coordonnées brutes ni sous la comparaison complète `ModelToViewTransform`. Les déviations complètes transformées vont d'environ `0.150887 m` à `0.464541 m`, bien au-delà des déviations brutes d'environ 4,24 à 14,14 mm. Cette différence signale que le repère utilisé par cette comparaison complète n'est pas encore étalonné par rapport aux coordonnées de polyligne ; elle ne démontre ni correspondance ni absence de lien.

Le commit `7389ff0` ajoute un contrôle de repère qui mesure les courbes de 38 arêtes source mappées et appariées comme visibles contre leurs polylignes `GetPolylines7`, ainsi que les 12 `ISilhouetteEdge.GetCurve` et les deux courbes de face par silhouette contre leur polyligne source. Chaque comparaison est diagnostique et exécutée en coordonnées brutes, après `ModelToViewTransform`, puis après normalisation XY par l'inverse de `GetXform`. Aucune candidate n'est acceptée et les classifications ne changent pas.

Les deux premières pièces jointes nommées `solidworks-hlv-edge-silhouette-face-curve-frame-calibration.json` et `solidworks-hlv-edge-silhouette-face-curve-frame-calibration-rerun.json` (356 443 octets chacune, SHA-256 `c49ce1e84cb2ec34107cfb3ca91066f170b7419623182b2fa910331141192b24`) étaient identiques, octet pour octet, au rapport transformé antérieur ; elles ne contenaient pas les nouveaux champs. Le hash Windows `77290187e861e9cbdda4557f6a6f2d26981afdb4d6cb1296997118ac803ca881` correspondait exactement au script `HEAD` `713a895` après conversion LF→CRLF. Le hash du script modifié était `db2a220b54ec75e11b3a21930821e588d3436104ef9765bb813606ca1e62aec1` en LF et `b92a990cceb0b1a08075b9f1f62b73059a7d6748f093e672dde2e3690d29e7b5` en CRLF. Après récupération du commit `7389ff0`, une nouvelle exécution a produit le rapport distinct ci-dessous avec les champs de calibration attendus.

### Rapport natif ciblé de calibration — commit `7389ff0`

Le rapport `solidworks-hlv-edge-silhouette-face-curve-frame-calibration-7389ff0.json` (439 340 octets, SHA-256 `6c1d56205ddd28ef7081d90d04738b0ba368db240e17dd75a1694df63eac3717`, non archivé) indique `drawing_file_name: 24-019-5298.SLDDRW`, le même `drawing_path_scope_sha256` `2ad94340930eb9c66c74b2f6c46da305f22f9243bc80f2b15b66d37199cee430`, SOLIDWORKS `31.5.0`, `read_only: true`, `opened_readonly_by_probe: true`, `view_edge_visibility_only: true`, `warnings: []` et `GetMathUtility` disponible. Les contrôles positifs d'identité passent dans les trois vues HLV ; leurs 38 arêtes appariées (10, 13, 15) sont toutes échantillonnées, sans troncature ni erreur. `model_to_view_polyline_calibration.status: returned` signifie que les mesures ont été produites, pas que le repère a été validé.

Le tableau donne, pour chaque variante et vue, l'intervalle entre le plus petit et le plus grand **maximum de déviation par arête contrôle**, en millimètres :

| Vue HLV | Courbe brute | `ModelToViewTransform` | `ModelToViewTransform` puis inverse XY de `GetXform` |
|---|---:|---:|---:|
| 2 | 37,537–154,318 | 132,583–249,531 | 76,485–121,140 |
| 3 | 19,723–161,133 | 57,229–265,117 | 29,997–200,062 |
| 4 | 68,950–121,846 | 384,553–473,102 | 73,830–121,140 |

Aucune variante ne rapproche uniformément les contrôles de leurs propres polylignes : les résidus restent de l'ordre du centimètre à plusieurs dizaines de centimètres. La variante modèle-vue seule est particulièrement éloignée en vue 4. Ces contrôles ne valident donc pas la chaîne géométrique proposée, même si le contrôle d'identité persistant est passé.

Pour les six silhouettes de chacune des vues 3 et 4, `GetCurve` a été comparé à sa propre polyligne source. Les intervalles des maxima de déviation mesurés (mm) sont :

| Vue HLV | `GetCurve` brut | Après `ModelToViewTransform` | Après `ModelToViewTransform` puis inverse XY de `GetXform` |
|---|---:|---:|---:|
| 3 | 63,640–77,524 | 79,882–87,268 | 67,119–88,102 |
| 4 | 63,820–91,071 | 462,093–475,156 | 72,132–83,725 |

Les comparaisons des deux courbes de face par silhouette ont également été produites pour les 24 cas : **zéro candidate dans chacune des trois variantes et zéro erreur de comparaison**. Les 12 enregistrements conservent `source_model_entity_unavailable`; `source_silhouette_curve_face_edge_match_accepted`, `source_silhouette_curve_face_edge_view_transform_match_accepted` et `source_silhouette_curve_face_edge_polyline_match_accepted` restent tous `false`, avec des listes d'indices candidats vides. Ces écarts ne valident donc aucun repère de `ISilhouetteEdge.GetCurve`; puisque les contrôles positifs ne s'alignent pas non plus, les absences de candidate ne prouvent ni absence de lien ni identité différente. Aucune conclusion topologique ou sur le rendu des pointillés n'est tirée.

Le diagnostic directionnel conserve les deux maxima orientés, sans les réduire à un seul écart symétrique. Le test simulé comprend une polyligne contenue dans une courbe et vérifie l'asymétrie attendue ; la mesure reste un indice géométrique échantillonné, pas un lien topologique.

La suite complète locale a passé 60 tests (16 règles déterministes et 44 cas de sonde simulés), notamment la calibration simulée de `ModelToViewTransform`, les trois repères de `GetCurve` contre sa polyligne source et le diagnostic d'écarts dirigés. Ces tests vérifient le comportement simulé ; les résultats natifs ci-dessous sont ceux du rapport SolidWorks fourni.

## Rapport natif directionnel — commit `c4d2fc4`

Le JSON `solidworks-hlv-edge-silhouette-directional-c4d2fc4.json` (503 766 octets, SHA-256 `4bf74ee9aed145adef3a18f2700c3e6641a9b8140503ffb10420ee4791b853ee`) indique le dessin `24-019-5298.SLDDRW`, SOLIDWORKS `31.5.0`, `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true`, `view_edge_visibility_only: true`, `warnings: []` et `GetMathUtility` disponible. Son empreinte de portée est `2ad94340930eb9c66c74b2f6c46da305f22f9243bc80f2b15b66d37199cee430`. Le JSON fourni n'est pas archivé dans le dépôt.

Cinq vues sont présentes. Les deux vues HLR (vue 1 et coupe A-A) sont `skipped_not_hlv` et n'ont pas de mesures directionnelles. Les trois vues HLV ont un contrôle positif passé et ces comptes : vue 2, 10/10 appariées et aucune silhouette non résolue ; vue 3, 13 appariées et 6 `source_model_entity_unavailable` ; vue 4, 15 appariées et 6 `source_model_entity_unavailable`. Les 38 contrôles positifs sont tous mesurés. Les 12 classifications non résolues ne changent pas.

Les tableaux donnent des millimètres. Pour chaque enregistrement, `C→P` est le maximum des distances des échantillons de courbe à la polyligne ; `P→C` est le maximum des distances des points de la polyligne à la polyligne échantillonnée de la courbe. Chaque cellule directionnelle indique le minimum–maximum puis la médiane de ces maxima par enregistrement. `|Δ|` est la différence absolue appariée entre les deux directions, résumée par sa médiane et son maximum sur le groupe. Les trois variantes sont : courbe brute ; après `ModelToViewTransform` ; après `ModelToViewTransform` puis normalisation XY par l'inverse de `GetXform`.

### Contrôles visibles mappés — comparaison à leur propre polyligne

| Vue HLV | Variante | n | C→P (min–max ; méd.) | P→C (min–max ; méd.) | `|Δ|` (méd. ; max) |
|---|---|---:|---:|---:|---:|
| 2 | Brute | 10 | 37,537–154,318 ; 140,923 | 37,537–153,799 ; 139,269 | 0,527 ; 4,007 |
| 2 | `ModelToViewTransform` | 10 | 132,583–247,666 ; 169,298 | 131,649–249,531 ; 223,859 | 4,970 ; 55,437 |
| 2 | Transform + inverse XY de `GetXform` | 10 | 76,322–121,140 ; 104,769 | 70,178–121,140 ; 93,227 | 3,211 ; 34,941 |
| 3 | Brute | 13 | 19,723–161,133 ; 100,817 | 19,723–161,133 ; 100,830 | 0,000 ; 1,171 |
| 3 | `ModelToViewTransform` | 13 | 43,052–265,117 ; 102,579 | 57,229–248,404 ; 105,328 | 7,283 ; 42,326 |
| 3 | Transform + inverse XY de `GetXform` | 13 | 26,868–200,062 ; 85,235 | 29,997–125,100 ; 82,298 | 3,392 ; 109,785 |
| 4 | Brute | 15 | 68,950–121,846 ; 106,743 | 68,172–121,147 ; 106,743 | 0,000 ; 3,016 |
| 4 | `ModelToViewTransform` | 15 | 383,610–472,509 ; 394,230 | 384,553–473,102 ; 398,687 | 4,457 ; 17,960 |
| 4 | Transform + inverse XY de `GetXform` | 15 | 73,830–121,140 ; 102,591 | 68,717–121,140 ; 102,713 | 3,392 ; 30,863 |

Les écarts des contrôles sont élevés dans les deux directions et sous les trois variantes. Un cas extrême atteint `|Δ| = 109,785 mm` pour la variante complète en vue 3, mais la médiane y est `3,392 mm` et les deux résidus directionnels restent eux-mêmes élevés. Les contrôles positifs d'appariement persistent mentionnés plus haut ont passé leur propre vérification ; leurs distances dirigées constituent une mesure géométrique séparée et ne valident pas la chaîne de coordonnées par rapport à `GetPolylines7`.

### `ISilhouetteEdge.GetCurve` non résolues — comparaison à la polyligne source

Six enregistrements sont présents dans chacune des vues 3 et 4 ; chaque courbe compte 9 échantillons et chaque polyligne source 2 points. La vue 2 n'a aucune silhouette non résolue.

| Vue HLV | Variante | n | C→P (min–max ; méd.) | P→C (min–max ; méd.) | `|Δ|` (méd. ; max) |
|---|---|---:|---:|---:|---:|
| 3 | Brute | 6 | 63,640–77,318 ; 71,889 | 63,388–77,524 ; 71,744 | 0,229 ; 1,506 |
| 3 | `ModelToViewTransform` | 6 | 78,883–86,760 ; 83,230 | 79,882–87,268 ; 83,760 | 0,631 ; 1,567 |
| 3 | Transform + inverse XY de `GetXform` | 6 | 65,368–88,102 ; 75,117 | 67,119–87,664 ; 78,132 | 2,168 ; 10,545 |
| 4 | Brute | 6 | 63,820–91,071 ; 77,904 | 63,820–91,071 ; 74,924 | 0,000 ; 8,759 |
| 4 | `ModelToViewTransform` | 6 | 460,176–475,049 ; 466,127 | 462,093–475,156 ; 469,829 | 1,908 ; 7,795 |
| 4 | Transform + inverse XY de `GetXform` | 6 | 69,527–82,861 ; 72,180 | 72,132–83,726 ; 82,861 | 2,605 ; 10,681 |

Les courbes silhouette ont des maxima dirigés de même ordre dans chaque hypothèse, malgré des résidus très élevés. L'écart médian absolu entre directions varie de 0 à 2,605 mm ; le maximum isolé est 10,681 mm. La plupart des directions ne favorisent donc pas fortement une couverture unilatérale. Dans les vues 3 et 4, certaines variantes transformées ont une direction légèrement plus grande pour les six enregistrements ; cette différence reste faible face aux résidus (par exemple 1,908 mm de médiane contre environ 466–470 mm en vue 4 sous `ModelToViewTransform`) et la tendance n'est pas stable dans les données brutes ni entre toutes les hypothèses.

### Courbes des deux arêtes de face — mesures candidates contre la polyligne source

Ces lignes représentent 2 courbes de bord évaluées par chacun des 6 enregistrements silhouettes (12 comparaisons par vue). Ce sont des mesures candidates, pas des liens établis entre les objets. Chaque comparaison a été calculée sans erreur. Les cellules gardent le même format que ci-dessus.

| Vue HLV | Variante | n | C→P (min–max ; méd.) | P→C (min–max ; méd.) | `|Δ|` (méd. ; max) |
|---|---|---:|---:|---:|---:|
| 3 | Brute | 12 | 69,584–77,318 ; 74,964 | 63,388–71,568 ; 68,761 | 5,608 ; 7,496 |
| 3 | `ModelToViewTransform` | 12 | 78,883–87,712 ; 83,230 | 79,444–87,382 ; 83,166 | 0,175 ; 0,561 |
| 3 | Transform + inverse XY de `GetXform` | 12 | 71,554–88,102 ; 75,243 | 67,119–82,298 ; 78,590 | 4,672 ; 6,690 |
| 4 | Brute | 12 | 65,622–91,640 ; 76,321 | 63,236–88,568 ; 75,987 | 3,109 ; 5,158 |
| 4 | `ModelToViewTransform` | 12 | 462,093–477,662 ; 468,349 | 460,176–472,571 ; 467,210 | 2,565 ; 5,091 |
| 4 | Transform + inverse XY de `GetXform` | 12 | 72,132–86,499 ; 75,697 | 69,527–81,012 ; 79,259 | 3,562 ; 6,386 |

Pour ces 24 comparaisons, le compte de candidate acceptée est `0` pour chacune des trois variantes ; `comparison_error_count` vaut `0` et les champs d'acceptation restent `false`. Les 12 sources demeurent `source_model_entity_unavailable`.

### Interprétation bornée

Les écarts directionnels ne montrent pas d'asymétrie grande et stable qui permettrait de privilégier l'hypothèse d'une polyligne ne couvrant qu'une portion de la courbe. Certaines mesures ont un sens privilégié dans une variante et s'inversent ou s'atténuent dans une autre ; les écarts centraux restent faibles par rapport aux distances mesurées. À l'inverse, de grandes distances dans les deux directions pourraient résulter d'un désaccord de repère ou d'autres différences d'échantillonnage ; le rapport ne permet pas d'en choisir la cause. Comme les 38 contrôles eux-mêmes ne s'alignent pas à faible déviation, aucune des trois hypothèses (`GetCurve` brut, `ModelToViewTransform`, transform suivi de l'inverse XY de `GetXform`) n'est validée.

Ces statistiques sont des maxima sur des échantillons et non une distance de Hausdorff continue. Elles ne permettent ni d'identifier une arête, ni d'établir ou d'exclure un lien topologique, ni de conclure à la présence/absence des pointillés. Aucun seuil ou classement n'est modifié : les 12 enregistrements des vues 3 et 4 restent non résolus.

## Reanalyse hors ligne du rapport natif `0167a26` — application de la matrice

Le rapport `solidworks-hlv-edge-silhouette-frame-samples-0167a26.json` (702 738 octets, SHA-256 `701a3032413ae2ddf0c9d6f12239cbe2f6d0b3aa0f4bcc492c31a6fbbe73964c`) concerne le même dessin et la même empreinte de portée. Il indique SOLIDWORKS `31.5.0`, lecture seule, ouverture en lecture seule par la sonde, `view_edge_visibility_only: true`, `warnings: []` et `GetMathUtility` disponible. Les 38 contrôles mappés et les 12 classifications non résolues sont inchangés.

L'export des neuf points par courbe permet de comparer l'ancienne voie `IMathPoint.MultiplyTransform` à l'application affine directe de `ModelToViewTransform.ArrayData`, puis à l'inverse XY de `GetXform`. Les champs `model_to_view_transform` et `model_to_view_transform_array_data` du JSON concordent à l'arrondi près. En vue 2, l'échantillon brut du contrôle de polyligne 0 vaut `[-65, -25, 5] mm`. `MultiplyTransform` le rapporte, avant normalisation `GetXform`, à `[117,760, 121,824, 73] mm`; l'application directe de `scale × R × point + translation` donne `[182,760, 116,824, 33] mm`, puis `[65, -5, 33] mm` après l'inverse XY de `GetXform` — le premier point de la polyligne source. L'ancienne chaîne `MultiplyTransform` suivie du même inverse donne environ `[0, 0, 73] mm`, donc les deux méthodes ne sont pas équivalentes sur ce cas. Cela pointe vers un problème de notre application COM du transform, mais doit encore être confirmé par une collecte native corrigée.

Le recalcul hors ligne ci-dessous applique directement les 13 premières valeurs de `ArrayData` (rotation 3×3, translation, échelle), puis normalise XY par `GetXform`. Les tableaux sont en millimètres; chaque direction donne min–max et médiane des maxima par enregistrement. `|Δ|` est calculé par paire. Le nombre « ≤ 1 mm » sert uniquement à résumer la calibration géométrique, pas à classifier une arête.

### Contrôles visibles mappés — recalcul `ArrayData` + inverse `GetXform`

| Vue HLV | n | C→P (min–max ; méd.) | P→C (min–max ; méd.) | `|Δ|` (méd. ; max) | Contrôles ≤ 1 mm |
|---|---:|---:|---:|---:|---:|
| 2 | 10 | 0,000–31,820 ; 10,000 | 0,000–31,820 ; 10,000 | 0,000 ; 0,000 | 4/10 |
| 3 | 13 | 0,014–150,000 ; 5,657 | 0,168–150,000 ; 0,308 | 0,154 ; 5,354 | 4/13 |
| 4 | 15 | 0,000–31,820 ; 5,000 | 0,000–31,820 ; 0,304 | 0,000 ; 5,354 | 8/15 |

Les médianes des maxima symétriques tombent ainsi à 10,000, 5,657 et 5,000 mm (vues 2, 3 et 4), contre 104,769, 85,235 et 104,418 mm avec l'ancienne voie COM normalisée. C'est une amélioration importante, mais pas une calibration universelle : la vue 3 conserve un contrôle à 150 mm et plusieurs autres résidus restent élevés. Dans les trois vues, la matrice de rotation de ce dessin est symétrique ; ces données seules ne distinguent donc pas une interprétation ligne/colonne transposée.

### Silhouettes `GetCurve` — recalcul `ArrayData` + inverse `GetXform`

| Vue HLV | n | C→P (min–max ; méd.) | P→C (min–max ; méd.) | `|Δ|` (méd. ; max) | Deux directions ≤ 0,001 mm |
|---|---:|---:|---:|---:|---:|
| 3 | 6 | 0,000–13,000 ; 0,707 | 0,000–15,033 ; 6,000 | 1,017 ; 10,586 | 3/6 |
| 4 | 6 | 0,000–12,000 ; 0,000 | 0,000–1,414 ; 0,000 | 0,000 ; 10,586 | 5/6 |

Huit des douze paires courbe/polyligne par même indice ont les deux maxima dirigés à moins de `0,001 mm` (précision des polylignes exportées). Les quatre autres sont : vue 3, indices 2 (`3,162 / 12,042 mm`), 3 (`1,414 / 12,000 mm`) et 4 (`13,000 / 15,033 mm`) ; vue 4, indice 2 (`12,000 / 1,414 mm`), dans l'ordre C→P / P→C.

Une comparaison hors ligne de chaque courbe aux **autres** polylignes de sa vue montre que chacune trouve une polyligne à moins de `0,001 mm`, parfois à un indice différent : vue 3, `0→0`, `1→1`, `2→5`, `3→1`, `4→1`, `5→5` ; vue 4, `0→0`, `1→1`, `2→0`, `3→3`, `4→4`, `5→5` (courbe source→meilleure polyligne géométrique). Les échantillons des sources 1/3/4 en vue 3 sont identiques dans le rapport; ceux de 2/5 en vue 3 et de 0/2 en vue 4 le sont également. La documentation 2023 de `IView.GetPolylines7` établit maintenant le critère déterminant : son tableau d'entités source et les enregistrements du buffer de polylignes correspondent par **indice**. Les appariements aux indices différents sont donc des coïncidences géométriques, pas des associations alternatives ; les résidus élevés au même indice sont des écarts échantillonnés à l'intérieur de la paire renvoyée par l'API, de cause encore inconnue. Ils ne démontrent ni couverture partielle ni défaut global de transformation, et ne justifient aucune réassociation ou identité topologique.

Les comparaisons transformées des courbes candidates des arêtes de face dans le rapport `0167a26` utilisaient encore l'ancienne voie `MultiplyTransform` et ne servent pas à valider le repère. Les comparaisons corrigées avec `ArrayData` direct sont consignées dans les rapports natifs `090564d` et post-`5bb6ea0` ci-dessous ; elles ne donnent toujours aucune candidate acceptée. Les 12 classifications restent `source_model_entity_unavailable`, sans preuve d'identité topologique ni du rendu des pointillés.

## Correctif de calcul et vérification native de `ArrayData`

La sonde applique `IMathTransform.ArrayData` directement (`scale × R × point + translation`) et ne retombe sur `IMathPoint.MultiplyTransform` que si les données de matrice sont indisponibles ou inutilisables. Le même chemin sert à la transformation inverse dans les comparaisons. Les tests simulés couvrent rotation, translation, échelle, repli COM, normalisation `GetXform` et export des coordonnées.

Le rapport natif `solidworks-hlv-edge-silhouette-arraydata-090564d.json` a été exécuté avec ce correctif. La réapplication hors ligne de la matrice reproduit les points transformés enregistrés pour les 15 contrôles de calibration de la vue 4 ; cela vérifie l'application de `ArrayData` sur cet échantillon, mais pas le repère global. Les comparaisons d'arêtes de face et de polylignes correspondantes sont reprises dans la section des résultats natifs post-`5bb6ea0`. Aucune classification n'est modifiée sur la seule base de proximités et aucun résultat ne conclut sur l'identité topologique ou le rendu caché.


## Résultats natifs du diagnostic ciblé — commit `5bb6ea0`

Le JSON fourni `solidworks-hlv-edge-silhouette-face-frame-proximity.json` (986 324 octets, SHA-256 `6d267961e573910aab82eaca708ad6370bd6b2fe0620a01293fb12297afd4063`, non archivé) concerne le même plan (`drawing_path_scope_sha256` `2ad94340930eb9c66c74b2f6c46da305f22f9243bc80f2b15b66d37199cee430`). Il indique SolidWorks `31.5.0`, ouverture par la sonde en lecture seule (`opened_by_probe: true`, `opened_readonly_by_probe: true`), `GetMathUtility` disponible et aucun avertissement. Les trois vues HLV conservent 10, 13 et 15 appariements positifs. Pour les 12 sources des vues 3 et 4, `GetFace` et `GetCurve` retournent et la face se mappe au modèle ; leurs classifications restent `source_model_entity_unavailable`.

### Proximité de la face mappée sous les trois hypothèses de repère

Chaque courbe silhouette a été échantillonnée en neuf points. Les valeurs ci-dessous sont le minimum, la médiane et le maximum des distances sur 54 échantillons par vue, en millimètres. `IFace2.GetClosestPointOn` renvoie le XYZ le plus proche sur la face et ses paramètres UV ([documentation](https://help.solidworks.com/2019/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IFace2~GetClosestPointOn.html)).

| Vue | Hypothèse | Minimum / médiane / maximum (mm) |
|---|---|---:|
| 3 | `GetCurve` brut traité comme espace modèle | 0 / 0 / 1,414 |
| 3 | inverse `ModelToViewTransform` | 184,511 / 190,285 / 195,261 |
| 3 | inverse `GetXform`, puis inverse `ModelToViewTransform` | 314,910 / 321,048 / 326,517 |
| 4 | `GetCurve` brut traité comme espace modèle | 0 / 0 / 0 |
| 4 | inverse `ModelToViewTransform` | 420,306 / 423,840 / 432,838 |
| 4 | inverse `GetXform`, puis inverse `ModelToViewTransform` | 841,469 / 845,714 / 855,789 |

Les 54 échantillons bruts de la vue 4 et 46/54 de la vue 3 ont une distance enregistrée de zéro à la face mappée. L'exception est la courbe d'indice 4 de la vue 3 : huit de ses neuf échantillons ont une distance non nulle, avec un maximum de 1,414 mm. Les deux variantes transformées sont beaucoup plus éloignées dans les deux vues. Cela soutient nettement, pour ces échantillons, l'hypothèse que `GetCurve` est déjà dans le repère du modèle ; l'écart de la vue 3 empêche toutefois de traiter le constat comme uniforme ou de fixer un seuil de validation.

Ce résultat permet de séparer deux questions : il renseigne sur le repère de la courbe silhouette par rapport à sa face, mais ne valide pas la calibration contrôle/polyligne de `ModelToViewTransform` et ne donne pas l'identité d'une arête. Les 24 comparaisons aux deux arêtes de bord de la face restent sans candidate acceptée. La documentation de `GetPolylines7` avertit qu'une polyligne de silhouette peut ne correspondre à aucune arête de modèle ([référence](https://help.solidworks.com/2015/English/api/sldworksapi/SolidWorks.interop.sldworks~SolidWorks.Interop.sldworks.IView~GetPolylines7.html)) ; l'absence de correspondance aux arêtes de bord n'établit donc ni une autre identité topologique ni l'absence de lien.

### Associations échantillonnées courbe/polyligne

Après `ModelToViewTransform` puis l'inverse XY de `GetXform`, neuf paires sur douze sont à moins de 0,001 mm dans les deux sens au même indice. Les trois exceptions et la meilleure autre polyligne de leur vue sont :

| Vue | Courbe | Même indice C→P / P→C (mm) | Autre polyligne la plus proche |
|---|---:|---:|---:|
| 3 | 3 | 1,414 / 12,000 | 1 (0 / 0 mm échantillonné) |
| 3 | 4 | 13,000 / 15,033 | 1 (0 / 0 mm échantillonné) |
| 4 | 2 | 12,000 / 1,414 | 0 (0 / 0 mm échantillonné) |

Les distances nulles restent des correspondances géométriques des échantillons ; elles ne changent ni l'indice source, ni une identité d'entité, ni un lien topologique.

### Répétabilité et données inchangées

Les 12 répétitions ont le statut `compared`, avec neuf échantillons par lecture. Les extrémités répétées sont identiques aux initiales et le maximum de différence entre séquences dans le même ordre est de 0 m dans les douze cas. La différence d'échantillon brut observée précédemment pour la vue 3, indice 2, n'est pas reproduite dans cette exécution : les neuf points coïncident exactement avec le rapport `090564d`, tandis que le rapport `0167a26` en diffère jusqu'à environ 12,042 mm. La cause de cette divergence entre rapports reste inconnue ; la répétition confirme seulement la stabilité au sein de la lecture actuelle.

La réapplication directe d'`ArrayData` conserve ses résultats de calibration précédents : écart contrôle/polyligne maximal de 31,82 mm en vue 2, 150 mm en vue 3 et 31,82 mm en vue 4. Les polylignes restent toutes de police `Visible` (10, 19 et 21 dans les vues HLV 2, 3 et 4). Aucune classification n'a changé ; les distances à la face, les comparaisons d'arêtes et les styles rapportés ne permettent pas de conclure sur l'identité topologique ou le rendu des pointillés.

### Association source/polyligne : contrat direct de `GetPolylines7`

La [documentation SOLIDWORKS 2023 de `IView.GetPolylines7`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetPolylines7.html) décrit deux résultats parallèles : un tableau de références d'entités (arêtes de modèle et silhouettes) et le buffer d'enregistrements de polylignes passé par argument de sortie. Les éléments se correspondent par indice. Elle précise aussi que certaines polylignes de silhouette peuvent avoir une entrée nulle dans le tableau source, car aucune arête topologique de modèle n'existe.

La sonde conserve maintenant cette relation explicitement dans `source_entity_association` et dans chaque polyligne : indice source, présence/nulle, type `IEntity.GetType` s'il est lisible, égalité des comptes et état tronqué. Elle marque l'association comme confirmée seulement si le buffer n'est pas tronqué et que les comptes sont égaux. Aucun rapprochement par distance n'est utilisé pour associer les objets. Dans le rapport natif ciblé, les comptes sont égaux : 19 entités/19 polylignes en vue 3 et 21/21 en vue 4. Les six sources non mappées de chaque vue portent les indices 0–5 ; `IEntity.GetType` reste non retourné pour ces 12 objets, mais `ISilhouetteEdge.GetView` renvoie la vue source attendue et `GetFace`/`GetCurve` retournent. Ainsi, leur association aux polylignes de mêmes indices suit le contrat API, indépendamment des échantillons. Le rapport v4 trouve toutefois des écarts échantillonnés pour trois paires et des polylignes d'autres indices géométriquement proches. Ces dernières ne sont pas des associations concurrentes : l'API fournit déjà l'indice source. Les résidus restent une différence entre données échantillonnées, de cause inconnue.

Ce lien direct identifie un objet source de vue associé à un enregistrement graphique du buffer, pas une arête `IEdge` persistante du modèle. Les 12 classifications restent donc `source_model_entity_unavailable` ; aucun `GetCorrespondingEntity2` vers une arête de modèle n'a été démontré. Une entrée source nulle, si elle apparaît, sera rapportée comme telle sans lui attribuer une identité ni modifier une classification.

### Peut-on relier ces silhouettes à des arêtes topologiques du modèle ?

La documentation SOLIDWORKS du [guide « Drawing Views and Model Entities »](https://help.solidworks.com/2023/english/api/sldworksapiprogguide/Overview/Drawing_Views_and_Model_Entities.htm) précise que les polylignes projetées ne sont pas reliées à la topologie du modèle. L'interface [`ISilhouetteEdge`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISilhouetteEdge.html) fournit notamment `GetView`, [`GetFace`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISilhouetteEdge~GetFace.html) et [`GetCurve`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISilhouetteEdge~GetCurve.html) : elle donne une vue, une face porteuse et la courbe de silhouette, mais pas de méthode qui retourne une `IEdge` modèle correspondante.

Dans les deux vues HLV concernées, les 12 sources passent ces sondes de vue/face/courbe et leurs faces se mappent au modèle. `GetCorrespondingEntity2` ne retourne aucune arête modèle. Chaque face mappée expose deux arêtes de bord ; les 24 comparaisons échantillonnées de `GetCurve` à ces arêtes n'ont accepté aucune candidate. Ce résultat géométrique reste limité par le repère et la tolérance non validés, mais il n'apporte aucun lien `IEdge` positif. Un rapprochement à une arête d'une autre face par proximité ou coïncidence éventuelle ne démontrerait pas davantage une identité topologique.

La conclusion défendable pour ces 12 objets reste un lien direct **source de vue → polyligne de même indice**, puis un lien de la source silhouette à sa **face modèle porteuse** ; aucun lien précis à une arête `IEdge` n'est établi. Les laisser `source_model_entity_unavailable` est intentionnel. Le diagnostic ciblé parcourt maintenant en lecture seule les arêtes du corps de chaque face mappée (`IFace2.GetBody` → `IBody2.GetEdges`) pour chercher des candidates au-delà du contour de face.

Pour chaque candidate échantillonnée, la sonde tente, lorsque l'extension du modèle et les références sont disponibles, de comparer sa référence persistante aux références des arêtes du contour avec `IModelDocExtension.IsSamePersistentID`; sinon le lien au contour reste non résolu. « Différente de toutes les arêtes du contour » établit seulement que la candidate n'est pas l'une de ces arêtes de face ; cela ne relie pas l'`IEdge` à la source `ISilhouetteEdge`. La recherche géométrique utilise l'hypothèse de coordonnées brutes, un seuil provisoire `1e-6 m` et un plafond de 5 000 arêtes par source. Elle ne modifie aucune classification.

#### Rapport natif du parcours des arêtes du corps (commit `5f91a78`)

Le rapport `solidworks-hlv-edge-silhouette-body-edge-scan.json` (1 090 566 octets, SHA-256 `270d54b72f5ca871e8ed3b071ad25415f2a4ae79a6224450ed945950fcef629e`, non archivé) a été exécuté sur `24-019-5298.SLDDRW` sous SOLIDWORKS `31.5.0`. Il conserve la portée `drawing_path_scope_sha256` `2ad94340930eb9c66c74b2f6c46da305f22f9243bc80f2b15b66d37199cee430`, indique `read_only: true`, `opened_by_probe: true`, `opened_readonly_by_probe: true`, `view_edge_visibility_only: true` et `warnings: []`. Les deux vues HLR ont été ignorées comme prévu. Dans les trois vues HLV, les deux contrôles positifs d'identité passent ; les 38 sources modèle mappables (10, 13 et 15) restent appariées à `GetVisibleEntities2`.

| Vue | Sources silhouette non mappées | Arêtes dans le corps par source | Arêtes comparables | Candidates géométriques | Erreurs | Troncature | Statut des six parcours |
|---|---:|---:|---:|---:|---:|---|---|
| Vue de mise en plan3 | 6 | 47 | 282/282 | 0 | 0 | non | `no_sampled_geometric_candidate` |
| Vue de mise en plan4 | 6 | 47 | 282/282 | 0 | 0 | non | `no_sampled_geometric_candidate` |

Les 12 sources gardent `source_model_entity_unavailable`; `source_to_candidate_topological_identity_established` reste `false`. Chaque scan a parcouru les 47 arêtes sans erreur ni troncature. Les distances maximales bidirectionnelles des arêtes les plus proches conservées par source vont de `0.004242640687 m` à `0.012 m` (4,24 à 12 mm), contre un seuil de candidate de `0.000001 m` (0,001 mm). Certaines projections les plus proches tombent aussi hors de l'intervalle rogné de l'arête. Les codes `ICurve.Identity` ne servent pas à l'appariement.

Aucune candidate géométrique n'ayant franchi les deux critères, aucune comparaison `IsSamePersistentID` candidate→contour n'a été effectuée : le résultat ne permet donc pas de classer une arête du corps comme étant, ou n'étant pas, l'une des deux arêtes du contour. Il ne prouve ni l'absence d'une relation dans un autre repère ou sous une autre tolérance, ni l'identité d'une arête précise avec une silhouette. Aucune classification ni conclusion sur le rendu des pointillés ne change.

#### Dernière tentative convenue : valider le repère avec des arêtes visibles connues

Le même JSON contient le contrôle indépendant des courbes de `IEdge` déjà mappées et visibles contre leur propre polyligne `GetPolylines7`, dans chaque vue HLV. Pour considérer un repère réutilisable, le contrôle conservateur retenu est que la même variante passe le seuil `1e-6 m` sur tous les contrôles de cette vue. Les variantes brutes et `ModelToViewTransform` seules passent **0/10, 0/13 et 0/15** contrôles. La variante composée `ModelToViewTransform` puis inverse de `GetXform` passe seulement **4/10** en vue 2, **0/13** en vue 3 et **5/15** en vue 4 ; les écarts maximaux vont jusqu'à 31,82 mm en vues 2/4 et 150 mm en vue 3. Elle n'établit donc pas un repère validé pour les deux vues contenant les silhouettes non mappées.

Le contrôle complémentaire des courbes silhouette à leur propre polyligne, sous cette même variante composée, passe **4/6** sources en vue 3 et **5/6** en vue 4 ; les autres gardent des écarts d'environ 12 à 15 mm. Il n'est donc pas cohérent pour toutes les sources ciblées non plus. Selon la règle d'arrêt convenue, nous ne relançons pas une recherche d'arêtes dans ce repère non validé et nous consignons que l'association topologique précise à une `IEdge` n'est **pas démontrable par cette voie**. Cela ne prouve pas qu'aucune arête physique correspondante n'existe ; cela fixe la limite des données et API explorées ici, sans changer les classifications ni conclure sur le rendu.

### `HiddenEdges` et préférences de style (lecture seule)

Le mode `--view-edge-visibility-only` lit maintenant également le getter `IView.HiddenEdges` sans setter, ainsi que les préférences `ISldWorks.GetUserPreferenceIntegerValue(swEdgesHiddenEdgeDisplay)`, `IModelDocExtension.GetUserPreferenceInteger(swLineFontHiddenEdgesStyle, swDetailingNoOptionSpecified)` et l'équivalent pour `swLineFontVisibleEdgesStyle`. La première est une option système dont la documentation énumère « Solid/Dashed » ([référence 2017](https://help.solidworks.com/2017/english/api/swconst/SO_Display.htm)); les deux autres sont les styles par défaut du document de mise en plan ([référence API 2023](https://help.solidworks.com/2023/english/api/swconst/dp_linefont.htm)). Les styles réellement retournés par polyligne restent rapportés séparément via `GetPolylines7`.

Ces scopes ne sont pas interchangeables : l'option système n'est pas ici tenue pour une preuve du rendu HLV d'une vue de dessin, et un style par défaut de document peut être remplacé au niveau d'un composant ou d'une entité. `IView.HiddenEdges` est une liste distincte d'objets explicitement renvoyés par cette propriété, pas un inventaire garanti de toutes les portions cachées calculées ou dessinées en HLV. Aucun de ces getters ne montre qu'une arête cachée donnée existe, n'établit ses portions occultées, ni ne prouve le rendu des pointillés.

### Rapport natif après le commit `2359f59`

Le rapport joint `solidworks-hlv-edge-silhouette-direct-association.json` (1 037 866 octets, SHA-256 `11b797a20e8f8c9f7b532dec35ebf2a0eec2c6b6710e672791d88dcc1ad05274`, non archivé) concerne le même dessin et la même portée (`drawing_path_scope_sha256` `2ad94340930eb9c66c74b2f6c46da305f22f9243bc80f2b15b66d37199cee430`). Il indique SOLIDWORKS `31.5.0`, `read_only: true`, ouverture par la sonde en lecture seule, `GetMathUtility` disponible et aucun avertissement à la racine. Cinq vues ont été lues.

Les préférences système et document retournées sont :

- système : `swEdgesHiddenEdgeDisplay`, code de préférence `94`, valeur `2` (`swEdgesHiddenEdgeDisplayDashed`) ;
- valeurs par défaut du document de mise en plan, option `swDetailingNoOptionSpecified` (code `0`) : `swLineFontHiddenEdgesStyle`, code `56`, valeur `1` (`swLineHIDDEN`) ; `swLineFontVisibleEdgesStyle`, code `54`, valeur `0` (`swLineCONTINUOUS`).

La lecture de `IView.HiddenEdges` a retourné `None` dans les cinq vues (`status: null_return`, `edge_count: 0`) ; le rapport porte un avertissement local dans chaque vue. Ce retour nul n'est pas un inventaire vide confirmé et ne permet pas de conclure à l'absence de géométrie ou de traits cachés.

Les cinq tableaux source et buffers de polylignes ont des comptes égaux, zéro entrée source nulle et l'état `documented_positional_alignment`. Le nombre de polylignes retournées, leur type source lisible et le résultat du comparateur sont :

| Vue | `GetDisplayMode2` | Sources / polylignes | Sources de type `edge` (code 1) | `GetType` illisible | Comparaison visibilité |
|---|---:|---:|---:|---:|---|
| `Vue de mise en plan1` | 2 | 28 / 28 | 22 | 6 | ignorée, mode non-HLV |
| `Vue de mise en plan2` | 1 (HLV) | 10 / 10 | 10 | 0 | contrôle positif passé, 10 entités visibles appariées |
| `Vue de mise en plan3` | 1 (HLV) | 19 / 19 | 13 | 6 | partielle : 13 visibles appariées, 6 sources non mappées au modèle |
| `Vue de mise en plan4` | 1 (HLV) | 21 / 21 | 15 | 6 | partielle : 15 visibles appariées, 6 sources non mappées au modèle |
| `Vue en coupe A-A` | 2 | 20 / 20 | 14 | 6 | ignorée, mode non-HLV |

Les six sources non mappées des deux vues HLV partielles occupent les indices `0–5` ; leurs polylignes associées sont donc celles des mêmes indices selon le contrat de `GetPolylines7`. Pour ces objets, `IEntity.GetType` échoue avec `Membre introuvable`, mais les lectures dédiées `ISilhouetteEdge.GetView` correspondent à la vue source et `GetFace`/`GetCurve` retournent. `GetCorrespondingEntity2` ne fournit toujours pas d'arête `IEdge` modèle correspondante : les 12 classifications restent `source_model_entity_unavailable`. Le contrôle positif est passé dans les trois vues HLV. Ces résultats confortent l'association source/polyligne, sans établir d'identité topologique ni ce qui a été rendu.

Le champ de compte de silhouettes par type `IEntity.GetType` vaut zéro, mais il ne faut pas le lire comme une preuve d'absence : les six objets ci-dessus ont un type non lisible par cette méthode. Dans ces trois vues HLV, les 50 polylignes rapportent toutes `line_style_code: 0` et `line_font_name: Visible` ; c'est l'information de style par enregistrement retournée par `GetPolylines7`, distincte du réglage système `Dashed` et des valeurs par défaut documentaires. Cette différence ne prouve ni l'absence ni la présence des pointillés dans le rendu. Les données du rapport ne modifient aucune classification et ne démontrent pas le rendu visuel.

Le JSON téléversé reste hors du dépôt. La commande PowerShell et le chemin de sortie sont consignés dans [`tools/README.md`](../tools/README.md) si une nouvelle collecte devient nécessaire.

## Calibration native des notes et tolérances individuelles

Le rapport `solidworks-probe-native-v2.json` a été généré avec la sonde mise à jour sous SOLIDWORKS `31.5.0`, en lecture seule. Il contient 31 dimensions, trois notes, `note_scan_status: returned` et aucun avertissement à la racine. L'API ne retourne pas d'objet `ISheet.TitleBlock` pour la feuille (`no_title_block`) ; les notes de vue capturées sont `NOT FOR MANUFACTURING`, `No sharp edges` et une note de texte blanc. Le JSON source reste hors du dépôt.

Deux cas ont été comparés au texte réellement affiché dans SOLIDWORKS :

- `RD7`, type `swTolBILAT`, nominal 150 mm : `GetMinValue2` renvoie `-0,00003 m` et `GetMaxValue2` `+0,00005 m`, tous deux avec le code de validité `0`. L'affichage confirmé est `150 +0,05 / -0,03 mm`. Cela confirme l'interprétation en écarts signés pour ce cas bilatéral.
- `Vue de mise en plan2/D1`, type `swTolSYMMETRIC`, nominal 10 mm : `GetMinValue2` renvoie `0` avec le code `1` (invalide), tandis que `GetMaxValue2` renvoie `+0,00004 m` avec le code `0` (valide). L'affichage confirmé est `10 ±0,04 mm`. Pour ce motif précis, la sonde expose la magnitude symétrique dans la borne maximale valide ; l'importeur la reflète en borne basse négative et inscrit `normalization_method: symmetric_maximum_mirrored`, tout en conservant les retours COM bruts.

Le même rapport contient deux autres cotes `swTolSYMMETRIC` (RD8 et RD5) dont les affichages n'ont pas été contrôlés séparément. Leur normalisation s'appuie sur le type et le motif de validité calibré, sans traiter les autres types de tolérance de la même façon. L'alias d'énumération `swTolFIT`/`swTolMETRIC` reste ambigu. Cette calibration ne valide ni les autres types ni toutes les versions de SOLIDWORKS ; les valeurs non confirmées restent visibles en preuve et ne sont pas déclarées conformes à une norme.
