# Pièce test 1 — code de fonctionnement et fichiers du run réussi

Consignation du **run Cotation 1 validé par l'utilisateur (« cotation parfaite »)**
sur la pièce test 1 : profilé **UPE 140** soudé, longueur de coupe **210 mm**,
trou **Ø30** dans l'âme, rainure **8 × 20** (largeur × entraxe des bouts).

- Version du code : branche PR #4, commit §107 (`7a5856f`) + cette consignation.
- Mode utilisé : **Cotation 1 = natif seul nettoyé** (§99) : AutoDimension
  SolidWorks sur toutes les vues, puis suppression des redondances/surcotations
  et des cotes de section du profilé, **aucun import Model Items**, seule
  exception reposée : la rainure (largeur + longueur, §105/§107).

## Résultat obtenu (voir `run/plan.PNG`)

| Vue | Cotes restantes |
|---|---|
| Face (mise en plan1) | 30 (bord→trou), 90 (haut→centre du trou), Ø30 |
| Coupe A-A | 4 (épaisseur d'âme) |
| Dessous (mise en plan4) | 210 (longueur de coupe), 140 (bord→rainure), 20 (longueur de rainure), 8 (largeur de rainure), 10 (position de rainure) |

L'analyse après pose signale encore : bulle « UPE 140 » absente (normale en
natif-seul, aucun outil de note) et profondeur Z de l'usinage du Ø30. Le point
« hors-tout 65 » a été **tranché (§108, décision utilisateur)** : 65 est la
largeur de la section du profilé, couverte par la désignation (§72) — pas de
cote, et l'analyseur ne réclame plus les encombrements de section quand un
profilé standard est détecté (seule la longueur de coupe reste exigée).

## Comment ça fonctionne (chaîne complète)

1. **Extraction** (`code/cotation_extraction.py`, mode exe
   `--alice-cotation-extract`) : lit le plan + la géométrie 3D du modèle
   (faces BRep via `code/solidworks_model_geometry.py` : cylindres, plans,
   cônes, tores, avec feature source — les faces du profilé sont marquées
   `is_from_profile_feature`, §102). Sortie : `run/extraction_cotation_src.json`.
2. **Plan de cotation** (`code/cotation_plan.py`, fonction
   `build_cotation_plan`) : calcule les cotes attendues (encombrements,
   positions des centres, rainure) et **écarte la section du profilé** (§72 :
   pas de cotes sur la section, désignation en bulle) en enregistrant ses
   valeurs dans `profile_section_dims` (§100) — positions des faces, centres
   et tangentes des congés, milieu de boîte, écarts et rayons (§103).
   Sortie : `run/plan_cotation.json`.
3. **Pose — mode natif-seul** (`code/cotation_pose.py`, `_natif_seul99`) :
   a. AutoDimension natif sur chaque vue (§88, journal `[spike autodim §88]`).
   b. Suppression §92 (`_cibles_suppression92`), toutes vues confondues :
      - règle 0 : cotes de **section de profilé** (linéaires par axe §104,
        rayons de congé §100), jamais une valeur gardée par le planner ;
      - règle 0b : **bords de trous** centre±rayon si le centre est couvert (§104) ;
      - règles 1-3 : encombrements/sommes/copies excédentaires (§92, garde
        somme §101) ;
      - règle 5' : **datum opposé** redondant supprimé, encombrement gardé (§107) ;
      - rayons de bout de rainure supprimés (§105).
      L'**axe local** de chaque cote native est lu via ses entités attachées
      (annotation `GetAttachedEntities3`, extrémités en coordonnées modèle —
      le `Type2` feuille ne distingue pas H/V sur SW2026, §104/§105) ;
      illisible → repli par valeur seule.
   c. **Rainure** (§105/§106/§107) : repose de la largeur 8 et de la longueur
      20 du planner (mini-plan borné, **sans import Model Items**), centres
      amorcés sur la position d'origine non posée, valeur relue après pose.
   d. Enregistrement + fermeture du plan par Alice.
4. **Analyse** (`code/analyze_drawing.py`) : relecture du plan coté,
   manquants/alertes affichés dans l'IHM et le bilan. Capture PNG via
   `code/export_png.py`. Sorties : `run/analyse_apres_pose.json`,
   `run/analyse_plan.json`, `run/bilan.txt`, `run/journal.txt`.

Le journal (`run/journal.txt`) est la trace complète : comptages spike par
vue, diagnostic « cotes natives lues / axes locaux lus / section écartée »,
chaque suppression, la pose rainure, l'enregistrement.

## Reproduction

1. MAJ via Alice (reconstruit `dist\Alice\Alice.exe` depuis la branche PR #4).
2. Ouvrir « pièce test 1.SLDDRW », **supprimer toutes les cotes** (plan à zéro).
3. Bouton **Cotation 1**. Vérifier dans le journal : aucune ligne
   « import §85 » en Cotation 1, ligne `[rainure §105]`, largeur 8 et
   longueur 20 posées en vue de dessous, 210/140/30 gardés, 180 supprimé.

## Contenu du dossier

- `code/` — les 9 modules runtime de la chaîne (copies figées au commit de
  consignation ; le code vivant reste à la racine du dépôt).
- `tests/` — les suites qui verrouillent le comportement (§92 suppression,
  §102 faces planes du profilé, §103 centres/tangentes + Diametric,
  §104 axes/bords, §105 entités attachées + rainure, §93 branchements).
- `run/` — les fichiers du run validé (noms d'origine entre parenthèses) :
  `journal.txt` (`pièce test 1_journal-8.txt`), `bilan.txt`
  (`bilan_dossier-11.txt`), `plan_cotation.json` (`pièce test 1_cotation-3.json`),
  `extraction_cotation_src.json` (`pièce test 1_cotation_src-2.json`),
  `analyse_apres_pose.json` (`pièce test 1_apres_pose-8.json`),
  `analyse_plan.json` (`pièce test 1-8.json`), `plan.PNG` (`pièce test 1-11.PNG`).
