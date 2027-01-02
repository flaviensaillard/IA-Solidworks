# Familles de cotation

Une ligne par famille. Une famille sans plans de référence est une famille **non
protégée** : la colonne vide doit sauter aux yeux.

| Famille | État | Plans de référence | Dernière vérification | Protégée |
|---|---|---|---|---|
| Tournage | en cours | pièce test 2 (`tests/golden/piece-test-2_entree.json`) | 2026-12-21 (6/6 identiques) | oui |
| Fraisage | pas commencé | — | — | non |
| Tôlerie | pas commencé | — | — | non |
| Mécano-soudure | pas commencé | — | — | non |

## Reconnaissance d'une pièce (arbre de création, règles utilisateur)

| Famille | Critère |
|---|---|
| Tournage | première fonction = révolution |
| Prismatique (fraisage) | première fonction = extrusion |
| Tôlerie | première fonction = tôlerie, ou fonction « convertir en tôlerie » présente dans l'arbre |
| Mécano-soudure | première fonction = construction soudée |

Critères consignés le 21/12/2026, pas encore câblés dans le code.

## Règle d'ajout d'une famille

1. Rassembler 2 ou 3 plans représentatifs de la famille.
2. Enregistrer le résultat de l'analyse de chacun dans `tests/golden/`.
3. Isoler la logique de la famille dans son propre module : aucun réglage
   partagé modifié pour la faire marcher.
4. Lancer la vérification complète : les familles existantes doivent rester
   identiques.
5. Remplir la ligne de ce tableau.
6. Mettre `ETAT.md` à jour.

Tant que l'étape 2 n'est pas faite, la famille n'est pas protégée — et elle le
restera tant que la ligne du tableau est vide.
