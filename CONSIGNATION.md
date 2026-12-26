# CONSIGNATION DU CODE — IA-Solidworks (« Alice »)

Contrôles de plans industriels SolidWorks, 100 % locaux : extraction COM en
lecture seule → JSON → analyse déterministe (ISO / B-Rep / GD&T) → avis en
français, résumés par un LLM local (Ollama).

- **Date de consignation** : 2026-12-21
- **Branche** : `arena/905b3414-ia-solidworks` — **Pull Request #4** (ouverte vers `main`)
- **Commit de référence du code** : `48db0ac` (le présent fichier est ajouté juste après ; aucun code n'a changé entre les deux)
- **Journal d'adjudication détaillé** : `RAPPORT_ADJUDICATION_BATCH.md` (§1–§15)

Le code source complet et exécutable est constitué des fichiers du dépôt
inventoriés au §2, au commit de référence ci-dessus. Le présent fichier en
est la consignation : inventaire, architecture, catalogue de règles,
conventions, protocole de validation et empreintes SHA-256 d'intégrité (§10).

---

## 1. Pipeline

```
SolidWorks (Windows, COM lecture seule)
  └─ solidworks_extractor.py → solidworks_probe.py + solidworks_model_geometry.py
       └─ plan_*.json  (cotes, vues, annotations, GD&T, géométrie B-Rep du modèle)
            └─ analyze_drawing.analyze_drawing(data)   ← moteur de règles déterministe
                 └─ findings[{severity, rule, message}] (français)
                      └─ alice_app.py : GUI + résumé LLM local (Ollama qwen2.5)
```

Point d'entrée utilisateur : `alice_app.py` (enchaîne extraction puis analyse
puis résumé). L'analyseur seul se lance en CLI sur un JSON déjà extrait
(`analyze_drawing.py`, `main()`), ce qui rend la plupart des correctifs
« analyse uniquement » : aucun besoin de ré-extraire.

## 2. Inventaire des fichiers de code

