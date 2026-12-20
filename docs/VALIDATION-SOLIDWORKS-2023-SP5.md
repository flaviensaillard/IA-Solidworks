# Validation de la sonde — SolidWorks 2023 SP5.0

**État : extraction native réussie. Le BE confirme que `RD19` et `RD4` cotent le même alésage ; les traits cachés des autres vues restent à extraire pour une vérification graphique indépendante.**

**Essais :** 20 décembre 2026, plan `24-019-5298.SLDDRW` et pièce référencée `24-019-5298.SLDPRT`.

## Autorisation et traçabilité

L'utilisateur, technicien de bureau d'études et chargé du développement du projet, déclare disposer des autorisations nécessaires et donne son accord explicite pour analyser les fichiers fournis et consigner les résultats avec le projet. Il confirme aussi que `RD19` et `RD4` désignent le même alésage dans deux vues différentes et constituent la cotation redondante qu'il souhaitait voir détecter. Cette confirmation est une déclaration du BE, pas une vérification indépendante de notre part.

- Version SolidWorks rapportée par l'API : `31.5.0` ; la cible du poste est SolidWorks 2023 SP5.0.
- Les deux rapports archivés indiquent `read_only: true`, `opened_by_probe: true` et `opened_readonly_by_probe: true`.
- Rapport initial (avant correction du typage COM) : [`reports/solidworks-probe-24-019-5298-2026-12-20-initial.json`](../reports/solidworks-probe-24-019-5298-2026-12-20-initial.json), SHA-256 `10898cbe290074f11528a25c1afc69db6d2cb3ca15ebdf0c309e8a4ce51747af`.
- Rapport après correction : [`reports/solidworks-probe-24-019-5298-2026-12-20-v2.json`](../reports/solidworks-probe-24-019-5298-2026-12-20-v2.json), SHA-256 `7bcf68c417c09fb6734183b5f3bef4fe47ca690b40cb798473c5702233fefc45`.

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

## Vérification proposée par les traits cachés des autres vues

Le rapport v2 ne contient ni les polylignes projetées de chaque vue ni leur style de ligne ; les pointillés n'ont donc pas encore été examinés directement. Les axes cylindriques extraits apportent déjà une preuve de coaxialité au niveau de précision du JSON. L'inspection des traits cachés dans les vues restantes fournira une corroboration indépendante dans la projection du dessin et aidera à relier visuellement les bords au même alésage.

La sonde dispose maintenant d'une option facultative, en lecture seule, fondée sur [`IView.GetPolylines7`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetPolylines7.html). Elle enregistre les polylignes projetées, les données brutes de style/font et les noms de police avec l'API correspondant au champ : `GetLineFontName` pour `LineStyle != -1`, ou `GetLineFontName2(LineFont)` si `LineStyle == -1`. Ces valeurs ne sont pas assimilées à l'énumération `swLineStyles_e`. Le rapport capture aussi le mode courant, la transformation vue-feuille et la transformation modèle-vue. Selon la documentation, certains modes d'affichage (Shaded, Shaded with Edges, Draft Quality, Fast HLR/HLV) ne renvoient pas de polylignes. Elle signale aussi qu'après modification des pièces/assemblages, les polylignes peuvent être limitées à la zone visible au moment où le dessin a été ouvert. La sonde ne force pas l'affichage des traits cachés, ne modifie pas le mode et n'appelle pas `ViewZoomtofit2` ; une liste vide ne prouverait donc pas l'absence d'arêtes ou de traits cachés.

Commande à exécuter sous Windows avec SolidWorks 2023 :

```powershell
py -3.11 .\tools\solidworks_probe.py ".\24-019-5298.SLDDRW" --include-view-lines --out "$env:TEMP\solidworks-probe-v3-lines.json"
```

Cette option vient d'être ajoutée et testée sur objets COM simulés ; elle n'a pas encore été exécutée sur le poste SolidWorks. Le nouveau rapport v3 devra être examiné avant toute conclusion à partir des traits pointillés. La sonde expose leur géométrie et leur style, mais ne transforme pas à elle seule un trait en preuve d'identité physique.

## Interprétation et limites

La correction COM a rétabli l'accès aux annotations, positions, entités et surfaces cylindriques. La comparaison persistante ne trouve aucune paire de faces partagées, mais la confirmation BE montre pourquoi `different_persistent_faces` ne suffit pas à écarter un doublon fonctionnel. Les empreintes `reference_fingerprint_sha256` se répètent pour des entités que `IsSamePersistentID` classe pourtant comme différentes ; elles ne sont pas discriminantes dans cette exécution et ne doivent servir ni d'identifiant ni de preuve.

Le cas de validation à conserver pour le futur rapprochement est donc :

1. reconnaître `RD19` et `RD4` comme deux cotations du même alésage, donc comme une redondance à signaler ;
2. ne pas fusionner `RD3` à cause de sa seule valeur `Ø 8.1`, puisque son axe extrait est distinct ;
3. garder `RD2` en coupe prudent tant que sa sémantique et son rattachement physique ne sont pas éclaircis.

La règle de détection doit s'appuyer sur un lien de caractéristique physique démontré ou validé, pas uniquement sur une valeur, une empreinte répétée ou un axe/rayon similaire. Les 32 tests automatisés actuels (16 règles déterministes et 16 cas de sonde simulés) passent ; ils ne remplacent ni l'exécution de l'option sur SolidWorks 2023 SP5.0 ni la validation d'ingénierie.
