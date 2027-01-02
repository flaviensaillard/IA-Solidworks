# REPRISE — consignation du 21/12/2026 (pause du soir, reprise demain)

> **À lire en premier demain.** Ce fichier est l'état consolidé au
> moment de la pause. Le détail historique (chaque terrain, chaque
> hypothèse réfutée) reste dans `ETAT.md` (journal par sections
> numérotées §164 → §275) et `RAPPORT_ADJUDICATION_BATCH.md`.
> L'architecture de la face « analyse de plans » est dans
> `CONSIGNATION.md`.

## 0. Où on en est, en 30 secondes

- **Branche** : `arena/905b3414-ia-solidworks` — **PR #4 ouverte**
  vers `main` (ne pas la fermer sans consigne).
- **HEAD poussé** : `c9e8422` = **§275** (code `dimxpert.py` +
  rejeu AR64/AR65 + docs). **Aucun code en attente** : le dépôt
  compilé, c'est bien le §275 qui est dessus.
- **Suite de tests (6 fichiers) verte** au HEAD, vérifiée le
  21/12/2026 avant cette consignation :
  `test_alice_guard.py`, `test_feature_tree134.py`,
  `test_pose108.py`, `test_pose82.py`, `test_dimxpert164.py`
  (AR40→AR65, S1→S14), `run_regression.py` (golden test 2 : 6/6
  identiques).
- **Prochaine action (demain)** : **terrain test 5 (§275)** —
  lancer le run normal sur la pièce tôlerie et **coller le journal
  complet** (pas seulement des images). Protocole et arbre de
  décision au §7 ci-dessous.
- **Non suivis laissés tels quels** (ne pas `git add -A` aveugle) :
  `?? Cotation-1/` et `?? "Cotation-2/avis_alice_pièce.txt"`.

## 1. Objectif et procédure en vigueur (§251)

Objectif inchangé : **coter identiquement à DimXpert**, par une
procédure réimplémentée maison (mode normal : **zéro API de
l'add-in DimXpert** ; seuls les appels SolidWorks officiels
documentés sont utilisés — imports d'annotations du modèle,
créations de cotes vérifiées par valeur relue).

Procédure généralisée (§251, validée pièce par pièce) :

1. **Importer uniquement les cotes marquées** du modèle
   (`InsertModelAnnotations3`, par vue sur dessin vierge §265,
   puis toutes-vues).
2. **En coupe** : ne garder que l'intérieur des éléments
   **visibles dans cette coupe** (plusieurs coupes possibles ;
   la coupe visible prime §254).
3. **Hors coupe** : supprimer les intérieurs (taraudages/profondeurs
   internes invisibles), garder l'extérieur en vue principale.
4. **Chanfreins** : les importés sont écartés (§250) et remplacés
   par des **créés type10 jambe×angle** (§251/§271).

Garde-fous permanents : valeur relue exigée ±tolérance sinon la
cote créée est supprimée (revérifiée) ; si une cote fausse est
insupprimable → `PoseAbort`, run arrêté ; mort COM = arrêt net au
RPC seul (§§194-196).

## 2. État par pièce

### Pièce test 2 — ✅ VALIDÉE terrain (13/13) — ne pas casser

- Conforme §254 (coupe visible prime), **reconfirmée au terrain
  §265** (« c'est bon »). Rejeu de verrouillage : **AR48** (+AR49
  pour §255). Le golden de non-régression (`tests/golden/`,
  `run_regression.py` 6/6) couvre la face analyse de cette pièce.
- **Règle de méthode permanente** (post-§254, ta consigne) :
  avant tout changement du nettoyage/garde des cotes, **rejouer
  fonctionnellement les scénarios déjà validés** — « le but, c'est
  de faire progresser Alice, pas de casser ce qui fonctionne ».

### Pièce test 3 — prismatique (1re fonction extrusion) — ✅ VALIDÉE terrain (18/18)

- §270 : 17/17 importées conformes à ta référence, mais le
  chanfrein créé type10 « 10 × 45° » manquait en silence (specs
  émis uniquement depuis les faces **coniques** ; un chanfrein
  prismatique crée des faces planes).