| Fichier | Lignes | Rôle |
|---|---:|---|
| `alice_app.py` | 1147 | GUI bureau (v1, un plan à la fois) : lance l'extracteur `--include-model-geometry`, puis l'analyseur, puis Ollama (`qwen2.5:7b`/`3b`) pour un résumé en français, vouvoiement « tu ». Aucune donnée ne quitte le poste. |
| `cotation_plan.py` | 448 | Cotation automatique (fonctionnalité séparée de l'analyse) : calcule un plan de cotation (encombrements, diamètres, filetages, chanfreins, congés, positions) depuis le JSON d'extraction du probe — lecture seule, autonome (stdlib) ; bouton « Coter le plan » dans l'UI. Pose des cotes dans SolidWorks : phase suivante, en session COM. |
| `cotation_pose.py` | 1571 | Pose des cotes dans SolidWorks (phase 2 de la cotation) : connexion COM en écriture à l'instance ouverte, pose des cotes du plan dans les vues (ActivateView, pick EDGE/VERTEX, méthodes spécialisées avec valeur relue, ouverture du plan par Alice si fermé), enregistrement sur le plan lui-même (pas de copie) ; journal par cote, jamais fatal. Lancé en sous-processus (--alice-cotation-pose). |
| `cotation_extraction.py` | 611 | Extraction géométrie pour la cotation : Alice ouvre le plan fermé en lecture seule silencieuse puis le referme (réutilisé tel quel s'il est déjà ouvert ; rien d'enregistré) : réutilise `extract_model_geometry_evidence` de `solidworks_model_geometry` en import ; produit le JSON minimal consommé par `cotation_plan`. Contourne le garde-fou « plan fermé » du probe sans le modifier. |
| `solidworks_extractor.py` | 24 | CLI publique supportée de l'extracteur natif ; délègue à `solidworks_probe.main`. |
| `solidworks_probe.py` | 7 940 | Extracteur COM SolidWorks : cotes (valeurs, types, préfixes `<MOD-DIAM>`/`R`/`Ø`, parenthèses), entités attachées (empreintes `reference_fingerprint_sha256`, extrémités `start_mm`/`end_mm` quand disponibles), vues, annotations/notes, GD&T, traits d'axe et marques de centre (`null_return` = aucun), lignes de vue. `main()` L7839. |
| `solidworks_model_geometry.py` | 936 | Géométrie B-Rep du modèle (schéma **1.5.0**, L903) : faces cylindriques, planes, **coniques** (chanfreins, cônes de foret) et **toriques** (congés), filetages cosmétiques du modèle (sous-features `CosmeticThread`, désignation + `BlindDepth` + diamètre), bbox, profilés, soudé/multi-config. |
| `analyze_drawing.py` | 3 875 | **Moteur de règles** : `analyze_drawing(data)` L1663, CLI `main()` L3820. Voir §3.4 et §4. |
| `alice.spec` + `build_exe.bat` / `build_exe.ps1` | — | Packaging PyInstaller onedir → dossier `dist\Alice\` (`Alice.exe` + `_internal`, icône `alice.ico` générée depuis le logo) ; voir `PACKAGING_EXE.md`. Modes enfants gelés `--alice-extract` / `--alice-analyze`, CSV surchargeable à côté de l'exe. |
| `regles_matiere_traitement.csv` | 10 règles | Compatibilités matière/traitement **modifiables par l'utilisateur** (familles acier/inox/cuivre… × traitements incompatibles). |
| `iso2768_2_1989_classe_K.csv`, `modele_controle_iso2768_2_classe_K.csv` | — | Tables ISO 2768-2 classe K (tolérances géométriques générales). |
| `iso286_*.csv` | — | Tables ISO 286 (écarts fondamentaux, grades IT) pour les cotes tolérancées. |
| `plans_pdf/*.pdf` | 35 plans | Corpus de référence M-260061 (4100–4173, 5111 sans PDF). |
| `RAPPORT_ADJUDICATION_BATCH.md` | §1–§15 | Journal complet d'adjudication et de chaque lot de correctifs. |

## 3. Architecture par module

### 3.1 Extracteur (`solidworks_extractor.py` → `solidworks_probe.py`)
Ouverture **lecture seule** du plan et du modèle, jamais de sauvegarde.
Collecte par vue et par feuille : dimensions (`system_value` en mètres côté
COM, converti en mm par l'analyseur), type de cote, préfixe/suffixe affichés,
état parenthésé/référence, entités attachées avec empreinte physique
(`edge_curve_params` pour les arêtes) et extrémités modèle quand l'API les
rapporte ; annotations et notes (texte, désignations) ; GD&T (cadres,
datums, zones) ; traits d'axe et marques de centre de **toutes** les vues
(y compris vues de modèle, enregistrement minimal).

### 3.2 Géométrie modèle (`solidworks_model_geometry.py`)
- `_extract_brep_faces` → `(cylindres, plans, cônes, tores)` avec paramètres
  bruts, `face_box`, feature source. Les flags de surface sont tolérants
  (`_surf_flag` : propriété **ou** méthode `IsToroid`/`IsToroidal`/`IsTorus`…).
  Ordre réel `ConeParams` : `[origine, axe, rayon_référence(m), demi-angle(rad)]`.
- `_extract_model_cosmetic_threads` : traversal des sous-features
  `CosmeticThread` (`GetFirstSubFeature`/`GetNextSubFeature`,
  `CosmeticThreadFeatureData` : `ThreadCallout`, `Diameter`, `BlindDepth`).
- Profilés commerciaux (UPE/IPN…), corps soudés (`WeldmentFeature`,
  `CutListFolder`), multi-configurations, matériaux par configuration.

### 3.3 Format JSON d'entrée de l'analyseur
Clés principales : `dimensions[]`, `notes[]`, `gdt_evidence`,
`view_line_evidence[]` (par vue : `centerlines`/`center_marks`),
`model_geometry_evidence` (`bounding_box`, `cylindrical_faces`,
`planar_faces`, `conical_faces`, `toroidal_faces`,
`model_cosmetic_threads[]` {désignation, diamètre, `blind_depth_mm`},
`through_machining_features`, `profile_names`, `is_weldment`,
`materials_by_config`). **Règle de dormance** : les clés nouvelles absentes
des anciens JSON désactivent proprement les règles associées (le corpus
ancien reste analysable).

### 3.4 Moteur de règles (`analyze_drawing.py`)
Fonctions clés (ancres au commit de référence) :
`analyze_drawing` L1663 (orchestrateur) · `_check_overdimensioning_chains`
L681 (surcoté : passes empreintes / géométrie / hybride) ·
`_check_segment_chaining` L1001 (sous-coté par intervalles) ·
`_analyze_gtols_and_datums` L1342 · `_check_material_treatment_compatibility`
L93 (lit le CSV) · `_check_iso2768m_redundant_tolerances` L53 ·
`_dim_geom_segment(_checked)` L620/L666 · `_find_topological_chain` L528 ·
filetages : `_thread_nominal_mm` L364, `_is_cosmetic_thread_dim` L279 ·
cadre local : `_local_axis_labels` L581.

## 4. Catalogue des règles (38)

**Encombrement / cotes**
- `OVERDIMENSIONED_CHAIN` — chaîne fermée de cotes ≥2 membres partageant les mêmes points physiques (empreintes, coordonnées modèle, ou hybride localisé+entité) sommant à la cote totale : surcoté (error).
- `SEGMENT_CHAIN_UNDERCOTED` — intervalle déterminable non coté le long d'une chaîne (sous-coté).
- `BBOX_DIM_MISSING` — cote d'encombrement (bbox) absente sur un axe (message X/Y/Z uniquement).
- `BBOX_COVERED_BY_CHAIN` / `BBOX_POSSIBLE_SUM` — encombrement couvert par une somme topologique / somme possible (info/verification).
- `DUPLICATE_DIM` — même cote deux fois sur la même vue (références identiques, identité physique forte exigée).
- `DUPLICATE_DIM_ACROSS_VIEWS` — même cote (empreintes) ou même diamètre (cylindre unique) répété entre vues.
- `DIM_VALUE_MISMATCH` — valeur incohérente avec la géométrie.

**Cylindres, trous, filetages, profondeurs**
- `CYLINDER_DIAMETER_MISSING` — diamètre d'un cylindre non coté (un filetage est nommé par sa **désignation** : « cote du filetage M6 », jamais le Ø stocké).
- `HOLE_POSITION_MISSING` — position d'un trou non cotée sur un axe (par axe, indépendamment).
- `MACHINING_DEPTH_MISSING` — profondeur d'usinage/taraudage non cotée (foret ± fenêtre Q5, ou `BlindDepth` du modèle si la cote est portée par le filetage cosmétique).
- `THREAD_LENGTH_MISSING` — longueur de filetage extérieur non cotée (valeur modèle `BlindDepth` **ou** longueur de face acceptées).
- `SLOT_LENGTH_MISSING` — longueur de rainure non cotée.
- `LIKELY_ISO_TAP_DRILL` — diamètre de perçage probable de taraudage ISO (info).

**Chanfreins, congés, axes**
- `CHAMFER_DIMENSION_MISSING` — chanfrein non coté (patte axiale du cône, ou angle = demi-angle / supplémentaire, radians inclus).
- `FILLET_DIMENSION_MISSING` — congé non coté (seul un **rayon coté** couvre ; jamais « 2R »).
- `REVOLUTION_AXIS_LINE_MISSING` — trait d'axe absent sur une vue longitudinale d'une pièce de révolution (prouvée par segment longitudinal, ou par cote de longueur de filetage cosmétique).

**GD&T**
- `GTOL_MISSING_DIAMETER_ZONE` — zone de concentricité sans symbole Ø alors que la cote Ø n'est pas montrée sur la vue.
- `GTOL_INCOMPATIBLE_GEOMETRY` — cadre accroché à une géométrie incompatible (ex. concentricité sur face plane alors que la cible est un cylindre/cote diamétrale).
- `GTOL_MISSING_DATUM_DECLARATION`, `GTOL_MISSING_REQUIRED_DATUM`, `GTOL_POSITION_INCOMPLETE_DATUMS`, `GTOL_FORM_WITH_DATUM`, `DATUM_UNUSED` — datums manquants/inutilisés, position incomplète.
- Cas spécial : un cadre sur le cercle de perçage d'un taraudage = cible filetage (nommé par désignation), pas d'alerte Ø.

**Normes, matériaux**
- `ISO2768_NOTE_MISSING` — note de tolérance générale absente.
- `TOLERANCE_WIDER_THAN_ISO2768M` — tolérance plus large que l'ISO 2768-m (redondante/interdite).
- `MATERIAL_TREATMENT_INCOMPATIBLE` — traitement impossible pour la matière (règles du CSV utilisateur).

**Profilés, soudé, configurations**
- `PROFILE_NAME_MISSING` / `PROFILE_LENGTH_MISSING` — profilé commercial (UPE140, IPN…) non désigné / longueur non cotée (la désignation couvre la section).
- `WELDMENT_PART_DETECTED` (info) — pièce mécano-soudée : les règles pièce usinée passent en `warning`.
- `MULTI_CONFIGURATION_DRAWING` (info) — plan multi-configurations (déclassement analogue).
- `MODEL_GEOMETRY_MISSING` — géométrie modèle absente du JSON (extraction incomplète).

**Regroupements (info)**
- `COAXIAL_GROUPING_APPLIED`, `COPLANAR_GROUPING_APPLIED` — faces coaxiales/coplanaires regroupées (une seule cote couvre le groupe).

## 5. Conventions et décisions (validées par l'utilisateur)

1. **Cadre local unique** : sur les 3 axes, la plus grande dimension bbox = **X**, moyenne = **Y**, plus petite = **Z** (profondeur). Les messages de position/profondeur ne montrent que « X/Y/Z », jamais de valeurs manquantes.
2. **Surcoté** (définition formelle) : seules les cotes **réelles** comptent (une cote parenthésée est une référence, ignorée) ; surcoté = déterminable **mais** au moins une cote retirable. Chaîne = départ et retour au même point physique.
3. **Aucun mélange de cotes par la valeur** : les membres d'une chaîne partagent des points physiques (empreintes d'entités, coordonnées modèle, ou hybride : extrémité localisée constante + même entité dans la même vue). Jamais de jonction par égalité numérique.
4. **Détections inter-vues** : chaînes à coordonnées modèle globales (ferment entre vues) ; doublons même-vue et inter-vues ; diamètre répété entre vues attribué au cylindre **uniquement s'il n'existe qu'une face cylindrique** de ce diamètre (sinon ambiguïté → pas de signalement). Dédoublonnage par signature de boucle (nœuds) entre passes.
5. **Filetages par désignation uniquement** (« M6 », « G1/8 ») : jamais les valeurs Ø majeur/mineur/foret stockées dans les messages. Correspondance filetage↔face par le nominal de la désignation (le Ø stocké d'un filetage extérieur est le mineur).
6. **Profondeurs** : foret − fenêtre Q5 (±3,0), profondeur utile modèle (`BlindDepth`) si la cote est portée par l'entité filetage cosmétique ; les trous traversants de features sont exemptés.
7. **Non-régression prismatique** : tout correctif doit laisser la plaque prismatique de référence (pièce test 2-2) à **delta zéro** et le corpus à **18 = 18 findings, zéro delta**. Patchs présentés avant commit ; commits via `git commit -F <fichier>` (les messages avec « » cassent le shell).
8. **Matière/traitement** : règles dans `regles_matiere_traitement.csv`, modifiable par l'utilisateur ; grades distingués (S235+trempe impossible, C45+trempe OK, austénitiques trempe impossible, brunissage incompatible cuivres/inox, compatible acier…).
9. **Livraison `.exe`** : l'analyseur étant embarqué dans l'exe, un
   simple `git pull` ne met pas à jour le binaire — il faut un
   rebuild. **Voie normale : le bouton « Mettre à jour Alice »**
   (⚙ Paramètres ; le badge en bas à gauche signale les MAJ
   disponibles) — il enchaîne git pull + rebuild + copie + relance,
   sans PowerShell. **PowerShell (`cd …\IA-Solidworks ;
   git pull … ; .\build_exe.bat`) reste requis uniquement** quand le
   correctif touche le mécanisme de MAJ lui-même (bouton, script de
   copie/relance, format du packaging) — l'ancien exe ne peut alors
   pas toujours se remplacer lui-même — ou en cas d'échec du bouton
   (journal en erreur). À chaque livraison, préciser la voie
   (« via le bouton » ou « via PowerShell »). Rebuild inutile
   uniquement pour les changements de documentation seule.

## 6. Protocole de validation (portes qualité de chaque lot)

1. `py_compile` + `git diff --check`.
2. **Fixture synthétique 8 cas** attendus (BBOX manquant / sous-coté / boucle surcotée / propre, avec et sans cote de référence parenthésée) : 8/8.
3. **Corpus** : 18 pièces M-260061 (`Rapport-Alice-1/2`, 36 JSON) → **18 findings**, deltas nuls vs baseline. Baseline régénérable par `git show <sha>:analyze_drawing.py` copié à la racine du dépôt (important : les modules hors racine cassent les chemins CSV relatifs).
4. **Plaque prismatique 2-2** : delta zéro sortie vs sortie.
5. **Sanity reversals** : retirer la cote incriminée du JSON réel → le finding doit disparaître (et réapparaître sans le retrait).
6. Retour Windows réel à chaque lot touchant l'extracteur (les payloads COM réels diffèrent des simulations : ordre `ConeParams`, flags tore propriété/méthode, `null_return`…).

## 7. Historique (jalons)

162 commits sur l'historique de la branche ; la consolidation d'adjudication
est détaillée dans `RAPPORT_ADJUDICATION_BATCH.md` :
§1–§5 corpus M-260061 (29 → 9 findings, décisions Q1–Q5) · §6 format X/Y/Z ·
§7 phase graphe (chaînes topologiques seules) · §8 notes ·
§9 pièce test 2-4 axe analyseur (Ø15→Y+Z, nominal M4, GTol cylindre) ·
§10 lot probe 2-4 (cônes/tores, filetages modèle, traits d'axe) ·
§11 retour Windows 2-4 (désignation M6, tore robuste, `null_return`) ·
§12 pièce 2-5 (profondeur M4 via `BlindDepth`, Ø de concentricité avec sa cote, rayon R1 démasqué) ·
§13 pièce 2-6 vue de dessus (appel chanfrein Ø×45° en radians, trait d'axe vue 2) ·
§14 pièce UPE140 (chaîne hybride 30+180=210, doublons même vue Ø30/50) ·
§15 surcotations inter-vues (coordonnées globales, Ø répété en coupe).
Validation utilisateur confirmée à chaque pièce (« tout fonctionne », 2026-12-21).
Packaging exe : `Alice.exe` PyInstaller (icône logo, modes enfants gelés,
CSV embarqué + surchargeable à côté de l'exe) — build en 1 clic sur le PC
Windows via `build_exe.bat` (voir `PACKAGING_EXE.md`).

## 8. Utilisation (Windows)

```powershell
cd "C:\Users\flavien.saillard\Documents\IA-Solidworks"
git pull origin arena/905b3414-ia-solidworks
py -3.11 alice_app.py            # extraction + analyse + résumé, en un clic
```

Correctifs « analyse uniquement » : `git pull` suffit, **aucune ré-extraction**.

## 9. Limites connues

- Attribution d'un Ø répété impossible si plusieurs faces cylindriques partagent le diamètre (deux portées Ø70 de révolution, deux trous Ø5,5) : veto, pas de signalement.
- L'identité d'un segment d'axe de centre entre vues n'est pas fiable dans les données (empreinte de sketch non instanciée) : les chaînes hybrides inter-vues exigent des extrémités localisées ou des empreintes d'arêtes partagées.
- Les anciennes extractions réutilisent des empreintes entre entités distinctes (trous en motif) : les règles à empreintes exigent une identité physique forte (extrémités localisées ou face cylindrique adjacente) pour ne pas créer de faux doublons.
- `solidworks_probe.py` ne peut être validé que sur le poste Windows de l'utilisateur (COM SolidWorks réel).

## 10. Manifeste d'intégrité (SHA-256 au commit `48db0ac`)

| Fichier | SHA-256 |
|---|---|
| `analyze_drawing.py` | `013e5a3273abb18283ec316c159c7888c5a379f51c5c5d06e17a1680f1a2352d` |
| `solidworks_probe.py` | `d90086cfb97e9a2d383b26067c713c1a6a4b67b4a8ce6e6f47bf035b0ae512fe` |
| `solidworks_model_geometry.py` | `1c3c1fc8bb5d0a9c8c6950a19d3825e4253f450ed48cac22fb66fad0c5ff9c2c` |
| `solidworks_extractor.py` | `6d854ef3af80e535c9a914adba8186fe544c79de1bf53cc88a7196cd221ba9c1` |
| `alice_app.py` | `0eb825a3f2f3bc5aa91db72e9dd8d26aa74e524edb15665532f2ded060d566f3` |
| `cotation_plan.py` | `7186bc6c969a5c7b363e6f6a6e888368f0f7ff989dce3cf565aed876d5e9e20b` |
| `cotation_pose.py` | `4291290d84a5172a9ff30728106d85f8850dc04afa8989e7f06e502848ef0d1f` |
| `cotation_extraction.py` | `eb410cfebda731ea93339feb1b99ad5ef3112d04178ccde45a96370773cbc131` |
| `regles_matiere_traitement.csv` | `fec47cea142d0fab60d250a34255a5b21796f89aa3079cc69782b7027cbec7f4` |
| `alice.spec` | `ca9a9cdd8d6d2761a60ae3e7db4a52415e21096aeccf52fbf44069b2dd52f754` |
| `RAPPORT_ADJUDICATION_BATCH.md` | `7fdfe3eefb80ba3a058d6ee5c4faa6c0e6532f672e747c1bd48695daeb17419d` |

Vérification : `git show 48db0ac:<fichier> | sha256sum` — ou `git checkout 48db0ac`
pour restaurer l'intégralité du code consigné.
