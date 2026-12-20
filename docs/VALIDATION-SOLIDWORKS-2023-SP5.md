# Validation de la sonde — SolidWorks 2023 SP5.0

**État : le rapport v3 est la dernière extraction native exploitable.** Le BE confirme que `RD19` et `RD4` cotent le même alésage, et l'utilisateur a confirmé la légende : traits mixtes fins bleus = axes ; pointillés noirs fins = arêtes cachées. Le rapport v3 contient 98 polylignes de style/police `Visible`, mais ne permet pas de conclure à l'absence des pointillés. La sonde a été étendue pour lire séparément les arêtes cachées, annotations d'axe/repère et lignes/arcs d'esquisse, sans écriture. Le JSON reçu sous le nom `solidworks-probe-v4-line-sources.json` est toutefois strictement identique au JSON v3 (SHA-256 `bb3e2181c01a2f975df3ca4fb1f33441fef3b8f09dc0de98ca3de05c5b9c7727`) : il ne contient aucun des nouveaux champs de source. Il ne constitue donc pas une exécution native de l'extraction étendue.

**Essais :** 20 décembre 2026, plan `24-019-5298.SLDDRW` et pièce référencée `24-019-5298.SLDPRT`.

## Autorisation et traçabilité

L'utilisateur, technicien de bureau d'études et chargé du développement du projet, déclare disposer des autorisations nécessaires et donne son accord explicite pour analyser les fichiers fournis et consigner les résultats avec le projet. Il confirme aussi que `RD19` et `RD4` désignent le même alésage dans deux vues différentes et constituent la cotation redondante qu'il souhaitait voir détecter. Cette confirmation est une déclaration du BE, pas une vérification indépendante de notre part.

- Version SolidWorks rapportée par l'API : `31.5.0` ; la cible du poste est SolidWorks 2023 SP5.0.
- Les rapports initial et v2 indiquent `read_only: true`, `opened_by_probe: true` et `opened_readonly_by_probe: true`. Le rapport v3 indique `read_only: true`, mais `opened_by_probe: false` et `opened_readonly_by_probe: false` : il a réutilisé le dessin déjà ouvert et ne prétend pas l'avoir ouvert lui-même en lecture seule.
- Rapport initial (avant correction du typage COM) : [`reports/solidworks-probe-24-019-5298-2026-12-20-initial.json`](../reports/solidworks-probe-24-019-5298-2026-12-20-initial.json), SHA-256 `10898cbe290074f11528a25c1afc69db6d2cb3ca15ebdf0c309e8a4ce51747af`.
- Rapport après correction : [`reports/solidworks-probe-24-019-5298-2026-12-20-v2.json`](../reports/solidworks-probe-24-019-5298-2026-12-20-v2.json), SHA-256 `7bcf68c417c09fb6734183b5f3bef4fe47ca690b40cb798473c5702233fefc45`.
- Rapport avec polylignes : [`reports/solidworks-probe-24-019-5298-2026-12-20-v3-lines.json`](../reports/solidworks-probe-24-019-5298-2026-12-20-v3-lines.json), SHA-256 `bb3e2181c01a2f975df3ca4fb1f33441fef3b8f09dc0de98ca3de05c5b9c7727`.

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

Ces nouvelles lectures sont unit-testées sur interfaces simulées, mais aucun rapport natif v4 n'est encore disponible. Elles ne sélectionnent rien, ne changent pas les modes, et ne forcent pas `ViewZoomtofit2`.

Commande utilisée sous Windows avec SolidWorks 2023 pour produire le rapport v3 :

```powershell
py -3.11 .\tools\solidworks_probe.py ".\24-019-5298.SLDDRW" --include-view-lines --out "$env:TEMP\solidworks-probe-v3-lines.json"
```

### Commande de l'extraction étendue (à exécuter sous SolidWorks)

La commande conserve l'extraction des polylignes et ajoute les getters d'arêtes, annotations d'axe/repère et esquisses pour toutes les vues modèle. Elle ne sélectionne pas de vue, ne change pas le mode et ne force aucun recalcul d'affichage. Le nom ci-dessous est celui d'un nouveau rapport à produire ; aucun résultat v4 n'est encore disponible.