- §271 : spec chanfrein plan émis depuis les faits arbre
  (`_specs_chanfrein_plan`) + pose native
  `AddSpecificDimension(10)` sur l'arête diagonale
  (`try_planar_chamfer`). **Terrain §271 validé par toi**
  (« c'est bon pour moi ») : type10 posée en plan1, **18/18**,
  plan enregistré. L'écart de la post-analyse de référence
  (17 cotes sans type10 énuméré) est clos en pratique : la
  type10 créée recoupe ton « 10 x 45° » visuel.

### Pièce test 4 — révolution complexe — 🔧 REPRISE §302 (stand-by levé) — 27/31

- Stand-by §269 **levé par ta consigne §302** (« on leve les
  stand by »). Voie reprise : `ShowNamedView2` sur le modèle
  ouvert avant `CreateDrawViewFromModelView3` (§302B) — la
  création ne rend que si la vue nommée est affichée dans le
  modèle (patron documenté swforge). Historique du stand-by :
  §269 (« on va passer à un autre plan, on met en stand by pour
  le moment ce plan »).
- Ce qui marche : callouts officiels importés (§257, G1/4
  « nickel »), 27/31.
- Ce qui manque toujours, **en plan5 uniquement** : l'angle
  `D1@Esquisse8` **20°** et les positions des centres
  `Esquisse6/Esquisse8/Esquisse10` — présentes dans ton plan9
  importé manuellement (14 cotes), jamais rendues par
  `InsertModelAnnotations3` dans une vue existante, sous les
  8 formes essayées §§261-267 (toutes réfutées, voir §6).
- Blocage §268E/§269E : `CreateDrawViewFromModelView3` retourne
  **None en silence** (aucune erreur, 4 enveloppes sondées,
  3 orientations, test 4 **et** test 3) → le mécanisme « vue
  temporaire + `AttachAnnotation(2)` » n'a jamais pu dérouler.

### Pièce test 5 — tôlerie (1re fonction « Tôle de base pliée ») — 🔧 REPRISE §302 (stand-by levé), 26/28, terrain à refaire

Référence : ton plan copie = **23 cotes** (plan1 : 7, plan2 : 12,
plan6 : 2 type10 ajoutées à ta main — **5 × 45° et 1 × 45°** en
VUE B —, plan7 : 2). Chez Alice les vues se nomment plan1…plan4 ;
**plan4 chez Alice = ta VUE B** (vue auxiliaire faite depuis
plan1). Règle de référence : **cotes identiques → référentiel
Alice** ; exceptions et état :

| Sujet | État |
|---|---|
| Angle de pli **90°** (`D4@Pli d'arête1`) | ✅ écarté (ta directive : défaut tôlerie). Validé terrain §272 |
| Import des marquées (épaisseur 3, R3, Ø10, angles 140°/10°, R5/R1…) | ✅ rendues par vue (§265/§267C) |
| **Rayon de pli R3 en plan1** | 🔧 §275 : recréation sur l'arc de la **même vue** plan1 (`_recree_rayon_pli275`) car le leader importé « ne désigne rien ». Ta clarification §274 : la copie plan1 fait partie du même lot que les R3 de plan2 → suppression pure acceptable **si** un rayon de pli est bien désigné en plan1. (La migration §274 vers plan2 avait marché techniquement mais est supersédée par ta consigne.) |
| **Chanfreins 5 × 45° et 1 × 45° en plan4 (VUE B)** | 🔧 **le point ouvert principal.** Toujours absents aux terrains §§272-274. Depuis §274 tu as changé de méthode : plus de feature `Chamfer`, mais **3× `BreakCorner`** (`Coin-brisé1/2/3`) dans l'arbre modèle. Le code §275 doit émettre les specs depuis ces coins-brisés et poser les type10 en plan4 |

Historique des runs test 5 (détail dans `ETAT.md` §§272-275) :

- **Run 1 (§271)** : 24/25 — pli 90° gardé à tort (corrigé §272),
  5 × 45° non posée (mauvais segment plan4 : système lu 9,192 mm).
- **Run 2 (§272)** : 22/23 — pli 90° ✓ écarté ; specs coin-brisé
  **non émis** (jambe illisible) et jambe `D1@Coin-brisé2` écartée
  à tort (corrigé par le gate §273) ; candidat plan4 (6,5 mm
  feuille, 50°) → système 9,192 mm ≠ 5.
- **Run 3 (§274)** : 22/25 — migration R3 réussie ; **trois specs
  fantômes « chanfrein plan 1000 × 45° »** (bug §275, voir
  ci-dessous) ; aucun chanfrein posé. Diagnostics précieux :
  **les vues sont à l'échelle 1:2** (longueur feuille = longueur
  vue / 2 partout) et **aucun segment de 7,07 mm (diag du 5 × 45°)
  ni 1,414 mm (diag du 1 × 45°) dans aucun diag de récolte** —
  l'arête diagonale n'est visiblement **pas récoltée en
  « lignes »** (les récoltes journalisent « 1 silhouette(s) sans
  courbe » par vue : piste ouverte, voir §7).

Correctifs §275 (déjà poussés, à éprouver demain) :

1. **Repli « paramètres `*_mm` » retiré** : il lisait une clé
   parasite de la boucle générique de définitions (valeur au
   ×1000 → jambe 1000 mm). La jambe coin-brisé se lit désormais
   **uniquement dans les sous-features esquisse** (§273), plus
   **garde anti-incohérence** : jambe > 200 mm ignorée au schéma
   avec note (« jambe incohérente … ignorée (§275) »).
2. **Prédicat candidat simplifié** : longueur **vue** seule
   (`_cand_chamfrein_plan274(lgvue, largeurs)`, tolérance
   max(0,5 mm, 6 %)) — le ratio feuille/modèle §274 est abandonné
   (réfuté par les vues 1:2 : il rejetait tout).
3. **R3 de pli recréé en plan1** (`_recree_rayon_pli275`) :
   création sur un arc de rayon égal dans la même vue, copie
   importée supprimée **seulement après** création vérifiée,
   rollback (copie gardée) sinon.

## 3. Ce que contient le code au HEAD `c9e8422` (§275)

