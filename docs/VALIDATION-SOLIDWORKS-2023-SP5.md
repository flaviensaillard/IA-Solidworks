# Validation de la sonde — SolidWorks 2023 SP5.0

**État : extraction native des entités réussie ; identification de la caractéristique physique encore incertaine.**

**Essais :** 20 décembre 2026, plan `24-019-5298.SLDDRW` et pièce référencée `24-019-5298.SLDPRT`.

## Autorisation et traçabilité

L'utilisateur, technicien de bureau d'études et chargé du développement du projet, déclare disposer des autorisations nécessaires et donne son accord explicite pour analyser les fichiers fournis et consigner les résultats avec le projet.

- Version SolidWorks rapportée par l'API : `31.5.0` ; la cible du poste est SolidWorks 2023 SP5.0.
- Les deux rapports indiquent `read_only: true`, `opened_by_probe: true` et `opened_readonly_by_probe: true`.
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

Les coordonnées de cylindre sont des éléments de comparaison géométrique, pas un identifiant de fonction. `RD3` a un axe distinct de `RD19`/`RD4`. `RD19` et `RD4`, en revanche, ont le même axe extrait et le même rayon, mais SolidWorks les rapporte comme deux faces persistantes différentes. Elles forment **un candidat à vérifier** : elles peuvent correspondre à une même caractéristique représentée par plusieurs faces, ou à des faces distinctes coaxiales. Le rapport ne fournit ni l'étendue des faces ni leur feature propriétaire.

`RD2` en coupe a également un axe distinct et deux arêtes attachées donnant des candidats cylindriques au même axe. C'est une association d'une annotation, pas une preuve de deux caractéristiques différentes.

## Interprétation et limites

La correction COM a rétabli l'accès aux annotations, positions, entités et surfaces cylindriques. La comparaison persistante ne trouve toutefois aucune paire de faces partagées. Cela signifie qu'aucun doublon n'est **confirmé** par la sonde. Cela ne prouve pas que toutes les caractéristiques sont différentes : `different_persistent_faces` n'est pas une preuve de caractéristiques fonctionnelles distinctes.

Les empreintes `reference_fingerprint_sha256` du JSON se répètent pour plusieurs entités que `IsSamePersistentID` classe pourtant comme différentes. Elles ne sont donc pas discriminantes dans cette exécution et ne doivent servir ni d'identifiant ni de preuve. Seul le résultat `IsSamePersistentID`, dans le même modèle/configuration, est utilisé pour le statut de face partagée.

**Prochaine vérification BE :** contrôler dans SolidWorks si `RD19` et `RD4` pointent bien vers le même trou physique. Si oui, noter que la face persistante n'est pas commune ; il faudra enrichir le digest (par exemple étendue/topologie de face ou feature propriétaire) avant d'automatiser ce rapprochement. La répétition de `8.1` à elle seule ne suffit pas.

Les 26 tests automatisés actuels (16 règles déterministes et 10 cas de sonde simulés) passent. Ils ne remplacent pas la validation d'ingénierie de la caractéristique physique.