Le fichier joint après la tentative de cette commande pèse 248086 octets et a exactement le même SHA-256 que le JSON v3 archivé. Ses cinq objets `view_line_evidence` n'ont que le schéma pré-extension : il n'y a ni `hidden_edges`, ni `centerlines`, ni `center_marks`, ni `view_sketch_lines`/`view_sketch_arcs`. Le nom de fichier v4 ne correspond donc pas à son contenu. La cause reste indéterminée (copie de sonde antérieure dans le clone Windows ou ancien rapport joint) ; vérifier que le script Windows contient bien les nouveaux collecteurs avant de relancer.

```powershell
py -3.11 .\tools\solidworks_probe.py ".\24-019-5298.SLDDRW" --include-view-lines --out "$env:TEMP\solidworks-probe-v4-line-sources.json"
```

### Corroboration des projections circulaires

Un ajustement circulaire des points v3 donne les résultats suivants. Les centres sur feuille sont calculés avec `view_to_sheet_transform`; ces polylignes sont des cercles projetés de style `Visible`, pas des traits cachés pointillés.

| Cote / entité désambiguïsée | Vue | Index de polyligne | Centre ajusté en repère vue (mm) | Rayon ajusté (mm) | Centre sur feuille (mm) |
|---|---|---:|---|---:|---|
| `Feuille1/Vue de mise en plan1/RD19` | Vue de mise en plan1 | 18 | `[-22, 3, 5]` | 4.050 | `[95.760359, 236.217704]` |
| `Feuille1/Vue de mise en plan3/RD4` | Vue de mise en plan3 | 11 | `[-22, -3, 5]` | 4.050 | `[95.760359, 58.598168]` |
| `Feuille1/Vue de mise en plan3/RD3` (contrôle distinct) | Vue de mise en plan3 | 9 | `[50, -3, 5]` | 4.050 | `[167.760359, 58.598168]` |

Les axes de `RD19` et de `RD4` (chemins complets ci-dessus) sont tous deux `[22, 5, 5] mm`, direction `[0, 0, 1]`, rayon `4.05 mm`. Leur projection par `GetViewXform` donne les centres sur feuille indiqués, concordant avec les cercles ajustés aux polylignes. Le contrôle `RD3`, d'axe `[-50, 5, 5] mm`, se projette sur un autre cercle de même rayon, décalé dans la vue 3. Cela corrobore la cohérence des projections et distingue une géométrie de même diamètre à un emplacement différent ; l'identité fonctionnelle de `RD19`/`RD4` provient de la confirmation du BE, pas de la ressemblance de ces cercles.

Le rapport v3 contient aussi `Feuille1/Vue de mise en plan1/RD4`, avec une valeur système `0.067` et sans face cylindrique candidate. Ne pas confondre cette annotation avec `Feuille1/Vue de mise en plan3/RD4` (`Ø 8.1`) : le nom seul n'est pas unique.

Le code d'extraction dédiée des arêtes/annotations/esquisses est en place et testé hors SolidWorks ; il reste à exécuter sur le plan pour déterminer quelle source fournit les traits de la légende. Lire `IView.HiddenEdges` uniquement, sans écriture ; cette propriété n'est pas assimilée à l'ensemble des arêtes cachées montrées en HLV. Ne pas changer les modes d'affichage. Jusqu'à l'analyse du nouveau rapport, aucune conclusion graphique sur la coaxialité ne doit être tirée du v3.

## Interprétation et limites

La correction COM a rétabli l'accès aux annotations, positions, entités et surfaces cylindriques. La comparaison persistante ne trouve aucune paire de faces partagées, mais la confirmation BE montre pourquoi `different_persistent_faces` ne suffit pas à écarter un doublon fonctionnel. Les empreintes `reference_fingerprint_sha256` se répètent pour des entités que `IsSamePersistentID` classe pourtant comme différentes ; elles ne sont pas discriminantes dans cette exécution et ne doivent servir ni d'identifiant ni de preuve.

Le cas de validation à conserver pour le futur rapprochement est donc :

1. reconnaître `RD19` et `RD4` comme deux cotations du même alésage, donc comme une redondance à signaler ;
2. ne pas fusionner `RD3` à cause de sa seule valeur `Ø 8.1`, puisque son axe extrait est distinct ;
3. garder `RD2` en coupe prudent tant que sa sémantique et son rattachement physique ne sont pas éclaircis.

La règle de détection doit s'appuyer sur un lien de caractéristique physique démontré ou validé, pas uniquement sur une valeur, une empreinte répétée ou un axe/rayon similaire. Les 34 tests automatisés actuels (16 règles déterministes et 18 cas de sonde simulés) passent ; ils ne remplacent ni l'exécution native de l'extraction étendue ni la validation d'ingénierie.