- `dimxpert.py` — moteur de cotation automatique (mode normal) :
  - `_import_modele_247` : imports par vue sur dessin vierge
    (C `hidden=True` d'abord puis A, §267), toutes-vues, puis
    nettoyage §§248-255 (§248 anti-doublons/coupe ; §252 vue non
    vérifiable gardée ; §253 enlèvements en coupe ; §254 coupe
    visible prime ; §255 vue d'attache d'esquisse §255/Q1/Q2/Q4) ;
    §257 callouts officiels importés ; §259 angles gardés rendus
    visibles/repositionnés ; §260 doublon de position toléré
    (ta réponse « les deux »).
  - Tôlerie §272 : `_pli90_272` (angle 90° sur feature de
    pli/tôlerie écarté), faits arbre `break_corners`.
  - Chanfreins créés : conique `try_native_chamfer`, plan
    `try_planar_chamfer` (specs `_specs_chanfrein_plan` depuis
    `faits["chamfers"]` + `break_corners` non couverts ; garde
    jambe > 200 mm §275), diagnostic candidats par vue.
  - R3 de pli §275 : `_recree_rayon_pli275` (a remplacé
    `_migre_rayon_pli274`, supprimée).
  - Repli création maison (RD) **uniquement si l'import est vide**
    (§247).
- `exploration_auto` / mode EXP (`POSE_TOUT`) : **séparé du mode
  normal**, sert à sonder les appels SolidWorks (« tout essayer,
  tri manuel » §§222-229). Ne jamais le réintroduire dans le
  normal.
- Face « analyse de plans » (autre fonctionnalité, inchangée par
  §§271-275) : `alice_app.py` (UI + modes `--alice-dimxpert`,
  `--alice-postanalyse`, case EXP…), `alice_guard.py` (texte LLM
  validé contre le rapport déterministe), `analyze_drawing.py`,
  `solidworks_probe.py` / `solidworks_model_geometry.py`
  (extraction COM lecture seule). Détail : `CONSIGNATION.md`.

Reconnaissance des familles par l'arbre de création (tes règles) :
tournage = 1re fonction révolution ; prismatique = extrusion ;
tôlerie = « Tôle de base pliée » ou fonction « Convertir en
tôlerie » ; mécano-soudure = construction soudée.

## 4. Directives utilisateur en vigueur — à ne pas rediscuter

- Coter **identiquement à DimXpert** ; zéro API add-in en normal.
- **Pas de doublons entre les vues** ; en coupe uniquement ce qui
  est à l'intérieur **et visible dans cette coupe** ; rien d'autre.
- Enlèvement de matière **systématiquement en coupe** (profondeur).
- Une esquisse = une seule vue d'attache ; intérieur invisible
  partout mais présent en vue non récoltée → gardé là.
- Chanfreins : **créés type10 jambe×angle, jamais importés** ;
  jamais de Ø en bout de chanfrein.
- Angles : **ne pas créer manuellement de 349°** (Q5 clos — le
  « 349.07 » des journaux EXP = 20° en convention brute).
- EXP uniquement : « je les veux toutes, sur toutes les vues »,
  zéro repli en texte figé imposé.
- Tôlerie : **angles de pli 90° retirés** (défaut) ; cotes
  identiques aux deux plans → **référentiel Alice** ; un rayon de
  pliage bien désigné en **plan1** (arc de la même vue).
- Méthode : exploiter le journal (normal/EXP/post-analyse)
  comme preuve ; **rejeu fonctionnel des pièces validées avant
  tout changement du nettoyage** (test 2 d'abord).

## 5. Voies mortes — ne pas retenter (toutes réfutées au terrain)

- Patrons de callouts fabriqués à la main (§256, « pas concluant
  du tout ») → remplacés par l'import officiel §257.
- Imports par vue **après** les toutes-vues (§§261-264), variante
  `UsePlacementInSketch=True` après A → 0 annotation.
- Hypothèse « esquisses cachées » (`hidden=True` en premier =
  même ensemble que A, §267) ; sonde Types=8 par vue = 0.
- Extraction arbre complète des angles d'esquisse marquées :
  vide au terrain alors que l'import UI les rend (test 4).
- `CreateDrawViewFromModelView3` : None silencieux ×3 orientations
  ×2 pièces (§§268E-269E) — refus interne SolidWorks, pas une
  erreur d'enveloppe.
- Repli paramètres générique `*_mm` pour la jambe coin-brisé
  (§273) : lit du ×1000 parasite (§274) → retiré §275.
- Prédicat candidat chanfrein par ratio feuille/modèle (§274) :
  vues test 5 à 1:2 → tout rejeté → abandonné §275.
- Appels morts de longue date : `AddHoleCallout2` en batch (clic
  OK requis), `AddAngularRunningDim` None,
  `InsertModelDimensions`/`InsertBaseDim` None, AutoDimension
  absent, `DimXpertManager`/`GetAddInObject('DimXpert')` → None.

## 6. Demain — protocole terrain test 5 (dans l'ordre)

1. Lancer le **run normal** (§275, HEAD `c9e8422` ou plus récent)
   sur la pièce tôlerie retravaillée (3× `BreakCorner`).
2. **Coller le journal complet** dans la conversation (les images
   seules ne suffisent pas : les diagnostics de candidats sont au
   journal). Image zoomée de plan4 bienvenue en complément.
3. Vérifier dans le journal, dans l'ordre :
   - **Schéma** : aucun « 1000 » ; specs coin-brisé émis avec des
     jambes plausibles (5 et 1 attendus) **ou** note « sans
     distance exploitable / jambe incohérente ignorée (§275) ».
   - **R3** : ligne « §275 rayon de pli R3 recréé sur l'arc dans
     « Vue de mise en plan1 » … copie importée supprimée=True ».
     Si « copie gardée » : la ligne donne les refus (aucun arc du
     rayon dans la vue ? création None ?).
   - **§248** : pli 90° écarté ✓ (déjà validé §272) ; jambes
     coin-brisé écartées **seulement si** un spec a été émis.
   - **Chanfreins** : diagnostic candidats par vue (longueur vue,
     longueur feuille, angle°) — chercher ~**7,07 mm** (5 × 45°)
     et ~**1,414 mm** (1 × 45°) en plan4 ; « chanfrein plan natif
     posé » ×2 en plan4 = succès.
   - **Bilan** : nombre final jugé sur journal + image (le modèle
     ayant changé depuis la référence d'origine, pas de total
     figé à l'avance) ; critères visuels : pas de 90° de pli,
     R3 désigné sur l'arc en plan1, deux type10 en plan4, **aucune
     cote fausse conservée**.
4. Arbre de décision selon le journal (à trancher sur preuves,
   pas de code en dur) :
   - Jambe toujours illisible (`sans distance exploitable`) →
     prochaine voie : sonder l'interface dirigée de la feature
     `BreakCorner` (données de définition) plutôt que les
     sous-features esquisse.
   - Diagonale toujours absente des « lignes » récoltées →
     changer de voie de sélection : entités modèle projetées /
     décodage des « silhouettes sans courbe » de la récolte.
   - Candidat présent mais pose refusée → lire les valeurs
     système relues au journal (« système=… ») avant tout seuil.
   - R3 : si aucun arc de rayon 3 récolté en plan1, élargir la
     récolte d'arcs de cette vue avant de conclure.

## 7. Reprise éventuelle test 4 (condition, pas avant)

Le seul verrou restant est la création de vue
(`CreateDrawViewFromModelView3` = None). Reprise uniquement si
une enveloppe/méthode rend effectivement une vue (à prouver au
journal EXP d'abord), ou autre voie permettant de faire rendre
les marquées Esquisse6/8/10 dans une vue neuve comme le fait
l'UI (plan9 manuel). En attendant : test 4 figé à 27/31.

## 8. Vérification & git — les réflexes

- Rejouer avant/après chaque section :
  `for t in tests/test_*.py tests/run_regression.py; do python3 $t; done`
  (6 fichiers, sans SolidWorks). AR48 = verrou test 2 ;
  AR61-AR65 = chanfreins plans/tôlerie ; S14 = §268E (mock).
- Numérotation des sections continue (§276 = consignation de la
  reprise, docs seuls). Chaque section : code + rejeu + ETAT +
  RAPPORT + commit poussé + commentaire PR #4.
- Avant commit : `git diff --stat` ; **jamais `git add -A`**
  aveugle (les deux non suivis `Cotation-*` restent hors dépôt
  tant qu'on n'en décide pas autrement).
- Les éditions de code se font par ancres uniques assertées :
  toute exception dans un script de patch avant écriture =
  fichier inchangé (cas §275, 1er essai avorté proprement).

## 9. Ajout §277 (lendemain de la pause — avant reprise des terrains)

À la demande de l'utilisateur, deux fonctions Alice ajoutées
(code §277, rejeu AR68/AR69, suite verte) :

1. **Bouton « Exporter PDF + DXF + STEP »** (pied de fenêtre,
   actif dès qu'un plan/dossier est sélectionné) : exporte le
   plan sélectionné — ou chaque plan du dossier — en PDF et DXF
   depuis le plan, STEP depuis le modèle référencé ; fichiers
   déposés **à côté du plan(x)** ; journal détaillé à l'écran
   (`Bilan … pdf=OK dxf=OK step=OK`) et dans
   `raw_json/<plan>_export_journal.txt`. Aussi lançable en CLI :
   `dimxpert.py <plan|dossier> --export`.
2. **Case « Effacer toutes les cotes existantes avant la
   cotation »** (ligne d'options) : quand elle est cochée, la
   cotation commence par enlever **toutes les cotes déjà
   présentes** sur le plan (journal « §277 purge terminée :
   X/Y supprimée(s) ») — plus besoin de rouvrir le plan et de
   tout supprimer à la main entre deux essais. Décochée :
   comportement inchangé. En lot (dossier), purge plan par plan.

**Terrain à refaire avec §275** : tester ces deux fonctions en
même temps que le run test 5 (export d'un plan, puis cotation
avec purge cochée sur un plan déjà coté). Le prochain numéro de
section sera §278.

## 10. Terrain §277 (§278 : correctif export, purge à prouver sur plan déjà coté)

Journaux utilisateur reçus :

- **Export (pièce test 2) : ÉCHEC marshalling** — l'enveloppe
  typée refuse les `VARIANT` byref (« int() argument ... not
  'VARIANT' ») et `ExportData=""` donne un type mismatch en
  STEP. Ouverture du plan et modèle référencé trouvés OK.
  **§278** : `_sauve_export277` réécrite en matrice de voies
  (typée+entiers simples comme le `Save3` prouvé, données PDF
  typées pour la voie typée ; dynamique+byref ; replis sans
  données), chaque voie étiquetée au journal, succès = fichier
  produit. Rejeu AR70, suite verte.
- **Purge (pièce test 3) : journalisée, rien à enlever** — la
  copie lancée était vierge (« 0 cote(s) existante(s) ») ; la
  cotation a fini **18/18** et le plan a été enregistré : le
  fichier `pièce test 3.SLDDRW` contient désormais 18 cotes.
  **Prochain terrain purge** : relancer la cotation de la pièce
  test 3 avec la case cochée — attendu « §277 purge terminée :
  18/18 supprimée(s), 0 restante(s) » puis cotation 18/18.
- **Terrain à refaire** : (a) export pièce test 2 — bilan
  `pdf=OK dxf=OK step=OK` ou détail des voies au journal ;
  (b) purge pièce test 3 ci-dessus ; (c) terrain test 5 §275
  (inchangé). Prochain numéro de section : §279.

## 11. Terrain §278 (§279 : signatures officielles, STEP actif, purge multi-enveloppes)

- **Export (2e essai pièce test 2)** : toutes les voies
  `SaveAs2` à 6 arguments en « Le type ne correspond pas ».
  **Cause trouvée dans la doc officielle** : `SaveAs2` a **8
  paramètres** (texte de préfixe/suffixe + booléen entre
  ExportData et Errors) ; `SaveAs` en a 6 avec ExportData ;
  `SaveAs3` ajoute les options avancées. **§279** réécrit les
  voies : `SaveAs` d'abord (typé+entiers / dynamique+byref,
  données PDF de l'enveloppe), puis `SaveAs2` 8 arguments, puis
  `SaveAs3` ; le modèle est **activé** (`ActivateDoc3`, exigé
  par la doc pour le STEP) avant export, résultat au journal.
- **Purge (pièce test 3, 2e journal)** : toujours « 0 cote »,
  cotation 18/18 enregistrée. Deux lectures possibles : copie
  vierge relancée, ou enveloppe d'énumération muette (§175).
  **§279** : la purge collecte et recompte sur la **meilleure
  enveloppe par vue** et affiche le détail par vue au journal
  (« (Vue de mise en plan1=N, …) »). Si le fichier relancé
  contient ses 18 cotes, le détail le prouvera ; s'il est à 0
  partout sur les 3 enveloppes, la copie était vierge.
- **Terrain à refaire** : (a) export pièce test 2 ; (b) purge
  pièce test 3 sur le fichier sauvé (case cochée) ; (c) test 5
  §275. Prochain numéro de section : §280.

## 12. Terrain §279 VALIDÉ (§280 : activation STEP corrigée) — retour au test 5 §275

- **Export §277 : VALIDÉ terrain sur les 5 pièces** (test 1 à 5,
  en une passe dossier) — PDF, DXF et STEP OK partout via la
  première voie (`SaveAs typé+entiers`), fichiers déposés à côté
  des plans, bilans `pdf=OK, dxf=OK, step=OK`.
- **Purge §277 : VALIDÉE terrain sur la pièce test 3** —
  « 18 cote(s) existante(s)… (plan1=11, plan3=6, coupe A-A=1) »,
  « 18/18 supprimée(s), 0 restante(s) (re-scan) », puis cotation
  repartie de vierge et terminée **18/18**. Les « 0 cote » des
  runs §277-278 étaient des copies vierges relancées.
- **§280** : l'activation du modèle avant STEP (« Paramètre non
  facultatif » au terrain : `ActivateDoc3` exige 4 paramètres,
  nous n'en passions que 3 — le STEP passait quand même) passe
  par `_active_doc277` (typé+entiers puis dynamique+byref,
  best-effort journalisé). Rejeu AR72, suite verte.
- **Prochaine étape : terrain test 5 §275** — cotation de la
  pièce tôlerie (chanfreins 5×45°/1×45° en plan4, R3 de pli
  recréé en plan1), désormais lançable avec la case purge
  cochée sur le plan déjà coté. Protocole et arbre de décision :
  §6. Prochain numéro de section : §281.

## 13. §281 : jambe coin-brisé lue en dirigé (doc) + recours silhouettes — terrain test 5 à refaire

- **Terrain §275 (post-§280)** : purge 28/28, R3 de pli recréé
  en plan1 OK, terminé 28/28 — **seuls manquants : les 2
  chanfreins type10 plan4** (schéma : 3× « sans distance
  exploitable » malgré les jambes 3/5 mm visibles dans les
  imports gardés).
- **Recherche §281 (demandée : internet/forums)** : doc
  officielle — `BreakCorner`/`CornerTrim` →
  `IBreakCornerFeatureData` via `GetDefinition` ; `Distance`
  = jambe (BreakType=2) ou rayon (=1, `swBreakCornerTypes_e`
  : Fillet=1, Chamfer=2) ; pas de propriété `Angle`.
- **Code §281** : lecture dirigée `Distance`/`BreakType`
  (arrondi → `fillets`, aucun spec chanfrein ; chanfrein →
  `Distance_mm` prioritaire, angle type3 sinon 45°) ;
  `try_planar_chamfer` : extrémités de lignes reconstruites
  depuis les sommets (journalisées) + dernier recours
  silhouettes muettes (`_silh_muets`, ≤8/vues, vérification
  système stricte). Rejeu AR73, suite verte.
- **Terrain à refaire : test 5 §281** (case purge cochée) —
  attendu : 2 specs émis, poses 5×45°/1×45° en plan4. Si refus,
  lire au journal : candidates retenues plan4, lignes
  reconstruites §281, tentatives « silhouette muette §281 ».
- Prochain numéro de section : §282.

## 14. §282 : terrain §281 lu — BreakType recoupé, lignes sans extrémités, silhouettes Select4+View

- **Terrain §281 (journal complet, post-§281)** : schéma sans
  « sans distance » (lecture dirigée OK) ; spec « 3 × 45° »
  (Coin-brisé2) émis et tenté dans les 4 vues ; R3 recréé
  plan1, pli 90° écarté, 28 gardées — inchangés. **Bilan
  28/29** : Coin-brisé3 (5 mm) silencieux (ni spec ni note) →
  classé arrondi, `BreakType` lu = 1 contre sa cote propre
  type2 = 5,0. Silhouette muette : sélection « réussie » mais
  `AddSpecificDimension` = None err=0 (3 enveloppes, plan1/2/4).
  Plan4 : 8 lignes avec extrémités au diag, aucun 7,07,
  aucune reconstruction §281 (6 lignes sans extrémités).
- **Code §282** : décision coin-brisé recoupée par les cotes
  propres (type2 ⇒ chanfrein ; sinon BreakType=1/type5 ⇒
  arrondi), décisions journalisées au schéma (« §282
  coin-brisé … ») ; silhouettes en Select4/Select2+View
  d’abord (voie dans les refus) ; voie « lignes sans
  extrémités » (≤8/vues, diag sommets proches) entre
  candidates §271 et muettes ; création/vérification type10
  factorisées. Rejeu AR74, suite verte.
- **Terrain à refaire : test 5 §282** (case purge cochée) —
  attendu : 3 notes §282 au schéma (CB1 arrondi R3, CB2
  chanfrein 3 mm, CB3 chanfrein 5 mm), bilan 28/30, poses
  plan4 via lignes sans extrémités / muettes Select4+View.
  Si refus : lire le diag « §282 lignes sans extrémités »
  plan4 (distances sommet-droite) et les voies de sélection
  des muettes au journal des refus.
- Prochain numéro de section : §283.

## 15. §283 : terrain §282 lu — BreakType terrain (0/1), lignes dégradées, renommages UI

- **Terrain §282 (journal complet)** : notes §282 au schéma —
  CB1 arrondi (`BreakType=0.0`) ✓ ; CB2 chanfrein 3 mm lu
  `BreakType=1.0` mais classé arrondi (règle doc §281) ;
  **cotes propres arbre vides** (« cotes=[] ») — le
  recoupement §282 ne peut pas fonctionner sur ce modèle.
  L’utilisateur a remplacé Coin-brisé3 par `Chamfer:Chanfrein1`
  entre-temps : spec 5×45° tenté (27/28), refusé partout ;
  aucun journal « lignes sans extrémités » (les 6 lignes sans
  ends plan4 sont dégradées dir/point) ; muettes None même
  en Select4+View. R3 recréé, pli écarté inchangés.
- **Code §283** : règle BreakType sur les valeurs terrain
  (0 → arrondi, 1/2 → chanfrein ; type2/type5 en priorité) ;
  voie sans-extrémités étendue à toutes les lignes sans
  extrémités, dégradées comprises, catégories comptées au
  diag (dir+pt/dir/pt/aucun). Rejeu AR75 ; suite verte.
- **Renommages UI (demande utilisateur)** : fenêtre/en-tête
  « Alice: Assistante IA Solidworks », bouton « Cotation par
  Alice » (+ statuts, titre de journal), « Analyse de
  cotation » ; verrou G mis à jour. **Reconstruire l’exe
  Alice pour les voir.**
- **Terrain à refaire : test 5 §283** (exe reconstruit, case
  purge) — attendu : CB2 chanfrein 3 mm tenté, Chanfrein1
  5×45° tenté ; plan4 : diag « catégories=… » + tentatives
  sur lignes dégradées. Si refus : lire catégories et refus
  par entité au journal.
- Prochain numéro de section : §284.

## 16. §284 : terrain §283 lu — arête diagonale sans direction ; filtre levé

- **Terrain §283 (journal complet, plan6 ajoutée par
  l’utilisateur)** : renommages visibles ✓ ; schéma CB1
  arrondi / CB2 chanfrein 3 mm émis (règle §283 validée) ;
  2 specs tentés, bilan 26/28 ; D1@Coin-brisé2 écarté §272,
  D1/D2@Chanfrein1 écartés §250 ; nettoyage 26/54. Plan6 :
  récolte identique à plan4, même refus — le problème est la
  récolte de l’arête diagonale, pas la vue. **Aucun journal
  de la voie sans-extrémités étendue** : les lignes restantes
  ont des extrémités mais pas de direction (LineParams muet)
  — la diagonale 7,07/4,24 y est probablement.
- **Code §284** : filtre `dir` levé pour les lignes avec
  extrémités dans `try_planar_chamfer` (prédicat §275 =
  longueur 3D seule) ; candidates sans direction marquées
  « sdir » au journal ; reconstruction §281 toujours bornée
  dir+point. Rejeu AR76, suite verte.
- **Terrain à refaire : test 5 §284** (exe reconstruit, case
  purge ; plan6 gardée ou non au choix) — attendu : diag
  plan4 complété, candidates « sdir » ~7,07/~4,24, poses
  5×45°/3×45°. **+ contrôle test 3** (18/18 à reverrouiller).
- Prochain numéro de section : §285.

## 17. §285 : terrain §284 lu — hypothèse dir fausse ; exclues instrumentées + paires de sommets

- **Terrain §284** : test 3 **18/18 reverrouillé** ✓ (10×45°
  posé comme avant) ; test 5 **26/28 inchangé**, diag
  plan4/plan6 identique, aucun « sdir » ⇒ l’hypothèse §284
  est fausse. Par élimination : les 6 lignes exclues ont des
  extrémités (voie §283 muette) et des projections valides ⇒
  sortent sur **extrémités coïncidentes** ; les sommets
  individuels existent (18 en plan4).
- **Code §285** : journal « chanfrein plan exclues » (raison
  par ligne exclue) ; voie `_essaie_paires285` en dernier
  recours — paires de sommets à distance modèle jambe×√2
  (prédicat §275), pose type10 sur l’entité de la ligne
  joignant les sommets, patron §282, vérification système
  stricte, ≤8/vues. Rejeu AR77, suite verte.
- **Terrain à refaire : test 5 §285** (exe reconstruit, case
  purge ; plan6 gardée ou non) — attendu : « exclues »
  (preuve de la raison), paires ~7,07/~4,24, poses
  5×45°/3×45°. Contrôle test 3 seulement si le journal §285
  pose ailleurs qu’en plan1.
- Prochain numéro de section : §286.

## 18. §286 : UI — choix des formats d'export (cases PDF/DXF/STEP)

- **Demande utilisateur** (pendant son terrain §285) :
  cases à cocher à côté d’« Exporter » pour choisir les
  formats (PDF, DXF, STEP et combinaisons).
- **Code §286** : `alice_app.py` — 3 cases (défaut toutes
  cochées = §277), bouton « Exporter », validation ≥1 format
  (sinon rien ne lance), `--formats=` au sous-processus,
  statuts dynamiques (« Export PDF+STEP »), cases
  désactivées pendant les opérations. `dimxpert.py` —
  `_exporte_plan277(formats=)` filtré, `_formats_export286`
  (parsing, défaut les 3). Rejeu AR78, verrou test_pose82
  à jour, suite verte.
- **Terrain §285 chanfrein : toujours en attente** du journal
  (test lancé sur l’exe §285). Au prochain build (§286 inclus) :
  reverrouiller le terrain §285 + essayer les combinaisons
  de formats.
- Prochain numéro de section : §287.

## 19. §287 : terrain §285 lu — coïncidentes confirmées, paire 4,24/45° en plan1 ; reconstruction + paires §271

- **Terrain §285 (test 5, 26/28)** : journal « exclues » ⇒
  toutes les lignes hors candidates sont des **ends
  coïncidentes**. Voie paires : plan1 trouve la diagonale du
  Coin-brisé2 (**4,24 mm, 45,0°**) mais **arête seule refusée**
  partout (`AddSpecificDimension=None`) ; plan4/6 sans paires
  (sommets de la diagonale non récoltés). Diag plan1 tronqué
  à 14/28 au §285.
- **Code §287** : (1) coïncidentes avec dir+point reconstruites
  depuis les sommets sur la droite (patron §281) → candidates
  §271 normales ; (2) voie paires au patron §271 complet
  (support + adjacente, sélection double) ; (3) diag complet
  (40 entrées). Rejeu AR77 adapté + AR79, suite verte.
- **Terrain à refaire : test 5 §287** (build §286+§287, case
  purge) — attendu : poses 5×45°/3×45° (plan1 espéré), diag
  plan1 complet. Essayer aussi les cases d’export §286.
- Prochain numéro de section : §288.

## 20. §288 : export §286 validé — pièce 3D refermée après le STEP

- **Terrain §286** : cases d’export validées (« c’est
  nickel ») ; réserve unique = la pièce 3D restait ouverte
  après le STEP (refermeture réservée aux modèles ouverts
  par l’export).
- **Code §288** : `CloseDoc` systématique du modèle après
  STEP + restauration de chemin, qu’il soit déjà ouvert ou
  ouvert pour l’export ; journal « refermé après l’export
  (§288) » ; échec de fermeture journalisé, STEP valide.
  Rejeu AR80, suite verte.
- **Terrain §287 chanfrein : toujours en attente** (test en
  cours sur le build §286+§287). Au build §288 : reverrouiller
  le §287 + vérifier la pièce refermée après un STEP.
- Prochain numéro de section : §289.

## 21. §289 : terrain §287 lu, §288 validé — arrêt du jour (chanfreins test 5 ouverts)

- **Terrain §287 (test 5, 26/28)** : diag plan1 complet sans
  4,24/7,07 (diagonale non récoltée comme ligne) ; aucune
  reconstruction §287A ; voie paires §271 — plan1 muet
  (`None`), plan2/plan3 créent des cotes **fausses**
  (supprimées proprement). **§288 validé terrain** (pièce
  refermée après STEP) — export §286+§288 clos.
- **Décision utilisateur** : arrêt du jour ; pas de mise à
  jour ni de test aujourd’hui. **Aucun correctif codé au
  §289** (consignation seule) ; repo prêt à builder (HEAD
  §288 poussé, arbre propre hors non-suivis habituels).
- **État pièces** : test 5 = 26/28 (manquent 5×45° + 3×45°) ;
  test 3 = 18/18 ; test 2 = 13/13 ; test 4 = standby 27/31.
- **Pistes §290** : (1) journaliser support+adjacente choisis
  par paire ; (2) support joignant les DEUX sommets exigé ;
  (3) récolte sommets plan4 (feuille brute §237/§238 ?absents ?) ;
  (4) silhouette « sans courbe » plan1/2/4/6 jamais décodée.
  Commencer par l’instrumentation (1)+(3), trancher au terrain.
- Prochain numéro de section : §290.

## 22. §290 : reprise — voie paires durcie (bi-sommets) + diag écartées

- **Code §290** : `_essaie_paires285` — support joignant les
  DEUX sommets exigé (refus explicite sinon, distances d’appui
  journalisées) ; diag « paires écartées » (angle hors bande
  ou distance ≈ cible×0,5 = échelle feuille brute) consigné
  même sans paire retenue. Patron §271 / §287A inchangés.
  Rejeu AR79 adapté + AR81, suite verte.
- **Terrain à refaire : test 5 §290** (exe reconstruit, case
  purge) — lire : plan4 « paires écartées » (signature
  échelle ? conversion `_conv_brut` §238 fausse en vue
  tournée → §291), supports bi-sommets nommés, poses
  5×45°/3×45°. Silhouette « sans courbe » (piste 4) toujours
  en réserve si la diagonale reste introuvable.
- Prochain numéro de section : §291.

## 23. §291 : terrain §290 lu ; points enrichis sommets ∪ ends + support-droite

- **Terrain §290 (test 5, 26/28)** : plus aucune création
  fausse (durcissement bi-sommets efficace) ; aucun support
  bi-sommets trouvé pour les paires candidates (refus plan1
  6,71 mm ×3 et 4,24 mm ×3) ; diag « paires écartées » plan4/
  plan6 = `(2.0, 50.0)` seule — signature échelle « 3,54 »
  **non confirmée**, hypothèse §238 écartée comme cause.
- **Audit conversion** : sommets type-2 et ends de lignes =
  même chaîne §238 (rotation+translation à échelle 1,
  distances conservées) ; en plan4 les sommets de la
  diagonale sont absents de la récolte type-2 mais portés
  par les ends des arêtes d’entrée adjacentes.
- **Code §291** : `_points_geo291(g)` (sommets ∪ ends,
  dédup 0,01 mm) utilisé par la reconstruction §287A et la
  voie paires §285 ; repli support-droite (dir+point
  contenant les deux sommets à <0,05 mm). AR82 ; AR79
  inchangé ; suite 6 fichiers verte.
- **Terrain à refaire : test 5 §291** (exe reconstruit, case
  purge) — lire : reconstructions §287A plan1/plan4/plan6,
  supports-droite, poses 5×45°/3×45°. Réserve si échec :
  piste 4 §289 (silhouette « sans courbe »).
- Prochain numéro de section : §292.

## 24. §292 : terrain §291 lu ; voie paires par picking au point milieu

- **Terrain §291 (test 5, 26/28)** : aucune reconstruction
  §287A, aucune pose support-droite, paires inchangées —
  les points enrichis sommets ∪ ends sont **sans effet**
  (hypothèse « ends des entrées » réfutée). Diagonale toujours
  absente des lignes récoltées.
- **Code §292** : `_essaie_pick292` — à défaut de support
  (§290) et de droite (§291), sélection de l’arête au **point
  milieu feuille** de la paire (`_pick_exact`/`SelectByID2`
  EDGE puis vide), adjacente append, patron §271, vérif
  système stricte `_verifie_type10_282`. AR83 ; suite verte.
- **Terrain à refaire : test 5 §292** (exe reconstruit, case
  purge) — lire : picking accepté/refusé par paire + kind,
  créations (valeurs relues), poses 5×45°/3×45°. Réserve si
  échec total : piste 4 §289 (silhouette « sans courbe » :
  GetCurve/GetStartPoint/GetStartVertex tous muets).
- Prochain numéro de section : §293.

## 25. §293 : test 5 en pause — chantier pièce mécano-soudée

- **Décision utilisateur** : test 5 mis en pause avant le
  terrain §292 (non effectué) ; chanfreins plan
  5×45°/3×45° ouverts à 26/28 ; code §292 poussé (`a653d7b`)
  prêt à builder pour une reprise ultérieure. Réserve
  piste 4 §289 (silhouette « sans courbe »).
- **Nouveau chantier : pièce mécano-soudée** (weldment).
  Moteur : zéro gestion weldment aujourd’hui (grep §293).
  Familles connues : prismatique, chanfrein plan, tôlerie.
- **§293 = cadrage seul**, aucun code. À recevoir : fichier
  de la pièce + journal de première passe (schéma, récolte,
  import des cotes marquées) pour définir les familles.
- Pièces : test 5 = pause 26/28 ; test 3 = 18/18 ;
  test 2 = 13/13 ; test 4 = standby 27/31.
- Prochain numéro de section : §294.

## 26. §294 : cadrage pièce mécano-soudée (décidé par l’utilisateur)

- **Pièce** : fichier prêt (à fournir par l’utilisateur) ;
  **profilés seuls** soudés, sans plaques/goussets au départ.
- **Cible** : usinages sur les profilés (procédure §251) +
  **longueur de chaque profilé créée** (nouvelle famille) ;
  **aucune cote d’esquisse de profil** (`.sldlfp`) — à écarter
  à l’import §247 si elles y figurent. Pas de symboles de
  soudure.
- **Prochaine étape** : première passe d’observation (exe
  actuel) sur le fichier — journal à lire : arbre (noms des
  StructuralMember), schéma, origine des cotes marquées
  importées, récoltes. Puis lecture 3D des longueurs.
- Prochain numéro de section : §295.

## 27. §295 : pièce test 1 première passe — profil écarté, récolte à diagnostiquer

- **Terrain §294 (test 1, weldment UPE 140 + 2 enlèvements)** :
  import 14/14 posées dont les **9 cotes du plan juste**
  (210 longueur, Ø30, 30/50, coupe 1.0, 8/20/20/70) ; 5 cotes
  `@IPE 1201` (profil bibliothèque) gardées à tort.
  **Récoltes vides** (3 vues, 0 entité) : aucun composant de
  vue résolu malgré un modèle référencé (`ReferencedDocument`
  OK, schéma lu).
- **Code §295** : (A) `faits_arbre.feature_names` + règle §248
  (feature parente absente de l’arbre → « cote d’esquisse de
  profil externe écartée » ; inactive si arbre non lu) —
  AR84 ; (B) diag récolte « §295 vue sans composant résolu »
  (types d’enveloppes) + tentative `GetVisibleComponents`
  dynamique si résolution vide. Suite verte.
- **Terrain à refaire : test 1 §295** (exe reconstruit, case
  purge) — attendu 9/9 ; lire le diag récolte par vue.
  Référentiel test 1 = 9 cotes (plan juste de l’utilisateur).
- Prochain numéro de section : §296.

## 28. §296 : 9/9 terrain §295 validé — bulle du profilé ajoutée

- **Terrain §295 (test 1)** : **9/9 cotes** — écartement
  profil §295 validé (5 `@IPE 1201` supprimées au motif).
  Récoltes vides persistantes (diag : enveloppes IView
  typées OK, `GetVisibleComponents` None, `_dynamique` None)
  — sans impact via l’import.
- **Demande utilisateur** : bulle du profilé sur pièces
  soudées (capture : « UPE 140 », sans forme, leader).
- **Code §296** : `cutlists`/`weld_members` dans
  `faits_arbre` ; `_pose_bulles_profiles296` après l’import
  (branche normale) : désignation CutListFolder décomptée,
  picking au centre projeté (FACE→EDGE→vide),
  `InsertBOMBalloon2` (None/Custom) + `SetBomBalloonText`
  (Custom INote=1, relecture journalisée). AR85 ; suite verte.
- **Terrain à refaire : test 1 §296** — attendu 9/9 + bulle
  « UPE 140 » (texte relu au journal). Si « ? » : corriger
  la valeur Custom INote.
- Prochain numéro de section : §297.

## 29. §297 : terrain §296 validé — chantier mécano-soudée bouclé sur test 1/test 6

- **Terrain §296 (validé par l’utilisateur)** : test 1 =
  9/9 + bulle « UPE 140 » ; test 6 (Bosch 30×30L) = 1/1 +
  bulle, 13 `@Sketch1` écartées (règle profil OK en anglais).
- **Limites connues** : `GetBomBalloonText`/`GetPosition`
  None sans byref pywin32 (journal) — validation visuelle
  faite ; accrochage bulle par type vide (FACE/EDGE refusés).
  Récoltes weldment toujours vides (cause ouverte, sans
  impact via import).
- **Pièces** : test 1 ✅ (9 + bulle) ; test 6 ✅ (1 + bulle) ;
  test 2 ✅ 13/13 ; test 3 ✅ 18/18 ; test 5 ⏸ pause 26/28
  (terrain §292 non fait, code prêt) ; test 4 ⏸ standby 27/31.
- **§297 = consignation seule**, aucun code. Réserves :
  reprise test 5, multi-membres weldment, récolte weldment.
- Prochain numéro de section : §298.

## 30. §298 : campagne complète plans 1→6 — analyse croisée

- **Décision utilisateur** : lancer les 6 plans, corriger
  le reste en croisant les rapports (« la solution pour un
  est peut-être dans le rapport d’un autre »).
- **Reçus/validés** : test 1 (9 + bulle), test 6 (1 + bulle).
  **À recevoir** : test 2 (attendu 13/13), test 3 (18/18),
  test 4 (standby 27/31), test 5 (26/28 + picking §292 —
  première passe réelle depuis la pause §293).
- **Pistes croisées** : picking type vide qui accroche sur
  les vues weldment (bulle §296) ↔ voie §292 test 5 ;
  récoltes vides limitées aux plans weldment via composant
  d’assemblage contre plans de pièce directs (test 2/3/5).
- **§298 = cadrage**, aucun code. Puis analyse croisée et
  correctifs ciblés.
- Prochain numéro de section : §299.

## 31. §299 + §300 : régressions §295 corrigées ; la purge supprime aussi les bulles

- **Campagne §298 analysée** : test 1 ✅ 9/9 + bulle,
  test 2 ✅ 13/13, test 6 ✅ 1/1 + bulle ; test 3 17/17
  (RD §257 écartées au motif profil), test 5 24/26
  (`Epaisseur@Tôlerie`, `Pli d'arête` écartés hors weldment) —
  régressions §295 ; test 4 23/27 (standby §268E inchangé) ;
  picking §292 terrain-testé **négatif** sur test 5
  (`AddSpecificDimension` → None).
- **§299 (code seul)** : `_profil_ext295` n'écarte plus les
  callouts §257 et ne s'applique qu'avec `weld_members`
  présents ; filet anti-doublon bulle. AR86/AR87.
- **§300 (directive utilisateur)** : en mode purge
  « supprime les cotes », supprimer aussi les bulles BOM :
  `_bulles_vue300` (listage `GetFirstAnnotation3`/`GetNext3`),
  `_supprime_bulle300` (patron `delete_dim`),
  `_purge_cotes_existantes` élargie (re-listage de contrôle,
  journal `x/y bulle(s)`, échecs visibles, zéro-cote déroulé).
  Libellé Alice : « cotes et bulles ». Le filet §299 reste
  pour les runs sans purge. AR88 ; suite 6 fichiers verte.
- **Terrain à refaire** (exe reconstruit) : test 3 → 18/18,
  test 5 → 26/28 attendus (§299) ; test 6 purgé deux fois →
  « 1/1 bulle(s) » à chaque purge, aucun empilement (§300) ;
  tests 1/2 inchangés attendus.
- Prochain numéro de section : §301.

## 32. §301 : terrain §§299-300 — §299 validé, listage des bulles corrigé

- **Terrain §§299-300 (6 plans)** : test 1 9/9 + bulle,
  test 2 13/13, test 6 1/1 + bulle (non-régressions) ;
  **test 3 = 18/18** (RD §257 restauré) ; **test 5 = 26/28**
  (épaisseur restaurée, chanfreins picking §292 toujours
  négatifs) ; test 4 = 27/31 (RD restaurées, standby §268E).
- **Anomalie** : purge §300 « 0 bulle(s) » sur test 1/6
  malgré la bulle §296 enregistrée — listage par chaîne
  lecture seule inefficace au terrain.
- **Code §301** : `_bulles_vue300` via `IView.GetAnnotations`
  + `GetSpecificAnnotation`, `IsBomBalloon` par `_val`
  (propriété/méthode) ; suppression via
  `INote.GetAnnotation` aussi. AR89 ; suite verte.
- **Terrain à refaire** : exe reconstruit, test 1/test 6 en
  purge — attendu N/N bulle(s) supprimée(s) (N empilées),
  une seule bulle recréée ensuite.
- Prochain numéro de section : §302.

## 33. §302 : standbys levés — test 5 (attaches) et test 4 (ShowNamedView2)

- **Décision utilisateur** : « on leve les stand by » — reprise
  test 5 (chanfreins plan, picking §292 mort) et test 4
  (§268E/§269E, `CreateDrawViewFromModelView3` = None).
- **Test 5 (§302)** : au §248, avant suppression des copies
  importées Coin-brisé2/Chanfrein1, capture de leurs attaches
  (`GetAttachedEntities2` + leader `GetLeaderPointsAtIndex`)
  dans `geoms[("attaches302", id(vue))]` ; `try_planar_chamfer`
  sélectionne ces entités en priorité (vérification système
  stricte). Lignes attendues : « §302 attache chanfrein … »
  puis « chanfrein plan §302 attaches … natif posé » (→ 28/28).
- **Test 4 (§302B)** : `ShowNamedView2` sur le modèle ouvert
  (retrouvé via l'app du plan) avant création de vue
  temporaire, positions (0.05, 0.05) et (0.15, 0.15),
  enveloppes journalisées « §302B … ». Si la création rend,
  §268E déroule (import → `AttachAnnotation(2)` → plan5).
- AR90 ; suite complète verte. **Terrain à refaire** (exe
  reconstruit) : test 5 en premier, puis test 4 ; en parallèle,
  la preuve terrain §301 des bulles (test 1/test 6 purge).
- Prochain numéro de section : §303.
