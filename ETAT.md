# État du projet — dernière mise à jour : 21/12/2026

> Ce fichier se **réécrit**, il ne s'allonge pas. Un état qui grossit devient un
> journal, et un journal ne se lit plus. La mémoire longue va dans `JOURNAL.md`.

## Famille en cours

Cotation automatique multi-familles — moteur `dimxpert.py`, au **§302**
(branche PR #4). **État consolidé de reprise : voir `REPRISE.md`**
(état par pièce, directives, voies mortes, protocole terrain).
Pièces : test 2 ✅ validée 13/13 (§254/§265) ; test 3 ✅ validée
18/18 (§271) ; test 4 ⏸ stand by explicite 27/31 (§269) ;
test 5 tôlerie ⏸ en pause 26/28 (§293) ; test 1 mécano-soudée
✅ validée 9 cotes + bulle (§296) ; test 6 ✅ 1 + bulle (§296).

## Ce qui marche

- Suite de tests unitaires **6/6 verte** au §302,
  vérifiée le 21/12/2026 (voir bloc ci-dessous).
- Pièce test 2 validée terrain 13/13 (§254, reconfirmée §265) ;
  pièce test 3 validée terrain 18/18 (§271, chanfrein plan type10
  créé). Verrous rejeu : AR48 (test 2), AR61 (test 3).
- **Export PDF+DXF+STEP (§277) et purge des cotes existantes
  avant cotation (§277) VALIDÉS terrain §279** : 5/5 plans
  exportés (bilan OK partout, voie `SaveAs typé+entiers`), purge
  18/18 sur pièce test 3 (détail par vue 11+6+1, re-scan à 0)
  suivie d'une cotation 18/18 repartie de vierge.
- Affichage gardé : le texte du modèle (Ollama) est validé par
  `alice_guard.py` contre le rapport avant affichage ; tout élément absent
  du rapport (cote, filetage, datum, vue, code) écarte le texte et affiche
  la liste déterministe des findings. Mode « Sans IA » dans l'interface.
  Contrôles de couverture (chaque finding error/warning couvert par au
  moins un élément distinctif) et de polarité (manque signalé près de
  l'élément quand le finding l'exprime ; affirmation de manque/fausseté
  rejetée sinon) : omission et contradiction rejetées comme l'invention.
- Vérification automatique installée : workflow GitHub Actions
  `non-regression` (`.github/workflows/non-regression.yml`) — rejoue la
  référence pièce test 2 puis les 5 scripts `tests/test_*.py`, sans
  SolidWorks, sans pytest ni dépendance Windows.
- Terrain §188 : 13/13 cotes posées et plan enregistré sur pièce test 2,
  Ø6 et R1 en vue principale, chanfrein natif refusé dégradé vers le
  repli jambe (aucune cote parasite : re-scans stables).

## Ce qui est en suspens

- **Pièce test 5 — reprise §302 (stand-by levé par
  l'utilisateur)** : 26/28 au terrain §301 ; restent les deux
  chanfreins plans 5 × 45°/3 × 45° (arête diagonale absente des
  récoltes). Voie §302 : attaches des cotes importées capturées
  au §248 avant suppression. Terrain à refaire.
- **Pièce test 4 — reprise §302 (stand-by levé par
  l'utilisateur)** : 27/31 au terrain §301 ; angle 20° et
  positions Esquisse6/8/10 toujours non rendus en plan5 ;
  verrou = `CreateDrawViewFromModelView3` = None silencieux
  (§§268E-269E). Voie §302B : `ShowNamedView2` sur le modèle
  ouvert avant création. Terrain à refaire.
- Les points §§192-204 ci-dessous dans les décisions sont clos
  depuis §205 (15/15 terrain pièce tournage) — historique conservé
  dans « Décisions prises ».

## Vérification

Dernière exécution : 21/12/2026 — référence non-régression pièce test 2
créée (`tests/golden/`) ; casse volontaire vérifiée (THREAD_LENGTH_MISSING
error->warning : diff rouge exit 1, refus sans JE CONFIRME, remise en état
md5 identique, rejeu vert). Sortie brute :

```
$ python tests/run_regression.py
TOURNAGE 6/6 identiques
```

Garde-fou d'affichage, même session (`tests/test_alice_guard.py`) :

```
$ python3 tests/test_alice_guard.py
G1 OK texte fidèle au rapport : accepté
G2 OK cote absente : rejeté, liste déterministe affichée
G3 OK datum inexistant : rejeté
G4 OK normalisation : virgule décimale, zéros finaux, espaces insécables
N1 OK normalisation unitaire : 3,5 == 3.50 == 3.5
G5 OK tout-va-bien sur rapport en erreur : rejeté
G6 OK Ollama injoignable : liste déterministe, aucune exception
G7 OK sans IA : liste déterministe triée par sévérité
G8 OK filetage et code de règle inventés : rejetés
G9 OK liste déterministe : auto-validée
G10 OK rapport sans erreur : message déterministe, modèle non appelé
H1 OK polarité inversée (manque nié près de l'élément) : rejeté
H2 OK affirmation fausse sur valeur réelle : rejeté
H3 OK omission (1 erreur sur 5 citée) : rejeté, non-couverts listés
H4 OK « coté sans problème » sur finding de manque : rejeté
H5 OK rapport réel pièce test 2 : lignes acceptées, omission rejetée
OK alice_guard
```

Suite unitaire (4 fichiers), même session :

```
$ for f in tests/test_*.py; do python3 "$f"; done
AF1 OK §191 dirigé : HoleWzd -> wizard seul (ThreadDepth lu, zéro fuite)
AF2 OK §191 cosmétique : sonde de lecture consignée dans les paramètres
AF3 OK §191 diagnostic : la sonde du cosmétique est journalisée
OK dimxpert164
§134/§135 Phase A : arbre (listes blanches, ProfileFeature+Type2, cotes affichées, sous-features) OK
OK
section silencieuse §108 OK
repli §86 sans axe profilé OK
test_pose108 OK
premier niveau seul retenu, sous-dossiers ignorés OK : ['A.slddrw', 'b.SLDDRW']
dossier sans plan au premier niveau -> vide OK
sélecteur « Dossier… » branché sur la liste non récursive OK
test_pose82 OK
```

## Prochaine étape

- **Terrain test 5 au §275** : run normal sur la pièce tôlerie
  retravaillée (3× `BreakCorner`), **journal complet à coller**.
  Attendus : schéma sans « 1000 », specs coin-brisé réels,
  « §275 rayon de pli R3 recréé sur l'arc dans Vue de mise en
  plan1 », diag plan4 (segments ~7,07 et ~1,414 ?), deux type10
  posées en plan4. Détail : `REPRISE.md` §6.
- Test 4 : rien (stand by) tant que `CreateDrawViewFromModelView3`
  ne rend pas une vue.

## Décisions prises — à ne pas rediscuter

- Chaque famille a ses propres seuils, jamais de seuil partagé.
- Un plan multi-familles est signalé, jamais classé d'office.
- Les références de `tests/golden/` ne bougent pas sans accord explicite.
- Vue en coupe réservée au visible-uniquement-en-coupe (§188, choix
  utilisateur) : taraudage interne en coupe, tout l'externe en principale.
- Reconnaissance des familles par l'arbre de création (règles
  utilisateur, 21/12/2026) : tournage = première fonction révolution ;
  prismatique = première fonction extrusion ; tôlerie = première
  fonction tôlerie OU présence d'une fonction « convertir en tôlerie »
  dans l'arbre ; mécano-soudure = première fonction construction
  soudée. À appliquer quand le routage par famille sera câblé
  (l'extraction JSON actuelle ne porte pas la séquence ordonnée des
  fonctions ; l'arbre COM de dimxpert.py, si). La détection soudée
  existe déjà côté analyse (is_weldment dans model_geometry_evidence).
- §195 : le critère <unknown>. de _est_mort (§194) était un faux
  positif — AttributeError <unknown>.Type2 bénin (sonde _enreg_dim,
  tous les runs sains) a avorté un run vivant dès read_model.
  Signature de mort réduite au RPC seul ; <unknown> post-mortem
  reste visible au journal sans avaler le run zombie.
- §196 (run §195 : 13/14 enregistré) : picking M4 paires opposées
  complétée (sélections=1 paires=1) mais création de cote None —
  journal de sélection + repli AddDimension2 ajoutés ; longueur M6
  voie stations muette (aucun refus journalisé) — bilan
  candidats/sélections journalisé ; stall « souris » de
  SolidWorks après save : GraphicsRedraw2 après enregistrement.
- §197 (run §196 : 13/14, stall dès la 1re récolte) : la vue
  principale pas encore repeinte donne 12/12 silhouettes « sans
  courbe » + fautes serveur -2147417851 — GraphicsRedraw2 avant
  la 1re récolte et ré-essai auto (×2) si récolte dégradée
  (_recolte_degradee) ; bilan stations détaillé s0/s1.
- §198 (run §197 : SolidWorks mort pendant la 1re récolte, RPC
  -2147023174, aucun message) : critère d'arrêt récolte allégé
  (_harvest_ok : arêtes + sommets OU silhouettes — les sommets
  vides de la principale forçaient 5 plans + 2e passe + legacy) ;
  pose de vue par UpdateViewDisplayGeometry (IView officiel) ;
  redraw préventif §197 et ForceRebuild3 de ré-essai retirés ;
  jalons streamés avant chaque appel risqué + _essai sur
  GetVisibleEntities2 (arrêt net au RPC, étape fautive nommée).
- §199 (run §198 : plus de crash, 13/14 enregistré, récolte en
  3 appels/vue) : diagnostic picking M4 aveugle corrigé
  (GetSelectedObject6(i, -1) — la marque manquante rendait
  None/None) + ré-essai par re-sélection Select4 des objets pris ;
  longueur M6 : picking exact type vide au point cosmétique
  avant le repli générique (terrain §198 : cote 24,8 sur les
  génératrices voisines, relue et supprimée) ; détail des
  stations récoltées (cercles/extrémités) au bilan stations.
- §200 (run §199 : 13/14, détail stations décisif) : les paires
  cherchées étaient en négatif (stations du schéma, axe +X
  normalisé par build_schema) et les cercles récoltés en positif
  (axe brut de la face Ø6 en -X) — _axe_signe_schema() normalise
  l'axe de pose dans les deux fonctions filetage ; les points de
  picking longueur étaient calculés à l'envers (cote « cosmétique
  exacte » 24,8 du §199 elle-même faussée). Collecte des objets
  sélectionnés M4 sur indices (1, 2, 0) : l'indice 2 rendait None.
- §201 (run §200 : 13/14, signes alignés) : la station intérieure
  -3,8 n'a aucune entité (cercles@[-20,-15,-10,-8,-0,8,0]) — voie
  stations impossible ; picking d'extrémités du segment
  cosmétique sur les voisines (24,8 relue/supprimée). Nouvelle
  voie « segment en son milieu » : un picking exact au centre
  du segment cosmétique Ø4,891, entité seule dimensionnée,
  valeur relue exigée (suppression vérifiée sinon).
- §202 (correction utilisateur : référence = 15 cotes, on est à
  13/15) : la profondeur du taraudage M4 (8 mm) n'était jamais
  émise au schéma — spec « thread_depth » ajoutée
  (segment bouche->fond au Ø majeur nominal, bouche =
  extrémité proche d'un extrême de la boîte pièce), posée par
  pose_thread_length(interne=True) : coupe d'abord, mêmes voies
  (stations / segment en milieu / duo). Schéma terrain attendu :
  15 cotes.
- §203 (run §202 : 13/15, schéma 15 confirmé) : les segments
  cosmétiques ne sont pas pris en EDGE/type vide (milieu =
  génératrice du foret 11,5 en coupe, cercle Ø4,4 en
  principale — relus/supprimés). Essai type ANNOTATION au
  milieu du segment + voie « silhouettes muettes » (entités
  _silh_muets de la récolte, 6/12 en principale, essayées
  une à une, valeur relue exigée).
- §204 (run §203 : AVORTÉ, fausse cote « 4 » insupprimable) : le
  plan était DÉJÀ ouvert au lancement -> enveloppe différente,
  SelectByID2 de suppression en type mismatch (arg callout) sur
  les formes dynamiques, et la voie muettes a créé une fausse
  cote en principale pour la profondeur interne -> PoseAbort,
  run stoppé avant M6/chanfrein/R1, aucun save du run (disque
  vierge intact). Correctif : _ext_typee() en tête des voies
  picking/suppression (forme récolte) ; les 4 boucles de
  pose_thread_length restreintes à la vue allouée
  (bool(coupe) != bool(interne)).
- §204 terrain (run §204, plan fermé au lancement) : 13/15
  enregistré proprement, ZÉRO PoseAbort — les 9 fausses cotes
  des essais supprimées via extension typée (re-scans OK).
  Restent longueur M6 (segment lit 4,4 Ø col ; les 6 muettes
  sont des silhouettes réelles — le comptage 12/12 de la
  principale s'explique sans les traits cosmétiques, absents
  de GetVisibleEntities2) et profondeur M4 (segment lit 11,5,
  le foret).
- §205 : voie annotation CThread par nom (aide officielle
  2013/2021 : IView.GetCThreads, ICThread.GetAnnotation,
  entités attachées + rayons Circle/CylinderParams[6], tri par
  proximité au nominal/2, SelectByID2(nom, ANNOTATION)) dans
  pose_thread_length après les stations ; Ø cosmétique exact
  (params Diameter_mm) propagé au dict filetage puis au schéma
  (thread_length/thread_depth), cos_r exact au lieu de
  0,41 x nominal. Tests AR1-AR2.
- §205 terrain : 15/15 POSÉES/ENREGISTRÉES sur copie vierge —
  CRITÈRE ATTEINT. Longueur M6 par segment annotation au
  rayon EXACT 2,446 propagé (3,00 relue ; 2,46 lisait 4,4).
  Profondeur M4 par duo exacte (8,00 relue). La voie CThread
  a énuméré vide sur les 2 vues (aucune ligne) malgré les
  traits affichés.
- §206 : énumération CThread après activation de la vue +
  candidat cast IView ; journal explicite si énumération
  vide. Test AR3.
- §206 terrain (partie modifiée par l'utilisateur : taraudage
  M3x0.5 prof. 6, foret Ø2,5) : 15/15 À NOUVEAU — procédure
  pilotée par le modèle, généralisation confirmée sur
  variante. L'activation de vue a débloqué l'énumération
  CThread (2 annotations/vue) mais noms/rayons illisibles
  sur l'enveloppe brute (?/[]) : voie sautée, segment
  annotation a gagné les 2 cotes (6,00 et 3,00 relues).
- §207 : résolution nom CThread multi-enveloppes
  (IAnnotation castée, dynamique) et multi-sources
  (GetName/GetNameForSelection), rayons via cast ICurve.
  Test AR4.
- §208 (retour utilisateur : pièce sur-cotée, Ø4,4 doublé) :
  le schéma n'émet plus de redondance — diameter_profil
  dédupliqué par valeur+axe (col Ø4,4 garde, embouchure de
  chanfrein Ø4,4 écartée), overall écarté quand les tronçons
  couvrent la portée sans trou (terrain : 20 = 8+2+5+5).
  Référence terrain : 15 -> 13 cotes utiles. Test A ajusté
  (12 fixture), AS1 (chaîne trouée -> overall conservé).
- §207 terrain (exe §207,/schema 15 pré-§208) : 14/15 — la
  profondeur M3 (6) NON posée : le segment a lu 8,5 (foret)
  ce run-ci alors que 6,00 au §206, duo muet aussi. Le
  picking par points cosmetics/foret (0,25 mm) n'est PAS
  déterministe d'un run à l'autre. Noms CThread toujours
  vides (? rayons=[]) malgré §207 multi-enveloppes.
- §209 : voie CThread déterministe — sélection directe de
  l'objet annotation énuméré (Select3/Select4/Select2,
  enveloppes brute/castée/dynamique) quand le nom est
  illisible ; rayons attachées toutes enveloppes. Test AR5.
- §209 terrain (rebuild §208+§209) : schéma 13 confirmé
  terrain, plan propre (Ø4,4 unique, pas d'overall) — §208
  validé. 12/13 : profondeur M3 toujours absente — CThread
  « sélection refusée (nom et objet) » x2 (Select3/4/2
  refusés sur l'objet énuméré, toutes enveloppes), segment
  lit encore 8,5 (foret).
- §210 : variantes de sélection d'annotation — seldata.View
  vue sélectionnée (patron récolte) + IView.SelectEntity ;
  journal de diagnostic du 1er objet CThread (GetName/Type/
  attachées en _essai). Test AR6.
- §210 terrain : 12/13, cote manquante inversée — profondeur
  M3 posée (segment exacte 6,00, le picking a gagné) mais
  longueur M6 NON posée (segment None x2, CThread refusé).
  Les 2 cotes cosmétiques sont aléatoires d'un run à
  l'autre. Fait décisif : AUCUNE ligne « CThread diag » —
  l'objet résolu est None car GetAnnotation() rend None sur
  ces enveloppes terrain.
- §211 : l'objet CThread énuméré devient candidat annotation
  direct (ICThread hérite IAnnotation) quand GetAnnotation
  est None ; le diagnostic s'affichera sur cet objet. Test AR7.
- §211 terrain : 12/13 (profondeur manquante, longueur M6
  posée — l'aléatoire des pickings dans l'autre sens). Le
  diagnostic §210 s'affiche ENFIN et désigne le coupable :
  « AttributeError: GetCThreads.GetName » — les objets d'un
  retour tableau pywin32 sont des wrappers vides (type
  littéralement nommé « GetCThreads ») ; noms/attachées/
  sélections impossibles dessus.
- §212 : énumération par chaînage singulier d'abord
  (GetFirstCThread/GetNext, aide 2013), tableau en repli ;
  traversée GetFirstAnnotation3/GetNext3 (aide 2021) en
  candidats supplémentaires dédoublonnés (plafond 10) ;
  diagnostic sonde aussi les casts ICThread/IAnnotation.
  Test AR8.
- §212 terrain : 11/13 (les 2 courses segment perdues ce
  run-ci). Progrès réel : la traversée GetFirstAnnotation3
  rend des objets SAINS — noms lisibles « Représentation de
  filetage1 » / « Filetage de perçage1 » (+ nos RDx posées).
  Mais SelectByID2(nom, ANNOTATION) et les sélections
  d'objet restent refusés sur ces annotations saines ; les
  objets chaînés GetFirstCThread sont aussi cassés
  (« GetFirstCThread.GetName »), casts en échec.
- §213 : diagnostic ciblé sur la 1re annotation NOMMÉE
  (GetNameForSelection + résultats bruts _essai de Select3
  et SelectByID2) ; sélection par nom de sélection +
  marque -1 en variantes. Test AR9.
- §213 terrain : 11/13 (2 courses segment perdues). Diag sur
  l'annotation nommée : IAnnotation SAINE (GetName lu,
  castAnn OK, attachées=1 lues sans erreur, Type=1) mais
  selName=None, Select3=False SANS erreur, SelectByID2
  (nom) =False sans erreur.
- §214 : foi à l'état réel de la sélection — après chaque
  tentative de sélection CThread, vérification via
  GetSelectedObject6 (nom/description de l'objet sélectionné)
  plutôt que le retour de Select3/SelectByID2 ; diagnostic
  selAprèsSelect3 ajouté. Test AR10.
- §214 terrain : 13/13 mais par picking segment (les deux
  courses gagnées ce run) ; diag : selAprèsSelect3=None/None
  → sélection d'annotation vraiment refusée, les retours
  False ne mentaient pas. Non-déterminisme du segment non
  résolu (perdu §§212-213).
- §215 : sélection CThread par AddSelectionListObject
  (aide officielle ISelectionMgr : alimente la liste de
  sélection par l'objet sans UI), compteur >= 1 ou état
  vérifié ; diag AddList/selAprèsAddList. Test AR11.
- §215 terrain : 12/13 (profondeur segment gagnée, longueur
  perdue segment/muettes) ; AddList en type mismatch
  0x80020005 (DISP_E_TYPEMISMATCH), selAprèsAddList=None.
- §216 : diagnostic matriciel (objet dynamique / seldata
  None / pluriel tableau) et voie réelle plurielle
  AddSelectionListObjects. Test AR12.
- §216 terrain : 12/13 inversé (longueur segment gagnée,
  profondeur perdue). Matrice : sd=None membre introuvable
  (CreateSelectData absent du wrapper typé SelectionManager)
  -> seldata None partout, ALdyn/ALplur en mismatch sur ce
  None, pas sur l'objet.
- §217 : vrai ISelectData via enveloppe dynamique
  (_seldata_vue) pour les voies CThread objet/liste ;
  diag sdDyn + sonde Select3 avec seldata réel (S3sd).
  Test AR13.
- §218 (retour utilisateur modification du modèle) : les
  Ø/longueurs/R/longueur de filetage suivent (cotes
  pilotées), mais les DÉSIGNATIONS filetage et l'angle du
  chanfrein sont des littéraux FIGÉS à la pose (SetText) —
  interdit par l'utilisateur : le plan doit suivre la
  pièce. Correctif chanfrein : protocole natif officiel
  complet (extension typée, Error byref, variantes
  génératrice seule / +arête d'entrée, vérification par
  GetSystemChamferValues pilotées) ; les littéraux restants
  sont signalés FIGÉ au journal ; sonde de présence
  InsertCallout au diag CThread (callout piloté = seule
  désignation liée au modèle). Test AR14.
- §217/§218 terrain (modèle MODIFIÉ M5x0.8 / M3.5x0.6 /
  chanfrein 0,9x35 / R1,5 — build §218, plan possiblement
  pré-ouvert) : 12/14. Les avertissements FIGÉ §218
  apparaissent bien. Bugs schéma : thread interne dédoublé
  « M3.5x0.61 » (compteur collé au pas, nominal hors table)
  + « sans cylindre de foret : non émis » ; chanfrein natif
  sans génératrice trouvée à 35° et repli jambe sans
  candidat ; profondeur perdue au segment (7/11), longueur
  M5 gagnée segment exacte (2,055 / 4,00 relue). Diag :
  sdDyn membre introuvable AUSSI (CreateSelectData absent
  des 2 enveloppes), callout[InsertCallout=non …] partout.
- §219 : pas recalé hors table (+3.5:0.6, snap grille 0,05),
  fusion threads tolérante (±0,011), foret nominal-pas en
  repli ; diag GetSelectionSpecification -> Select3/AddList
  avec la spécification de la vue ; diag chanfrein élargi
  (cosdir,rayon) + repli zéro candidat journalisé. Test AS2.
- §219 terrain : 14/14 (modèle courant M4 prof. 8 / M6 avec
  prof. 4 / chanfrein 1x45° / R1,5) — profondeur et longueur
  posées par le segment exacte ce run (2,000/8,00 et
  2,446/4,00 relues) ; schéma 14 légitime (embouchure Ø4
  distincte du col Ø4,4). Diag : spec(1) en paramètre non
  trouvé ; chanfrein natif : création None err=0 sur les
  deux variantes (sélections acceptées, génératrice
  trouvée à 45°), repli jambe posé (suffixe FIGÉ).
- §220 : diag seldata v2 (SelectionManager via modèle
  dynamique -> sdDM/S3dm ; GetSelectionSpecification(1,
  marque) -> spec2a/spec2b) ; _seldata_vue étendu au modèle
  dynamique ; natif chanfrein : variantes placement décalé
  (0 / +10 mm) x enveloppes (typée/dynamique/doc). Test AR15.
- §221 (conseil utilisateur + images cotes manuelles) :
  <DIM> doit rester dans le texte de cotation pour garder
  la valeur pilotée. apply_text thread : quand la valeur
  mesurée égale le nominal, préfixe « M » + <DIM> +
  suffixe « x<pas> » (désignation pilotée, pas littéral) ;
  repli foret Ø3,3 inchangé en littéral FIGÉ signalé.
  Segment cosmétique : fractions 0,5/0,25/0,75 (fond de
  filet) en plus du milieu. Tests AC3/AD2 mis à jour,
  AR16 ajouté. Terrain §220 en cours côté utilisateur. Terrain §217
  toujours en cours côté utilisateur (résultat en attente).

## §222 — EXPÉRIENCE « TOUT POSER » + POST-ANALYSE (protocole utilisateur, deux journaux)

Proposition de l'utilisateur : faire poser à Alice « toutes les cotes possibles et
imaginables », supprimer soi-même les cotes sans sens sur le plan, puis repasser
Alice en post-analyse (« un bouton qui analyse post cotation et suppression le plan
et qu'elle crée un deuxième journal ») ; la comparaison des deux journaux dira
quels appels API fonctionnent réellement.

- **Mode tout-poser** (case UI « Tout poser (expérimental) », flag moteur
  `--pose-tout`) : `delete_dim` ne supprime plus rien — toute cote créée à valeur
  étrangère est GARDÉE et journalisée explicitement (« EXP-POSE-TOUT (§222) :
  cote « nom » valeur=… gardée », flush central en fin de run, les 10 sites de
  refus passent par `delete_dim`). Le run continue (plus de PoseAbort sur
  suppression), les alternatives suivantes sont toujours essayées, le plan est
  enregistré avec le surplus.
- **Bouton « Post-analyse (2e journal) »** (flag `--postanalyse`, enfant
  `--alice-postanalyse`) : lecture seule — énumère les cotes présentes par vue
  (nom stable, valeur lue, type, préfixe/suffixe/texte0 tronqués) dans
  `{stem}_postanalyse_journal.txt`, plan fermé sans enregistrement.
- Journal 1 nommé `{stem}_dimxpert_journal_posetout.txt` en mode EXP (distinct
  du journal normal).
- Test **AR17** : fixture AR2 en EXP → la 5,0 refusée est gardée (2 cotes),
  EXP explicite, postanalyse liste les 2 survivantes. Suite 5/5, harnais 6/6.

**Protocole terrain §222** : 1) copie vierge fermée ; 2) cocher « Tout poser »,
Cotation DimXpert ; 3) supprimer à la main les cotes sans sens, enregistrer ;
4) bouton Post-analyse ; 5) envoyer les deux journaux + le plan. Reste manuel :
protection de branche `main`.

## §223 — Terrain §222 EXP : 14/14 + chanfrein NATIF créé, crash Journal.extend corrigé

Run utilisateur « Tout poser » sur pièce test 2 (§222) : **14/14 posées**, plus
3 cotes parasites gardées EXP (valeurs relues 3141,59 / 4,4 / 15,0 issues des
paires de picking taraudage cosmétique — l'utilisateur les supprime à la main).
Faits terrain décisifs :

- **§221 `<DIM>` confirmé** : « posée : M6x1.0 … désignation pilotée <DIM>
  (nominal), pas littéral (§221) ».
- **Segments cosmétiques** : profondeur M4 (rayon 2,000, 8,00) et longueur M6
  (rayon 2,446, 4,00) posées au **milieu (fraction 0,5)** — les fractions
  0,25/0,75 §221 non sollicitées ce run.
- **Chanfrein natif CRÉÉ et accepté** : variante « génératrice+entrée dép0 »,
  valeurs système pilotées (0,001 m, 45°) — **terrain §220 validé**. (La
  relecture `_dim_value` vaut 785,398 = angle en milliradians ; l'acceptation
  passe par `ok_sys`, donc valide aussi en mode normal.)
- Taraudage par picking de paires : toujours refusé (valeurs étrangères),
  repli foret Ø3,3 FIGÉ posé — voie picking à classer non fiable au journal 2.

**Bug §222 corrigé** : `Journal` sans `extend` → crash APRÈS poses et
enregistrements (flush EXP en fin de run). `extend` ajouté (test AR18).
Le plan du run EXP reste valide (sauvegardes intermédiaires) : supprimer les
3 parasites, enregistrer, puis bouton Post-analyse (le chemin postanalyse ne
passait pas par le flush). Reste manuel : protection de branche `main`.

## §224 — EXP LIBRE : plus aucun repli imposé en texte figé (correction utilisateur)

Correction de l'utilisateur : « ne lui impose pas de "si tu n'arrives pas à
faire ça, alors écris ça". je veux voir ce que elle seule, avec tous les
appels d'API, appels de cote, elle peut faire ».

En mode expérimental (`POSE_TOUT`), `apply_text` ne produit **plus aucun
texte figé** :

- **taraudage/filetage** : le `<DIM>` (préfixe « M » + suffixe « x<pas> ») est
  tenté **même quand la valeur relue diffère du nominal** (repli foret Ø3,3 :
  l'affichage donnera la valeur relue entre M et x0.7) ; préfixe non relu ou
  désignation non décomposable → cote numérique gardée telle quelle,
  journalisée « EXP libre (§224) » — au lieu du littéral complet FIGÉ (§218)
  du run §222 ;
- **chanfrein** : ni le littéral intégral jambe×angle (`chanfrein-emb`), ni
  le suffixe « × 45° » figé (`chanfrein-jambe`) ne sont écrits en EXP — seule
  la voie native pilotée (terrain §222) porte l'angle.

Toutes les voies de **valeur** (sélections d'entités, segments cosmétiques,
picking, stations, natif) restent tentées et leurs créations gardées EXP ;
quand aucune voie ne passe, le journal dit « aucune voie » au lieu d'écrire
un texte de fortune. **Mode normal inchangé** (repli foret littéral FIGÉ
conservé hors EXP). Test **AR19** : foret EXP → `<DIM>` tenté, zéro appel
`SetText(0, littéral)` ; chanfrein EXP → zéro écriture ; normal → littéral
historique relu. Suite 5/5, harnais 6/6.

**Protocole terrain §224** : relancer le run tout-poser sur copie vierge
fermée (même démarche §222) — le journal 1 montrera ce qu'Alice pose seule,
uniquement en cotes liées ; suppression manuelle des parasites, puis
Post-analyse (journal 2). Reste manuel : protection de branche `main`.

## §225 — Comparaison des deux journaux §224 + TOUTES les voies de création câblées

**Comparaison journal 1 (§224 EXP) / journal 2 (post-analyse après tri) :**

- **Gardées (11)** : 5 / Ø15 / 5 / Ø10 / 2 / Ø4,4 / 8 / M6 (`M<MOD-DIAM>`+
  `x1.0`, §221 suit le modèle) / Ø4 / **chanfrein natif** (785,398 lu) / R1,5.
- **Supprimées par l'utilisateur** : foret EXP « M3,3… », 12× 11,5 (essais
  segment profondeur), 1029,7 et 4,4 parasites du picking taraudage.
- **Non posée** : profondeur taraudage (13/14) — segment **non déterministe**
  (22 essais/29 refus ce run, succès fraction 0,5 au run §222).
- Voies prouvées : Add{H,V}Dimension2, AddDiameterDimension2, segments
  (intermittent), natif chanfrein (2/2), `<DIM>` §221. Voies mortes :
  picking paires taraudage, CThread (sélection), stations.

**Inventaire complet des appels de cote (recherche aide 2023, demande
utilisateur « je les veux toutes »)** — câblés §225 dans
`_creation_variantes`/`_essais_creation` (create_dim + chaînes
segment/CThread/muettes) :

- IModelDoc2 : `Add{Horizontal,Vertical,Diameter,Radial,}Dimension2` (déjà là)
- Extension : `AddDimension(x,y,z,dir)` dir Right0/Up1/Left2/Down3 ;
  `AddSpecificDimension` types Ordinate1/Angular3/Radial5/**Diameter6**/
  HorLinear11/VertLinear12/RadialLinear14/**DiametricLinear15** (Chamfer10
  déjà là) ; `AddSymmetricDimension` (EXP only)
- Post-création : `IDisplayDimension.Diametric=True` tenté en EXP (branche
  diamètre d'`apply_text`)

Hors EXP : arrêt au 1er succès (comportement antérieur + replis). EXP libre :
**chaque variante qui crée est gardée** (les deux séries EXP-only incluses),
étiquette journal = liste des voies créées. Test **AR20**. Suite 5/5,
harnais 6/6. Post-analyse : nom via `_dim_name` (casts) + `Type2` réel
(les « ? »/None des runs §222-224 venaient de la lecture directe).

**Non câblés (charte §154, décision à confirmer)** : `InsertModelAnnotations2`,
`IDrawingDoc.AutoDimension`, `AutoDimensionScheme` DimXpert — moteurs
automatiques abandonnés/spikés avant §160 ; les brancher contredit
« procédure réimplémentée, zéro API add-in ». Reste manuel : protection de
branche `main`.

## §226 — EXP TOTALE : toutes les cotes, toutes les vues, tous les appels (correction utilisateur)

Reprise franche : le §225 n'ajoutait que des variantes de création aux cotes
du schéma, sur leurs vues allouées — pas ce qui était demandé (« absolument
tout et sur toutes les vues »).

- **Toutes les vues** : en EXP, l'allocation §188 est levée partout
  (`_coupe_autorisee` + les 6 filtres `coupe != interne` conditionnés à
  `not POSE_TOUT`) — chaque cote est tentée dans la vue principale ET en coupe.
- **Toutes les cotes imaginables** (`_specs_exp`, après le schéma) : Ø et
  rayon de **chaque face cylindrique**, rayon de chaque tore, Ø de référence
  de chaque cône — étiquettes `EXP-…`, appelées sur toutes les vues,
  exceptions converties en refus journalisés (jamais d'arrêt du run).
- **Tous les appels** : `exploration_auto` (une fois, après le bilan) —
  DimXpert `AutoDimensionScheme` sur le modèle (chaîne
  `DimXpertManager(config)→DimXpertPart→GetAutoDimSchemeOption→
  AutoDimensionScheme`, aide 2023) ; `InsertModelAnnotations3` ×3 combos
  (types 32768 marquées / 8 dimensions / 557064 tout, toutes vues) ;
  `InsertModelDimensions(0)` + `InsertBaseDim` par vue ; sonde +
  tentative `AutoDimension`. Chanfrein : `AddChamferDim` et
  `AddAngularRunningDim` tentés sur la sélection dyade en EXP.
- **Garde Z0 amendée** : le scan « zéro API DimXpert » exclut le bloc EXP
  délimité `exploration_auto` (déclenché seulement si `POSE_TOUT`) — le
  moteur normal reste vérifié propre ; l'exception est explicite et testée.

Test **AR21** (allocation EXP, génération des cotes imaginées, chaîne
DimXpert + inserts journalisés sur fakes). Suite 5/5, harnais 6/6.

**Protocole terrain inchangé** : copie vierge fermée → « Tout poser » →
suppression manuelle des cotes sans sens → enregistrement → Post-analyse →
les deux journaux. Reste manuel : protection de branche `main`.

## §227 — TOUS les interdits levés en EXP uniquement (directive utilisateur)

Directive : « tu peux lever tout les interdit uniquement en mode
experimental ». Appliqué à la lettre — en `POSE_TOUT` uniquement, le mode
normal reste intégralement verrouillé (garde Z0 inchangée, bloc EXP
délimité seul excepté) :

- **Assemblage** `.sldasm` référencé : lu/tenté au lieu de l'arrêt.
- **Schéma vide** : plus d'arrêt — les cotes imaginées seules sont tentées.
- **Vues non projetables** : gardées (journalisées) au lieu d'être écartées.
- **Plafonds d'essais** (boucle `pose_spec` et paires aux stations) levés.
- **Code retour** du run EXP : les cotes imaginées comptent comme succès.
- **Surface DimXpert complète** dans `exploration_auto` : en plus
  d'`AutoDimensionScheme` (§226), `GetDimOption`,
  `InsertLocationDimension`, `InsertSizeDimension`, `GetAnnotations`.
- **Cotes imaginées** : distances entre plans parallèles ajoutées
  (`EXP-dist…`, offsets signés des faces planaires).

**Seule règle maintenue en EXP** : aucun texte figé imposé en repli
(§224, correction antérieure de l'utilisateur) — les désignations restent
pilotées `<DIM>` ; si tu veux aussi lever celui-là, dis-le.

Test **AR22** (DimXpert complet journalisé sur fakes, distances de plans
générées). Suite 5/5, harnais 6/6. Protocole terrain inchangé ; reste
manuel : protection de branche `main`.

## §228 — Classement terrain des appels de cote + 3 correctifs

Run EXP §226/227 de l'utilisateur (14/14 schéma, 8/23 imaginées) — classement :

**Fonctionnent** : `AddHorizontalDimension2`, `AddVerticalDimension2` ;
`AddDimensionExt(0)` (R1,5 posé par cette voie ce run) ; segment
cosmétique fraction 0,5 (profondeur M4 rayon 2,000 + longueur M6 rayon
2,446 — mais **intermittent** : §222 ✓ / §224 ✗ / §227 ✓) ; `<DIM>` §221 ;
`InsertModelAnnotations3(0, 32768, toutes vues)` → **25 annotations**.
**Ne fonctionnent pas** : `AddChamferDim`, `AddAngularRunningDim` (None) ;
`InsertModelAnnotations3` types 8 et 557064 (0) ; `InsertModelDimensions`,
`InsertBaseDim` (None) ; `AutoDimension` absent d'`IDrawingDoc` ;
sélection CThread et stations (inchangés) ; picking paires taraudage.
`AddRadialDimension2` sur un cercle plein rend un diamètre (valeur relue
= Ø), pas un rayon.

**Correctifs** : (1) les extras EXP chanfrein, entrelacés dans la sélection
native au run §227 (natif en échec pour la 1re fois), passent **après** la
boucle native avec sélection fraîche ; (2) `DimXpertManager` retenté par
nom de configuration (« Default » inclus) × enveloppes ext/typée/dynamique ;
(3) `_axis_of` sans clé `axis` (faces planaires) levait `IndexError`
(`_dot((),())`) — repli sur la normale, les `EXP-dist` ne crashent plus.
Test **AR23**. Suite 5/5, harnais 6/6.

Suite du protocole : tri manuel + post-analyse sur le plan du run §227
pour confirmer les survivantes. Reste manuel : protection de branche `main`.

## §229 — Verdict complet deux journaux (§228) : survivantes du tri utilisateur

Run §228 + post-analyse de l'utilisateur (« supprimé tout ce qui était
inutile ou redondant, sans m'attarder à la sur-cotation ») : **20 cotes
survivantes** (18 principale, 2 coupe), noms/types désormais lisibles.

- **Dims modèle insérées gardées (7)** : `D6` Ø15 type6, `D3` 2, `D4` 10,
  `D7` 5, `D8` 20, `D1` 4 (@Représentation de filetage1), `D2` Ø4 type6
  (@Filetage de perçage1, coupe) — `InsertModelAnnotations3` types=32768 :
  voie **confirmée par le tri**, pas seulement par la création.
- **Chanfrein** : les DEUX cotes type10 gardées — natif §220 (`RD6`) ET
  **`AddChamferDim` créé** ce run (`RD30`, sélection dyade fraîche §228) ;
  `AddAngularRunningDim` toujours refusé.
- **Segment** : profondeur M4 non posée ce run (2/4 runs), longueur M6
  posée fraction 0,75 (4/4) — intermittent confirmé, profondeur plus faible.
- **EXP-dist** : 6/10 posées (8/10/12/15/20/5), `RD40/RD41/RD43` gardées ;
  18/23/30/35 sans entité mesurée.
- **Supprimées** : toutes les valeurs parasites (11,5×10, 0, 24,8, 1082…),
  le foret EXP « M3,3… », et la désignation M6 « x1.0 » ne se retrouve pas
  telle quelle au journal 2 (Ø6 nus gardés à la place).
- `DimXpertManager` : toujours None via Extension (6 essais, configs
  dédupliquées) — §229 sonde la voie application
  (`GetApplication`/`GetAddInObject`), journalisée si présente.

Test **AR24**. Suite 5/5, harnais 6/6. Reste manuel : protection de
branche `main`.

## §230 — Verdict d'architecture : hybride InsertModelAnnotations3 + moteur maison

Réponse à « à toi de me dire quelle voie amène les meilleurs résultats »,
et application immédiate en mode normal :

**Classement final des voies (preuves terrain §222-229) :**
1. **`InsertModelAnnotations3` (marquées, types=32768)** — déterministe
   (25 annotations, 0 échec), liée au modèle, **7/7 gardées au tri**.
   Limites : cotes marquées seulement, ni désignations ni chanfrein.
2. **Moteur maison** (segment + natif + `<DIM>`) — seul à poser filetages
   pilotés et chanfrein système ; segment intermittent (prof. 2/4).
3. `AddChamferDim` (créé §228) — legacy ; natif `Specific(10)` préféré.
4. Replis : `AddDimensionExt`, types `AddSpecificDimension`.
5. Morte : CThread, stations, picking paires, `InsertModelDimensions`,
   `InsertBaseDim`, `AddAngularRunningDim`.

**§230 (mode normal)** : avant la boucle du schéma, import des dims
marquées (anti-doublon) puis **déduplication** — une cote du schéma dont
la valeur est déjà insérée est sautée (« couverte par dim insérée ») ;
filetages, profondeurs, longueurs et chanfrein restent **toujours** au
moteur maison. Modèle sans dims marquées → comportement antérieur
intact. Zéro add-in conservé (appel cœur `IDrawingDoc`, sous schéma
maison) ; l'EXP juxtapose tout comme avant. Test **AR25**. Suite 5/5,
harnais 6/6.

**Terrain attendu** : run normal sur copie vierge — journal « §230 »
(insérées + couvertes + posées maison) ; objectif 14/14 déterministe
hors segment profondeur. Reste manuel : protection de branche `main`.

## §231 — Insert retiré du mode normal : c'est lui qui surchargeait (terrain §230)

Run normal §230 de l'utilisateur : 12/14, mais doublons constatés et
rappel de règle — « en mode normal, les cotes sont sur la pièce, non en
coupe ; en coupe, seulement ce qui est à l'intérieur ».

**Méthode qui surcharge identifiée** : `InsertModelAnnotations3`
(toutes vues) posait des cotes externes en coupe (le « 8 » et le « R1,5 »
« couverts » venaient de valeurs insérées hors vue principale) et doublait
les valeurs entre vues (Ø4 présent des deux côtés) ; sa dédup par valeur
écrasait en outre les deux tronçons « 5 » du schéma en un seul. Le moteur
maison, lui, a respecté l'allocation sur tout le run (Ø4,4/M6/chanfrein en
principale, foret en coupe car interne). L'insert fait donc le même
travail **en moins bien sur le placement** → **retiré du mode normal**
(dédup §230 et appel supprimés) ; il reste dans le bloc EXP
(`exploration_auto`), augmenté d'un diagnostic des valeurs présentes
par vue après insertion.

**Segment** : ce run, profondeur ET longueur ont échoué (36/46, 72/80) —
l'intermittence reste le chantier ouvert n°1 du moteur maison.

Test **AR26** (absence du câblage normal, diagnostic EXP présent) ; AR25
conservé pour `_valeurs_cotes_presentes`. Suite 5/5, harnais 6/6.
Reste manuel : protection de branche `main`.

## §232 — Deux Ø retirés du schéma (règle chanfrein) + profondeur/longueur durcies

Terrain §231 (normal, maison seule) : 13/14 propre, allocation
respectée — mais retour utilisateur : « les deux cotes de Ø ne
servent à rien, on ne cote jamais le diametre en bout de
chanfrein. il faut remettre la profondeur de taraudage, elle a
sauté ainsi que la longueur de filetage ».

**Ø retirés du schéma (14 -> 12 cotes)** :
- **Ø4 d'embouchure** : la spec `diameter_profil` du bloc chanfrein
  est supprimée — jamais d'Ø en bout de chanfrein ; le chanfrein se
  cote jambe × angle (natif), l'Ø nominal reste celui du tronçon.
- **Ø4,4 du col** : tronçon gorge (Ø4,4 L2 entre Ø10 et Ø6)
  inférieur au nominal du filetage externe voisin — Ø non émis,
  la désignation M6 tient lieu (note au schéma).
L'EXP reste libre (Ø imaginés toujours tentés).

**Profondeur (M4) et longueur (M6) — appels prouvés, rendus
déterministes autant que possible** : la voie segment (annotation
en son milieu, valeur relue exigée) est la seule qui mesure ces
cotes (stations/CThread/muettes réfutés) ; elle passe en **3
rondes** avec `GraphicsRedraw2` entre chacune (le picking dépend
de l'état de sélection), fractions réordonnées **0,75 d'abord**
(prouvé longueur §§228/231), et le duo essaie désormais les
extrémités en type **ANNOTATION** explicite avant le type vide.

Test **AR27** (gorge + embouchure absentes du schéma, rondes
présentes) ; test A ajusté (schéma fixture 12 -> 11). Suite 5/5,
harnais 6/6. **Terrain attendu** : run normal — 12/12 si le segment
accroche la profondeur à une des 3 rondes, journal « ronde » sinon.

## §233 — Terrain §232 : 11/12, profondeur toujours invisible en coupe — ordre + diagnostic

Run §232 : schéma 12 confirmé (note gorge au journal), longueur
M6 posée **ronde 1, fraction 0,75, mode annotation** ; profondeur
M4 en échec aux 3 rondes (36 essais/rondes, picks toujours
acceptés mais jamais la valeur 8). Les rondes seules ne suffisent
pas : en coupe, le picking au point du segment cosmétique prend
systématiquement autre chose.

**Hypothèse §233** : la cote de désignation M4 (RD1, créée en
coupe avant la profondeur dans l'ordre du schéma) concurrence le
picking — ses lignes de rappel/leader sont des annotations
voisines des points du segment. Correctif : **profondeur et
longueur se posent avant les désignations de filetage** (partition
stable des specs dans la boucle de pose) — coupe vierge de cotes
au moment du picking. En renfort, **diagnostic `seg-diag`** : mode,
fraction, signe, axe radial, nom de l'entité réellement
sélectionnée (`GetSelectedObject6`) et valeur relue pour les
8 premiers essais faux — le prochain journal dira exactement ce
que le pick prend en coupe si la profondeur résiste encore.

Test **AR28** ; suite 5/5, harnais 6/6. Terrain attendu : 12/12
si l'hypothèse RD1 est la bonne ; sinon les seg-diag désignent
l'entité parasite. Reste manuel : protection de branche `main`.

## §234 — Terrain §233 : seg-diag désigne le blocage (création None en coupe) — voie hybride

Run §233 : 11/12 (mêmes cotes qu'au §232 — pas de régression de
comptage ; Ø retirés comme demandé). Longueur posée ronde 1
(repli, 0,75). Profondeur toujours absente, mais le seg-diag
tranche : aux points du segment en coupe,
- **annotation/exacte : création `None`** (le cosmétique est bien
  pris au pick, mais `Add*Dimension2` sur l'entité seule refuse
  en vue de coupe) ;
- **repli (offsets EDGE) : 11,5 relue** — la génératrice du foret.

L'ordre (profondeur avant RD1) n'a donc pas débloqué : la coupe
elle-même refuse la cote sur le seul segment cosmétique.
**§234 — voie hybride bouche réelle + fond cosmétique** : l'entité
de bouche (station extrême récoltée, sélection par objet
`_select_ent` déterministe) + un seul pick au point de fond
(extrémité du segment, modes ANNOTATION/vide/VERTEX) ; cote
entre les deux, valeur relue exigée. Diag seg-diag désormais
trié (valeurs créées d'abord) et étendu à l'hybride.

Test **AR29** ; suite 5/5, harnais 6/6. Terrain attendu : 12/12
via l'hybride, ou seg-diag hybride désignant le point de fond.

## §235 — Dossier de plans en cotation : déjà prévu (lot séquentiel) + cas limite durci

Question utilisateur : « c'est dérangeant si je sélectionne un
dossier de plan ? » — **non** : le bouton dossier de l'UI
alimente `selected_files` avec tous les `.SLDDRW` du dossier
(non récursif, §82) et la cotation les traite **l'un après
l'autre** (journal par plan `{stem}_dimxpert_journal.txt` +
`bilan_dimxpert_dossier.txt`), chaque plan étant enregistré et
fermé avant le suivant.

Durcissement §235 du seul cas limite : un **chemin de dossier**
donné au sélecteur de *fichier* (tapé/collé) — avant : le moteur
tentait d'ouvrir le dossier comme un plan. Maintenant : côté UI,
`_set_folder` partagé traite ce chemin comme une sélection de
dossier ; côté moteur CLI, refus net avec message explicatif
(retour 2, avant toute connexion SolidWorks).

Test **AR30** (garde CLI testée sans COM) ; suite 5/5, harnais
6/6. Pour le test §234 (profondeur), un fichier unique reste le
plus lisible.

## §236 — Bug de coordonnées à la récolte : les sommets de dessin sont en feuille, pas en modèle

Terrain §234 (11/12) : hybride en échec — seg-diag `3,3` (c'est le
cercle Ø3,3 de bouche que `_ents_station` trouvait seul) et
`11,5` (foret). En relisant le journal des stations :
`extrémités@[109.93, 113.43, ...]` — ces valeurs sont les stations
modèle (-20, -16.5, ...) **décalées de +129,93**, signature de
coordonnées **feuille**. Cause : `IVertex.GetPoint` sur une vue de
dessin rend le point en coordonnées feuille, alors que
`CircleParams`/`LineParams` (courbes du modèle sous-jacent)
rendent le modèle. La récolte mélangeait donc deux référentiels
depuis §164 — d'où des stations à « 0 candidat » à tous les runs
§§193-234 (les lignes aux stations ne matchaient jamais, seuls
les centres de cercles, en modèle, pouvaient matcher).

**§236** : les paramètres de la meilleure projection sont
conservés (`proj_params`) et `_vertex_point(v, vue)` convertit
feuille -> modèle via l'inverse de `sheet_point_m` (composante
normale perdue — sans effet sur les stations/rayons des vues de
côté). Les silhouettes (`_mathpoint_mm`, déjà modèle — la
principale donnait des stations justes) sont inchangées.

Effets attendus : stations réelles enfin candidates (lignes
radiales et sommets aux vraies stations), bouche de l'hybride =
vraie ligne radiale de bouche (plus le cercle), extrémités@
des stations en valeurs modèle lisibles. Test **AR31** ; suite
5/5, harnais 6/6.

## §237 — Terrain §236 : stations candidates enfin, mais projection fausse — re-choix sur lignes récoltées

Run §236 (11/12) : la conversion feuille->modèle fonctionne —
les stations trouvent **18 candidats / 18 sélections** (au lieu
de 0 depuis §193). Mais les cotes créées lisent **10,0 au lieu
de 8** : la projection retenue à la vérification n'est fausse
qu'en échelle/rotation — le contrôle « par centre » (contour
illisible) ne peut pas les distinguer, et la conversion inverse
décale les stations récoltées (entités réelles à -10 lues -12).

**§237** : tous les candidats de projection sont conservés, et
après la récolte, `_choisir_proj_harvest` re-choisit la projection
dont `proj(point modèle LineParams)` tombe sur le segment des
extrémités feuille brutes des lignes récoltées (écart médian) —
vérité terrain geometry, pas le centre seul. La conversion
feuille->modèle (§236) est différée après ce re-choix. Le détail
des stations (cercles/extrémités/sommets convertis) est journalisé
systématiquement pour l'interne.

Test **AR32** ; suite 5/5, harnais 6/6. Terrain attendu : ligne
« proj re-choisie » au diag de récolte si la coupe change de
projection, stations lisant 8, profondeur posée (12/12).

## §238 — Terrain §237 : le repère brut des sommets est à l'échelle 1 — t_raw estimé par moindres carrés

Run §237 (11/12) : aucun « proj re-choisie » — le re-choix §237
comparait la projection feuille (échelle de la vue, ex. 5:1 pour
la coupe) aux extrémités brutes, qui ne sont **pas** en
coordonnées feuille. Le détail des stations converties donne la
loi exacte : valeurs lues = **0,2 × réel − 10** sur toute la
plage (sommets@ de -14 à -10 pour des stations réelles -20..0).
Donc : les points bruts `IVertex.GetPoint` vivent dans un repère
**rotation + translation, échelle 1** (`raw = R*m + t_raw`), quand
la projection feuille applique en plus l'échelle de la vue.

**§238** : la translation `t_raw` du repère brut est estimée par
moindres carrés sur les lignes récoltées (le point modèle
`LineParams` projeté par R seul doit tomber sur le segment des
extrémités brutes), puis les sommets/extrémités bruts sont
convertis avec R seul et ce t_raw (repli : inverse §236 si
indécidable). La projection feuille §193+ (picks) est inchangée.

Test **AR32** réécrit (§238) ; suite 5/5, harnais 6/6. Terrain
attendu : diag « repère brut (§238) : t_raw=… », sommets@ aux
vraies stations (-20,-15,-10,-8,-1,0), stations lisant 8,
profondeur posée (12/12).

## §239 — Terrain §238 : conversion validée (vraies stations), hybride à 5,85 — diag par genre d'entité

Run §238 (11/12) : **conversion §238 confirmée au journal** —
`t_raw=(129.93,83.69)` estimé, stations converties vraies
(`extrémités@/sommets@ = -20,-16.5,-15,-10,-8.5,-8,-7.51,-1,0`).
Les stations profondeur retrouvent 7 entités de bouche mais
0 au fond -12 (normal : aucune arête réelle à la profondeur du
taraudage, le foret continue à -8.5). L'hybride essaie 70
combinaisons et lit **5,85** systématiquement (annotation/vide),
11,5/10 (vertex) — sans qu'on sache quelle entité de bouche ni
quel sens de cote produit cette valeur.

**§239** : `_ents_station` tague le genre de chaque entité
(ligne/sommet/cercle) ; l'hybride essaie **les deux sens** de
cote (dominant puis autre) avec re-sélection complète ; le
seg-diag inclut genre+rayon de la bouche, fn réelle, et les
`seltype/cnt` de sélection du segment (type d'entité réellement
prise au pick). Diag hybride dédupliqué (16 entrées).

Test **AR33** ; suite 5/5, harnais 6/6. Terrain attendu : les
seg-diag hybrides désignent la bouche et le sens qui donnent
8 — ou l'entité parasite exacte (seltype).

## §240 — Terrain §239 : seltype=12 était la vue ; le type CTHREAD (39) n'avait jamais été essayé

Runs normal + EXP §239 : toujours **11/12**, profondeur M4 absente.
Le diag §239 tranche trois points :

- **Bouche hybride = ligne radiale de la face**, milieu à
  r=4,57 (`ent=ligne rep_r=4.57`) : elle donne 5,85 en
  ANNOTATION/`""` (AddDimensionExt comme AddVertical — le sens
  ne change rien) et 11,5/10,0 en VERTEX.
- **`seltype=12` = `swSelDRAWINGVIEWS`** : l'index 1 de la
  sélection est la vue, pas l'entité pickée (l'entité est à
  l'index 2, jamais lue). `cnt` rendait None (`GetSelectedObjectCount`
  inadapté ; `GetSelectedObjectCount2(-1)` est la forme API).
- Le `8,0` de la liste « valeurs présentes » en coupe (EXP) est
  la valeur insérée du tronçon (§231 déjà identifié : l'insert
  met le tronçon 8 en coupe) — rien dans le journal ne le
  rattache au taraudage, et aucune voie ne lit une cote de
  profondeur existante.

**§240** : le type de sélection **`CTHREAD`**
(`swSelCTHREADS=39`) — jamais essayé — est ajouté : sélection
par nom dans la voie CThread (avant ANNOTATION), picking au
point exact du segment (`kind="CTHREAD"`) et du fond hybride.
Vérification d'état acceptant le type 39 aux index 1/2. Les
directions radiales parallèles à l'axe (points sur l'axe qui
accrochaient les voisines) sont filtrées dans segment et
hybride. Le seg-diag lit désormais l'entité réelle : `sel2/t2`
(index 2) au lieu du type de la vue.

Test **AR34** ; suite 5/5, harnais 6/6. Terrain attendu : run
normal — soit « posée : Profondeur taraudage » par CThread/
segment/hybride (t2=39 au diag), soit seg-diag avec t2 réel.

## §241 — Profondeur par import ciblé des marquées : la cote 8 que l'utilisateur voit en coupe vient d'InsertModelAnnotations3

Retour utilisateur sur §240 (journal collé encore au format
§239 — exe à reconstruire) : « je viens de te donner un texte
qui te disais comment la prendre ». Relecture du journal EXP
§239 fourni : la seule voie qui produise une cote **8,0 en
coupe** est `InsertModelAnnotations3` types=32768 (25
annotations rendues) — la valeur 8,0 figure dans les « valeurs
présentes » de la coupe après import, alors que toutes les
voies maison (stations/segment/hybride/CThread) échouent.
C'est la cote que l'utilisateur voit sur le plan.

**§241** : dernier recours de `pose_thread_length(interne)`
(hors EXP) — import ciblé des marquées
(`InsertModelAnnotations3(0, 32768, True, False, False, False)`,
même combo que l'EXP), instantané avant/après des cotes par
vue ; on garde la première cote insérée **en coupe**, à la
valeur de profondeur, dont la base de nom n'existe pas en
principale (filtre doublon inter-vues §231) ; **toutes** les
autres cotes insérées sont supprimées (pas de retour des
doublons §230/231). Cote insérée insupprimable ⇒ suppression
de la candidate tentée + `PoseAbort` (arrêt net, plan non
enregistré par ce run). EXP inchangé (l'exploration importe
déjà tout).

Test **AR35** ; suite 5/5, harnais 6/6. Terrain attendu (exe
reconstruit, copie vierge, mode normal) : « posée :
Profondeur taraudage M4x0.7 8 [… §241 cote insérée … gardée] »
et **12/12**.

## §242 — Terrain §241 : 12/12 (profondeur par segment cthread) ; M6 purgé de MOD-DIAM

Run normal §241 (exe §240+§241) : **12/12 cotes posées**,
plan propre. La profondeur est prise dès la ronde 1 par le
**segment cosmétique `cthread`** (fraction 0,75, rayon
2,000 mm, 8,00 relue, coupe) — le picking au type CTHREAD
(§240) accroche enfin la génératrice cosmétique ; la longueur
M6 suit par le même segment (4,00 relue). L'import ciblé
§241 n'a pas été sollicité : conservé en dernier recours.

Retour utilisateur sur le M6 : « toi tu le force
M<MOD-DIAM><DIM>x1.0 au lieu de <DIM> » — déjà lisible en
postanalyse §225 (préfixe `M<MOD-DIAM>`) : notre vérification
ne contrôlait que le préfixe posé, pas le symbole diamétral
réintroduit par l'affichage diamétral de la cote.

**§242** : dans `apply_text` (désignations filetage), après
pose préfixe/suffixe : `Diametric=False` forcé sur la cote,
son Dimension2 et son annotation ; purge de tout
`<MOD-DIAM>`/`Ø` du préfixe relu ; revérification complète
(préfixe == lettre, aucun MOD-DIAM dans préfixe ni texte) —
token restant = refus (cote supprimée, candidat suivant),
jamais accepté en force. La désignation pilotée redevient
`M<DIM>x<pas>` (§221), sans symbole Ø.

Test **AR36** ; suite 5/5, harnais 6/6. Terrain attendu (exe
reconstruit, copie vierge, normal) : 12/12, détail M6
« sans MOD-DIAM (§242) » au journal.

## §243 — M6 en affichage linéaire : DisplayAsLinear=True (le levier documenté, pas Diametric)

Terrain §242 : **12/12** une nouvelle fois (profondeur par
segment cthread ronde 1), M6 journalisée « sans MOD-DIAM
(§242) » — mais retour utilisateur : « pas bon pour le M6,
regarde tout est la!! » + bloc EXP. Relecture du bloc EXP :
la cote M6 naît en `AddHorizontalDimension2` sur le **cercle
Ø6** (palier cercle de `_cands_diametre`) — donc en type
**diamètre**, d'où le `<MOD-DIAM>` dans son texte. Or
`Diametric=False` (§242) bascule, d'après l'aide API,
diamètre/rayon — pas diamètre/linéaire : mauvais levier,
le token revenait malgré la purge du préfixe.

**§243** : dans la branche filetage d'`apply_text`,
`DisplayAsLinear=True` forcé **avant** l'écriture préfixe/
suffixe, sur la cote, son cast `IDisplayDimension`, son
Dimension2 et son annotation — propriété documentée :
« whether this diameter dimension is displayed as a linear
dimension ». Purge + revérification §242 conservées
(MOD-DIAM restant = refus). La désignation redevient
`M<DIM>x<pas>` en affichage linéaire, sans symbole Ø.

Test **AR37** (AR36 amendé) ; suite 5/5, harnais 6/6.
Terrain attendu (exe reconstruit, copie vierge, normal) :
12/12 et, sur le plan, « M6x1.0 » sans Ø.

## §244 — Bêtement le journal EXP : désignations filetage créées linéaires sur la paire d'abord

Retour utilisateur pendant le run §243 : « Je comprends pas
pourquoi tu essaye d inventer des trucs alors qu'en fait tout
est déjà donné ici pour les différents type de forme et
d'usinage : [journal EXP] tu ne peux pas bêtement appliquer
ça??? » Relecture du journal EXP fourni : pour chaque type,
l'appel prouvé y est déjà écrit — tronçons et Ø en
`Add{H,V}Dimension2` sur entités sélectionnées, M6 en
`AddHorizontalDimension2` + `<DIM>` pilotée, chanfrein en
natif, R en `AddRadialDimension2`, tore en `AddDimensionExt`.

**§244** : application bête de ce patron pour les
désignations filetage — dans `pose_spec(kind="thread")`, les
candidats `_cands_diametre` sont réordonnés **paire de
génératrices d'abord** (cotation linéaire, comme les cotes
Ø15/Ø10/M6 gardées du journal EXP), le cercle (type
diamètre, `<MOD-DIAM>` dans le texte) ne restant qu'en
repli. `DisplayAsLinear` (§243) conservé en garde pour ce
repli ; purge/revérification §242 inchangées.

Test **AR38** ; suite 5/5, harnais 6/6. Terrain attendu
(exe reconstruit §243+§244, copie vierge, normal) : 12/12,
M6 « sans MOD-DIAM (§242) » au journal et sans Ø sur le plan.

## §245 — Copie bête de la postanalyse de référence : 13 cotes, slots recopiés

Retour utilisateur : « arrête de te prendre la tête, c'est ça
qui fonctionne » + post-analyse de son plan de référence
(13 cotes). §245 recopie ses signatures une pour une, sans
rien inventer autour :

- longueurs 4/5/2/8 et profondeurs : valeur nue, slots vides ;
- Ø15/Ø10 : type2 linéaire, préfixe **`<MOD-DIAM>`** (token,
  plus le « Ø » littéral) ;
- M6 (nominal) : **valeur nue pilotée `<DIM>` seule**, slots
  vides (RD9 : 6.0) — fini « M »/« x1.0 » forcés (§§221-243) ;
  `DisplayAsLinear` (§243) + purge/revérification (§242)
  conservés pour le repli cercle ;
- M4 (foret Ø3,3) : désignation complète **en préfixe piloté**
  (« M4x0.7 »), valeur foret pilotée — fini le littéral figé
  en override (§218) ;
- R1,5 : préfixe **« R »** toujours écrit ;
- chanfrein : **deux** cotes type10 45° en principale (RD10
  natif + RD30) — le schéma émet la seconde copie, posée par
  `AddChamferDim` (patron EXP §228 prouvé,
  `try_addchamferdim`), jamais par les replis jambe/embouchure
  absents de la référence. Schéma : 12 → **13 cotes**.

Test **AR39** (+ B/C/U1/Y2/AC3/AD2/AR16/AR19 alignés) ; suite
5/5, harnais 6/6, golden inchangée. Terrain attendu (exe
reconstruit, copie vierge, normal) : **13/13**, puis
post-analyse à comparer slot pour slot avec la référence.

## §246 — Terrain §245 validé : 13/13 en mode normal

Run normal sur copie vierge (pièce test 2), journal complet
reçu : **13/13 cotes posées**, plan enregistré. Chaque
signature de la référence est présente au journal : M6
« valeur nue pilotée <DIM> seule, sans MOD-DIAM (§242)
(§245 référence RD9 : slots vides) » (6,00 relue,
AddHorizontalDimension2 sur la paire) ; M4 « désignation en
préfixe piloté, valeur foret pilotée (§245 référence M4) »
(3,30 relue, coupe, après les refus attendus du picking
cosmétique) ; Ø15/Ø10 « Ø présent » (token <MOD-DIAM> §245) ;
R1,5 « R sans Ø (§245) » ; chanfrein natif posé (785,398…
relue, valeurs système) **et** « chanfrein AddChamferDim
§245 posé [type=10, 785.398… relue] » — la seconde cote
type10 de la référence est obtenue en normal. Profondeur
M4 par segment (8,00, ronde 1), longueur M6 par segment
(4,00, ronde 1). Aucun code modifié en §246 : consignation
terrain seule. Reste le contrôle visuel utilisateur sur le
plan (rendu des slots) et la protection de branche main
(manuelle, inchangée).

## §247 — À la lettre : normal = import des annotations du modèle, RD en repli

Run EXP §246+ (vues Vue de mise en plan4 / Vue en coupe E-E)
puis tri manuel utilisateur et post-analyse : **14 cotes
gardées, toutes importées du modèle** (D@Esquisse1 ×8,
D@Chanfrein1 jambe+angle, D@Congé1 R, D@Représentation
longueur, D@Filetage profondeur+Ø4). Types gardés : Ø en
**type6** (Ø6/Ø10/Ø15/Ø4,4/Ø4 taraudage nominal), angle
chanfrein en **type3**, jambe/longueurs/profondeur/longueur
filetage en type2 (overall 20 conservé), R en type5.
**Zéro cote créée RD conservée** (ni type2 à préfixe token,
ni type10 ×2 de §245). Retour utilisateur : « tu as juste à
appliquer ça à la lettre » + « tu ne remarque rien sur le
type de cote que j'ai gardé ? ».

**§247** : en mode normal, `_import_modele_247` appelle
`InsertModelAnnotations3(0, 32768, True, False, False,
False)` (arguments exacts du journal EXP §226/§241), garde
toutes les cotes importées (rien supprimé, rien créé),
énumère chacune au journal (nom/valeur/type) et fixe le
compteur final. Les créations RD (§246, 13/13) ne tournent
que si l'import rend vide. EXP inchangé. Le schéma §245
(13 cotes) reste journalisé et pilote le repli. Test
**AR40** ; suite 5/5, harnais 6/6. Terrain attendu (copie
vierge — un plan déjà coté doublerait les importées —
normal) : « §247 : 14 cote(s) importée(s) gardée(s) »,
terminé 14/14, post-analyse identique à la référence
(12 principale + 2 coupe).

## §248 — Règle rappelée appliquée à l'import : ni doublon inter-vues, ni extérieur en coupe

Retour utilisateur : « je rappelle la règle qu'il faut
appliquer : pas de doublons entre les vues, sur les coupes,
uniquement ce qui est à l'intérieur, rien d'autre ». Elle
s'applique au chemin §247 (l'import rend les annotations
dans plusieurs vues : 28 rendues pour 14 uniques dans la
post-analyse de référence). **§248** : `_import_modele_247`
groupe les importées par définition (D@feature) —
extérieur gardé en **principale seule**, intérieur
(features de taraudage interne, `source_feature` des faits)
gardé en **coupe seule**, toutes les autres copies
supprimées, journalisées (« doublon inter-vues » /
« intérieur gardé en coupe seule » / « extérieur : rien
d'autre en coupe ») ; insupprimable → `PoseAbort`, arrêt
net sans enregistrement (§175). Import entièrement
nettoyé à vide → repli créations RD (§246, déjà conformes
à la règle par l'allocation §188). EXP inchangé (POSE-TOUT
garde tout, tri manuel). Test **AR41** ; suite 5/5,
harnais 6/6. Terrain attendu (copie vierge, normal) :
« §248 : 14 gardée(s), 14 supprimée(s) », terminé 14/14 —
post-analyse identique à la référence (12 principale +
2 coupe, l'intérieur en coupe seule).

## §249 — Bug terrain §248 corrigé : l'intérieur est le COSMÉTIQUE, pas le parent

Run normal §248 reçu : les deux cotes du taraudage interne
(Ø4 type6 et profondeur 8, `D@Filetage de perçage1`) sont
gardées en **principale** et supprimées en coupe (« doublon
inter-vues ») — la coupe finit vide. Cause : la détection
d'intérieur §248 comparait le segment feature des noms
importés (`Filetage de perçage1` = le cosmétique) aux
`source_feature` des faits, qui portent le nom du **parent**
HoleWzd. **§249** : `faits_arbre` stocke `cosmetic_name`
(both branches CosmeticThread et HoleWzd), et §248 teste
les deux noms (`source_feature`, `cosmetic_name`) des faits
internes. Test **AR42** (arbre factice HoleWzd+cosmétique :
nom du cosmétique retrouvé ; externe inchangé) ; suite 5/5,
harnais 6/6. Terrain attendu (copie vierge, normal) :
Ø4/profondeur « gardés en coupe E-E » (« intérieur gardé en
coupe seule » pour leurs copies en principale), 12 en
principale + 2 en coupe, terminé 14/14.

## §250 — Chanfreins : créés type10 jambe×angle, importés écartés

Post-analyse §249 reçue (« voilà, là c'est bon » pour le
reste) avec une correction : les deux chanfreins importés
(jambe 1,0 type2 + angle 785,398 type3, `D@Chanfrein1`)
sont remplacés à la main par **une cote créée type10**
(RD1, jambe×angle pilotée). Retour utilisateur : « pour les
chanfreins, je veux ceux qui sont cotés avec la jambe comme
avant, pas ceux qui sont importés ». **§250** : au
nettoyage §248, les importées de feature chanfrein
(`source_feature` des faits chamfer) sont **toujours
écartées** (« chanfrein importé écarté (§250) ») ; quand
l'import réussit, la boucle de pose ne garde que le
chanfrein de base (hors copie `double_chamfer` §245),
posé par le chemin natif éprouvé (§246). Le compteur
final = importées gardées + chanfreins de base. Import
vide → repli §246 complet inchangé (double chanfrein).
Test **AR43** (AR40 amendé) ; suite 5/5, harnais 6/6.
Terrain attendu (copie vierge, normal) : 12 importées
gardées + chanfrein natif type10 créé, copies importées
du chanfrein supprimées, terminé **13/13** — post-analyse
identique à celle reçue (11 principale + 2 coupe).

## §251 — Procédure généralisée : cotes dites, intérieur visible par coupe, chanfreins remplacés

Validation §250 (« c'est parfait ! ») puis procédure pour
toutes les pièces à venir, énoncée par l'utilisateur :
importer uniquement les cotes dites (comme pièce test 2),
en coupe ne garder que l'intérieur **des éléments visibles**
dans cette coupe (plusieurs coupes possibles), supprimer
l'intérieur des vues non-coupe, remplacer les chanfreins.
**§251** généralise le nettoyage §248/§250 en conséquence :
(1) filtre de types — seules les cotes de référence
(**types 2/5/6**) survivent à l'import, les autres types
sont écartés (« type hors référence écarté (§251) ») ;
(2) visibilité par coupe — pour chaque taraudage interne,
le contexte (face, stations, rayons foret/cosmétique)
est testé sur la géométrie récoltée de chaque coupe
(`_visible251` : génératrices axiales au rayon dans les
stations) ; l'intérieur est gardé dans la première coupe
**où l'élément est visible**, supprimé des autres coupes
(« élément non visible dans cette coupe ») et des vues
non-coupe (inchangé) ; visible nulle part → supprimé
partout, journalisé (« élément visible en aucune
coupe ») ; (3) chanfreins remplacés inchangés (§250).
Pièce test 2 inchangée (une coupe, élément visible) :
terrain attendu identique §250, **13/13**. Test **AR44** ;
suite 5/5, harnais 6/6.

## §252 — Pièce test 4 : vue non vérifiable gardée, visibilité toute vue, callout du trou

Référence utilisateur pièce test 4 (post-analyse EXP
triée : 28 cotes — plan5 : 10, coupe A-A : 11, plan7 : 7)
comparée au run normal §251 (13 gardées, 22 supprimées,
chanfreins 1/8). Écarts corrigés :

- **vue plan5 exclue à tort** (projection non vérifiable,
  écart centre 25 mm) : en normal elle reste dans les vues
  (`proj_ok=False`), récolte sautée, mais l'import §247
  l'énumère et la nettoie comme les autres (§251 la
  perdait : ses copies restaient sur le plan) ;
- **visibilité intérieur** : testée dans **toute vue** —
  cercle du trou vu de face (rayons foret/cosmétique dans
  les cercles récoltés) en plus des génératrices axiales ;
  gardée dans la première vue où l'élément est visible
  (G1 Ø13,157 reste en plan5 comme la référence) ;
- **callout du trou** : une importée dont le préfixe porte
  la désignation du taraudage (`M6x1.0 - 6H A TRAVERS TOUT`,
  tokens `<HOLE-…>`) remplace les cotes simples de ce trou
  (Ø/profondeur supprimés, « remplacé par le callout ») ;
  la fusion des faits identiques garde tous les noms de
  cosmétiques (`cosmetic_names` : les deux trous M6) ;
- **chanfrein natif en coupe** autorisé en normal (les
  génératrices vivent dans le profil coupé ; ordre des vues
  inchangé : principale d'abord) ;
- extérieur rendue seulement en coupe : **gardée en coupe**
  au lieu d'être supprimée (« jamais perdu »).

Test **AR45** ; suite 5/5, harnais 6/6. **Écart restant
connu** : placement `Esquisse2`/`Enlèv. mat.-Extru.3`
(référence : coupe A-A ; §252 : plan7, première principale)
— règle de distinction Esquisse1(plan7)/Esquisse2(coupe)
demandée à l'utilisateur. Terrain attendu pièce test 4 :
plan5 couverte (ØG1 gardé, callouts gardés, simples M6
supprimés), chanfreins type10 en coupe.

## §253 — Enlèvement de matière : coupe systématique

Règle utilisateur (pièce test 4, réponse à l'écart
Esquisse2/Enlèv. mat.) : « un enlèvement de matière est
forcément dans une coupe pour la profondeur… on mettra
systématiquement la partie enlevée dans une coupe ».

- `faits_arbre` extrait `removals` = {fonction, type,
  esquisse profil} : détection par type API (« cut » dans
  GetTypeName2 : ExtrudeCut, CutExtrusion…) OU par nom
  (FR « Enlèv. mat.-… », EN « Cut-Extrude… », Pocket) ;
  esquisse profil = sous-feature esquisse directe, sinon
  esquisse top-level consommée juste avant dans l'arbre ;
- nettoyage §248 : `_noms_coupe253` (fonction + profil) —
  branche avant l'intérieur : première copie en coupe
  gardée (« §253 enlèvement gardé en coupe »), les autres
  supprimées (motifs §253) ; repli nom seul si l'arbre
  n'a pas livré le type ; la détection est journalisée en
  tête du nettoyage pour confirmation terrain ;
- pièce test 4 : `D1@Enlèv. mat.-Extru.3` 4,0 (profondeur)
  et les cotes de son esquisse profil basculent en coupe
  A-A, comme la référence 28 cotes.

Test **AR46** ; suite 5/5, harnais 6/6. Limite connue :
le repli RD (import vide) ne crée toujours pas de cote de
profondeur d'enlèvement (schéma §245 inchangé).

## §254 — Régression pièce test 2 (§252) : la coupe visible prime

Retour terrain utilisateur : pièce test 2 recotée après
§253 — plus de cotes en coupe, migrées vers la principale.
Cause (§252, pas §253 dont le sens est inverse) : le garde
intérieur était devenu « première vue où l'élément est
visible », exigence coupe retirée ; or `_visible251` est
vrai en principale via les génératrices **cachées**
récoltées (`_lignes_axiales` ne filtre pas le caché) — la
copie principale, énumérée en premier, était gardée et la
copie coupe supprimée.

Correction : `_vis254` collecte les copies visibles, puis
la priorité va aux copies **en coupe** ; le repli
« toute vue visible » (§252) ne sert que si aucune copie
n'est visible en coupe (trou vu de face, G1 plan5 pièce
test 4 — comportement préservé). Motif « non visible dans
cette coupe » étiqueté §254.

Test **AR47** (+ assertion AR44 alignée) ; suite 5/5,
harnais 6/6. Terrain attendu : pièce test 2 sur copie
vierge → Ø/profondeur du Filetage de perçage1 de nouveau
en coupe ; pièce test 4 inchangée (plan5).

## Règle de méthode — non-régression terrain (post-§254)

Régression pièce test 2 introduite par §252 (retour
utilisateur) : une règle validée terrain ne se modifie
plus sans rejeu. Avant tout changement du
nettoyage/garde, les scénarios déjà validés (pièce test 2
§250 : intérieur en coupe malgré les génératrices cachées
visibles en principale ; pièce test 4 §252/§253 : plan5,
callout, enlèvement en coupe) sont rejoués contre le vrai
code de sélection — test fonctionnel, pas de chaîne source
(la forme AR45 qui a laissé passer §252 est insuffisante).
Si le rejeu ne peut pas conduire le vrai code, le
changement n'est pas livré tant que le harnais de rejeu
n'existe pas. La validation terrain reste l'arbitre, mais
elle ne doit plus servir de test de non-régression.

## Terrain §254 — pièce test 2 conforme ; écarts pièce test 4 ouverts (§255)

Pièce test 2 (journal utilisateur) : **13/13**, conforme
§250 — intérieur revenu en coupe E-E, §253 « aucun »
enlèvement à juste titre. Pièce test 4 (journal +
image-1 référence utilisateur vs image-2 Alice) :
19 gardées import + 4 chanfreins posés / 27, contre 28
en référence. Écarts relevés, **aucun corrigé** (règle de
méthode : réponses utilisateur + rejeu d'abord) :

- **Esquisse5 en coupe à tort** : `30@Esquisse5` et
  `D1@Esquisse5` gardés en coupe A-A (§253 : Esquisse5
  détectée profil d'Enlèv. mat.-Extru.1/2), la référence
  les garde en plan5 — et `D2@Esquisse5` reste en plan5
  (pas de copie coupe) : l'esquisse est éclatée ;
- **Esquisse1 Ø en plan5** : `D1/D2@Esquisse1` (Ø50/Ø100)
  gardés en plan5 (première non-coupe), référence : plan7
  avec D3/D4 (eux bien en plan7) ;
- **G1 supprimé partout** : `D2@Filetage de perçage3`
  Ø13,157 « visible en aucune vue (§252) » ×3 — plan5 non
  récoltée (projection non vérifiable) donc sans cercles,
  absent des génératrices de coupe ; référence : plan5 ;
- **callouts absents** : aucun groupe callout dans
  l'import (48 rendues, zéro callout) — les 3 callouts de
  référence (fraise 9,4×90°, M6 - 6H, spotface Ø8) étaient
  des créations EXP ; les Ø6 simples des Filetage1/2
  restent en coupe à la place ;
- **chanfreins** : 4/8 posés en coupe mais jeu faux
  (1×785 + 3×2356 vs 2+2 en référence, 4 échecs
  « aucune génératrice au demi-angle ») ;
- **D3@Répétition circulaire1** (349°, type3) absent de
  l'import et exclu par le filtre §251 (2/5/6), présent
  en référence plan5.

Confirmés conformes test 4 : Extru.3 + Esquisse2 en
coupe, Congé1/2, Esquisse12 en plan5, D3/D4 en plan7.
Questions posées à l'utilisateur (profil d'esquisse →
vue de vraie grandeur ? une esquisse = une vue d'attache ?
création des callouts en normal ? repli « jamais supprimer
un intérieur partout » ? type3 Répétition ?).

## §255 — Q1/Q2/Q4 appliquées : vue d'attache des esquisses, repli G1

Réponses utilisateur : Q1 oui (les cotes d'une esquisse
vont dans la vue où son profil est vu en vraie grandeur),
Q2 oui (une esquisse = une seule vue d'attache), Q4 oui
(un intérieur invisible partout mais présent en vue non
récoltée y est gardé). Q3/Q5 reformulées en langage simple
(callouts à fabriquer ? 349° de répétition voulu ?),
en attente de réponse.

Méthode (règle post-§254 tenue) : d'abord le rejeu
fonctionnel AR48 conduisant le vrai `_import_modele_247`
avec de faux objets COM — S1 (pièce test 2 §250/§254)
passait déjà, S2/S3 échouaient exactement sur les écarts
terrain test 4 ; puis le code ; rejeu vert ensuite.

- `faits_arbre` exporte `sketches` (noms des esquisses
  de l'arbre, sous-features comprises) ;
- **vue d'attache** d'une esquisse au nettoyage : la vue
  rendant le plus de ses cotes (compté sur l'énumération
  de l'import) ; à égalité non-coupe d'abord, puis ordre
  des vues ; toutes ses cotes y sont gardées (motif
  « esquisse gardée dans sa vue d'attache (§255) ») —
  Esquisse1 -> plan7, Esquisse5 -> plan5, Esquisse2 ->
  coupe sur pièce test 4 (rejoue la référence) ;
- **§253 recentré** : seule la fonction d'enlèvement est
  forcée en coupe ; son esquisse profil suit sa vue
  d'attache et n'est plus déplacée en coupe à tort ;
- **Q4** : intérieur sans copie visible nulle part mais
  présent dans une vue non récoltée (géométrie absente —
  plan5 à projection non vérifiable) : gardé là
  (« (§255 repli vue non récoltée) » au journal) — le Ø
  G1/4 13,157 revient en plan5.

Tests **AR48** (rejeu 4 scénarios) + **AR49** ; suite 5/5,
harnais 6/6. Restent ouverts : callouts (Q3), 349°
répétition (Q5), jeu de chanfreins créés faux sur test 4.

## §256 — Callouts de trous fabriqués en normal (Q3 oui) ; Q5 retirée

Q3 : **oui** — l'utilisateur fournit les patrons verbatim
lus dans les trous (tête fraisée / taraudage / lamage).
Q5 : **retirée** — pas de 349° sur le plan de référence
(image-1) ; c'était une erreur de transcription EXP de
ma part, le type3 reste exclu (§251) sans conséquence.

- `IWizardHoleFeatureData2` lit en plus CounterBore/
  CounterSink (diamètres/profondeur en mm, angle via
  `_angle_depuis_brut`) ;
- `faits_arbre` exporte `holes` : un fait par HoleWzd
  (Ø, profondeur, désignation, cosmétique, fraisage,
  lamage), trous simples inclus, dédupliqué par fonction ;
- `_callouts_depuis_trous` : une signature par
  (kind, Ø cible, désignation, fraisage, lamage) —
  `<NUM_INST>` porte la multiplicité ; taraudage =
  désignation métrique M cohérente avec le Ø cosmétique
  (G1 tuyauterie et faux « M41 » du G1/4 exclus) ;
- `_cree_callouts_256` (après les chanfreins, import OK) :
  cote diamètre sur le cercle cible récolté en vue pleine
  (récolte locale si la vue n'a pas été récoltée), valeur
  relue vérifiée, préfixe = patron utilisateur
  (`<NUM_INST>…<hw-…>`, écrit via `set_literal_verified`,
  relu au journal — l'extension des jetons par SW ne se
  prouve qu'au terrain) ; échec = callout supprimé
  vérifié, simples conservées ;
- `_supprime_simples_callout` : seulement si le callout
  est créé, les simples du même trou sont supprimées
  (discipline §175) ; compteurs « terminé » ajustés.

Tests **AR50** (suppression des simples, vrai code) +
**AR51** (3 signatures, exclusions) — écrits avant le
code, rouges puis verts ; AR48 toujours vert. Suite 5/5,
harnais 6/6. Terrain attendu test 4 : 3 callouts créés
(taraudage M6 Ø5 en plan5, fraise Ø9,4 en plan5, lamage
Ø8 en plan7), Ø6 simples des M6 supprimés, G1 Ø13,157
toujours en plan5. Reste le jeu de chanfreins (§257).

## Historique des références

- 2026-12-21 — référence pièce test 2 mise à jour : 6 apparu(s). création initiale de la référence pièce test 2 (sortie actuelle de l analyse)

## §257 — Terrain §256 non concluant, doc officielle : callouts IMPORTÉS (bit 1048576), angles type3 admis — rejeu AR52/AR53 fait, terrain test 4 à refaire (2026-09-03)

Instruction utilisateur après le run test 4 (§256) : « pas concluant du tout. regarde la doc solidworks
pour la cotation des trous lamés, fraisés, taraudés, lisse, etc... quand c'est fait depuis au dessus et
en utilisant l outil de cotation "symbole pour le perçage" » + signalement angles : « Je vois qu'alice
n arrive pas a extraire les angles des répétition circulaire, ni les angles coté alors que pour l angle
coté dans l esquisse du 3D, j avais bien coché "marquer la cote à importer dans une mise en plan" ».

**Doc officielle consultée** (help.solidworks.com 2019/2022) :
- `InsertModelAnnotations3` : `Types` = OU bits `swInsertAnnotation_e` — 32768 marqué pour le plan,
  1048576 **hole callouts** (« Symbole pour le perçage » côté import : SolidWorks génère les callouts
  ET étend les `<hw-…>`), 8 dimensions. `DuplicateDims` = éliminer les doublons (True) ; `HiddenFeatureDims`
  = coter aussi les entités cachées (True) ; `AllViews` = toutes les vues (True).
- `AddHoleCallout2(X,Y,Z)` : « the user must click OK in the dialog » — clic humain requis, inutilisable
  en batch → écarté.

**§256 abandonné au profit de §257** : création manuelle rejetée — jetons `<hw-…>` bruts sur la cote
ordinaire créée (terrain), fraise refusée en plan5 (« projection absente »), taraudage M6 sans signature.
Nouveau : 1er import `32768 | 1048576` (callouts générés par SolidWorks) ; les callouts dont la valeur
matche une signature (lamé Ø8, fraise Ø9,4, taraudage M6 foret Ø5) remplacent leurs simples (§252/§257),
ceux hors signatures (tuyauterie G…) sont écartés et le Ø simple conservé (référence test 4 : Ø13,157).
**Cible taraudage assouplie** : Ø HoleWzd lu 0/absent au terrain — le foret du fait filetage devient la
cible principale (AR52).

**Angles (§257)** : le 1er import normal ne rendrait que marquées + callouts ; les angles cotés non
marqués (répétition circulaire) et les marquées éventuellement filtrées n'arrivent pas. 2e import
`8 | 32768` hidden=true, **garde snapshot** : avant le 2e, on photographie l'existant par vue (clef
`D@feat`/`RD`) ; seule une cote type3 hors snapshot survit (les autres sont doublons rendus seulement
ici → supprimées « rendu seulement par le 2e import » — anti-flood sans casser le test 2 validé).
Admission type3 hors angle-de-chanfrein (`_hors_ref251` 2/3/5/6, branche chanfrein inchangée) : angle
d'esquisse marqué (20° Esquisse8) et angle de répétition gardés en principale (schéma §248).

**Rejeu fonctionnel** : AR50 (création manuelle) **remplacé** par AR53 — S6 angles type3 gardés sauf
chanfrein ; S7 callout M6 importé gardé en plan5 + Ø6 simples remplacés, callout G1 sans signature
écarté + Ø simple conservé ; S8 garde snapshot (linéaire du 2e import écartée, angle gardé).
AR51 aligné (valeurs, plus de patrons) + AR52 (foret → cible). Suite 5 fichiers + harnais verts.
**À refaire au terrain** (test 4) : (1) le callout importé affiche-t-il les jetons étendus ? (2) les
callouts arrivent-ils (bit 1048576) ? (3) les angles marqués/non marqués arrivent-ils par le 2e import ?
(4) jeu de chanfreins toujours faux (1×785 + 3×2356) — chantier suivant.

## §258 — Terrain §257 test 4 (« gros progrès mais pas parfait ») : marquées du 2e import restaurées, callouts de fentes écartés, tuyauterie assumée, angles extraits — rejeu AR54 fait, terrain à refaire (2026-12-21)

Journal + images terrain §257 (pièce test 4 copie, terminé 27/31) : les 3 callouts
s'affichent étendus (M6x1.0-6H, fraise Ø9,4x90°, lamage Ø8 prof. 4) — **§257 validé sur ce
point**. Défauts relevés par comparaison à l'image référence de l'utilisateur :
1. **D1/D2@Esquisse5 supprimées** (« rendue par le 2e import seulement ») : les 10 (haut
   gauche / centre) et le 6 (fente, haut) manquent au plan Alice ; en §255 elles vivaient.
2. **4 callouts « 6 X16 »** sur la même fente (RD1/RD5/RD6/RD7, valeur 3 type5) : groupe RD
   non détecté callout (ni jeton au préfixe, ni IsHoleCallout fiable) → gardés à tort.
3. **Angle 20° toujours absent** : aucun D1@Esquisse8 dans le nettoyage (les 3 imports
   §257 ne le rendent pas) — et la valeur brute lue en degrés×1000/57,3 expliquait le faux
   « 349° » d'EXP (0,349 rad × 1000).
4. Callout G1/4 (Ø11,8) gardé et Ø13,157 supprimé par le §252 littéral : conforme à
   l'image référence (texte « G1/4 »), mais contraire au dessein §257 — assumé §258.
5. Chanfreins : 4 étiquettes « 1×45° » visuellement justes, mais 8 specs tentées
   (4 posées 785/2356, 4 « non posée ») — doublons de specs, à traiter ensuite si besoin.

**Correctifs §258** (rejeu fonctionnel d'abord : S8 refait en 3 temps, S7 révisé, AR54) :
- **Imports en 3 temps** : 1) marquées+callouts (S1) ; 2) marquées hidden — ses nouveautés
  sont admises (`_marquees258`, D1/D2@Esquisse5 restaurées) ; 3) général hidden — seuls
  les type3 nouveaux entrent (anti-flood conservé pour le linéaire).
- **Callouts** : à l'import sur copie vierge, tout groupe `RD…` est un callout généré ;
  il ne survit que s'il matche une signature (valeur, ou désignation — signature ou fait
  filetage — dans préfixe/texte0). Fentes « 6 X16 » sans signature → écartées.
- **Tuyauterie** : signature « tuyauterie » (G/R…) dans `_callouts_depuis_trous` —
  valeurs [foret du fait filetage, nominal] ; le callout G1/4 est gardé, son Ø simple
  remplacé (S7 révisé, AR51 aligné 4 signatures).
- **Angles** : `faits_arbre` extrait les cotes type3 d'esquisse (`angles`, nom@sketch,
  degrés) — journalisés ; s'ils ne sont pas rendus, tentative d'import marquées en vue
  pleine active avec placement d'esquisse (`UsePlacementInSketch=True`) ; valeur type3
  journalisée en degrés (plus de 349).
**À refaire au terrain** : D1/D2@Esquisse5 présentes ? « 6 X16 » disparus ? angle 20°
rendu (import placement) ? callout G1/4 inchangé ? Puis chanfreins (specs doublons).

## §259 — Terrain §258 : 10/6 revenus, fentes parties, G1/4 nickel ; angle D3 gardé mais invisible → repositionnement visible — rejeu AR55 fait, terrain à refaire (2026-12-21)

Retours utilisateur terrain §258 (test 4, 26/30) : « Le 10 et le 6 sont-ils revenus ? oui ·
les 6 X16 ont-ils disparu ? oui · l'angle 20° apparaît-il ? non · le callout G1/4 est-il
inchangé ? il est nickel ». Le journal précise le non-dit : `D3@Répétition circulaire1`
est **gardée en plan5, valeur=20.0 type=3** (rendue par l'import marquées hidden §258) —
la cote existe mais n'est pas visible sur le plan (texte/arc importés au centre, sous le
carré central). Aucune ligne « angles extraits » : l'extraction §258 ne lisait que les
esquisses (D1@Esquisse8 non lue), pas les display_dimensions du motif de répétition.

**Correctifs §259** (doc officielle `IAnnotation.SetPosition2` / `IView.GetOutline`) :
- `faits_arbre` extrait aussi les angles type3 des **motifs de répétition**
  (pattern/répétition, display_dimensions du motif) — l'angle de chanfrein reste exclu.
- Une cote d'angle **gardée** est rendue visible (`Annotation.Visible`) et repositionnée
  par `SetPosition2` (texte décalé coupé le temps du déplacement, restauré ensuite) :
  centre bas de sa vue, 12 mm sous le contour (`GetOutline`) — journal `§259 angle …
  repositionné visible (avant=… -> …)`.
Rejeu : S9 (angle gardé + position (0,1 ; −0,012) m vérifiée sur mock), AR55 (extraction
motif, chanfrein exclu) ; AR48-suite intacts. Suite 6 fichiers verte.
**À refaire au terrain** : l'angle 20° est-il visible (texte sous la vue du haut) ?
Reste le chantier chanfreins : 8 specs tentées, 4 posées (1×785 + 3×2356), 4 « non posée »
— dédupliquer les specs par feature/position si le plan montre des doublons.

## §278 — Terrain §277 : export en échec de marshalling COM (VARIANT refusé par l'enveloppe typée, ExportData="" en type mismatch) -> matrice de voies typé+entiers / dynamique+byref ; purge journalisée sur copie vierge (test 3 revalidé 18/18, fichier maintenant sauvé avec 18 cotes = terrain purge) — terrain à refaire (2026-12-21)

**Terrain §277 (deux journaux utilisateur)** :
- **Export pièce test 2 : PDF/DXF/STEP tous ÉCHEC**, locaux au
  marshalling `SaveAs2` : enveloppe typée + `VARIANT` byref ->
  `TypeError: int() argument ... not 'VARIANT'` ; données PDF
  dynamiques dans l'enveloppe typée et `SaveAs` typé+VARIANT ->
  « Python instance cannot be converted to a COM object » ;
  STEP (modèle bien trouvé : `pièce test 2.SLDPRT` via les vues)
  -> `com_error (-2147352571, 'Le type ne correspond pas.', arg 4)`
  avec `ExportData=""`. Ouverture du plan et résolution du
  modèle : OK des deux côtés.
- **Purge pièce test 3 : « §277 purge demandée : 0 cote(s)
  existante(s) »** — la copie lancée était déjà vierge de cotes ;
  la cotation (§275 inchangé) repart et finit **18/18, plan
  enregistré et fermé**. Conséquence heureuse : le fichier
  `pièce test 3.SLDDRW` contient maintenant 18 cotes — le
  prochain run avec la case cochée est le vrai terrain de la
  purge (attendu : « purge terminée : 18/18 supprimée(s),
  0 restante(s) »).

**§278 implémenté** : `_sauve_export277` réécrite en matrice de
voies étiquetées au journal, patrons éprouvés du dépôt —
(1) `SaveAs2` enveloppe **typée + entiers simples** (comme le
`Save3` qui enregistre le plan), `ExportData=None` hors PDF,
données PDF **typées** (`_app_typee(sw).GetExportPdfData()`) pour
le PDF ; (2) `SaveAs2` **dynamique + byref VARIANT**, données PDF
dynamiques ; (3-4) replis PDF sans données ; (5) `SaveAs` typé ;
(6) dernier repli dynamique chaîne vide. Succès toujours =
fichier présent non vide. Rejeu AR70 (boucle de voies sur doubles
: succès seulement sur fichier produit, échec détaillé) ; suite
6 fichiers verte.
**Terrain à refaire** : export pièce test 2 (bilan
`pdf=OK dxf=OK step=OK` ou détail des voies au journal) ; purge
pièce test 3 case cochée (18/18) ; puis terrain test 5 §275.

## §302 — Standbys levés (utilisateur) : test 5 = attaches des cotes importées ; test 4 = ShowNamedView2 avant création de vue — terrain à refaire (2026-12-21)

**Décision utilisateur** : « on leve les stand by » — reprise
des deux chantiers mis en pause (test 4 §269E, test 5 §293),
sur la base des journaux terrain §301 (test 4 27/31,
test 5 26/28).

**Test 5 — voie §302 (attaches)** : les copies importées
`D1@Coin-brisé2`/`D@Chanfrein1`, supprimées au §248
(§250/§272), prouvent que la diagonale est dimensionnable
dans leurs vues — mais ni le picking au point milieu (§292),
ni les silhouettes muettes (§281), ni les paires de sommets
(§285/§290) ne créent la type10. Nouveau : au §248, avant
suppression, `_attache_chamfrein302` lit les entités attachées
(`IAnnotation.GetAttachedEntities2`, repli `GetAttachedEntities`)
et le 1er point de leader (`GetLeaderPointsAtIndex`) de la
cote importée ; captures stockées par vue+feature dans
`geoms[("attaches302", id(vue))]`, journalisées
(« §302 attache chanfrein … »). `try_planar_chamfer` essaie
en priorité ces entités (ordre, inverse, seules ; points
leader puis position) avec la vérification système stricte
inchangée — SolidWorks désigne lui-même les arêtes de SA cote.

**Test 4 — voie §302B (vue temporaire)** : le patron documenté
sur SolidWorks réel (swforge) — `CreateDrawViewFromModelView3`
ne rend que si la vue nommée existe **affichée** dans le modèle
ouvert. Avant chaque création : modèle retrouvé via
l'application du plan (`GetApplication` → `_trouver_doc`),
`ShowNamedView2("*Front/*Top/*Right")` journalisé, puis
création essayée à (0.05, 0.05) et (0.15, 0.15) sur les
4 enveloppes ; vue temporaire activée avant son import.
Si la création rend, §268E déroule inchangée (import →
candidates → `AttachAnnotation(2)` → plan5).

AR90 ; suite 6 fichiers verte. **Terrain à refaire** (exe
reconstruit) : test 5 — lignes « §302 attache chanfrein » au
§248 puis « chanfrein plan §302 attaches … natif posé »
(attendu 28/28) ; test 4 — lignes « §302B ShowNamedView2 » /
« §302B création » (résultat non-None attendu), puis §268E.

## §301 — Terrain §§299-300 : §299 validé partout ; listage des bulles §300 corrigé (GetAnnotations) — terrain bulles à refaire (2026-12-21)

**Terrain (6 plans, exe §§299-300)** :
- **§299 validé** : test 3 **18/18** (RD1 gardé, RD2-RD5
  supprimées §257 — plus au motif profil — chanfrein plan
  posé) ; test 5 **26/28** (`Epaisseur@Tôlerie` gardée en
  plan1, `D4@Pli d'arête1` écartée §272, RD §257 ; chanfreins
  5×45°/3×45° toujours non posés, picking §292 → None) ;
  test 4 **27/31** (§248 23 gardées — RD2/RD3/RD4 plan5 et
  RD1 plan7 restaurées vs 19 au §298 — 4 chanfreins coupe
  posés, 4 non posés ; standby §268E inchangé).
- Non-régressions : test 1 **9/9 + bulle** « UPE 140 »,
  test 2 **13/13**, test 6 **1/1 + bulle** « Bosch 30×30L ».
- **Anomalie §300** : la purge annonce « 0 bulle(s) » en
  test 1/test 6 alors qu'une bulle §296 des runs précédents
  est enregistrée dans le plan — le listage par chaîne
  `GetFirstAnnotation3`/`GetNext3` (annotations en lecture
  seule) + cast `INote` ne voit pas les bulles au terrain ;
  une bulle est reposée par-dessus.

**Correctif §301** : `_bulles_vue300` passe par
`IView.GetAnnotations` (objets modifiables, guide officiel),
note via `GetSpecificAnnotation`, `IsBomBalloon` lu par
`_val` (propriété ou méthode selon l'enveloppe, repli
`HasBalloon`) ; `_supprime_bulle300` tente aussi
`INote.GetAnnotation`. AR89 ; suite 6 fichiers verte.

**Terrain à refaire** (exe reconstruit) : test 6 et test 1
en purge — attendu « N/N bulle(s) supprimée(s), 0 restante(s) »
(N = bulles réellement empilées, le journal le dira), puis
une seule bulle recréée par run.

## §300 — Purge « supprime les cotes » : supprimer aussi les bulles (directive utilisateur) — terrain à refaire (2026-12-21)

**Directive utilisateur** : « pour les bulles, il suffit juste
lors de la suppression des cotes en mode "supprime les cotes"
de supprimer également les bulles ». §299 avait livré entre
temps, en code seul : exemption callout §257 à la règle profil
§295 (test 3 doit retrouver 18/18, test 4 ses RD), règle profil
limitée au weldment (test 5 doit retrouver 26/28) et filet
anti-doublon bulle `_bulle_deja296`.

**Code §300** : `_bulles_vue300` liste les bulles BOM d'une vue
(`GetFirstAnnotation3`/`GetNext3`, `INote.IsBomBalloon`, texte
`GetCompoundTextAtIndex(0)`, enveloppe la plus complète) ;
`_supprime_bulle300` suit le patron `delete_dim` (sélection
d'annotation `Select3`/`Select2`, `DeleteSelection2(0)`) ;
`_purge_cotes_existantes` compte les bulles, déroule même à
zéro cote, supprime les bulles une à une en revérifiant par
re-listage et journalise `x/y bulle(s) supprimée(s),
z restante(s)` (échecs visibles). Le libellé Alice devient
« Effacer toutes les cotes et bulles existantes avant la
cotation ». `_bulle_deja296` (refactoré sur le même listage)
reste en filet si la purge n'est pas cochée ou si une bulle
n'a pas pu être supprimée. AR88 ; suite 6 fichiers verte.

**Terrain à refaire** (exe reconstruit) : §299 sur tests
3/5 (et 4 : RD restaurées) ; §300 sur test 6 en purgeant
deux fois de suite — attendu : purge « 1/1 bulle(s) »
aux deux runs, aucun empilement, bulle recréée une seule
fois par run (§296 inchangé : tests 1/6 = 9/9 et 1/1 + bulle).

## §298 — Campagne complète plans 1→6 lancée (utilisateur) : corrections croisées entre rapports (2026-12-21)

**Décision utilisateur** : lancer les 6 plans et corriger
le reste en croisant les rapports — « la solution pour un
est peut-être dans le rapport d’un autre ». Test 1 et
test 6 déjà reçus/validés (§296/§297) ; restent à recevoir
test 2, test 3, test 4 (standby — relire son journal avec
les yeux croisés) et **test 5 = première passe réelle du
§292** (picking au point milieu des chanfreins, jamais
terrain-testé depuis sa pause §293).

**Attentes par pièce (références pour l’analyse croisée)** :
test 2 = 13/13 (non-régression §292-§296) ; test 3 = 18/18 ;
test 4 = standby 27/31 (`CreateDrawViewFromModelView3`=None) ;
test 5 = 26/28 + picking §292 (à lire : accrochage au point
milieu, créations relues, poses 5×45°/3×45°).

**Pistes croisées déjà visibles** : le picking type vide
accroche sur les vues weldment (bulle §296 validée) alors
que FACE/EDGE y refusent — même patron que la voie §292
test 5 ; récoltes vides uniquement sur les plans weldment
(vues via composant d’assemblage « pièce test 1-1 »/
« SectionAssembly » vs plans de pièce directs test 2/3/5).

**Aucun code au §298** (campagne en cours). Prochaine
étape : recevoir les journaux test 2/3/4/5, analyser en
croisé, puis correctifs ciblés.

## §297 — Terrain §296 VALIDÉ (utilisateur : « c’est bon ») : test 1 9/9 + bulle, test 6 1/1 + bulle (2026-12-21)

**Terrain §296 (deux pièces, validé visuellement par
l’utilisateur)** :
- **Test 1** : 9/9 cotes + « §296 bulle profilé posée
  « UPE 140 » » (accrochage type vide, `SetBomBalloonText`
  accepté) — plan conforme, bulle au bon endroit.
- **Test 6** (nouvelle pièce weldment Bosch 30×30L) : 1/1
  (longueur 250) + bulle « Bosch 30×30L » ; les 13 cotes
  `@Sketch1` (profil en anglais) écartées au motif profil
  §295 — la règle tient hors français.
- Limites journalisées sans conséquence (validation
  visuelle faite) : `GetBomBalloonText`/`GetPosition` sans
  byref rendent None sous pywin32 (relecture/position avant
  non prouvées par le journal) ; picking FACE/EDGE refusés
  sur ces vues, le type vide accroche.
- Récoltes toujours vides sur les weldments (cause non
  tranchée) — sans impact : import + bulle suffisent.

**État des pièces** : test 1 ✅ validée (9 cotes + bulle,
§296) ; test 6 ✅ première passe (1 cote + bulle) ;
test 2 ✅ 13/13 ; test 3 ✅ 18/18 ; test 5 ⏸ pause 26/28
(code §292 prêt à builder) ; test 4 ⏸ standby 27/31.

**Aucun code au §297** (consignation de validation). En
réserve : reprise test 5 (§292 terrain), weldments
multi-membres (plusieurs bulles), diagnostic récolte
weldment si une création géométrique devient nécessaire.

## §296 — Terrain §295 : profil écarté VALIDÉ (9/9) ; bulle du profilé ajoutée (demande utilisateur) (2026-12-21)

**Terrain §295 (test 1)** : **9/9 cotes posées** — les 5
`@IPE 1201` supprimées au motif « cote d’esquisse de profil
externe écartée (§294/§295) », plan conforme au plan juste.
Récoltes toujours vides (diag §295 : `obj=IView` typé des
deux côtés, `GetVisibleComponents` None partout,
`_dynamique(obj)` rend None → TypeError — cause non
tranchée, sans impact tant que l’import suffit).

**Demande utilisateur (§296)** : « pour les pièces soudées,
il manque juste une bulle qui indique le profilé » (capture :
bulle texte libre « UPE 140 » sans forme, leader sur le
membre, panneau Bulle SW `Style=<AUCUN>`, texte = propriété
personnalisée Description).

**§296 implémenté** :
- `faits_arbre` collecte `cutlists` (CutListFolder) et
  `weld_members` (WeldMemberFeat).
- `_pose_bulles_profiles296` (branche normale, après l’import
  §247, jamais en postanalyse) : désignation = nom du dossier
  de liste de coupe sans compteur (« UPE 140<1> » → « UPE 140 »,
  dédupliquée, ≤4) ; accrochage au centre projeté de la bbox
  modèle dans la première vue pleine (picking FACE→EDGE→vide,
  patron §292) ; bulle par `InsertBOMBalloon2`
  (`CreateBalloonOptions` : Style swBS_None=0,
  UpperTextContent swBalloonTextCustom=0, Size Tightest) ;
  texte posé après création par `SetBomBalloonText` (valeur
  Custom côté INote = 1, décalage documenté vs
  swBalloonTextContent_e — relecture `GetBomBalloonText` au
  journal) ; position décalée (+50/+20 mm feuille) via
  `IAnnotation.SetPosition`. Échec = journal seulement.
  La bulle n’est **pas** comptée dans les cotes.
- AR85 (désignation décomptée, texte Custom, aucune bulle
  sans membre weldment) ; suite 6 fichiers verte.

**Prochaine étape : terrain test 1 §296** (exe reconstruit,
case purge) — attendu : 9/9 cotes + « §296 bulle profilé
posée « UPE 140 » » (accrochage, texte relu, position). Si
le texte relu est « ? »/vide : la valeur Custom INote (1)
sera corrigée selon la relecture.

## §295 — Première passe pièce test 1 (mécano-soudée) : import 14/14 dont 5 cotes de profil à écarter ; récoltes vides à diagnostiquer (2026-12-21)

**Terrain §294 (pièce test 1, weldment 1 profilé UPE 140 +
2 enlèvements, vues plan1/coupe A-A/plan4)** :
- **Import §247 + nettoyage fonctionnent** : 14/14 posées,
  dont les **9 cotes du plan juste** de l’utilisateur (post-
  analyse de référence : D1@Esquisse1=210 longueur profilé,
  Ø30 + 30/50 Esquisse13, coupe 1.0, 8/20/20/70 Esquisse14).
- **5 cotes hors sujet gardées** : toutes `@IPE 1201`
  (140, 9, 65, 5, 12) — l’esquisse de profil de bibliothèque
  référrencée par le `WeldMemberFeat:Poutrelle upe 140(1)`.
- **Récoltes vides sur les 3 vues** (0 entité) :
  `GetVisibleComponentCount -> 0`, `RootDrawingComponent`
  None, `GetVisibleComponents` None sur toutes les
  enveloppes — la vue référence pourtant le modèle
  (« pièce test 1-1 », coupe « pièce test-SectionAssembly »).
  Aucune création géométrique possible en l’état (la longueur
  210 arrive déjà par l’import marqué).

**§295 implémenté** :
- (A) **Règle profil au §248** : `faits_arbre` collecte
  `feature_names` (tous les noms de l’arbre, subfeatures
  incluses) ; une cote importée dont la feature parente
  (segment [1] du nom complet) est **absente de l’arbre du
  modèle** est écartée partout, motif « cote d’esquisse de
  profil externe écartée (§294/§295) ». Garde : arbre non lu
  (ensemble vide) → règle inactive. AR84 (les deux cas).
- (B) **Diagnostic récolte borné** (`harvest`) : uniquement
  si aucun composant résolu — journalisation des types
  d’enveloppes (obj/brut/sélectionnée) + tentative
  `GetVisibleComponents` sur l’enveloppe dynamique de
  l’objet typé. Aucun impact si la résolution réussit.

**Prochaine étape : terrain test 1 §295** (exe reconstruit,
case purge) — à lire : les 5 `@IPE 1201` supprimées au motif
profil (attendu 9/9), et le diag « §295 vue sans composant
résolu » par vue (types d’enveloppes) pour trancher la
récolte. Pièce test 1 = nouveau référentiel mécano-soudé :
9 cotes attendues.

## §294 — Cadrage pièce mécano-soudée (utilisateur) : profilés seuls, usinages + longueurs, zéro cote d’esquisse de profil (2026-12-21)

**Décisions utilisateur (§294)** :
- Le fichier de la pièce **existe** (à fournir) ; construction
  en **profilés seuls** soudés (pas de plaques/goussets pour
  commencer).
- **Cible de cotation** : « aucune des cotes de l’esquisse du
  profilé, seulement les usinages et la longueur du profilé ».
  → (a) **écarter** toute cote issue de l’esquisse de profil
  (bibliothèque `.sldlfp` référencée par le StructuralMember)
  si elle arrive à l’import §247 ; (b) **usinages** sur les
  profilés par la procédure §251 existante ; (c) **longueur
  de chaque profilé créée** (nouvelle famille, comme les
  longueurs DimXpert sur weldment). Pas de symboles de
  soudure (hors moteur).

**Prochaine étape : première passe d’observation** sur le
fichier fourni (exe actuel, sans nouveau code) — à lire dans
le journal : arbre des features (comment les StructuralMember
apparaissent), schéma lu, import §247 (origine des cotes
marquées : esquisses de profil présentes ou non), récoltes.
Puis §295 : lecture 3D des longueurs d’éléments + règle
d’écartement des cotes de profil.

## §293 — Test 5 mis en PAUSE (décision utilisateur) ; nouveau chantier : pièce mécano-soudée (2026-12-21)

**Décision utilisateur** : test 5 mis en pause — le terrain
§292 (picking au point milieu) **n’a pas été effectué** ;
les chanfreins plan 5×45°/3×45° restent ouverts à **26/28**.
Le code §292 est poussé (`a653d7b`) et prêt à builder si on
y revient. Réserve consignée : piste 4 §289 (silhouette
« sans courbe » jamais décodée).

**Nouveau chantier** : pièce **mécano-soudée** (weldment).
État du moteur vérifié au §293 : **zéro gestion weldment**
(aucune occurrence de soud/weld/structural dans
`dimxpert.py`/`alice_app.py`) — les familles connues sont
prismatique (test 2), chanfrein plan (test 3), tôlerie
(test 5). Le chantier part de zéro : reconnaissance des
features weldment (profilés, plaques, cordons), familles
de cotes cibles, lecture du modèle 3D.

**Aucun code au §293** (cadrage seul). Prochaine étape :
recevoir le fichier de la pièce mécano-soudée et son
journal de première passe (schéma/récolte/import), puis
définir les familles de cotes à poser.

## §292 — Terrain §291 lu (26/28, points enrichis sans effet) ; voie paires par picking au point milieu (2026-12-21)

**Terrain §291 (test 5, 26/28 inchangé)** :
- **Aucune reconstruction §287A** journalisée (plan1/2/3/4/6),
  **aucune pose** via le support-droite §291 ; les paires
  journalisées sont **identiques au §290** (plan1 5×45°
  `[(6.71, …)]`, 3×45° `[(4.24, 45.0)×3, …]` ; plan4 « paires
  écartées » toujours `[(2.0, 50.0)]`). Les points enrichis
  (sommets ∪ ends) n’ont **rien ajouté** : l’hypothèse « les
  ends des entrées portent les sommets de la diagonale » est
  **réfutée**. La diagonale n’est ni une ligne récoltée
  (diag plan1 complet toujours sans 4,24/7,07), ni
  reconstruisible depuis les points, ni portée par une
  droite de ligne récoltée.
- Récoltes inchangées (plan1 14c/28l/28s … plan4 10/14/18) ;
  1 silhouette « sans courbe » en plan1/2/4/6 (piste 4 §289
  toujours en réserve), silhouettes=None en plan3.

**§292 implémenté** (nouvelle voie, jamais tentée sur une
paire) : quand ni le support bi-sommets (§290) ni le
support-droite (§291) ne joignent les deux sommets,
`_essaie_pick292` sélectionne l’arête **au point milieu
feuille de la paire** via `_pick_exact` (`SelectByID2` exact,
kind `"EDGE"` puis type vide), append de l’arête d’entrée
adjacente la plus longue aux deux sommets, patron §271
(séquences arête+entrée puis arête seule), création
`_cree_type10_282`, vérification système stricte
(`_verifie_type10_282`). Refus de picking journalisés une
fois par kind et par paire. Rejeu AR83 (paire sans aucun
support ; picking EDGE → posée « paires picking §292
arête+entrée ») ; AR79 inchangé (picking muet par défaut
dans le fake → refus §290 conservé) ; suite 6 fichiers verte.

**Prochaine étape : terrain test 5 §292** (exe reconstruit,
case purge) — à lire : picking EDGE au point milieu accepté
ou refusé par paire, créations consécutives (valeurs relues
au journal de refus/pose), poses 5×45°/3×45°. Si le picking
échoue partout : piste 4 §289 (décodage de la silhouette
« sans courbe » — aujourd’hui GetCurve/GetStartPoint/
GetStartVertex muets sur l’entité brute).

## §291 — Terrain §290 lu (26/28, plus de création fausse) ; points géométriques enrichis sommets ∪ ends + repli support-droite (2026-12-21)

**Terrain §290 (test 5, 26/28 inchangé)** :
- **Plus aucune création fausse** : le durcissement bi-sommets
  a éliminé les poses plan2/plan3 du §287 (rejets (0,00186 m,
  69,6°), (0,00093 m, 83,5°), (0,0253 m, 180°) disparus).
  Purge §277 OK (26/26 supprimées), export inchangé.
- **Aucun support bi-sommets trouvé** dans les lignes
  récoltées pour les paires candidates : refus explicites
  plan1 « aucun support joignant les deux sommets pour la
  paire 6.71 mm » (5×45°, ×3) et « paire 4.24 mm » (3×45°, ×3).
- Diag « paires écartées » : plan1 5×45° `[(3.33, 25.8)]×2` ;
  plan2 `[(7.41, 90.0)]×2` ; plan3 série (3,33/25,8°, 7,41/90°,
  3,29-3,5/24-31°) ; plan4/plan6 une seule paire `(2.0, 50.0)`
  (3×45°) — **pas la signature nette « 3,54 »** (cible×0,5)
  attendue : l’hypothèse échelle feuille brute (§238) n’est
  **pas confirmée**.

**Audit conversion (§291, lecture de code)** : `_lignes_rotation`,
`_estime_t_raw`, `_modele_depuis_raw`/`_feuille`, `_vertex_point`
et la conversion à la récolte (`_conv_brut` §238) relus :
sommets type-2 et extrémités (« ends ») des lignes partagent
la **même chaîne** (rotation+translation du repère brut à
échelle 1) — une erreur de translation/rotation **conserve
les distances** entre points convertis. Les distances entre
sommets convertis sont donc justes ; explication retenue
pour plan4 : les sommets de la diagonale sont **absents de
la récolte type-2**, mais leurs positions sont portées par
les ends des arêtes d’entrée adjacentes, bien décodées.

**§291 implémenté** :
- `_points_geo291(g)` : points géométriques de la vue =
  sommets récoltés ∪ extrémités converties des lignes,
  dédupliqués à 0,01 mm.
- La reconstruction des coïncidentes (§287A, patron §271) et
  la voie paires (§285) utilisent ces points enrichis au
  lieu des seuls sommets type-2.
- Repli « support-droite » dans `_essaie_paires285` : à
  défaut de support joignant les deux sommets par ses ends,
  une ligne dont la droite (dir+point) contient les deux
  sommets à <0,05 mm sert de support.
- Rejeu AR82 (diagonale reconstruite depuis les ends des
  entrées, aucun sommet type-2 sur la diagonale → candidate
  §271 posée) ; AR79 inchangé (refus mono-sommet conservé :
  la droite d’un support mono-sommet ne contient pas l’autre
  sommet) ; suite 6 fichiers verte.

**Prochaine étape : terrain test 5 §291** (exe reconstruit,
case purge) — à lire : reconstructions §287A en plan1/
plan4/plan6 (« reconstruite(s) depuis les sommets
(§281/§287) »), supports-droite éventuels, poses
5×45°/3×45°. Si les diagonales restent introuvables :
piste 4 §289 (silhouette « sans courbe » jamais décodée
en plan1/2/4/6).

## §290 — Reprise : voie paires durcie (support bi-sommets exigé) + diag « paires écartées » (signature échelle) — terrain à refaire (2026-12-21)

**§290 implémenté** (pistes 1+2 du §289, instrumentation
bornée) : dans `_essaie_paires285`, (1) le support doit
joindre les **deux** sommets de la paire (un end à <0,05 mm
de chacun) — les créations fausses de plan2/plan3 au terrain
§287 venaient de supports mono-sommets ; refus explicite
« aucun support joignant les deux sommets » sinon, et
distances d’appui du support retenu journalisées ;
(2) diag « paires écartées » : paires rejetées proches des
cibles — prédicat OK mais angle hors bande, ou distance
≈ cible×0,5 (signature points sommets restés en **feuille
brute à 1:2** : 3,54 au lieu de 7,07 — la conversion §238
`_conv_brut` appliquée à tous les sommets à la récolte peut
être fausse pour une vue tournée) — consignées même quand
aucune paire n’est retenue. Patron §271 et reconstruction
§287A inchangés. Rejeu AR79 adapté (refus mono-sommet) +
AR81 (signature échelle) ; suite 6 fichiers + golden verte.

**Prochaine étape : terrain test 5 §290** (exe reconstruit,
case purge) — à lire : (a) plan4 « paires écartées » →
signature échelle ou non (si oui : §291 convertira les
points sommets feuille→modèle correctement) ; (b) supports
bi-sommets nommés en plan1/2/3 ; (c) poses 5×45°/3×45°.

## §289 — Terrain §287 test 5 lu, §288 validé terrain ; arrêt du jour — chanfreins test 5 toujours ouverts (26/28), pistes §290 consignées (2026-12-21)

**Terrain §287 (test 5, journal complet, 26/28 inchangé)** :
- **Diag plan1 complet** (28 entrées) : toujours **ni 4,24 ni
  7,07** — la diagonale n’est pas une ligne récoltée, en
  plan1 comme ailleurs. **Aucune reconstruction §287A** : les
  coïncidentes plan2/3/4/6 restent exclues telles quelles
  (10/12/6) — dir/point absents ou sommets hors droite.
- **Voie paires au patron §271** : en plan1, toujours
  `AddSpecificDimension=None err=0` (arête+entrée comprise) ;
  en **plan2/plan3, la création répond enfin** mais avec des
  **valeurs fausses** — plan2 : système (1,86 mm, 69,6°) ;
  plan3 : (0,93 mm, 83,5°) puis (25,3 mm, 180°) — supprimées
  proprement (`supprimée=True`, aucun résidu). Les supports
  choisis ne sont donc pas l’arête du Coin-brisé2 (ou la vue
  ne la présente pas sous cet angle de sélection).
- **§288 validé terrain** : « pour la fermeture de la pièce
  après création du step, c’est bon » — la pièce 3D se
  referme bien après le STEP. Export §286 (cases) + §288
  (fermeture) : **clos**.

**État des lieux (arrêt du jour, décision utilisateur)** :
test 5 = **26/28** (manquent les deux chanfreins plan
5×45°/3×45°) ; test 3 = 18/18 ; test 2 = 13/13 ; test 4 =
standby 27/31 ; export = validé. Repo prêt à builder
(HEAD §288 poussé) ; **aucun correctif codé ce soir** — pas
de test avant la reprise.

**Pistes §290 (à l’aveugle sinon)** : (1) journaliser le
support et l’adjacente **choisis** pour chaque paire (le
journal §287 ne les nomme pas) ; (2) exiger un support
joignant les **deux** sommets de la paire (≈0,05 mm des deux
côtés), pas un seul ; (3) inspecter la récolte **sommets
plan4** (18 sommets, aucune paire 7,07/4,24 : points lus en
feuille brute §237/§238 mal projetés ? sommets de la
diagonale réellement absents ?) ; (4) la **silhouette
« sans courbe »** de plan1/2/4/6, jamais décodée — si la
diagonale du chanfrein est une silhouette de sa face en vue
tournée, c’est elle. Trancher au prochain terrain avec
l’instrumentation (1)+(3) d’abord.

## §288 — Export §286 validé terrain (« c’est nickel ») ; la pièce 3D est refermée après le STEP — terrain §287 chanfrein toujours en cours (2026-12-21)

**Terrain §286 (retour utilisateur pendant son test §287)** :
les cases PDF/DXF/STEP fonctionnent — « pour les exports
c’est nickel ». Seule réserve : la pièce 3D restait ouverte
après l’export STEP. Cause : `_exporte_plan277` ne refermait
le modèle que s’il avait été ouvert **par** l’export
(`ouvert_mod`) — un modèle déjà ouvert dans la session
(cas nominal : référencé par les vues) restait ouvert.

**§288 implémenté** : après l’export STEP (et la restauration
de chemin §277), le document modèle est **toujours** refermé
(`CloseDoc`), qu’il ait été ouvert pour l’export ou déjà
ouvert ; la fermeture est journalisée (« refermé après
l’export (§288) ») et un échec de fermeture est journalisé
sans invalider le STEP produit. Rejeu AR80 (modèle déjà
ouvert refermé + fermeture refusée non bloquante) ; suite
6 fichiers + golden verte.

**Terrain §287 chanfrein : toujours en attente** du journal
(test en cours chez l’utilisateur sur le build §286+§287).
Au prochain build (§288 inclus) : reverrouiller le §287 +
vérifier la fermeture de la pièce après un STEP.

## §287 — Terrain §285 test 5 : exclues = « ends coïncidentes » confirmées ; paire (4,24 mm, 45°) trouvée en plan1 mais arête seule refusée — reconstruction des coïncidentes + paires au patron §271 — terrain à refaire (2026-12-21)

**Terrain §285 (test 5, 26/28 inchangé)** : le journal
« exclues » tranche — toutes les lignes hors candidates sont
des **ends coïncidentes** (plan4/6 ×6, plan2 ×10, plan3 ×12).
La voie paires trouve en plan1 la vraie diagonale du
Coin-brisé2 (**4,24 mm à 45,0° feuille**, spec 3×45°) et des
paires 6,71/7,07 ailleurs, mais les poses échouent toutes en
**arête seule** (`AddSpecificDimension=None err=0`) — le
patron qui pose (test 3 §271) sélectionne **arête+entrée**.
En plan4/6, toujours aucune paire : les sommets de la
diagonale n’y sont pas récoltés.

**§287 implémenté** : (1) les lignes à ends coïncidentes avec
dir+point sont **reconstruites depuis les sommets sur leur
droite** (patron §281) avant le diag → candidates normales du
patron §271 (arête+entrée d’abord) ; (2) la voie paires passe
au patron §271 complet (support + adjacente la plus longue,
sélection double, arête seule ensuite) ; (3) diag affiché
complet (40 entrées — en plan1 il était tronqué à 14, la
diagonale pouvait y figurer invisible). Rejeu AR77 adapté +
AR79 ; suite 6 fichiers + golden verte.

**Prochaine étape : terrain test 5 §287** (exe reconstruit
§286+§287 inclus, case purge) — attendu : en plan1,
candidates reconstruites ou paires arête+entrée posées
5×45°/3×45° ; diag plan1 complet montrant la diagonale. En
plan4/6, si les sommets restent absents, la pose en plan1 (ou
plan3) suffit (une cote, une vue).

## §286 — UI : cases à cocher PDF/DXF/STEP à côté d’Exporter (choix des formats exportés) — terrain §285 chanfrein toujours en cours (2026-12-21)

**Demande utilisateur** : pouvoir choisir les formats
exportés (combinaisons PDF, DXF, STEP, PDF+DXF, …) via des
cases à cocher à côté du bouton Exporter.

**§286 implémenté** : `alice_app.py` — trois `CTkCheckBox`
PDF/DXF/STEP (toutes cochées par défaut = comportement §277)
juste avant le bouton, renommé « Exporter » ; `_start_export`
valide (au moins un format, sinon statut d’erreur sans rien
lancer), transmet `--formats=PDF,DXF` au sous-processus ;
statuts et titre de journal dynamiques (« Export PDF+STEP ») ;
cases désactivées pendant cotation/post-analyse/export comme
le bouton (`_set_export_checks`). `dimxpert.py` —
`_exporte_plan277(..., formats=)` ne tente que les formats
demandés (non demandé = ni produit ni en échec ; vide =
abandon journalisé) ; `_formats_export286` parse `--formats=`
(défaut les 3). Rejeu AR78 (parsing + filtrage fonctionnel) ;
verrou UI `test_pose82` mis à jour (ancien libellé mort) ;
suite 6 fichiers + golden verte.

**Terrain §285 chanfrein : toujours en attente** (test lancé
par l’utilisateur sur l’exe §285, sans rapport avec ce §286).
Au prochain build : vérifier les cases (combinaisons) en
même temps que le journal §285.

## §285 — Terrain §284 : test 3 18/18 reverrouillé ; hypothèse « sans direction » fausse — exclusions instrumentées + voie paires de sommets — terrain à refaire (2026-12-21)

**Terrain §284** : test 3 **18/18 confirmé** (le 10×45° se pose
comme avant, critère « dir ») — aucune régression du filtre
levé. Test 5 : **26/28 inchangé**, diag plan4/plan6
**strictement identique** (8 entrées, toujours pas de 7,07,
aucun marqueur « sdir ») : l’hypothèse §284 est fausse. Par
élimination dans le code : la voie §283 journalise toute ligne
sans extrémités ⇒ les 6 lignes exclues ont des extrémités ;
`sheet_point_m` ne rend `None` que sans projection (vérifiées)
⇒ elles sortent très probablement sur **extrémités
coïncidentes** — les sommets individuels de la vue, eux,
existent.

**§285 implémenté** : (1) chaque ligne exclue des candidates
journalise sa raison (« chanfrein plan exclues « vue » : [...] ») ;
(2) nouvelle voie `_essaie_paires285`, dernier recours après
sans-ends §283 et muettes §281 : paires de sommets de la vue à
distance modèle ≈ jambe×√2 (prédicat §275 sur la corde 3D,
angle feuille diagonal hors axes purs), pose sur l’entité de la
ligne joignant les deux sommets (extrémité à <0,05 mm), patron
§282, vérification système stricte, borné ≤8/vues. Rejeu AR77 ;
suite 6 fichiers + golden verte. (Note d’atelier : 6 edits
parallèles sur un même fichier se sont écrasés — séquentiel
depuis.)

**Prochaine étape : terrain test 5 §285** (exe reconstruit,
case purge) — attendu : journal « exclues » disant la raison
des 6 lignes, diag « paires de sommets » ~7,07/~4,24, poses
5×45°/3×45°. Si les paires n’apparaissent pas ou le support
manque, le journal « exclues » + l’absence de paires
resserreront encore (sommets non récoltés ? diagonale en
silhouette ?).

## §284 — Terrain §283 test 5 : règle BreakType validée, 2 specs tentés ; l’arête diagonale est parmi les lignes avec extrémités sans direction — filtre dir levé — terrain à refaire (2026-12-21)

**Terrain §283 (journal complet, vue plan6 ajoutée par
l’utilisateur)** : renommages visibles (« cotation par Alice
terminée » ✓). Schéma : CB1 arrondi (0.0) ✓, CB2
**chanfrein jambe=3.0 émis** ✓ (règle terrain §283 validée) ;
les 2 specs sont tentés (5×45° Chanfrein1, 3×45° Coin-brisé2),
bilan **26/28** ; D1@Coin-brisé2 écarté §272 dans les 4 vues,
D1/D2@Chanfrein1 écartés §250, nettoyage 26 gardées/54
supprimées (doublons plan6 supprimés). La vue ajoutée plan6
a une récolte **identique à plan4** (24 arêtes, 14 lignes,
même diag) et le même refus : le problème n’est pas la vue
mais la récolte de l’arête diagonale. **Aucun journal
« lignes sans extrémités » ni « catégories »** malgré la voie
étendue §283 : les lignes restantes de plan4/plan6 ont donc
des extrémités (exclues de la voie sans-ends) mais pas de
direction (exclues du diag) — l’arête diagonale 5 mm (7,07)
et/ou 3 mm (4,24) est très probablement parmi elles
(LineParams muet, `dir=None` dès la récolte).

**§284 implémenté** : dans `try_planar_chamfer`, le filtre
d’entrée ne rejette plus les lignes sans direction lorsqu’elles
ont des extrémités — le prédicat §275 ne compare que la
longueur 3D des extrémités ; la reconstruction §281 reste
bornée aux lignes avec dir+point. Les candidates retenues
sans direction sont marquées « sdir » au journal des
candidates (preuve terrain). Patron de pose §271 inchangé
(arête+entrée puis arête seule, vérification système
stricte). Rejeu AR76 ; suite 6 fichiers + golden verte.

**Prochaine étape : terrain test 5 §284** (exe reconstruit,
case purge) — attendu : diag plan4/plan6 complété (lignes
sans direction visibles), candidates « sdir » ~7,07/~4,24,
poses 5×45°/3×45°. **Contrôle associé : terrain test 3**
(18/18 à reverrouiller — le filtre dir levé ajoute des
candidates potentielles ; le 10×45° doit toujours se poser).

## §283 — Terrain §282 test 5 : BreakType réel lu (0=arrondi, 1=chanfrein), cotes propres vides ; règle terrain + lignes dégradées essayées ; renommages UI — terrain à refaire (2026-12-21)

**Terrain §282 (journal complet)** : notes §282 au schéma —
`Coin-brisé1 : BreakType=0.0 … -> arrondi R=3.0` ✓ ;
`Coin-brisé2 : BreakType=1.0 … -> arrondi R=3.0` ✗ (chanfrein
3 mm réel, son import type2=3.0 reste gardé en plan2) ;
**cotes propres arbre vides (`cotes=[]`) sur les deux** — le
recoupement §282 par type2 ne peut pas fonctionner sur ce
modèle. Entre §281 et §282, l’utilisateur a remplacé
Coin-brisé3 par une vraie feature `Chamfer:Chanfrein1`
(imports D1/D2 écartés §250 ✓) : le spec tenté est le
**5×45° de Chanfrein1** (bilan 27/28), refusé partout —
aucune candidate longueur, **aucun journal « lignes sans
extrémités »** (les 6 lignes sans ends de plan4 sont
dégradées : dir et/ou point absents), muettes toujours
`None` même en Select4+View (retombée SelectEntity
journalisée). R3 recréé, pli écarté, 27 gardées inchangés.

**§283 implémenté** : (a) règle BreakType sur les **valeurs
terrain** (0 → arrondi ; 1/2 → chanfrein ; recoupement
type2/type5 conservé en priorité ; la doc .NET Fillet=1/
Chamfer=2 ne correspond pas à la lecture réelle — faits
terrain priment, décisions toujours journalisées) ;
(b) voie sans-extrémités étendue à **toutes** les lignes
sans extrémités, dégradées comprises (entité sélectionnable,
point de pose = 1er sommet projeté si la ligne n’a ni point
ni droite proche), **catégories comptées au diag**
(dir+pt/dir/pt/aucun). Rejeu AR75 (valeurs terrain + ligne
dégradée), AR73/AR74 ajustés aux valeurs terrain ; suite
verte. (c) **Renommages UI** (demande utilisateur) :
« Alice Solidworks Assistante » → **« Alice: Assistante IA
Solidworks »** (titre, en-tête), « Cotation Dimxpert » →
**« Cotation par Alice »** (bouton + statuts + journaux),
« Analyser » → **« Analyse de cotation »** ; verrou G mis
à jour (anciens libellés en morts).

**Prochaine étape : terrain test 5 §283** (exe reconstruit,
case purge) — attendu : CB1 arrondi / CB2 chanfrein 3 mm
tenté / Chanfrein1 5×45° tenté ; en plan4, diag « catégories »
+ tentatives sur les lignes dégradées (l’arête diagonale
5 mm y est probablement). Si refus persiste, les catégories
et les refus par entité diront exactement ce qui est vu.

## §282 — Terrain §281 test 5 : jambe lue mais Coin-brisé3 classé arrondi à tort ; décision recoupée par les cotes propres + voie « lignes sans extrémités » — terrain à refaire (2026-12-21)

**Terrain §281 (journal complet)** : schéma **sans aucun
« sans distance »** — la lecture dirigée lit (Coin-brisé2 →
spec « 3 × 45° » émis et tenté) ; R3 recréé plan1 et pli 90°
écarté inchangés ; 28 gardées. Mais **un seul spec tenté**
(bilan 28/29) : Coin-brisé3 (5 mm) silencieux au schéma —
ni spec ni note → classé arrondi en silence, donc
`BreakType` lu = 1 pour un chanfrein dont la cote propre
importée est linéaire type2 = 5,0. Et la silhouette muette
(plan1/2/4) est « sélectionnée » mais `AddSpecificDimension`
rend `None` sans erreur sur les 3 enveloppes ; en plan4,
diag inchangé (8 lignes avec extrémités, aucun 7,07, aucune
reconstruction §281 journalisée — 6 lignes sans extrémités
invisibles au diag).

**§282 implémenté** : (a) décision coin-brisé **recoupée par
les cotes propres** de la feature — type2 présent ⇒
chanfrein (jambe `Distance_mm` sinon valeur type2) malgré
BreakType ; sinon BreakType=1 ou type5 ⇒ arrondi (`fillets`,
aucun spec) — chaque décision journalisée au schéma
(« §282 coin-brisé … -> chanfrein jambe=… / arrondi R=… ») ;
(b) `try_planar_chamfer` : création/vérification type10
factorisées (`_cree_type10_282`/`_verifie_type10_282`,
même vérification système stricte) ; sélection des
silhouettes par **Select4/Select2 + SelectData.View d’abord**
(SelectEntity peut rendre True sans sélectionner en contexte
vue — voie journalisée dans les refus) ; nouvelle voie
**lignes sans extrémités** entre les candidates §271 et les
muettes (entités réelles sélectionnables, ≤8/vues, point de
pose = sommet le plus proche de la droite projeté, diag
sommets proches journalisé). Rejeu AR74 ; suite 6 fichiers +
golden verte.

**Prochaine étape : terrain test 5 §282** (case purge) —
attendu : notes §282 au schéma (CB2 chanfrein 3 mm, CB3
chanfrein 5 mm, CB1 arrondi R3), bilan 28/30, poses cherchées
en plan4 via lignes sans extrémités puis muettes Select4+View.

## §281 — Jambe coin-brisé lue via `IBreakCornerFeatureData` (doc officielle) + recours silhouettes muettes au chanfrein plan — terrain test 5 à refaire (2026-12-21)

**Terrain §275 (post-§280, journal complet)** : purge 28/28
(plan1=8, plan2=14, plan3=6, plan4=0), terminé **28/28** ;
R3 de pli **recréé en plan1** (`AddRadialDimension2`, 3,00 mm
relue, copie importée supprimée), pli 90° écarté — mais
**3× « chanfrein plan Coin-brisé1/2/3 sans distance
exploitable »** au schéma : aucun spec émis, les 2 chanfreins
type10 de plan4 (5×45°, 1×45°) jamais posés, alors que les
imports gardés montrent les jambes (3 et 5 mm). La lecture
arbre §273 (sous-features esquisse) ne trouve rien sur
l'arbre réel. Utilisateur : « tout est bon sauf les chanfreins
de la vue de mise en plan4 » + recherche internet/forums
demandée.

**Recherche §281 (doc officielle)** : `BreakCorner` et
`CornerTrim` → interface **`IBreakCornerFeatureData`** via
`GetDefinition` ; propriété **`Distance`** (« chamfer length
or fillet radius, depending on the break corner type ») ;
propriété **`BreakType`** (énumération
`swBreakCornerTypes_e` : **Fillet=1, Chamfer=2**) — pas de
propriété `Angle`. Le PropertyManager confirme : type
Chamfer → Distance (jambe), type Fillet → Radius.

**§281 implémenté** : lecture dirigée
(`_TYPE_VERS_INTERFACE["BreakCorner"/"CornerTrim"]` +
`_DEFS_PAR_INTERFACE["IBreakCornerFeatureData"]`) produisant
`Distance_mm`/`BreakType` ; branche BreakCorner :
BreakType=1 → `fillets` (arrondi, aucun spec — la cote R
importée reste gérée §§248/251), sinon jambe = `Distance_mm`
prioritaire (repli cotes affichées/esquisse inchangé),
angle type3 ou 45°. De plus, dans `try_planar_chamfer` :
extrémités reconstruites depuis les sommets pour les lignes
sans extrémités (borné au patron, journalisé) et **dernier
recours silhouettes muettes** (`_silh_muets` §203, ≤8/vues,
type10 vérifié système stricte, suppression si faux) — au
terrain §274 plan4, l'arête diagonale 5 mm (7,07) est absente
des lignes récoltées et « 1 silhouette sans courbe » est
journalisée. Rejeu AR73 (dirigé + arrondi écarté + muette
posée/refusée-supprimée) ; suite 6 fichiers + golden verte.

**Prochaine étape : terrain test 5 §281** (case purge
cochée) — attendu : schéma sans « sans distance », specs
5×45°/1×45°, pose en plan4 (candidate 7,07 reconstruite ou
silhouette muette). Si refus persiste, le journal dira quelle
voie a été tentée (« §281 » + diag lignes plan4).

## §280 — Terrain §279 VALIDÉ : export PDF+DXF+STEP 5/5 plans, purge 18/18 pièce test 3 ; activation STEP corrigée (`ActivateDoc3` 4 paramètres) — terrain test 5 §275 suivant (2026-12-21)

**Terrain §279 (journaux utilisateur)** :
- **Export validé sur les 5 pièces** (test 1→5, dossier) :
  `PDF : OK`, `DXF : OK`, `STEP : OK` partout, première voie
  `SaveAs typé+entiers -> (True, 0, 0)` pour les trois formats,
  bilan `pdf=OK, dxf=OK, step=OK`, fichiers déposés à côté des
  plans. Seul bruit : l'activation du modèle avant STEP
  (« Paramètre non facultatif » — `ActivateDoc3` à 3 arguments
  au lieu de 4) alors que le STEP passait (documents fraîchement
  ouverts = actifs).
- **Purge validée pièce test 3** : « §277 purge demandée :
  18 cote(s) existante(s) à enlever avant la cotation (Vue de
  mise en plan1=11, Vue de mise en plan3=6, Vue en coupe A-A=1) »
  puis « purge terminée : 18/18 supprimée(s), 0 restante(s)
  (re-scan) » ; la cotation repart d'un plan vierge (imports
  §267C 15/12, nouveautés 20 = patron plan vierge) et finit
  **18/18, plan enregistré**. L'ambiguïté §279 est tranchée :
  les « 0 cote » des runs précédents étaient des copies vierges
  relancées ; le fichier sauvé à 18 cotes est bien compté par
  la purge multi-enveloppes.

**§280 implémenté** : `_active_doc277` — `ActivateDoc3` à
**4 paramètres** (nom, préférences, options, erreurs), enveloppe
typée+entiers d'abord puis dynamique+byref, best-effort
journalisé ; utilisé avant le STEP. Rejeu AR72 ; suite 6 fichiers
verte. Les deux fonctions §277 sont closes côté terrain.
**Prochaine étape inchangée : terrain test 5 §275** (chanfreins
plan4 + R3 recréé plan1) — désormais lançable avec la case purge
cochée sur le plan déjà coté de la pièce test 5.

## §279 — Terrain §278 : `SaveAs2` a 8 paramètres (doc officielle) — voies `SaveAs`/`SaveAs2` 8-args/`SaveAs3`, activation du modèle avant STEP ; purge multi-enveloppes avec détail par vue — terrain à refaire (2026-12-21)

**Terrain §278 (export pièce test 2, 2e essai)** : les 4 voies
`SaveAs2` à 6 arguments échouent toutes en
`(-2147352571, 'Le type ne correspond pas.')` (arg 7 typée /
arg 4 dynamique, PDF comme DXF comme STEP) et `SaveAs typé` à
5 arguments en « cannot be converted to a COM object » sur
l'ExportData. **Doc officielle consultée (§279)** :
`IModelDocExtension.SaveAs(Nom, Version, Options, ExportData,
Errors, Warnings)` — 6 paramètres, ExportData nul = toutes les
feuilles en PDF ; `SaveAs2` = SaveAs + `ReferencePrefixOrSuffixText`
+ `AddTextAsPrefix` avant Errors/Warnings — **8 paramètres** :
nos 6 arguments tombaient sur le paramètre texte. `SaveAs3`
(+ `AdvancedSaveAsOptions`) existe aussi. Remarque doc pour le
STEP : le document à convertir doit être **actif**
(`ActivateDoc3` puis `ActiveDoc`).
**Purge pièce test 3 (§278, 2e journal)** : à nouveau « 0 cote »
avec cotation 18/18 enregistrée — soit la copie relancée était
vierge, soit l'enveloppe d'énumération unique rend un scan vide
(terrain §175). Ambiguïté à trancher au journal §279.

**§279 implémenté** :
- `_sauve_export277` : voies dans l'ordre `SaveAs` typé+entiers
  (données PDF typées via `_app_typee`) → `SaveAs` dynamique+byref
  (données PDF dynamiques) → `SaveAs2` **8 arguments**
  (`""`, False) typé puis dynamique → `SaveAs3` (options avancées
  None) typé puis dynamique → replis PDF sans données. Succès
  toujours = fichier non vide.
- STEP : `ActivateDoc3` du modèle avant l'export, résultat
  journalisé (`_essai`).
- Purge : `_dims_vue277` collecte les DisplayDimensions sur la
  **meilleure enveloppe** par vue (dynamique/brute/cast IView,
  patron `_dim_sources`) pour la collecte ET le re-scan final ;
  le journal de demande affiche le détail par vue
  (« (Vue1=2, Vue2=0…) ») — si le fichier relancé contient des
  cotes, le détail ne peut plus être à 0 partout sans que ce
  soit visible.
Rejeu : AR70 réaccordé aux signatures officielles (doubles
`SaveAs` 6p/`SaveAs2` 8p), AR71 (`_dims_vue277` meilleure
enveloppe + détail par vue à la purge) ; suite 6 fichiers verte.
**Terrain à refaire** : export pièce test 2 (bilan pdf/dxf/step
OK ou voies au journal) ; purge pièce test 3 case cochée sur le
fichier sauvé à 18 cotes (détail par vue + « 18/18 supprimée(s),
0 restante(s) » attendus) ; puis terrain test 5 §275.

## §277 — Deux ajouts Alice demandés avant reprise : bouton Export PDF+DXF+STEP du plan/du dossier sélectionné + case « Effacer toutes les cotes existantes avant la cotation » (purge) — terrain à refaire (2026-12-21)

**Demande utilisateur** : « 1) un bouton permettant d'exporter en
PDF + DXF + STEP le plan ou le dossier de plan sélectionné ;
2) une case à cocher qui permet à Alice d'enlever toutes les
cotes déjà présentes du/des plans avant de commencer sa
cotation (j'en ai marre de rouvrir chaque plan et supprimer
toutes les cotes avant de pouvoir faire de nouveaux essais) ».

**1) Export (§277)** : bouton « Exporter PDF + DXF + STEP »
(footer Alice, activé dès qu'un plan ou un dossier est
sélectionné) → sous-processus `--alice-export` par plan
(**mode `export_main` dans `dimxpert.py`**, aussi lançable en
CLI : `dimxpert.py <plan|dossier> --export`) :
- **PDF** = `GetExportPdfData` + `SaveAs2` depuis le plan
  (`ViewPdfAfterSaving=False`) ; **DXF** = `SaveAs2` depuis le
  plan ; fichiers déposés **à côté du plan**, au nom du plan.
- **STEP** = depuis le **modèle référencé** par les vues
  (`_modele_depuis_vues`, seul document exportable en STEP), au nom
  du modèle, à côté du plan ; repli « depuis le plan » seulement
  si aucun modèle référencé.
- Succès = fichier présent non vide après retrait de l'ancien
  (jamais un simple retour API) ; tentatives typée/dynamique
  journalisées. Les documents ouverts pour l'export sont
  refermés sans enregistrement ; un document **déjà ouvert**
  est ramené à son chemin d'origine si le SaveAs l'avait
  réassocé à l'export (`_restaure_chemin277`) — un
  enregistrement ultérieur de l'utilisateur ne peut pas écrire
  dans le PDF/DXF/STEP. Journal par plan + bilan
  `pdf=OK dxf=OK step=OK`, fichier
  `{plan}_export_journal.txt` dans `raw_json/`.

**2) Purge des cotes existantes (§277)** : case « Effacer toutes
les cotes existantes avant la cotation » (ligne d'options sous
les boutons Plan/Dossier) → flag `--purge-cotes` au
sous-processus de cotation. Dans `_main_run`, juste après la
récolte des vues et **avant toute lecture/pose** :
`_purge_cotes_existantes` supprime **toutes les
DisplayDimensions de toutes les vues** via `delete_dim`
(prouvé terrain §§248-275, revérifié par re-scan), compte le
reste par re-scan global et journalise « §277 purge terminée :
X/Y supprimée(s), Z restante(s) ». En EXP POSE-TOUT, `delete_dim`
refuse (§222) : la purge explicite lève le drapeau le temps de
l'opération puis le restaure ; en post-analyse (lecture seule)
la purge est ignorée avec note. **Case décochée = comportement
inchangé** (l'avertissement « cotes déjà affichées » d'avant
reste). Dossier : la purge s'applique plan par plan comme le
reste de la cotation de lot.

**Rejeu** : AR68 (purge : 3/3 supprimées, re-scan à 0, échec
visible compté en restantes, POSE_TOUT restauré), AR69
(plan d'export pdf/dxf/step + `export_main` sur dossier premier
niveau, `~$` et sous-dossiers exclus), verrous source §277 dans
`test_pose82` (case, flag, mode export, bouton). Suite 6 fichiers
verte. **Terrain à refaire** : (a) bouton Export sur un plan →
3 fichiers à côté du plan + bilan OK au journal ; (b) case
cochée sur un plan **déjà coté** → « §277 purge terminée :
N/N supprimée(s), 0 restante(s) » puis cotation qui repart de
zéro ; (c) les deux en dossier. Point de vigilance : une cote
manuelle type10 à leader (note) n'est peut-être pas énumérée par
`GetDisplayDimensions` (cf. écart post-analyse §271) — le
compteur « restantes » du journal le montrera si elle survit ;
auquel cas la purge devra aussi balayer les annotations.

## §276 — Pause du soir : consignation complète de reprise (docs seuls, aucun code) — 21/12/2026

Demande utilisateur : « on reprend demain ; consigne bien tout,
l'état d'avancement sur chaque pièce, etc. ». Création de
**`REPRISE.md`** (état consolidé : procédure §251, état par pièce
test 2 ✅ 13/13 / test 3 ✅ 18/18 / test 4 ⏸ stand by 27/31 /
test 5 🔧 §275 terrain à refaire, directives en vigueur, voies
mortes à ne pas retenter, protocole terrain test 5 du lendemain
avec arbre de décision, condition de reprise test 4, réflexes
de vérification/git) et **rafraîchissement du haut d'`ETAT.md`**
(famille en cours / ce qui marche / en suspens / prochaine étape,
qui dataient du §191). Suite 6 fichiers revérifiée verte au HEAD
`c9e8422` avant la pause. **Aucune ligne de code ne change** :
§276 = docs seuls ; le code reste le §275.

## §275 — Terrain §274 : ma migration R3 OK mais consigne changée (recréer en plan1) ; bug specs « 1000 × 45° » (repli params ×1000 retiré) ; diags vues 1:2 — terrain à refaire (2026-12-21)

**Terrain §274 (modèle retravaillé par l'utilisateur : la
fonction Chamfer est remplacée par `Coin-brisé2` + `Coin-brisé3`)** :
« §274 rayon de pli R3 migré de plan1 vers plan2
(AddRadialDimension2, 3.00 relue) ; copie supprimée=True » —
migration techniquement réussie, **mais clarification de
l'utilisateur qui la supersède** : « le R3 sur la vue plan1 fait
partie du même lot que les rayons R3 de la vue plan2, donc si on
le supprime purement et simplement c'est bon. Il faudrait juste
ajouter à un endroit un rayon de pliage sur la vue plan1 ».
§248 : 22 gardées/29 supprimées (pli 90° ✓, jambes coin-brisé
écartées). **Bug §275** : trois specs « chanfrein plan **1000 ×
45°** » — le repli params §273 a lu une clé `*_mm` parasite de la
boucle générique `_params_definition` (ex. `Depth` 1 m → 1000 mm) ;
jambes coin-brisé écartées via cette distance (« exploitable »
faussement) → aucun chanfrein, **22/25**.

**Diags §274 (données)** : (longueur vue, longueur feuille)
avec ratio feuille/vue = **0,5 partout** (vues à l'échelle 1:2,
extrémités en coordonnées du plan de vue) — le filtre ratio
feuille/modèle §274 rejetait donc tout candidat. Segments
vue notables : plan4 (11.0@50°, 5.0, 3.0, 9.0…), plan1 (9.0, 5.0,
10.35…), plan2/3 (72.91, 5.77, 2.89…) — **aucun 7,07 ni 1,414**
dans les lignes récoltées : les arêtes diagonales de chanfrein
ne sont pas en « lignes » (silhouette sans courbe en plan1/plan4 ?).

**§275 implémenté** : (a) repli params `*_mm` **retiré** (jambe
coin-brisé = sous-features esquisse uniquement) + garde jambe
> 200 mm incohérente ignorée avec note ; (b) prédicat candidat =
longueur vue seule (`_cand_chamfrein_plan274(lgvue, largeurs)`) ;
(c) R3 de pli : `_recree_rayon_pli275` remplace la migration —
recréation sur un arc de rayon égal **dans la même vue** (plan1),
copie importée supprimée seulement après création vérifiée,
rollback sinon. Rejeu AR64 (prédicat nouvelle signature) + AR65
(jambe 1000 ignorée) ; suite 6 fichiers verte.
**Terrain à refaire (test 5)** : schéma sans « 1000 » (specs
Coin-brisé2/3 réels si jambes relues en sous-features), « §275
rayon de pli R3 recréé sur l'arc dans Vue de mise en plan1 »,
diag plan4 lu au regard des jambes réelles (le segment 11.0 vue
pourrait être la diagonale de Coin-brisé3). Si les diagonales
restent absentes des lignes récoltées, voie suivante : décoder
les silhouettes sans courbe de la récolte.

## §274 — R3 de pli migré en vue de face (création d'abord, rollback) + prédicat candidat chanfrein modèle×ratio — terrain à refaire (2026-12-21)

**Retour utilisateur §273 (images zoomées, journal non collé)** :
(1) R3 `D1@Tôlerie` en plan1 : leader sur la ligne d'extension,
« ne désigne rien » ; en plan2 il désigne l'arc — migration
demandée (ma note §273 « impossible » était trop rapide : des
arcs de rayon égal existent en plan2). (2) « toujours pas les
chanfreins sur la vue de mise en plan 4 » (vue auxiliaire faite
depuis plan1).

**§274 implémenté** :
(a) `_migre_rayon_pli274` — pour la copie gardée type5 de
feature `Tôlerie` : recréation du rayon dans la première autre
vue pleine via `_cands_rayon` (arc de même rayon), vérification
valeur relue + texte (`apply_text` spec radius) ; copie source
supprimée **seulement après** création vérifiée, rollback
complet (créée supprimée, source gardée) sinon ; journal « §274
rayon de pli R3 migré de « plan1 » vers « plan2 » » ou ligne
d'échec détaillée.
(b) Prédicat candidat chanfrein plan factorisé
`_cand_chamfrein_plan274(lgmod, lgfeuille, largeurs)` : longueur
**modèle** ≈ largeur de face ET feuille ≥ 55 % du modèle (arête
bien vue dans la vue ; le segment terrain §272 — 13 mm modèle /
6,5 mm feuille — est rejeté des deux côtés). L'ordre des vues
reste la liste (plan1 d'abord : non-régression test 3).
Rejeu AR64 (prédicat : 7,07/6,5 ✓, 7,07/2,0 ✗, 13/6,5 ✗,
14,142/14,142 ✓, 1,414/1,3 ✓) ; suite 6 fichiers verte.
**Terrain à refaire (test 5)** : coller le journal — lignes
attendues « §274 rayon de pli R3 migré … vers « Vue de mise en
plan2 » », diag plan4 (longueurs modèle) montrant l'arête
7,07 récoltée ou non, candidats/posés chanfrein en plan4 ;
si l'arête n'est pas récoltée en plan4, le diag le prouvera
et la pose devra passer par une autre voie (sélection
d'entités modèle projetées).

## §273 — Terrain §272 test 5 : pli 90° ✓, mais jambe coin-brisé illue (spec non émis, jambe écartée à tort) et candidat feuille trompeur — lectures modèle (§273) — terrain à refaire (2026-12-21)

**Terrain §272 (test 5)** : pli 90° écarté au §248 (« angle de
pli 90° par défaut écarté (§272) ») ✓ ; schéma journalise «
chanfrein plan Coin-brisé1/2 sans distance exploitable : ignoré
» — **aucun spec coin-brisé émis**, mais la jambe linéaire
`D1@Coin-brisé2` est quand même écartée ×3 (« coin-brisé
remplacé… ») : ni linéaire ni chanfrein au plan. Pose 5×45° :
diagnostic §272 « candidats plan4 : [(6.5, 50.0)] » (feuille) →
système lu 9,19 mm (= 6,5√2) refusé proprement ; **22/23**.

**Causes** : (1) `BreakCorner` sans interface dirigée dans
`_TYPE_VERS_INTERFACE` et `GetFirstDisplayDimension` muet →
params vides, display_dimensions propres vides ; la jambe (1 mm,
`D1@Coin-brisé2` importée) n'est lue nulle part. (2) Le matching
candidat sur longueur **feuille** est trompeur en vue auxiliaire
(6,5 mm apparents à 50° pour une arête modèle de 7,07 mm
attendue).

**§273** : (a) branche BreakCorner — jambe cherchée aussi dans
les `sketch_dimensions`/`display_dimensions` des **sous-features**
(esquisse de la coupe), repli toute clé `params *_mm` numérique ;
(b) nettoyage — jambe coin-brisé écartée **seulement si distance
exploitable** (spec réellement émis ; sinon linéaire gardée,
jamais perdue) ; (c) `try_planar_chamfer` — matching sur
**longueur modèle** des segments (tolérance max(0,5, 6 %)),
angle feuille en garde-fou non-axial seul (10-80°), diagnostic
complet `(longueur modèle, longueur feuille, angle°)` journalisé
par vue. Rejeu AR63 (jambe relue en sous-feature) ; suite verte.
**Terrain à refaire (test 5)** : schéma sans note Coin-brisé2
(spec « 1 × 45° » émis ; Coin-brisé1 = arrondi R3, aucun spec
attendu), diag plan4 montrant l'arête modèle ~7,07 si récoltée,
« chanfrein plan natif posé » ×2 en plan4, 22 gardées + 2
créées = **24/24** ; si la jambe reste illue, gate §273 garde la
linéaire 1 mm (23 gardées) au lieu de la perdre.

**R3 de pli (remarque utilisateur §272)** : « le rayon de 3 sur
la mise en plan 1 ne désigne pas grand chose, il serait mieux
sur la mise en plan 2 » — l'arc de pli n'existe comme entité
qu'en plan1 (profil) ; en plan2 (vue de face) le pli n'est qu'une
ligne, aucune arête d'arc à coter : migration impossible
proprement. Laissé en plan1 (conforme à la référence
utilisateur elle-même : RD3 R3 en plan1 post-analyse).

## §272 — Test 5 tôlerie : 24/25, pli 90° écarté (directive), coin-brisé émis en spec plan, diagnostic candidats — terrain à refaire (2026-12-21)

**Terrain test 5 (tôlerie, 1er run)** : arbre lu —
`SheetMetal:Tôlerie3`, `SMBaseFlange:Tôle de base pliée1`,
`EdgeFlange:Tôle pliée sur arête1`, `BreakCorner:Coin-brisé1/2`,
`Fillet:Congé1`, `Chamfer:Chanfrein1`, `FlatPattern` ; schéma
6 cotes/4 tronçons, projections vérifiées (écarts centre
0,00-2,11 mm), récoltes 4 vues OK (silhouettes illisibles
retentées avec succès). Imports par vue rendent **tout**
(snapshot 26 bases : `Epaisseur@Tôlerie`, `D1@Tôlerie` R3 pli,
`D4@Pli d'arête1` 90° type3, `D10@Esquisse9` angle 10°…) ;
§259 repositionne les 3 angles gardés. §248 : **24 gardées /
28 supprimées** ; chanfrein plan 5×45° **non posée** (segment
retenu en plan4 → valeurs système lues jambe 9,19 mm/45° ≠ 5 →
supprimée proprement) ; terminé **24/25**.

**Adjudication vs référence utilisateur (23 cotes)** :
identiques à noms près (RD↔modèle ; directive : « pour des
cotes identiques entre les deux plans, tu garde le référentiel
d'alice ») — plan1 Esquisse1 75/50/80/140°, épaisseur 3, R3,
20 ; plan2 Esquisse9 Ø10/10/R5/25/35/50/10°, Coin-brisé1 R3,
Congé1 R1 ; VUE A Esquisse10 40/10. **Écarts** : (1) chanfreins
VUE B manquants — **5×45°** (Chanfrein1, pose §271 sur mauvais
segment) et **1×45°** (Coin-brisé2, jamais émis ; l'utilisateur
les a ajoutés à la main) ; (2) `D4@Pli d'arête1` **90° gardé en
trop** — directive : « par défaut un angle en tôlerie est de
90°, donc pas besoin de garder les angles de pliage à 90° » ;
(3) mineurs : `D1@Coin-brisé2` 1 mm linéaire gardé en plan2
(référence : rien), `D2@Tôle de base pliée1` 50 gardé en plan2
en plus du `D9@Esquisse9` 50 (doublon de valeur même vue, non
tranché).

**§272 implémenté** : (a) `faits_arbre` branche `BreakCorner`
→ `break_corners` (jambe = 1re cote type2 affichée, angle lu
type3 sinon 45°) ; `_specs_chanfrein_plan` étendu aux
coins-brisés → spec « 1 × 45° ». (b) Nettoyage : angle type3
90° sur feature de pli (`_pli90_272` : nom contient « pli »/
« tôlerie ») écarté « angle de pli 90° par défaut écarté (§272) »
; jambe type2 d'un coin-brisé écartée quand spec émis («
coin-brisé remplacé par le chanfrein plan créé (§272) »).
(c) `try_planar_chamfer` : diagnostic `(longueur, angle°)` des
candidats retenus journalisé par vue même quand un candidat
existe ; adjacence = **plus longue** arête incidente (plus
l'arête d'entrée) ; variantes paires d'abord, arête seule en
dernier. Rejeu AR62 (faits coin-brisé, spec « 1 × 45° »,
`_pli90_272`) ; suite 6 fichiers verte.
**Terrain à refaire (test 5, normal)** : pli 90° et jambe
coin-brisé écartés au §248 (22 gardées), deux « chanfrein plan
natif posé » en plan4 (VUE B) pour 5×45° et 1×45°, terminé
**24/24** attendu ; le diagnostic candidats tranche le segment
si un refus persiste.

## §271 — Test 3 : référence reçue — « 10 x 45° » confirmé en plan1, spec+pose chanfrein plan (§271) — terrain à refaire (2026-12-21)

**Adjudication test 3** (images + post-analyse + EXP utilisateur) :
le plan de référence de l'utilisateur porte « **10 x 45°** » avec
leader sur l'arête chanfreinée (haut-gauche du profil en L,
plan1) — exactement la cote type10 jambe×angle que §250 attend
de la création, et que le plan Alice (image-2) n'a pas. Sa
post-analyse énumère les **17 importées** (identiques aux 17
gardées d'Alice : Esquisse1 D1-D4 100/50/100/50, Esquisse5
16/30/69/10, Congé1 R2, RD1 callout `G1/8 - 6H <HOLE-DEPTH> 19.46`
Ø8,8 ; plan3 : Boss.Extru 50, Esquisse6 3/3/44/44, Congé2 R5 ;
coupe : Enlèv.2 5) **sans type10** — écart consigné : soit le
« 10 x 45° » utilisateur est une note à leader (pas une display
dimension), soit `GetDisplayDimensions` de la post-analyse saute
le type10. Le terrain §271 tranchera visuellement : si la type10
créée recoupe le « 10 x 45° » de la référence, cible test 3 = 18.

**Correctif §271** : (1) `_specs_chanfrein_plan(faits,
sources_couvertes)` — émet `kind="chamfer", planar=True` (jambe,
angle, label « 10 × 45° ») pour chaque feature Chamfer des faits
non couverte par un spec conique (noms de features des cônes
ayant émis + fait apparié au cône) ; sans distance = note au
schéma, rien émis. (2) `try_planar_chamfer` — même patron que le
natif conique §218/§220 (sauvegarde avant essai, sélection
arête diagonale de profil [longueur ≈ jambe/sin ou cos, angle ≈
40-50° modèle attendu angle/90−angle en feuille, jamais alignée
axe] + arête d'entrée adjacente aux 2 bouts, variants
arête seule/arête+entrée × dép 0/0.01, enveloppes Extension
typée/dynamique/doc, `AddSpecificDimension(10)`), vérification
valeurs système `GetSystemChamferValues` ou valeur+textes lus,
suppression revérifiée sinon (`PoseAbort` si insupprimable) ;
diag (longueur,angle) de toutes les lignes journalisé quand
aucun candidat. Dispatch `planar` en tête de la branche chamfer
de `pose_spec` (aucun repli linéaire : mauvais type vs référence).
Le filtre §250 compte le spec plan dans le total (cible 18/18).
Rejeu : AR61 (helper : émis si non couvert, jamais si couvert/
sans distance) ; AR48/S14 intacts ; suite 6 fichiers verte.
**Terrain §271 (test 3, normal) — VALIDÉ par l'utilisateur**
(« c est bon pour moi ») : schéma passé à **7 cotes** (spec plan
émis), imports/nettoyage inchangés (17 gardées/26 supprimées),
« chanfrein plan 10 × 45° : sauvegarde du plan avant essai
natif », variante arête seule refusée proprement
(`AddSpecificDimension sans cote`, err=0), puis **« chanfrein
plan natif posé dans « Vue de mise en plan1 » [arête+entrée
dép0, valeurs système pilotées=(0.010000000000000037,
44.999999999999844), …] »**, terminé **18/18**, plan enregistré.
Test 3 = 3e plan validé terrain (test 2 : 13/13 §265 ; test 3 :
18/18 §271 ; test 4 : standby 27/31 §269). L'écart post-analyse
(17 sans type10) est clos en pratique : la type10 créée recoupe
le « 10 x 45° » de la référence visuelle de l'utilisateur.

**§272 ouvert — pièce de tôlerie** (décision utilisateur) : 1re
fonction attendue « Tôle de base pliée » (BaseFlange) ou fonction
« Convertir en tôlerie » dans l'arbre. À observer au 1er run :
détection du type de 1re fonction dans `faits_arbre`, schéma
émis (faces planes pliées, cylindres de plis), imports par vue
des cotes marquées (épaisseur, plis), comportement des tronçons
sans axe de révolution. Journal terrain à recevoir.

## §270 — Pièce test 3 (prismatique, 1re fonction extrusion) : 17/17 affiché mais chanfrein jamais créé (specs = faces coniques seules) — référence attendue (2026-12-21)

**Terrain test 3, 1er run normal complet** : pièce prismatique
(1re fonction `Boss.-Extru.1`, plus de révolution), 28 features,
filetage arbre G1 (`Filetage de perçage1` G1/8, foret Ø9,728 prof
19,46, centre [30, 30, 25]). Projections vérifiées 0,00 mm sur les
3 vues ; récoltes plan1 4 cercles/9 lignes, plan3 6/12, coupe 4/16.
Imports par vue (§267C) 15 (plan1) / 12 (plan3), nouveautés 20
bases (`D1@Boss.-Extru.1`, `D1/D2@Chanfrein1`, `D1@Congé1/2`,
`D1@Enlèv. mat.-Extru.2`, `D1`-`D4@Esquisse1`, `D1`-`D4@Esquisse5`,
`D1`/`D2`/`D3`/`D4@Esquisse6`, `D1/D2@Filetage de perçage1`) —
**toutes les esquisses rendent en par-vue**, contrairement au
test 4. §268E : None ×3 orientations (standby, inchangé). Imports
toutes-vues 14 + 2 + 0. §248 : **17 gardées / 26 supprimées** —
conformes §§251-255 : `D1@Boss.-Extru.1` 50 gardée plan3 (doublon
coupe supprimé), enlèvement `D1@Enlèv. mat.-Extru.2` 5 gardé en
coupe seule (§253, supprimé en plan1), esquisses gardées dans
leur vue d'attache (§255), simples filetage remplacés par le
callout (§252), callout RD1 Ø8,8 gardé plan1 (foret G1/8),
RD2-RD5 écartés hors signatures (§257). **Terminé 17/17**, plan
enregistré.

**Anomalie chanfrein (prouvée au code)** : `D1@Chanfrein1` (plan1,
coupe) et `D2@Chanfrein1` (plan1) sont écartées au §248
« chanfrein importé écarté (§250) », mais la branche de création
§250 ne pose **rien** — aucune ligne « chanfrein … » au journal.
Cause : les specs `kind == "chamfer"` ne sont émis que dans la
boucle `for cone in cones:` (faces **coniques** d'axe parallèle à
l'axe principal, dimxpert.py ~1805) ; un chanfrein sur arête vive
prismatique crée des faces **planes** → aucun spec → le filtre
§250 (`kind == "chamfer"`, dimxpert.py:6282) est vide → 0 essai,
et `_total247` ne compte que les importées gardées. Le 17/17 est
donc un compteur d'import seul : la cote jambe×angle type10
attendue par §250 est **absente du plan**, en silence. (Sur le
test 4, révolution, les chanfreins coniques émettaient des specs
et la création tournait : 4 posées / 4 « non posée ».)

**Attente** : la référence test 3 de l'utilisateur (journal EXP
et/ou post-analyse du plan coté de référence, comme pour le
test 4) pour adjudication — en particulier : la référence
porte-t-elle le chanfrein créé type10 ? RD2-RD5 écartés sont-ils
bien hors cible ? Correctif envisagé si référence confirme :
émettre un spec chanfrein depuis `faits["chamfers"]` (feature
`typ == "Chamfer"`, distance/angle lus §267 déjà en faits) quand
aucun cône ne la couvre, ancré sur les faces planes du chanfrein
pour la pose existante ; rejeu + terrain. Aucun code touché tant
que la référence n'a pas parlé (méthode §§239/245).

## §269 — Terrain §268E : CreateDrawViewFromModelView3 = None ×3 orientations (via _dd seul) → sonde d'enveloppes _essai journalisée — rejeu S14 vert, terrain à refaire (2026-12-21)

Retour terrain §268E (test 4) : trois lignes « §268E vue temporaire
créée *Front/*Top/*Right -> 'temp268*…' » — le nom affiché est le
**nom de repli**, preuve que `_tvue268` était None à chaque fois :
`CreateDrawViewFromModelView3` a retourné None via `_dd` seul
(aucune ligne d'import vue temporaire ensuite, aucun rattachement).
Le chemin modèle était pourtant valide (pas de ligne « vue
temporaire ignorée »). `_call` avalant l'erreur, le journal §268E
ne disait ni si la méthode est absente du wrapper typé `_dd`
(leçon §171 : `ActivateView` absent du typé IModelDoc2), ni si
SolidWorks a rejeté les arguments (orientation/position/chemin).

**Correctif §269E** : la création sonde 4 enveloppes dans l'ordre
(`_dd`, dynamique(`_dd`), `doc_plan`, dynamique(`doc_plan`)) via
`_essai` — chaque tentative journalise enveloppe#, type, résultat
et **texte d'erreur** ; arrêt au premier succès, puis §268E
inchangée (sélection, import, candidates, AttachAnnotation(2),
suppression). Rejeu : S14 vert tel quel (le mock reçoit l'appel via
la 1re enveloppe) ; suite 6 fichiers verte.

**Terrain §269E (test 4)** : `res=None err=None` sur enveloppe#1
(IDrawingDoc typée) **et** #2 (dynamique), idem #4 ; #3 énumère
l'absence sur IModelDoc2 (normal). SolidWorks accepte l'appel et
retourne None **en silence** — ni wrapper ni exception : refus
interne. Pistes pour la reprise (non tranchées) : modèle référencé
non « ouvert » dans la session, position (0.05, 0.05) hors feuille/
en chevauchement, orientation refusée, feuille inactive. Le bloc
§268E entier (import vue temporaire → candidates → AttachAnnotation
→ suppression) reste câblé derrière le premier succès de création ;
il n'a jamais tourné au terrain. Suite inchangée le jour où la
création rendra une vue : import vue temporaire, candidates,
attach=True, suppression, positions+angle en plan5. Reste aussi le
chantier chanfreins.

**STAND BY (décision utilisateur, 2026-12-21)** : « on va passer à
un autre plan on met en stand by pour le moment ce plan » — le
test 4 est mis de côté en l'état (27/31, angles/positions §268E en
attente d'un `CreateDrawViewFromModelView3` qui rende). Reprise
test 4 = d'abord sonder pourquoi la création retourne None en
silence (ouvrir le modèle dans la session ? autre position ?
essayer `CreateDrawViewFromModelView` v2 avec échelle ?), puis
laisser §268E dérouler. On passe à un autre plan de test.

## §268 — Terrain §267 : C vierge = même ensemble qu'A, sonde Types=8 = 0 → vue temporaire + AttachAnnotation (mécanisme UI plan9) — rejeu S14 fait, terrain à refaire (2026-12-21)

Retour terrain §267 (test 4) : §267C (hidden=True, PREMIER, vierge)
rend 14/18 — **exactement le même ensemble qu'A** (§267A ensuite
= 0) : l'hypothèse « esquisses cachées » est réfutée proprement.
Sonde §267D Types=8 par vue = **0 annotation**, nouveautés
« aucune ». Conclusion : `InsertModelAnnotations3`, sous toutes
ses formes essayées (types 32768/8, toutes vues/par vue
sélectionnée, dup/hidden/sketch, vierge/après), ne rend JAMAIS
Esquisse6/8/10 ni `D1@Esquisse8` dans une vue existante. La seule
différence restante avec le succès UI plan9 : la vue était NEUVE.

**Correctif §268E** (`_import_modele_247`, remplace la sonde D) :
pour chaque orientation (*Front, *Top, *Right — arrêt dès des
candidates rattachées) : `CreateDrawViewFromModelView3` (chemin
modèle via `_ref_vue`) → sélection de la vue temporaire → import
des marquées (combo officiel) → candidates = cotes de la vue
temporaire hors snapshot `_marquees258` → pour chacune :
`Select3(False)` de l'annotation + activation + sélection
append de la 1re vue pleine + **`AttachAnnotation(2)`**
(swAttachAnnotationOption_View=2, enum officielle — multi-
sélection annotation+vue, patron exemple officiel) → admise si
attach=True → suppression de la vue temporaire
(`DeleteSelection2(0)` sans confirmation, doc ; `EditDelete` en
repli ; vérification `GetName2` après). Tout journalisé.
Rejeu : S14 (création *Front enregistrée, attach=(2,), Select3 de
l'annotation, suppression enregistrée, cote gardée au nettoyage),
S8/S11 réaccordés (sonde retirée), AR48 vert, suite 6 fichiers verte.

**À refaire au terrain (test 4)** — lignes §268E : création vue
temporaire (nom/orientation), import (N), candidates (noms),
une ligne « rattachée à plan5 » par cote (attach=True), suppression
(nom_après=None), puis §248 : Esquisse6/8/10 gardées en plan5,
angle 20° rendu (visible ou repositionné §259). Si la vue
temporaire ne rend toujours pas les manquantes : l'écart UI n'est
ni l'ordre, ni la sélection, ni les drapeaux, ni la nouveauté —
restera l'option d'import du dialogue UI (Option=2 selected
feature ?) à sonder, puis la création directe des positions
depuis les centres §260. Reste le chantier chanfreins.

## §267 — Terrain §266 : C (hidden=True) APRÈS A = 0 (test non concluant) → protocole propre : C d'abord sur vierge + sonde D Types=8 par vue non admise — rejeu S8/S11 réaccordés + S12/S13 faits, terrain à refaire (2026-12-21)

Retour terrain §266 (test 4) : §266A rend toujours 14/18 ;
**§266C (hidden=True) = 0** dans les deux vues — mais C tournait
après A, qui avait déjà posé ses 14 dans chaque vue : soit les
esquisses 6/8/10 ne sont pas des « features cachées » au sens API,
soit C ne peut rien ajouter une fois A passé. Nouveautés inchangées
(24 bases, toujours ni Esquisse6/8/10 ni l'angle) ; §248 23/35,
27/31.

**Correctif §267** (protocole de diagnostic en un run) :
- **C d'abord** : variante hidden=True (types=32768) en PREMIER,
  sur dessin vierge, avant A — si les esquisses sont cachées,
  C seul doit rendre les manquantes (nouveautés) ;
- **A ensuite** inchangée (rendu prouvé 14/18) ;
- **Sonde D Types=8 par vue** (hidden=True, sélectionnée) :
  NON admise — nouveautés journalisées seulement ; au nettoyage,
  un angle type3 rendu par D est auto-admis (§257), les linéaires
  sonde sont supprimés (§251) en attendant le verdict terrain.
Rejeu : S8/S11 réaccordés (5 snapshots), S12/S13 §267 (C, A et D
émis ; sélection assertée), AR48 vert, suite 6 fichiers verte.

**À refaire au terrain (test 4)** — trois lignes décisives :
« §267C …plan5 : N » (N>14 ou nouveautés Esquisse6/8/10+angle =
hypothèse cachées confirmée) ; « §267 nouveautés » ; « §267D
sonde Types=8 …plan5 : N » + « §267D nouveautés sonde » (si D rend
les manquantes : §268 admettra D de façon restreinte — angles +
positions matchées, jamais en aveugle). Si C et D restent muets :
repli vue neuve temporaire + `AttachAnnotation` vers plan5
(mécanisme UI plan9). Reste le chantier chanfreins.

## §266 — Terrain §265 : l'ordre vierge débloque l'import par vue (A=14/18), test 2 confirmé 13/13 AU TERRAIN ; mais pas Esquisse6/8/10 ni l'angle → variante C hidden=True — rejeu S12/S13 faits, terrain à refaire (2026-12-21)

Retours terrain §265 : **test 2 : « c'est bon » — 13/13** (journal :
§265A rend 14 en plan4, §248 12 gardées/16 supprimées, chanfrein
posé, terminé 13/13) — la non-régression test 2 des §§261-265 est
validée au terrain, pas seulement en rejeu AR48. **Test 4** :
§265A (sk=False, sélectionnée, AVANT les toutes-vues) rend **14
annotations en plan5, 18 en plan7** — l'ordre vierge était bien la
clé des 0 précédents — mais les nouveautés (24 bases) ne contiennent
**ni Esquisse6/8/10 ni D1@Esquisse8** ; §265B (sk=True) = 0 après A ;
imports 1-2 réduits à 22+4 (l'essentiel déjà posé par A) ; §248
23/35, 27/31 inchangés.

**Correctif §266** : la variante B est remplacée par **C
(hidden=True, sk=False)** — hypothèse : les esquisses 6/8/10 sont
cachées dans le modèle (consommées par les perçages), l'API les
saute avec `HiddenFeatureDims=False` alors que l'import UI plan9
les force. Même patron/order/snapshot ; journal §266A/§266C.
Rejeu : S12/S13 (combo C émis), S8/S11/AR48 intacts, suite 6
fichiers verte.

**À refaire au terrain (test 4)** : « §266C » en plan5 rend-il
Esquisse6/8/10 + l'angle (nouveautés) ? Si oui : positions 40/40/
35/10 et 20° en plan5, zéro perte au nettoyage. Si C ajoute des
doublons sans les manquantes : §267 = Types=8 par vue hidden
(admission restreinte à journaliser), puis repli vue neuve +
`AttachAnnotation`. Reste le chantier chanfreins (test 4 : 8
specs, 4 posées ; test 2 : 1/1 posé).

## §265 — Terrain §264 : patron officiel après les toutes-vues = 0 → imports par vue AVANT les toutes-vues (dessin vierge, comme plan9 UI), variantes sk=False/sk=True — rejeu S8/S11 réaccordés + S12/S13 faits, terrain à refaire (2026-12-21)

Retour terrain §264 (journal complet) : « §264 import marquées
vue plan5 (sélectionnée=True, activée=True, combo officiel
dup=False) : **0 annotation** », idem plan7, nouveautés « aucune »,
§248 23/35, 27/31. L'utilisateur demande si le plan test 2
fonctionne toujours : le rejeu AR48 (scénario test 2 §254
verrouillé, 13/13) est vert avant et après §265 — confirmation
terrain par un run test 2 toujours bienvenue.

**Correctif §265** : les imports par vue (§264, patron officiel)
passent **avant** les imports 1-2, sur dessin vierge — les
conditions de l'import UI plan9 (vue ciblée, aucun import
préalable dans la session). Deux variantes journalisées A
(sk=False) puis B (sk=True) ; snapshot avant/après → nouveautés
admises comme marquées ; imports 1-2 complètent ensuite
(`_marquees258 |=`), nettoyage §248 inchangé ; retour anticipé
inclut les rendus par vue. Rejeu : mock `_Vue48bis` généralisé
(N listes cumulées), S8/S11 réaccordés sur le nouvel ordre des
snapshots (S0, après-par-vue, import1, import2, nettoyage),
S12/S13 §265 — AR48 (test 2) vert ; suite 6 fichiers verte.

**À refaire au terrain** : comparer « §265A » vs « §265B » en
plan5 (la variante qui rend > 0 désigne le drapeau sketch) ;
nouveautés Esquisse6/8/10 ; angle 20° en plan5 ; zéro perte au
nettoyage. + un run **test 2** pour confirmer 13/13 au terrain.
Si A=B=0 en plan5 : l'hypothèse restante est la vue NEUVE elle-même
(le patron UI crée une vue puis importe) — alors : créer une vue
temporaire, importer dedans, recopier les cotes dans plan5
(inspection du mécanisme UI : `CreateDrawViewFromModelView3` +
mêmes appels), ou `AttachAnnotation` des cotes rendues en vue
temporaire vers plan5. Reste le chantier chanfreins.

## §264 — Terrain §263 : sélectionnée=True mais 0 partout → doc officielle : DuplicateDims=True ÉLIMINE les doublons ; AllViews=False vise la vue sélectionnée → patron officiel (SelectByID2 append=False + combo False/False/False) — rejeu S12/S13 réécrits fait, terrain à refaire (2026-12-21)

Retour terrain §263 (journal complet) : « §263 import marquées
toutes vues combo EXP : **0** », « par vue (activée=True,
**sélectionnée=True**, dup/hidden/sketch=True) : **0** » ×2,
nouveautés « aucune », §248 23/35, 27/31. L'utilisateur : « ça ne
fonctionne pas, ça veut dire qu'il faut trouver la méthode pour
importer les angles, tout les angles ».

**Doc officielle consultée** (`InsertModelAnnotations3`,
IDrawingDoc, aide 2019) : `DuplicateDims` — « **True to eliminate
duplicate dimensions, false to allow duplicate dimensions** »
(sens inverse de l'hypothèse §§262-263 : avec dup=True après les
imports 1-2, tout est éliminé → 0, conforme aux journaux) ;
`AllViews` — « false to insert annotations only in the **selected
view** » ; l'exemple officiel sélectionne la vue
(`SelectByID2 DRAWINGVIEW`, append=False), l'active, puis appelle
`(0, swInsertDimensionsMarkedForDrawing, …, False, False, False)`.

**Correctif §264** : par vue pleine — `ClearSelection2`, puis
`SelectByID2(nom, "DRAWINGVIEW", 0,0,0, append=False, 0, None, 0)`
via `Extension` (`IModelDocExtension`) + activation, sélection
maintenue pendant l'appel, puis
`InsertModelAnnotations3(0, 32768, False, False, False, False)`
(combo officiel). Nouveautés admises par snapshot unique ; les
type3 sont admis au nettoyage de toute façon (§257) — la méthode
« tous les angles » = ce patron, appliqué à chaque vue pleine.
Rejeu : S12 (combo officiel émis) et S13 (sélection DRAWINGVIEW
append=False enregistrée avant l'import) réécrits, S11/AR48/AR53
intacts, suite 6 fichiers verte.

**À refaire au terrain** : « §264 import marquées vue …plan5 »
(sélectionnée=?, activée=?, combo officiel dup=False) : N>0
attendu au moins en plan5 ; nouveautés Esquisse6/8/10 ; angle 20°
rendu (visible ou repositionné §259) ; zéro perte au nettoyage
§248. Si encore 0 en plan5 avec sélectionnée=True : tenter
l'ordre inverse (imports par vue AVANT les imports toutes-vues,
dessin vierge comme l'import UI plan9), puis `Option=2`
(selected feature) est hors sujet (pièce, pas assemblage).
Reste le chantier chanfreins : 8 specs, 4 posées, 4 « non posée ».

## §263 — Terrain §262 : activée=True mais toujours 0 annotation → combo EXP toutes-vues + vue SÉLECTIONNÉE (SelectByID2) — rejeu S13 fait, terrain à refaire (2026-12-21)

Retour terrain §262 (journal complet) : « §262 import marquées vue
plan5 (**activée=True**, seule, dup/hidden/sketch=True) : **0
annotation** », idem plan7, nouveautés « aucune », §248 23/35,
27/31 — l'activation n'est donc pas la cause, et les drapeaux par
vue non plus. Restent deux formes prouvées ailleurs : l'EXP rend
`349.07` en plan5 par un import **toutes-vues** au combo
`(dup, hidden, sketch=True)` ; la récolte, elle, sélectionne la
vue (`SelectByID2 DRAWINGVIEW` → True au terrain) avant de la lire.

**Correctif §263** (`_import_modele_247`, remplace le bloc §262) :
deux tentatives journalisées séparément, admission par **un seul
snapshot** après les deux (S8/S11 inchangés) —
(b) `InsertModelAnnotations3(0, 32768, True, True, True, True)`
(toutes vues, combo EXP complet) ;
(a) par vue pleine : activation + `ClearSelection2` +
`SelectByID2(nom, "DRAWINGVIEW", …, True, 0, None, 0)` via
`Extension` (`IModelDocExtension`), puis import §262
(`AllViews=False`, dup/hidden/sketch=True) ; journal
« sélectionnée=True/False ». Types = 32768 (marquées, §251).
Rejeu : S13 (combo toutes-vues présent + SelectByID2 DRAWINGVIEW
« plan5 » enregistré), S12 aligné §263, S11/AR48/AR53 intacts,
suite 6 fichiers verte.

**À refaire au terrain** : comparer les compteurs des deux lignes
§263 (toutes-vues vs par vue sélectionnée) — celle qui rend >0
désigne la voie ; nouveautés Esquisse6/8/10 + angle en plan5,
zéro perte au nettoyage §248. Si les deux restent à 0, l'hypothèse
suivante sera Types=8 (Dimensions générales, combo EXP n°2
`(8, dup=True, hidden=True)`) admis en type3 + positions matchées
par nom — jamais d'admission massive (règle §251). Reste le
chantier chanfreins : 8 specs, 4 posées, 4 « non posée ».

## §262 — Terrain §261 : « pas bon », imports par vue = 0 annotation → combo EXP prouvé (dup/hidden/sketch=True) + activation journalisée — rejeu S12 fait, terrain à refaire (2026-12-21)

Retour terrain §261 : « pas bon ». Journal : imports 45+13, **§261 import
par vue = 0 annotation** (plan5 et plan7), nouveautés « aucune », §248
23/35, terminé 27/31 — positions Esquisse6/8/10 et angle toujours absents
de plan5 (image jointe). Diagnostic : le combo §261
`(0, 32768, False, False, False, False)` bloquait tout — `DuplicateDims
=False` refuse les cotes déjà insérées par les imports toutes-vues
précédents, `UsePlacementInSketch=False` ne place pas les cotes
d'esquisse sans placement automatique. Le combo EXP (§226) qui rend
`349.07` en plan5 au terrain test 4 est `(dup=True, hidden=True,
sketch=True)` (3e import EXP types=557064).

**Correctif §262** : l'import par vue devient
`InsertModelAnnotations3(0, 32768, False, True, True, True)` (Types =
marquées seules, §251) ; `_activate_view` est journalisé
(« activée=True/False ») pour diagnostiquer un échec d'activation le
cas échéant. Admission/nettoyage inchangés. Rejeu : S12 (mock
enregistrant les appels — le combo §262 est présent, ligne §262 au
journal), S11/AR48/AR53 intacts, suite 6 fichiers verte.

**À refaire au terrain** : « §262 import marquées vue … activée=? :
N annotation(s) » avec N>0 en plan5 ; nouveautés listées incluant
Esquisse6/8/10 ; positions 40/40/35/10 et angle 20° en plan5 ; zéro
perte au nettoyage §248 (une cote une vue hors §260). Si N=0 avec
activée=True, l'étape suivante sera la sélection explicite de la vue
(SelectByID2, comme la récolte) avant l'import. Reste le chantier
chanfreins : 8 specs tentées, 4 posées, 4 « non posée ».

## §261 — Terrain §260 : angle toujours invisible, positions Esquisse6/8/10 absentes de plan5 → import des marquées PAR VUE ACTIVE (preuve plan9 manuel) — rejeu S11 fait, terrain à refaire (2026-12-21)

Retours terrain §260 : « non ça n apparait pas » (angle) ; positions des perçages/
taraudages/trous lamés/fraisés toujours absentes en plan5. Journal : imports
43+13+0, §248 22 gardées/34 supprimées, doublon `D1@Esquisse2` confirmé en plan5
avec suffixe §260, mais **scan angles vide** (« aucun angle type3 extrait de
l'arbre ») et Esquisse6/8/10 jamais rendues en plan5 par les imports toutes-vues.
**Preuve décisive de l'utilisateur** : import UI manuel des cotes marquées dans
une vue neuve (**plan9**), post-analyse = 14 cotes dont les manquantes :
`D1@Esquisse6` 40 t2, `D2@Esquisse8` 40 t2, **`D1@Esquisse8` 20° t3** (post-analyse
brute `349.0658503988667` = 0,349 rad ×1000, convention `_dim_value`),
`D1@Esquisse10` 35 t2, `D2@Esquisse10` 10 t2. L'EXP trouve aussi `349.07` présent
en plan5 (§231) alors que le normal ne l'extrait pas.

**Correctif §261** (`_import_modele_247`) : après le 2e import §258
(`32768 hidden`), import des marquées **par vue pleine activée**
(`InsertModelAnnotations3(0, 32768, False, False, False, False)`, vue active
seule comme plan9) ; les nouveautés sont admises comme marquées, le nettoyage
§248 enlève ensuite les copies hors vue d'attache. L'extraction arbre des angles
(§§258-260, vide au terrain malgré la cote marquée) est abandonnée comme voie :
c'est l'import ciblé par vue qui rend la cote. Rejeu : S11 (mock 4 étapes :
`D1@Esquisse6` admise par l'import par vue, `D9@Esquisse9` générale écartée),
AR48/AR53 byte-identiques, suite 6 fichiers verte.

**À refaire au terrain** : lignes « §261 import marquées vue » + nouveautés au
journal ; positions Esquisse6/8/10 (40/40/35/10) en plan5, zéro perte au
nettoyage (une cote une vue hors exception §260) ; angle 20° rendu en plan5 —
visible tel quel ou repositionné §259 (`SetPosition2`) si le placement importé
le cache. Reste le chantier chanfreins : 8 specs tentées, 4 posées, 4 « non posée ».

## §260 — Terrain §259 : pas de 20°, positions de trous manquantes en plan5 → scan arbre complet des angles + doublon de position en vue pleine (utilisateur : « les deux ») — rejeu AR56/AR57/S10 fait, terrain à refaire (2026-12-21)

Retours terrain §259 : « pas de 20° » ; « Il manque aussi les cotes de positions des
différents trous et taraudages sur la vue de mise en plan 5 ». Au journal : imports
43+13+0 sur copie vierge, **aucun groupe Répétition circulaire** (le D3 gardé en §258
était préexistant sur le fichier rouvert, jamais rendu par l'import), aucune ligne
d'extraction (arbre réel : les blocs esquisse/motif §258-259 n'ont rien livré), aucun
repositionnement §259 déclenché. Question posée à l'utilisateur (doublon D1@Esquisse2
et/ou positions des centres à coter) → réponse : **les deux**.

**Correctifs §260** :
- **Angles** : scan généralisé de l'arbre — toute fonction (affichées + esquisse),
  tout type3 hors chanfreins, dédupliqué par nom ; journal négatif explicite si rien
  ne sort (« aucun angle type3 extrait de l'arbre (scan …) »). Si l'angle extrait
  n'est pas rendu par les imports, la tentative §258 (placement d'esquisse, vue
  pleine active) se déclenche enfin ; s'il est rendu, le repositionnement §259 suit.
- **Positions** : le centre de chaque trou/taraudage (arête du cosmétique,
  `EdgeCentre_mm`) est stocké dans les faits filetage. Une cote linéaire d'esquisse
  dont la vue d'attache est une coupe, dont la valeur égale (à 0,06 mm) une
  composante absolue d'un centre, **garde aussi sa copie en vue pleine** — journal
  « (§260 position trou/taraudage aussi en vue pleine) ». En référence test 4 :
  D1@Esquisse2=10 (composante du centre G −10) en plan5 ET en coupe ; D5=11 (hors
  centres) reste en coupe seule. Les autres positions (30, D1/D2@Esquisse5…) étaient
  déjà en plan5. Test 2 non touché (vue d'attache principale, pas de coupe).
Rejeu : AR56 (scan + dédup), AR57 (centre en fait), S10 (doublon D1 oui / D5 non) ;
AR48-suite intacts, suite 6 fichiers verte.
**À refaire au terrain** : journal §260 — angles extraits listés ou ligne négative ;
angle rendu par l'import placement ? D1@Esquisse2 doublée en plan5 (« §260 position »)
avec D5 non doublonnée ? Angle visible après repositionnement ? Puis chanfreins.

## §303 — Croisement des 3 campagnes terrain (normal / « tout poser » / analyse) : trois voies aveugles corrigées — terrain à refaire (2026-12-21)

**Contexte** : l'utilisateur a fourni les journaux complets des trois campagnes (cotation normale avec purge préalable, cotation « tout poser » EXP, analyse de cotation après normale) pour les 6 pièces, et demandé de les croiser. Lecture seule d'abord, puis corrections ciblées §303. Résultats normaux inchangés vs §299 : t1 9/9+bulle, t2 13/13, t3 18/18, t4 27/31, t5 26/28, t6 1/1+bulle.

**Bug 1 — test 5 (§302 muet, chanfreins plan toujours non posés)** : `_attache_chamfrein302` n'appelait que `GetAttachedEntities2` (repli legacy). La doc 2023 dit `GetAttachedEntities2` **obsolète**, remplacé par `GetAttachedEntities3` (+ `GetAttachedEntityCount3`) [1](https://help.solidworks.com/2023/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IAnnotation~GetAttachedEntityTypes.html) ; idem `GetAttachedEntityTypes2` [4](https://help.solidworks.com/2022/english/api/sldworksapi/Get_Types_of_Entities_for_Selected_Dimension_Example_VBNET.htm). Terrain §302 : aucune ligne « §302 attache chanfrein » sur test 5 → la capture rendait None en silence. §303 : ordre `GetAttachedEntities3` → `GetAttachedEntities2` → `GetAttachedEntities`, chaque essai via `_essai` ; si rien ne rend, `diag` reçoit une ligne (enveloppe ann, `count3`, erreurs par méthode) journalisée par l'appelant (« §303 attache chanfrein … ILLISIBLE : … »). La voie `_essaie_attaches302` et la vérification type10 §282 sont inchangées.

**Bug 2 — test 4 (§302B jamais exercé)** : `_val(doc_plan, "GetApplication")` rend toujours `None` — le membre réel est la **propriété `Application`**. Résultat terrain §302 : « §302B modèle de la vue temporaire : None » sur les 6 pièces, `ShowNamedView2` jamais tenté, création toujours None. §303 : `_val(doc, "Application")` (repli `GetApplication`), journal avec l'app ; si le modèle référencé n'est pas ouvert, les docs ouverts sont listés puis l'ouverture silencieuse éprouvée `_ouvrir_doc` est tentée et `_trouver_doc` rejoué ; si le modèle reste introuvable et la création est muette, les orientations suivantes sont **sautées** (balayage inutile). Même correction au §229 EXP (`GetAddInObject` via `Application`), terrain déjà négatif en §226 — juste pour fermer la voie. Le reste du bloc §268E est inchangé.

**Bug 3 — tests 1/6 (purge bulles toujours `0 bulle(s)`)** : la bulle §296 est posée et sauvée à chaque run (texte vérifié visuellement « UPE 140 » / « Bosch 30×30L »), mais la purge §300/§301 annonce `0/0` aux deux runs — la chaîne de lecture `_bulles_vue300` ne voit jamais la bulle. §303 : `diag` borné — la purge journalise une seule ligne par vue (« §303 bulles vue « … » : enveloppe: N ann (types × comptes) via annotations/chaine, K bulle(s) »), soit en lecture seule, sans changer le tri. Le terrain dira si `GetAnnotations` rend les bulles, si `GetType` les distingue, ou si `_note_bulle` les rejette.

**Contradictions normal ↔ analyse (à vérifier sur le plan réel, pas du code)** :
- **Test 2** : l'analyse déclare « il manque la cote du taraudage M4 » + « profondeur Z », alors que le normal a gardé `D2@Filetage de perçage1` 4.0 type6 (coupe, §248) et `D1@Filetage de perçage1` 8.0 type2 (coupe). Faux négatif analyse probable (filetage cosmétique non reconnu) — ou cotes mal ancrées sur le plan réel.
- **Test 4** : l'analyse déclare « position X du Ø4,5 manquante » et « position Y du G1/4 manquante », alors que le normal garde `D1@Esquisse2` 10.0 en plan5 **et** en coupe (§260) + RD2 9.4/RD3 5.0/RD4 11.8 en plan5. Axe X/Y permuté ou cote dans la mauvaise vue ?
- **Test 4** : « Ø6,00 mesure 12,41/10,26 » de l'analyse sans équivalent dans le normal (RD gardés = 9.4/5.0/11.8/8.0) — mesure d'analyse suspecte.
- **Test 5** : hors-tout « 124.14 mm sur X / 123.97 mm sur Y absents » (valeurs non entières) — vrai manque de cotes d'encombrement, ou artefact BBox sur tôle pliée ? Le normal ne pose que cotes d'esquisse 75/50/80 + angle 140°.

**Artefacts EXP « tout poser » (à ne pas confondre avec le mode normal)** : les cotes refusées sont **gardées par construction** (§222) — valeurs absurdes sauvées sur les plans des tests 1/6 (`1082.1`, `349.07`, fractions radians `785.4`/`2356.19`/`3141.59`, distances coordonnées `74.64`/`124.14`…). Bugs EXP réels : (a) tentative **Ø puis R systématique** — `AddRadialDimension2` sur un cercle plein relit le **diamètre** (2× la cible), donc tous les `EXP-R*` échouent en faux négatif en chaîne ; (b) doublons massifs (même Ø10/R5, Ø6/R3, dist50 répétés par face/vue, 560 candidats test 6) ; (c) statut final faux négatif tests 1/6 (« échec ou import sans gain ») alors que l'import d'exploration §226 pose les cotes (valeurs §231 présentes). **Solution « sous le nez »** : l'import §247 normal est la voie qui marche ; l'EXP RD/harvest ne sert à rien sur weldment (récoltes vides tests 1/6).

**Rejeu** : AR91 (fake `…3` lu, fake sans méthode → diag exigé, diag bulles présent) ; suite 5 fichiers + tournage 6/6 verte.
**À refaire au terrain (exe reconstruit)** : test 5 — lignes « §302 attache chanfrein » (ou « §303 … ILLISIBLE » borné) au §248, puis « chanfrein plan §302 attaches … natif posé » ; test 4 — « §302B modèle … app=… » non-None, `ShowNamedView2` journalisé, création peut-être réussie ; tests 1/6 — ligne « §303 bulles vue … » à la purge (dire ce que `GetAnnotations` rend), puis empilement bulle ? ; test 2/test 4 — vérifier sur le plan réel les contradictions ci-dessus (captures bienvenues).

## §304 — Crash terrain §303 (exe gelé, cp1252) : le symbole ∅ du diag bulles tuait la cotation — corrigé, terrain à refaire (2026-12-21)

**Contexte** : premier terrain du §303 (exe reconstruit depuis le clone propre `ecf7df4`), pièce test 1, purge avec bulles préexistantes. Crash immédiat :

```text
Failed to execute script 'alice_app' due to unhandled exception:
'charmap' codec can't encode character '\u2205' in position 79
  File "dimxpert.py", line 7547, in _purge_cotes_existantes
    journal.append(f"[dimxpert maison] §303 bulles vue ...")
  File "dimxpert.py", line 134, in append
    print(texte, flush=True)
UnicodeEncodeError: 'charmap' codec can't encode character '\u2205'
```

**Cause** : le diag §303 de `_bulles_vue300` affichait `'∅'` quand une enveloppe ne voyait aucune annotation. En exe gelé, `stdout` est en cp1252 (Windows) et `∅` (U+2205) n'y est pas encodable ; `Journal.append` imprimait brut, donc la journalisation — simple diagnostic en lecture — faisait échouer toute la purge/cotation. Audit cp1252 de `dimxpert.py` : hors commentaires/docstrings, `∅` était le seul caractère non encodable dans une chaîne journalisée (les autres symboles exotiques ≥/<, ∪, ≈… ne vivent qu'en commentaires).

**Correction §304** :
- diag bulles : `'∅'` remplacé par `'vide'` (cp1252-safe) ;
- `Journal.append` durci : `print` en `try`, repli `encode('cp1252','replace')` sur `UnicodeEncodeError` — journaliser ne doit jamais lever. Aucun autre comportement changé (lignes conservées telles quelles en mémoire/UI).

**Rejeu** : AR92 (stdout factice cp1252 qui lève comme le gelé : `Journal` ne lève plus, sortie repliée en `?` ; vue sans annotation → diag contient `vide`, aucun `∅`, encodable cp1252) ; suite 5 fichiers + tournage 6/6 verte.
**À refaire au terrain** : rebuild via le bouton MAJ depuis le clone propre `IA-Solidworks-303` (le §304 ne touche pas au mécanisme de MAJ), puis test 1 : la purge doit dérouler et la ligne « §303 bulles vue … » doit apparaître en entier — c'est elle qui dira enfin pourquoi la bulle §296 reste invisible pour la purge.

## §305 — Campagne §304 propre (aucun crash, comptes inchangés) + analyse Alice : attaches vides réelles, app §302B toujours None, bulle t6 doublonnée — voies de secours bornées (2026-12-21)

**Terrain §304** (exe reconstruit depuis le clone propre `IA-Solidworks-303`, bouton MAJ) : campagne normale tests 1→6 complète, **aucun crash** — le correctif cp1252 §304 est validé. Comptes inchangés : t1 9/9 + bulle UPE 140, t2 13/13, t3 18/18, t4 27/31, t5 26/28, t6 1/1 + bulle Bosch 30×30L. Mais les trois voies §302/§303 restent aveugles au journal :

- attaches chanfrein **ILLISIBLE partout** (`GetAttachedEntities3` rend 0, `count3=0` ; enveloppe `CDispatch` en `TypeError: 'NoneType' object is not callable` sur 3/2/legacy ; cast `IAnnotation` à 0 sans erreur) → `_attache_chamfrein302` rend `None`, aucune capture, la voie §302 ne prend jamais le relais (t2/t3 passent par les voies natives §250/§271/§281 ; les chanfreins plan t5 5×45°/3×45° restent non posés) ;
- §302B : `modèle de la vue temporaire : None (app=None, …)` **malgré** le correctif `Application` §303 — `_val(doc_plan, "Application")` rend `None` sur l'enveloppe réelle du document → `ShowNamedView2` jamais tenté, création `*Front` muette → « §303 orientations suivantes sautées » (les 4 chanfreins 1×45° t4 restent sans voie temporaire) ;
- diag bulles borné à la purge : **non observé** cette campagne (aucune purge dans le run fourni) → preuve toujours en attente.

**Analyse Alice post-cotation fournie** (nouveau signal, à croiser avec les journaux) : t2 « cote du taraudage M4 / profondeur Z manquante » ; t4 « position en X du perçage Ø4,5 absente, position en Y du taraudage G1/4 absente, Ø6 mesuré 12,41 vs 12,00 (écart 0,41) et 10,26 vs 10,00 (0,26) » ; t5 warnings hors-tout absents (123,97 Y / 124,14 X) ; t6 warning note « Bosch 30×30L » répétée 2× en `Vue de mise en plan1`. Croisements établis : t2 le normal **garde** `D2@Filetage de perçage1` 4,0 type6 (coupe) et `D1@Filetage de perçage1` 8,0 type2 (coupe) → faux négatif d'analyse ou cote mal reconnue ; t4 le normal garde `D1/D5@Esquisse2` 10/11 en plan5 **et** en coupe (§260) → axe/vue mal interprétés par l'analyse, ou positions attendues dans une autre vue ; « Ø6 mesuré 12,41/10,26 » sans équivalent dans les gardées ; t5 hors-tout non entiers (le normal pose 75/50/80 + angle 140°) ; t6 le §296 ne pose qu'1 bulle/run → doublon = bulle préexistante non purgée/non vue au contrôle §299. Question utilisateur : « tu n'arrives pas à insérer les cotes manquantes ? »

**Faits nouveaux (doc officielle 2021/2023, revérifiés au §305)** : `GetAttachedEntities3` rend un tableau **vide** si l'annotation n'est associée à aucune géométrie (note sans leader…) et `GetAttachedEntityCount3` inclut les attaches NULL dangling/non supportées — donc `count3=0` au terrain n'est pas qu'un problème d'enveloppe : ces cotes de fonction importées ne déclarent **aucune** entité attachée lisible. En revanche leur **leader** reste lisible (`GetLeaderPointsAtIndex(0)`) et désigne le point de la géométrie — le §292 a déjà prouvé que le picking exact (`SelectByID2` kind `EDGE` puis vide) au point désigné sélectionne, là où le point milieu échouait.

**Corrections §305** (bornées, vérification système stricte inchangée, comptes de référence attendus inchangés sauf voie débloquée prouvée) :

- **Leader seul exploitable** : `_attache_chamfrein302` rend désormais `([], pt_leader, pt_pos)` quand les attaches sont vides mais le leader (ou la position) est lisible — essai direct borné `GetLeaderPointsAtIndex(0)` aussi quand `GetLeaderCount` est muet ; `None` + diag §303 seulement si ni entités ni points. L'appelant §248 journalise « §305 attache chanfrein … aucune entité attachée, leader seul capturé ».
- **Picking leader §305** : `_essaie_attaches302`, quand `ents` est vide, tente le picking exact au point de leader (puis de position) de la copie importée : kinds `EDGE` puis vide ; séquence seule puis **+ arête d'entrée adjacente** la plus proche du leader en feuille (≤50 mm) ; création type10 + vérification système stricte (§282) inchangées ; borné ≤2 points × ≤2 kinds × ≤2 séquences, refus journalisés. C'est le §292, mais au point **désigné par la cote importée elle-même** au lieu du point milieu de la paire.
- **App connectée §302B/§268E** : `_import_modele_247(…, sw=None)` reçoit l'objet application **déjà connecté** du run (`_connecter_sw`, même enveloppe que tous les autres appels) ; le bloc §302B prend `sw` d'abord, replis document ensuite. `ShowNamedView2` + création de vue temporaire peuvent enfin être tentés sur le modèle réel — c'est la voie §268E censée importer les positions marquées (Esquisse6/8/10, dont les positions de trous t4) dans une vue neuve.
- **Bulle profilé dédoublonnée post-pose** (t6) : après chaque pose §296 réussie, re-listage des bulles de la vue ; les exemplaires au-delà du premier portant le même texte sont supprimés (patron §300) et journalisés (« §305 bulle … en doublon … 1 seule conservée »). Le contrôle pré-pose §299 reste en première ligne.

**Rejeu** : AR93 (fake attaches `[]` + leader lu → capture `([], pt, pos)` ; picking `EDGE` au leader → type10 créé et vérifié, « §305 leader » au journal ; asserts source : paramètre `sw`, app connectée, site d'appel, dédoublonnage bulle) ; asserts AR40 (signature/site d'appel §247) mis à jour ; suite 5 fichiers + tournage 6/6 verte. Comportements antérieurs préservés : AR90/AR91 (entités lues → voie §302 inchangée ; ni entités ni points → `None` + diag).

**À refaire au terrain (bouton MAJ, clone propre)** :

- t5 : chercher « §305 attache chanfrein … leader seul capturé » au §248 puis « chanfrein plan §305 leader seul … natif posé » — les chanfreins plan 5×45°/3×45° doivent passer à 27/28 et 28/28 si le picking mord ; sinon les refus §305 diront le point exact (kind, brut, err).
- t4 : « §302B modèle de la vue temporaire : … (app=…non-None…) », `ShowNamedView2` journalisé, « §302B création … res=… » — si la vue temporaire est créée, les positions marquées importées dans la vue neuve (§268E) doivent enfin arriver (compte t4 au-delà de 27/31, positions X Ø4,5 / Y G1/4).
- t6 : si une bulle préexistante est présente, « §305 bulle « Bosch 30×30L » en doublon … » doit apparaître et l'analyse ne doit plus voir la note répétée.
- t2/t4/t5 contradictions analyse↔journal (M4/profondeur, Ø6 mesuré 12,41/10,26, hors-tout 123,97/124,14) : **non tranchées** — captures postanalyse bienvenues ; aucun changement de schéma §305 sur ces points (les cotes existent au journal pour t2/t4 ; les hors-tout t5 ne sont pas au schéma).
- tests 1/6 avec purge cochée : la ligne « §303 bulles vue … » reste à observer (preuve §300 toujours en attente).

## §306 — Terrain §305 : purge bulles enfin observée (verdict aveugle démasqué), leader multi-enveloppes, §302B flag+repli booléen (2026-12-21)

**Terrain §305** (bouton MAJ, purge cochée cette fois) : campagne complète, comptes inchangés (t1 9/9, t2 13/13, t3 18/18, t4 27/31, t5 26/28, t6 1/1, bulles posées). Trois voies avancées ou démasquées :

- **§303 bulles vue OBSERVÉ** sur les 6 tests à la purge : l'enveloppe `IView` (cast) voit les annotations via `GetAnnotations` (types comptés, ex. t1 plan1 : `6 ann (4x4, 6x1, 15x1)`), les enveloppes `CDispatch` voient 0 ann « via chaine ». Mais verdict **« 0 bulle(s) » partout**, alors que l'analyse du même run voit « UPE 140 répétée » (t1, 2×) et « Bosch 30×30L répétée 3 fois » (t6 — empilement des runs §296/§304/§305, la purge n'ayant jamais rien supprimé). Cause trouvée à la doc 2023 : `IsBomBalloon` est une **méthode** ; notre bulle §296 (ballon libre, style None, texte custom) y rend `False` mais `HasBalloon()` rend `True` — et `_note_bulle` ne tentait `HasBalloon` que si `IsBomBalloon` rendait `None` : `False` sautait le repli. Même famille : `GetBomBalloonText` exige un **booléen** (`True`=texte du haut, exemple VBA officiel) — notre appel sans argument rendait `None` (« relu=None » au §296 depuis le début) ; `GetCompoundTextAtIndex` est obsolète post-2016.
- **Leader §305 toujours ILLISIBLE** : `_attache_chamfrein302` ne lisait leader/position que sur `ann` (enveloppe `CDispatch` : « TypeError: 'NoneType' object is not callable » sur toutes ses méthodes), jamais via le cast `IAnnotation` qui, lui, répond (0 entité sans erreur au diag). Aucune capture, donc le picking §305 n'a jamais été exercé au terrain (t5 toujours 26/28, refus §281/§290/§292 inchangés).
- **§302B** : l'app connectée §305 est trouvée (`app=CDispatch`, modèle CDispatch) et `ShowNamedView2` est tenté (résultat `None` indécidable via `_call`) — mais `CreateDrawViewFromModelView3` rend toujours `None` (4 enveloppes × 2 positions × 3 orientations, `err=None` : appel dispatché, vue null côté SolidWorks). §268E temporaire toujours sans voie (t4 27/31 inchangé ; les positions D1@Esquisse2=10 restent gardées plan5+coupe via §260, D5=11 en coupe seule).

**Corrections §306** (bornées) :

- `_note_bulle` : verdict `IsBomBalloon()` **OU** `HasBalloon()` (jamais sauté sur `False`), flag CDispatch des méthodes lues ; `_texte_bulle` : `GetBomBalloonText(True)` puis `(False)`, replis inchangés. Conséquence attendue : purge §300 supprime enfin les bulles préexistantes (t1/t6), le contrôle §299 voit la bulle d'un run précédent (pas de doublon), et le dédoublonnage post-pose §305 devient effectif.
- `_attache_chamfrein302` : flag CDispatch dès la boucle des attaches ; leader/position lus sur **toutes** les enveloppes (cast `IAnnotation` d'abord, puis ann, dynamique, cast `IDisplayDimension`, res) — premier point lu gagne ; diag ILLISIBLE étendu (`leader@<n>env pt=… pos=…`). Si le leader se lit enfin, le picking §305 s'exerce (t5 attendu 27–28/28).
- §296 : relecture `GetBomBalloonText(True)` (le journal dira enfin le texte relu).
- §302B : flag `ShowNamedView2` + `_essai` journalisé (err visible) ; vue du plan activée avant création ; flag `CreateDrawViewFromModelView3` ; **repli booléen borné** : si toutes les enveloppes pointeur rendent `None`, un seul essai `CreateDrawViewFromModelView` (obsolète, retour booléen) puis re-scan des vues pour récupérer la vue créée — journalisé « §306 création booléenne … ».

**Rejeu** : AR94 (note `IsBomBalloon()=False` + `HasBalloon()=True` + `GetBomBalloonText(True)` → bulle lue « Bosch 30×30L », `_bulle_deja296` cohérent ; leader lisible uniquement via `res` → capture `([], pt, pos)` ; asserts source §302B) ; faux `_Note296` aligné sur la signature réelle ; suite 5 fichiers + tournage 6/6 verte. Comportements antérieurs préservés (AR89/AR90/AR91/AR93 verts).

**À refaire au terrain (bouton MAJ)** :

- t1/t6 avec purge : « §277 purge demandée : … et N bulle(s) » avec N≥1 si bulle préexistante, purge des bulles >0 — puis analyse sans doublon ; sans purge, « §296 bulle … déjà présente — non doublée » au 2e run, ou « §305 bulle … en doublon » si deux coexistent.
- t5 : « §305 attache chanfrein … leader seul capturé » (leader=(x, y) non-None dans la ligne §302) puis « chanfrein plan §305 leader seul … natif posé ».
- t2/t3/t4 : « §302B ShowNamedView2 … err=… » visible ; « §306 création booléenne … » si le pointeur échoue encore — dire si `True` (vue récupérée par re-scan) ou `False`/err.
- Contradictions t2 (M4/profondeur), t4 (positions, Ø6 mesuré), t5 (hors-tout) : toujours non tranchées, captures postanalyse bienvenues ; aucun changement de schéma §306.

## §307 — Campagne multi-pièces : bilan compact incrémental par pièce (2026-12-21)

**Demande utilisateur** : lancer une campagne sur plus de pièces en une fois pour détecter d'autres bugs et chercher d'autres solutions. L'infrastructure existait (bouton « Dossier… » §82 non récursif, une pièce = un sous-processus isolé, journal par pièce dans `raw_json/`, timeout 15 min/pièce avec kill, la campagne continue après un échec, `bilan_dimxpert_dossier.txt` concaténé) — mais le bilan était illisible à renvoyer (tous les journaux concaténés) et rien n'était écrit avant la fin du lot.

**Correction §307** (`alice_app.py`, bornée) :

- `_resume_campagne(nom, lignes, retour, timeout, durée, erreur)` (fonction module, testée par extraction AST comme `lister_plans_dossier`) : une ligne par pièce — statut (`OK` / `ÉCHEC(n)` / `TIMEOUT` / `ERREUR`), durée, `X/Y cotes` (ou comptage postanalyse), `§248 gardées/supprimées`, `bulle(s)`, compteurs `ILLISIBLE` et `non posée`, alertes SW injoignable / Traceback, et — en échec — la fin du journal (3 dernières lignes) pour signer le crash sans ouvrir le fichier complet.
- `_run_dimxpert` écrit `raw_json/bilan_campagne.txt` (ou `bilan_postanalyse.txt`) **au fil de l'eau** : en-tête (mode, purge, date, nombre de plans) réécrit après chaque pièce — si Alice ou SolidWorks meurt en pleine campagne, le bilan des pièces déjà traitées est sur disque.
- Badge final « Campagne X/N OK » quand le lot a plus d'une pièce ; aucun autre comportement changé (journaux par pièce et bilan concaténé inchangés).

**Rejeu** : bloc §307 de `test_pose82.py` (résumés OK/ÉCHEC+Traceback/TIMEOUT/ERREUR lancement/journal vide, asserts source bilan) ; suite 5 fichiers + tournage 6/6 verte.

**Campagne à lancer** : bouton MAJ (récupère §306+§307 en un rebuild), plans dans UN dossier plat (sous-dossiers ignorés) avec leurs modèles référencés accessibles, **sur des copies** (la cotation enregistre le plan modifié), SolidWorks ouvert, purge cochée recommandée (plan vierge = comparable), bouton « Dossier… » puis Cotation. Renvoyer `bilan_campagne.txt` + les journaux des pièces en échec/TIMEOUT/avec ILLISIBLE.

## §308 — Campagne §306+§307 (17 pièces) : crash filetage corrigé, attaches coniques, schéma vide → import-seul, §302B noms localisés (2026-12-21)

**Terrain campagne §307** (bouton MAJ, purge cochée, dossier `M-260061-3500`, 17 plans) : **12 pièces OK complet** (3501 34/34, 3502 18/18, 3503 5/5, 3504 6/6, 3505 6/6, 3506 16/16, 3507 10/10, 3531 5/5, 3532 8/8, 3541 19/19, 3542 18/18, 3551 8/8) ; **2 partielles** (3511 5/15, 3521 5/17 — chanfreins coniques non posés) ; **2 crashs** (3512, 3522 — traceback dans `_thread_edge_info` pendant `read_model`, pièce entière perdue) ; **1 schéma vide** (3533 — arrêt avant import §247). Le bilan §307 a traversé les crashs sans s'arrêter (sous-processus isolé/pièce) — objectif atteint. Détail §302B terrain : `ShowNamedView2 err=-2147352561 « Paramètre non facultatif »` partout, « §306 création booléenne → False » partout, attaches §302 `leader=None, position=(x, y)` sur 3511/3521.

**Corrections §308** (bornées, `dimxpert.py`) :

- **Crash filetage (3512/3522)** : `_thread_edge_info` appelait `edge()` à froid dès que `_call(data_obj, "Edge")` rendait falsy — `com_error` « Membre introuvable » non rattrapé → traceback dans `read_model`, pièce perdue. Garde : repli `{}` (attache inconnue) sur toute exception de l'appel nu ; un filetage cosmétique illisible ne tue plus jamais la lecture du modèle.
- **Chanfreins coniques (3511/3521)** : le natif échouait (« aucune génératrice au demi-angle », les lignes récoltées n'ont que cosdir 0/1) et le repli géométrique n'avait « aucun candidat », répétés 10×/12× pour le même chanfrein. Nouvelle voie `_essaie_attaches302_conique` (entre natif et repli dans `pose_spec`) : attaches §302 de la copie importée (entités désignées par SolidWorks lui-même, ou picking exact §305 au leader/position capturés), vérification système stricte du natif conique (jambe axiale + angle pilotés, suppression vérifiée sinon). Borne associée : une spec chanfrein identique (label/jambe/angle/double/planar) déjà en échec complet n'est plus retentée (« §308 … répétition sautée », total ajusté).
- **Schéma vide (3533)** : l'arrêt « schéma vide : arrêt » avant l'import est remplacé par un repli import-seul §247 (journal « §308 schéma vide : repli import-seul §247 ») — `_specs_pose` vide, seule la copie de la référence gardée cote la pièce, aucune création RD inventée.
- **§302B (création toujours muette)** : deux causes documentées trouvées — (1) `ShowNamedView2` prend `(VName, ViewId)` : l'appel à 1 argument §306 levait `DISP_E_PARAMNOTOPTIONAL` (« Paramètre non facultatif ») ; essais §308 en `(nom, id)`, `("", id)`, `(nom, -1)` ; (2) sur SolidWorks localisé (FR), les vues standards du modèle ne s'appellent pas `*Front`/`*Top`/`*Right` et `CreateDrawViewFromModelView3` rend `None` en silence — résolution `_nom_vue_modele308` : noms réels via `GetModelViewNames`, orientation retrouvée par égalité de rotation (`GetNamedViewRotation` vs `GetStandardViewRotation`, swStandardViews_e 1/2/3). Plan réactivé (`ActivateDoc3` via `_active_doc277`) avant la création et avant les imports §257 (le modèle a pu devenir le document actif). Journal honnête : « vue temporaire NON créée » au lieu de l'affirmation sur `None`.

**Rejeu** : AR95 (Edge mort → `{}` sans exception propagée ; chemin nominal rayon lu ; `*Front`→`*Avant` / `*Top`→`*Dessus` par rotation sur modèle factice localisé ; asserts source des replis) ; suite 5 fichiers + tournage 6/6 verte.

**À refaire au terrain (bouton MAJ, sur des copies)** :
- 3512/3522 : doivent coter (plus de traceback filetage).
- 3511/3521 : « chanfrein … attaches §308 posé » attendu ; un chanfrein resté en échec ne se répètera plus qu'une fois (« répétition sautée »).
- 3533 : « §308 schéma vide : repli import-seul §247 » puis cotes importées comptées.
- §302B : « §308 vues du modèle : […] » + « §308 vue *Front résolue en … » puis « §268E vue temporaire créée » réelle ; si la création reste muette, la liste des noms du modèle tranchera.

## §309 — Terrain §308 : NameError `_echoues308` (deux lignes §308 perdues), §302B noms FR réels vus au terrain, vues temporaires non supprimées, bilan muet (2026-12-21)

**Terrain §308** (campagne relancée sur copies) : crash filetage corrigé (3512 lit son modèle et cotera), §302B débloqué en partie — `GetModelViewNames` liste les noms FR réels `['*Normal à', '*Face', '*Arrière', '*Gauche', '*Droite', '*Dessus', '*Dessous', '*Isométrique', '*Trimétrique', '*Dimétrique']`, la création §268E rend une vraie `IView` (« vue temporaire créée » réelle), mais : (1) **NameError `_echoues308`** sur 3511 dès la boucle de pose — l'initialisation `_echoues308 = {}` ET la ligne d'enregistrement d'échec §308 manquent au fichier commité `dc9989e` (éditions parallèles du même fichier enchevêtrées ; AR95 ne les verrouillait pas) ; (2) la correspondance par rotation échoue via CDispatch (« aucune vue du modèle à la rotation de *Front (id=1) ») → repli `*Normal à` pour les 3 orientations (création OK mais orientation unique, candidates §268E toujours « aucune ») ; (3) **suppression des vues temporaires en échec** (`EditDelete=None DeleteSelection2(0)=False nom_après='Vue de mise en plan4'`) — plan4/5/6 partent dans le plan enregistré des copies 3501…3507 ; (4) `bilan_campagne.txt` « vieux » dans `dist\Alice\raw_json` : les échecs d'écriture du bilan étaient avalés (`except: pass`). Comptes OK inchangés sur 3501 (34/34), 3502 (18/18), 3503 (5/5), 3504 (6/6), 3505 (6/6), 3506 (16/16), 3507 (10/10).

**Corrections §309** (bornées) :
- `_echoues308 = {}` ré-ajouté après `vue_par_filetage = {}` + ligne d'enregistrement `if not ok and _sig308 is not None` restaurée ; AR96 verrouille les deux lignes en source (anti-récurrence de la perte silencieuse).
- `_nom_vue_modele308` : casts typés d'abord (`IModelDoc2`/`IModelDocExtension`) pour les rotations ; si toujours aucune correspondance, diag journalisé (cible + rotations nommées lues, borné à 3) puis **repli littéral FR** sur les noms standards observés au terrain (`*Front`→`*Face`, `*Top`→`*Dessus`, `*Right`→`*Droite`) avant le repli « 1er nom * » — fini le `*Normal à` partout.
- Suppression vue temporaire §268E : vue ACTIVÉE avant sélection (`_activate_view`), résultat de sélection journalisé, second essai borné via `_dd` si `GetName2` montre la vue toujours présente.
- Bilan §307 (`alice_app.py`) : chemin du fichier journalisé dès le départ de campagne (« [bilan §307] récap incrémental : … ») et première erreur d'écriture rendue visible au journal (« [bilan §309] écriture impossible dans … ») au lieu du `except: pass`.

**Rejeu** : AR96 (repli FR comportemental rotations muettes → `*Face`/`*Dessus`/`*Droite` ; verrous source init/enregistrement/activation/diag ; bilan §309 dans `alice_app.py`) ; suite 5 fichiers + tournage 6/6 verte.

**À refaire au terrain (bouton MAJ, copies FRAÎCHES — les copies §308 ont des vues temporaires plan4/5/6 sauvées dedans, à ne pas réutiliser)** :
- 3511 : plus de NameError ; « chanfrein … attaches §308 » enfin exercé sur le conique 1,5 × 60° (position §302 capturée des deux vues) ; borne anti-répétition visible.
- §302B : « §308 vue *Front : repli nom localisé '*Face' » (ou « résolue en … (rotation) » si les casts typés débloquent la rotation — le diag rotations_named tranchera) ; suppression : `nom_après=None` attendu.
- Bilan : le journal de campagne commence par « [bilan §307] récap incrémental : <chemin> » ; si le fichier reste vieux, la ligne « [bilan §309] écriture impossible … » dira pourquoi.

## §310 — Terrain §309 : §302B OK (noms FR), suppression vues temporaires toujours en échec, attaches coniques 0 posé (2026-12-21)

**Terrain §309** (campagne complète 17 pièces + t1..t6, rejeu journal 15 433 lignes + analyse post-pose) :

- **§302B RÉSOLU** : « §308 vue *Front : repli nom localisé '*Face' (§309) » ×54, `*Dessus` ×37, `*Droite` ×29 ; diag rotations : cible lue, rotations nommées toutes `[0.0]*9` via CDispatch même avec casts typés (0 « résolue en ») — le repli littéral FR fait le travail, les vues temporaires sont créées dans la bonne orientation.
- **Suppression vues temporaires : 0/120 partie** — `nom_après=None` jamais vu ; les 2e tentatives §309 (`sel='True/False'`) prouvent que le 1er essai n'a rien supprimé (vue encore là). `GetName2` sur l'objet COM orphelin survivait de toute façon comme preuve : verdict non fiable.
- **Attaches coniques §308 : 0 « posé »** (0 refusé avec cote non nulle non plus) — les variantes leader-seul échouent toutes en « AddSpecificDimension sans cote (brut=None, err=0) » : le point d'attache (position d'annotation) n'est pas sur l'arête du chanfrein. La borne anti-répétition fonctionne (3511 : 1 essai complet du 1,5 × 60° puis « répétition sautée » ×9 ; 4101, 4121, 4123, 4125 idem). Les natifs refusés avec création rendant une valeur aberrante (3141.59 rad, textes vides) sont bien supprimés au profit des variantes suivantes — comportement sain et nécessaire.
- **Bilan §307 OK** : ligne 1 du journal « [bilan §307] récap incrémental : C:\Users\flavien.saillard\IA-Solidworks-303\dist\Alice\raw_json\bilan_campagne.txt » — écritures incrémentales au bon chemin pendant la campagne.
- **Comptes §309** (aucun crash, aucun NameError) : 4101 6/7, 4111 20/21, 4112 16/16, 4116 5/5, 4117 20/20, 4118 8/8, 4121 21/22, 4122 19/20, 4123 20/22, 4125 10/11, 3501 34/34, 3502 18/18, 3503 5/5, 3504 6/6, 3505 6/6, 3506 16/16, 3507 10/10, 3511 5/6, 3512 20/20, 3521 5/6, 3522 22/22, 3531 5/5, 3532 8/8, 3533 8/8 (schéma vide -> import-seul OK), 3541 19/19, 3542 18/18, 3551 8/8, t1 9/9, t2 13/13, t3 18/18, t4 23/24, t5 26/28, t6 1/1. Les manques restants sont les chanfreins coniques (attaches) et, en analyse post-pose, des hors-tout (BBOX_DIM_MISSING) et positions de perçage — hors du périmètre de la pose.
- **t4** : 23/24 en import-seul ; l'analyse post-pose confirme le seul manque = chanfrein C1 (+ positions Ø4.5/G1/4 hors pose). Le 27/31 du terrain §305 n'est pas comparable (état des copies différent, autre régime de comptage des specs).
- **t6** : la note « Bosch 30×30L » ×4 est toujours vue par l'analyse alors que la purge §303/§300 journalise « 0 bulle(s) » — écart de détection §300 sur cette pièce, noté sans correctif aveugle.

**Corrections §310** (bornées) :
- Suppression vue temporaire §268E : plan **réactivé** (`_active_doc277`) avant suppression (contexte de sélection — le modèle a pu devenir le document actif après `ShowNamedView2`), vérité terrain par **re-listage** des vues du plan (`_vues_du_plan`) au lieu de `GetName2` sur l'objet COM, second essai via l'extension du document dessin ; journal « vue_présente_après=True/False (§310) ».
- Attaches coniques leader-seul : après l'échec du picking au point brut, picking au point **projeté** sur les 3 lignes récoltées les plus proches (distance au segment ≤ 50 mm feuille via `_dist_seg310`), appariées dans les deux ordres (`pick+ligne`, `ligne+pick`) ; vérification système stricte (§218/§220) inchangée — toute cote fausse est supprimée vérifiée, échec bruyant sinon.

**Rejeu** : AR97 (verrous source réactivation/re-listage/`vue_présente_après`/`_dist_seg310`/borne 3 lignes ; AR96 ajusté au mécanisme §310) ; suite 5 fichiers + tournage 6/6 verte.

**À refaire au terrain (copies FRAÎCHES impératif — les vues temporaires §268E s'accumulent toujours dans les plans §309 enregistrés)** :
- Suppression : « vue_présente_après=False » attendu ; si True persiste, le journal donnera sel/EditDelete des deux essais pour trancher.
- Chanfreins coniques : « attaches §308 bord §310 … posé » ou refus journalisés par ligne candidate (« §310 bord pick+ligne »).
- §302B : inchangé (§309 validé au terrain).

## §311 — Audit des extractions jamais gardées : mises en sommeil réversibles (2026-12-21)

**Audit** (journal terrain §309, 15 433 lignes) des voies d'extraction dont le produit n'est jamais gardé dans le plan final :

- **`ShowNamedView2` (§302B, pré-affichage de la vue dans le modèle)** : **0 succès sur 720 essais** (2 enveloppes × 3 jeux d'arguments × 120 orientations), alors que la création de la vue temporaire réussit sans lui dans 120/120 cas. → **Sommeil §311** : tenté sur la 1re orientation de chaque pièce ; échec complet → plus aucune tentative sur les suivantes (« §311 ShowNamedView2 … en sommeil … création directe »).
- **Correspondance des vues par rotation (§308)** : rotations nommées lues toutes nulles via CDispatch sur install FR (diag §309 : `[0.0]*9` partout), le repli littéral localisé pose 120/120. → **Sommeil §311 par sonde** : lecture de la 1re rotation nommée ; muette (None/zéros) → balayage des rotations sauté, repli littéral direct (« §311 rotation … muette (sonde) »). Rotation saine (non nulle) → balayage §308 inchangé (contrôle AR95).
- **Capture attaches §302 + essais attaches** : 153 captures au terrain §309, toutes « 0 entité, leader=None » (leader-seul), **0 pose** sur §305→§309. → **PAS de sommeil maintenant** : le picking bord §310 vient d'être livré pour ce chemin, verdict terrain §310 requis avant de trancher. Registre documenté, drapeau prêt.
- **Vues temporaires §268E** : 120 créations, **89 `attach=True`**, noms retrouvés en « import gardé » (§248) — produit gardé, coût réel mais utile. Pas de sommeil ; un garde-fou « aucune cote marquée manquante » exigerait la liste des cotes marquées côté modèle, absente de `faits` (threads/chamfers/fillets/sketches/holes) — piste notée, non implémentée à l'aveugle.
- **Listage bulles §303** : 244 listages de vues, « 0 bulle » partout sauf t1/t6 (gardées via §296) — nécessaire au nettoyage pré-cotation §300 des copies, coût faible. Actif.
- **EXP §226 `exploration_auto`** : déjà inerte de fait (`POSE_TOUT = False`, 0 ligne au journal §309). Rien à endormir.

**Mécanisme** : registre `SOMMEIL_EXTRACTIONS` (module `dimxpert.py`, près de `POSE_TOUT`) — clés `show_named_view2`, `rotation_vues302B` (True = sommeil actif). Aucune suppression de code : passer une clé à False réveille la voie. Chaque sommeil est journalisé une fois par pièce.

**Rejeu** : AR98 (faux modèle FR à rotations muettes comptées : repli `*Face` avec ≤3 appels de sonde, journal §311 ; verrous source registre/marques ; AR95 rotation saine inchangé) ; suite 5 fichiers + tournage 6/6 verte.

**Attendu au terrain** : journaux §302B allégés d'environ 480 essais `ShowNamedView2` par campagne (120 orientations × 6, sauvées ~4/6 par pièce après la 1re orientation en échec) et de ~10 lectures de rotation par orientation ; lignes « §311 … en sommeil » visibles ; comptes inchangés.

## §312 — Pré-vol campagne finale : version figée (2026-12-21)

**Version livrée pour le test propre** : code = `c3f593c` (§311) ; §312 n'ajoute que cette documentation. Pré-vol sandbox sur cet arbre exact : suite 5 fichiers verte (AR95–AR98 inclus), `TOURNAGE 6/6 identiques`, compilation OK des 7 modules livrés (`dimxpert`, `alice_app`, `alice_guard`, `analyze_drawing`, `solidworks_extractor`, `solidworks_model_geometry`, `solidworks_probe` — tous présents dans `alice.spec`), aucun marqueur TODO/inachevé dans le code livré. **Aucun correctif de code au pré-vol** : rien de cassé n'a été trouvé ; les implements restent le rejeu terrain §310/§311.

**Protocole impératif** : bouton MAJ, puis campagne sur **copies FRAÎCHES** — les copies §309 contiennent toujours les vues temporaires §268E non supprimées (plan4/5/6…) et ne doivent pas être réutilisées.

**À contrôler dans le journal (par ordre)** :
1. Ligne 1 : « [bilan §307] récap incrémental : …\dist\Alice\raw_json\bilan_campagne.txt » (§309 validé, doit rester).
2. §268E : « vue_présente_après=False (§310) » sur les suppressions de vues temporaires ; si True persiste, les `sel=/EditDelete=` des deux essais trancheront.
3. §311 sommeils : « §311 rotation … muette (sonde) » puis « §311 ShowNamedView2 … en sommeil » visibles ; campagne plus courte qu'en §309.
4. Chanfreins coniques : « attaches §308 bord §310 … posé » OU refus journalisés par ligne candidate (« §310 bord pick+ligne/ligne+pick ») — 3511/3521 à 6/6 si posé.
5. **Non-régression** : comptes identiques au §309 sauf chanfreins coniques (§309 : 4101 6/7, 4111 20/21, 4112 16/16, 4116 5/5, 4117 20/20, 4118 8/8, 4121 21/22, 4122 19/20, 4123 20/22, 4125 10/11, 3501 34/34, 3502 18/18, 3503 5/5, 3504 6/6, 3505 6/6, 3506 16/16, 3507 10/10, 3511 5/6, 3512 20/20, 3521 5/6, 3522 22/22, 3531 5/5, 3532 8/8, 3533 8/8, 3541 19/19, 3542 18/18, 3551 8/8, t1 9/9, t2 13/13, t3 18/18, t4 23/24, t5 26/28, t6 1/1).

**Imperfections connues, acceptées pour cette campagne (rien d'implanté à l'aveugle au pré-vol)** :
- Hors-tout `BBOX_DIM_MISSING` en analyse (ex. t5 123,97/124,14 non entiers) : cotes dérivées de la boîte englobante, hors specs modèle — chantier dédié ultérieur si voulu.
- `HOLE_POSITION_MISSING` (t4 Ø4.5 en X, G1/4 en Y) : le plan pose des positions d'esquisse ; écart analyse↔plan documenté depuis §305, pas un défaut de pose prouvé.
- t6 : note « Bosch 30×30L » répétée ×4 toujours signalée par l'analyse — la purge §300 ne vise que les bulles BOM, pas les notes.
- Attaches §302 : si le §310 « bord » échoue encore au terrain, sommeil de la capture/essais en §313 (registre `SOMMEIL_EXTRACTIONS` prêt, une clé à ajouter).

## §313 — Export PNG haute résolution (print capture 300 DPI) (2026-12-21)

**Demande utilisateur** : ajouter l'export PNG aux exports existants (PDF/DXF/STEP, §277/§286).

**Implémentation** (`dimxpert.py` + `alice_app.py`, 4e format **opt-in** — le défaut reste PDF/DXF/STEP, la cotation n'est pas touchée) :
- Destination : `<plan>.png` à côté du plan (`_plan_export277`), sauvegarde par la matrice §279 éprouvée (`_sauve_export277`, ExportData=None comme DXF/STEP).
- **Haute résolution** : avant l'export, les préférences image SolidWorks sont basculées en « print capture » à **300 DPI** via `Get/SetUserPreferenceIntegerValue` (constantes `swUserPreferenceIntegerValue_e` de la type-lib : `swTiffScreenOrPrintCapture`=6 → 1, `swTiffPrintDPI`=9 → 300 ; aide API officielle « System Options > Export > TIF/PSD/JPG/PNG »), avec relecture de contrôle journalisée (« PNG §313 : capture … DPI … (relecture) »), puis **restauration des valeurs d'origine** (« PNG §313 : préférences image restaurées »). Le défaut « capture écran » (résolution du moniteur) n'est jamais utilisé.
- Journal : « PNG : OK -> <chemin> (… ; 4961x3508 px) » avec les dimensions réelles relues dans l'en-tête IHDR du fichier produit (`_png_dimensions313`, sans nouvel import). Multi-feuilles : seule la feuille active est exportée (journalisé si >1 feuille) — v1 bornée.
- UI Alice : case **PNG décochée par défaut** à côté de PDF/DXF/STEP (§286) ; `--formats=…PNG…` accepté en CLI (`_formats_export286`).

**Rejeu** : AR99 (fausse application : pose capture=1/DPI=300 puis restauration exacte ; `_formats_export286` PNG ; destination `.png` ; IHDR synthétique lu/rejeté ; export PNG seul via `_exporte_plan277` forgé, aucun autre format tenté, préférences restaurées ; verrous UI). Suite 5 fichiers + tournage 6/6 verte.

**À contrôler au terrain** : cocher PNG dans Alice → journal « PNG §313 : capture 0 -> 1 … DPI 96 -> 300 (relecture) » (les valeurs « avant » sont celles de ta machine), puis « PNG : OK -> …png (… ; WxH px) » — pour un A4 à 300 DPI, ≈ 3508×2480 px ; un A3 ≈ 4961×3508.

## §314 — Campagne run-312 comparée aux cotations manuelles : fandango des valeurs d'angle, perçages simples, doublons RD, tableaux (2026-12-21)

**Matière** : paires `run-312/par-alice/` (PNG + journal 14 572 lignes + analyse) vs `run-312/cotation-par-moi/` (PNG + analyse), 54 pièces. **Verdicts terrain §310/§311** : zéro crash ; suppression des vues temporaires §268E **116/116** ; attaches coniques §308 posées **61** ; sommeils §311 actifs. Comptes `terminé` ≥ §309 partout (4123 : 32/33 contre 20/22, 4111 18/19, etc.).

**Défauts prouvés au journal, corrigés en §314 (pose, `dimxpert.py`)** :
1. **Perçages HoleWzd simples sans signature** (4155 : Ø6.0/Ø9.0 lus par l'arbre, callouts RD1/RD2 supprimés « hors signatures » §257 → plan vidé à 2 cotes alors que « terminé : 2/2 ») : `_callouts_depuis_trous` émet une signature « perçage » (cible = Ø de perçage), écartée si le même trou a déjà une signature forte (taraudage/tuyauterie/lamage/fraise, AR51 ajusté).
2. **Doublon RD inter-vues** (3506 : RD1 Ø15 gardé dans plan2 ET plan3) : le nom RD embarque la vue, le regroupement §248 ne fusionnait jamais → clé de groupe = numéro RD + valeur arrondie ; admission §258 par numéro (`_rd_snap258`).
3. **Chanfrein reposé** (4112 : « 1 × 45° » natif posé 5× dans la même coupe B-B) : mémo des signatures chanfrein **déjà posées** (`_poses308`), miroir du mémo d'échec §308 — répétition sautée et journalisée.
4. **Bord §310 muet** (3511, 1,5 × 60° : aucun essai « bord » au journal, point d'attache à > 50 mm) : si aucun candidat ≤ 50 mm, repli aux 3 lignes les plus proches (« §310 bord … lointain », la vérification système stricte §308 écarte les fausses cotes) ; absence de géométrie journalisée au lieu d'un silence.

**Analyseur (`analyze_drawing.py`) — les « 2356,19 » étaient des angles** : `_dim_value_mm` multipliait les radians par 1000 (135° → « 2356.19 mm », 45° → « 785.40 ») → DUPLICATE_DIM fantômes sur les plans Alice. Garde : types d'affichage 3 (angle) et 10 (chanfrein) et code modèle 1 refusés ; `_angles54` relit `system_value` directement. GTol : localisation à **1 datum** acceptée (18 faux positifs sur tes plans manuels — tes cadres portent A + cotes de base) ; avertissement Ø de zone seulement sur preuve non vide (`raw_text` vide = extraction muette). **Tableaux** : Ø ou positions portés par un tableau/note = cotés (`_table_diam_covers314`/`_table_pos_covers314`, gabarits 3511/3521 : ton tableau REPERE/POSITION X/POSITION Y/TAILLE ne produit plus « Ø17 manquant » ni « position X et Y manquante ») ; lecture des tableaux ajoutée à `extract_gdt_evidence` (`solidworks_model_geometry.py`, défensive, échec = preuve absente).

**Rejeu** : AR100 (signatures perçage Ø6/Ø9, sources §314 verrouillées en source), H6 (`_dim_value_mm`, POSI 1 datum, Ø zone, couverture tableau avec témoin négatif) ; AR51 ajusté à la 5e signature perçage. Suite complète verte (5 fichiers), tournage 6/6 **inchangé** (aucune finding du golden modifiée).

**Différés documentés (pas d'angle mort caché)** :
- `HOLE_POSITION_MISSING` hors tableaux (43 Alice / 17 manuel en run-312) : l'appariement par frames min/max/centre/origine + chaînes reste à auditer pièce par pièce (3511/3521 manuels = tableaux, couverts §314 ; les autres cas exigent une lecture PNG dédiée).
- `BBOX_DIM_MISSING` sur plans Alice (17) : les hors-tout importés sont souvent écartés par la purge (esquisse hors vue d'attache §255 / non marqués §258) — à trancher avec la même lecture PNG.
- 4155 positions (34/17) : jamais importées (annotations du modèle absentes de l'import marqué) — rien à garder ; les Ø reviennent par le correctif 1.
- Tableaux : noms de méthodes COM non vérifiables hors SolidWorks — si « drawing_tables » reste vide au terrain, le journal d'extraction aura le warning §314 qui le prouve.

**À contrôler au terrain** : 4155 doit garder ses callouts Ø (« §247 import gardé RD… » ×2, plan complet) ; 3506 un seul RD1 Ø15 ; 4112 un seul « 1 × 45° » posé (les répétitions en « §314 … déjà posé ») ; 3511 « §310 bord … lointain » tenté ou refus explicite ; à la relecture, plus aucun « 2356.19 mm », et les plans gabarit sans « Ø17 manquant ».

## §315 — Audit pièce par pièce des findings différés : centre de motif, ↧ en texte, Ø de construction, partie texte 0 (2026-12-21)

Suite du chantier run-312 : chaque famille différée §314 a été tranchée par lecture PNG + journal. Verdicts : **4156 manuel est un plan SANS aucune cote** (vues nues) — ses findings sont de vrais positifs, l'analyseur a raison ; **4111** : pitch Ø59,1/120° de centre décalé de la boîte + un Ø300 de construction gardé par la pose ; **4123** : Ø94 dessiné à la main (jamais en item modèle — l'import ne peut pas le ramener, la création reste le chantier séparé) ; **3533** : « M6-6H ↧12 » dans le texte du callout.

**Correctifs §315** :
1. **Analyseur — centre de motif** (`analyze_drawing.py`) : le cercle primitif est accepté au centre du motif lui-même (extrémités équiradiales, circumcentre) adossé à une cote Ø/R, en plus du centre de boîte — « position en Y manquante » Ø4.2/M4 de 4111 disparaît des deux côtés.
2. **Analyseur — profondeurs en texte de cote** : `_note_thread_profs118` tolère la classe (« M6**-6H** ↧12 ») et ↓ ; les textes des cotes (parties + preuves) alimentent la même recherche (`_dim_txts315`) → THREAD_LENGTH (3533 ×4) et MACHINING_DEPTH couverts par les callouts.
3. **Extracteur** (`solidworks_probe.py`) : partie **texte 0** lue (`"text": 0` — « 0,62×45° » des chanfreins type10) ; **analyseur** : scans chanfrein (cône + plat) sur la partie 0, angles type3 **et type10** (supplément accepté), crédit type10 jambe×angle en texte (4192/4195/4198), notation jambe×angle en **note** créditée pour les chanfreins coniques (4161 « C0.5 » des deux côtés).
4. **Pose — garde Ø de construction** (`dimxpert.py`) : tout Ø (type6) importé > diagonale du modèle ×1,05 est écarté (« diamètre de construction > diagonale du modèle (§315) », seuil journalisé) — le Ø300 de 4111 ne part plus sur les plans.

**Rejeu** : H7 (motif à centre décalé + témoin négatif, regex ↧, chanfrein en note, partie 0 en source), AR101 (garde + appel `diag_modele`) ; deux verrous source AR247/§305 alignés sur la nouvelle signature. Suite complète verte (5 fichiers), tournage 6/6 inchangé.

**Reste documenté** : Ø94/Ø74-class (diamètres extérieurs dessinés à la main, absents des items modèle — création de cotes Ø/hors-tout en mode import = chantier dédié, risque doublons) ; plans d'Alice à textes qui se chevauchent (4111 : placement des callouts importés, cosmétique) ; hors-tout non entiers des pièces inclinées (avertissements des deux côtés, acceptés).

## §316 — Correctif crash terrain : consommateur Q5 non protégé contre la garde angles §314 (2026-12-21)

Crash réel au lancement de l'analyse (`TypeError: unsupported operand type(s) for -: 'NoneType' and 'float'`, alice_app → analyze_drawing ligne 4021) : la garde §314 de `_dim_value_mm` (angles/chanfreins → `None`) a exposé un consommateur qui ne testait pas le `None` — le bloc Q5 des profondeurs filetées (`abs((_dv4 := _dim_value_mm(_d4)) - float(d_mm))` dans une expression génératrice). Avant §314, la valeur en radians ×1000 masquait le défaut. **Audit complet des 33 sites d'appel** de `_dim_value_mm` : un seul non protégé (4021) ; les autres testent `None` (`is None`, `if _v`, `isinstance`) ou n'arithmétisent pas (clé de dédoublonnage §81). Correctif borné : `(_dv4 := ...) is not None and abs(...)` — une cote angulaire/chanfrein dans le pool Q5 est simplement sautée, le comportement de détection inchangé. **Rejeu** : H8 (données minimales reproduisant le chemin exact du traceback — face taraudée, fond 8,0 en pool linéaire, cote type10 en tête : l'ancien code levait `TypeError` à la 1re itération ; le nouveau rend `MACHINING_DEPTH_MISSING` sans planter). Suite garde-fou + tournage 6/6 inchangés. Si la relecture DPI reste inchangée, les slots seront à revoir (diag complet au journal).
