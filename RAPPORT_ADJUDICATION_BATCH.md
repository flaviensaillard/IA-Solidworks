# Rapport d'adjudication consolidé — corpus M-260061 (36 plans)

**État (lot2 + format X/Y/Z + phase graphe)** : branche `arena/905b3414-ia-solidworks` —
les5 décisions Q1–Q5 (`ab5824f`) ont été **revalidées en production** sur le lot2
`Rapport-Alice-2/` : **9 findings identiques à l'attendu,32/36 propres,0 faux OK/non-OK**
(section5). Format **X/Y/Z** livré (`363b50c`, section6) ; **chaîne de cotes
sous-coté/surcoté** livrée (`5b1e484`, section7) :7/7 cas de ta table, corpus +1 finding
(4121, **à trancher** section7). Détail des9 (section3), décisions (section4).
Corpus : `Rapport-Alice-1/` (lot1) + `Rapport-Alice-2/` (lot2) + PDF (`plans_pdf/`).

---

## 1. Correctifs livrés sur cette arc (9 commits)

| Commit | Contenu |
|---|---|
| `90df4fb` | Fix A (plan médian), Fix B (cercle de diamétrage), élassion « L'usinage », hoist Ø/R |
| `7866642` | `raw_json\` conservé à chaque run (gitignoré) |
| `91781cc` | Partage de cote (repère+valeur+axe), datum origine, suggestion de bord, multi-trous≠rainure, prof via callout `↧` même Ø |
| `2dbd877` | Prof ignorée sur tournages `Rev*` ; callouts de filetage exclus du pool linéaire |
| `c8028cb` | Rainure =2 extrémités à sections miroir (fbox identique) |
| `e822a5f` | **Prof : boss exclus, composite spot+bore traversant, motif hérité du through ; Ø taraudé implicite via designatif M** |
| `ab5824f` | **Rulings Q1–Q5** : encoche en bord exemptée ; positions par angle/cercle + tangence+R ; chaînes somme/différence de cotes ; cote proche → incohérence (pas « manque ») ; prof de filet (cote attachée au filet cosmetique) suffit |
| `363b50c` | **Format X/Y/Z** : messages de manque sans valeurs, cadre local (Z=prof, X/Y=positions), noms taraudage/perçage/usinage de la forme, fusion position+prof |
| `5b1e484` | **Chaîne de cotes** : sous-coté (total seul) + surcoté (cotes en trop) toutes vues, refs entre parenthèses exclues, dédoublonnage prof/segment |

**Bilan de cette arc : 36 → 29** findings err/warn ; plans propres **22 → 23** (4131 rejoint) —
*état intermédiaire : **9** après les rulings Q1–Q5, voir section3*.
Les7 tués ce tour (tous FP prouvés) : 4113 prof Ø30 (motif d'un pocket traversant),
4122 prof Ø5.5 (motif d'un fraisage traversant) + prof Ø420 (boss = matière ajoutée),
4131 ×2 (trous traversants composites : ↧3.4+6.6=10 et ↧4.4+5.6=10), 4133/4143 Ø4.13
(« Tap1/2 » = diamètre mineur du M5 coté sur le plan).

**Validation** : smoke9/9 (bourrage borgne toujours signalé, callout↧, composite, boss,
motif-through, taraudage avec/sans M) ; **régression legacy14 JSON :0 différence** vs HEAD ;
`debug_4111` =0 erreur.

---

## 2. Sortie Alice vs moteur

Le texte d'Alice est généré par le LLM local (Ollama) à partir des findings : sur **4133/4143
il a « oublié » la ligne de profondeur** (le moteur, lui, la produit). La source de vérité =
findings déterministes = **9** ci-dessous (état après Q1–Q5). Le récapitulatif Alice complet
est dans `Rapport-Alice-1/avis_alice_M-260061-4100.txt`.

---

## 3. Les9 findings restants — chacun tranché (re-run après Q1–Q5)

**Bilan : 29 → 9** (4 erreurs + 5 avertissements). Les20 autres ont été tués par les
rulings : chaînes (4114, 4161 ×2, 4132, 4141 ×2, 4121-Ø6,4701/1451/1491 legacy),
angles/cercle (4121-Ø43 + slot140, 4122-Ø45 + Ø5.5 ×15 + slot154), tangence+R
(4141-Ø26, 4171 ×3), encoche en bord (4162-100), prof de filet (4133/4143/4163),
incohérence remplaçant « manque » (4121-Ø5.5/Ø8 reclassés en warning).

### ✅ VRAI — à ajouter sur le plan (4 erreurs)
| Plan | Finding | Preuve |
|---|---|---|
| 4113 | hors-tout **184** | chaîne du plan 15+17+70+17+3 = 122 ; le fork n'est pas coté en longueur |
| 4171 | hors-tout **98** | aucune cote directe (dérivable 83+2×R7,5 — à défaut, reste un vrai manque de cote de contrôle) |
| 4121 | prof Ø3.3 = **11.50** | callout `4 x M4 - 6H` **sans ↧**, trou borgne 11.5 dans plaque 20 (Q5 : aucune prof de filet attachée au filet M4 → reste signalé) |

### ❓ À CONFIRMER avec toi (1)
| Plan | Finding | Doute |
|---|---|---|
| 4113 | prof Ø40 = **74.24** | le plan a « 70 » dans la chaîne ; écart 4.24 = pointe de foret gonflée (FP) ou écart réel modèle/plan ? |

*(4121 position Ø6 = 101.50 : **résolu** par chaîne 38+70.5 — n'est plus signalé.)*

### 🔄 Incohérences Q4 (2 avertissements — nouveau message, plus « manque »)
| Plan | Finding | Message actuel |
|---|---|---|
| 4121 | Ø5.5 (Chambrage M53) | « le plan indique **142.00** mais le modèle mesure **141.60** (écart 0.40) ; le plan indique **172.50** mais le modèle mesure **172.66** (écart 0.17) » |
| 4121 | Ø8 (perçage jumeau du Détail F) | idem — les deux cotes que tu mesures **sont bien sur le plan** ; l'écart modèle↔plan reste <0.5 mm (au-delà de l'arrondi d'affichage, donc à confirmer côté modèle) |

### ℹ️ Avertissements informatifs (3) — comportement voulu « à vérifier »
4124 (45 = 10+35), 4171 (26 = 8+18, 20 = 10+10 : sommes indicatives à confirmer
manuellement — cotes chaînées, pas de cote directe).

---

## 4. Décisions appliquées (Q1–Q5 — tes réponses)

| # | Ta décision | Implémentation (`ab5824f`) |
|---|---|---|
| **Q1** | *« Oui, le bord suffit »* — encoche/ouverture posée sur un bord | Usinage **non-HoleWzd dont le centre touche un bord de la bbox** → cet axe est exempté de cote de distance (4162-100 disparaît ; l'autre axe reste coté ✓) |
| **Q2** | *« Oui, elles suffisent »* — angles, rayons, entraxes, tangences | (a) **Arc/motif circulaire** : ≥2 extrémités à rayon égal du centre + un angle (code3) sur le plan → positionnées (4121-Ø43+slot140, 4122-Ø45/Ø5.5/slot154) ; (b) **Tangence+R** : face concentrique de rayon r touchant le bord + r coté R/Ø sur le plan → positionnée (4141-Ø26 via R23+Congé5, 4171 ×3 via R7,5) |
| **Q3** | *« Oui, accepter les chaînes »* — somme/différence de cotes | Fixpoint : une position = distance d'un repère déjà positionné ± une cote du plan (partagée, jamais consommée) → 4114 (12,5+27), 4161 (8+48,5 / 8+60,5), 4132/4122 (extrémités de rainure), 4141 (40+10, 10+12,5), 4121-Ø6 (38+70,5)… Les rainures dont les **2 extrémités sont positionnées** n'exigent plus l'entraxe (dérivable) |
| **Q4** | *« il y a bien 172.5 et 142 … regarder l'arrondi »* | Une cote du plan **à <0,5 mm (strict)** de la distance demandée → **warning `DIM_VALUE_MISMATCH`** « le plan indique X mais le modèle mesure Y (écart Z) » au lieu de « manque ». L'incohérence prime sur les chaînes (la cote directe existe). Borné strictement : 4161 (écart pile 0,5) reste une chaîne Q3 ✓. L'arrondi d'affichage (135,492 → « 135,5 ») est déjà couvert par la tolérance stricte0,05 |
| **Q5** | *« Oui, la prof de filet suffit »* | Une cote **attachée à l'entité filet cosmetique** (`attached_entities.type_name == "cosmetic_thread"`, ex. cote 10 des deux bouts de filet M5/M3) avec écart ≤3 mm à la prof modèle → prof acceptée (4133/4143/4163 tués). Garde-fou : sans lien au filet (4121-M4 : la seule cote attachée au filet est Ø4), le finding reste — **pas de faux OK** |

**Validation après implémentation** : corpus **9** findings (4 err + 5 warn, section3) ;
smoke **15/15** (T1–T9 + Q1/Q2/Q3/Q4/Q5 + garde-fous Q5) ; **régression legacy33 JSON :
13 fichiers changés — tous attribuables aux rulings** (manque→incohérence, manque→résolu
par chaîne/angle/tangence ; plus aucun flood de doublons),0 exception ; `debug_4111` =
0 erreur.

---

## 5. Lot2 — `Rapport-Alice-2/` (re-run post-rulings, adjudiqué)

36 JSON frais poussés par toi + `avis_alice_M-260061-4100.txt` (126 lignes), analysés
avec le moteur `ab5824f` :

- **9 findings err/warn = exactement les9 attendus** (section3) : 4113 (hors-tout184 +
  prof Ø40 74.24), 4121 (`DIM_VALUE_MISMATCH` Ø5.5 + Ø8 — les deux axes par Ø — +
  prof M4 11.50), 4124 (somme45), 4171 (hors-tout98 + somme26 + somme20).
  **32/36 plans propres.**
- **0 faux OK, 0 faux non-OK, 0 finding inattendu** → les rulings Q1–Q5 tournent en
  production.
- Avis Alice : lignes61–126 toutes « Aucune erreur » sauf4171 (les3 attendus) ; deux
  particularités LLM **sans impact moteur** : l'avis4121 éclate les incohérences en4 lignes
  (le moteur émet2 findings, un par Ø, axes groupés dans un même message) ; l'avis5111
  s'arrête à l'en-tête (pas de rendu — le moteur, lui, le dit propre).
- Liste de surveillance inchangée : 4113-184 & 4171-98 (VRAI), 4121-M4-11.50 (VRAI),
  4113-74.24 (à confirmer), sommes 4124/4171 (informatifs), Q4 4121-Ø5.5/Ø8.

---

## 6. Format de reporting X/Y/Z (commit `363b50c`)

Demande : **plus de valeurs** dans les messages de manque, **cadre local** d'axes,
noms de features.

| Avant | Après |
|---|---|
| « Il manque la profondeur (11.50 mm) du perçage borgne Ø3.30 mm sur le plan. » | **« Pour le taraudage M4 il manque la profondeur Z. »** |
| « Le perçage Ø4.00 mm n'est pas positionné : il manque la cote de distance de 20.50 mm et de 8.50 mm. » | **« Pour le perçage Ø4 il manque la position en X et en Y. »** |
| (aucun format combiné) | **« Pour le taraudage M8x1.00 il manque la profondeur Z et une cote en X. »** |

- **Cadre local** : Z = toujours la profondeur, X/Y = les2 positions, **peu importe
  l'orientation** (un trou horizontal de l'axe modèle X affiche ses positions en X/Y local,
  sa prof en Z — vérifié sur fixture).
- **Noms de features** : `taraudage M4` / `taraudage M8x1.00` (fname « Trou taraudé M42 »
  → M4 ; pas repris du callout quand il est écrit), `perçage Ød`,
  `usinage de la forme "…"`.
- **Fusion** : un même feature sans position ET sans prof → **un seul message**
  (« …il manque la profondeur Z et une cote en X. »).
- **Conservé avec valeurs** : incohérences Q4, hors-tout, sommes — ce ne sont pas des
  cotes manquantes.
- **Validation** :72 plans (lot1+lot2) → **18 findings avant /18 après,0 écart de
  règle ou sévérité,0 message hors cible** ; fixture synthétique **4/4** formats
  (position simple un axe, position+prof fusionnés, taraudage avec pas, cadre local
  horizontal).

---

## 7. Phase graphe — chaîne de cotes : sous-coté / surcoté (commit `5b1e484`)

Règles nouvelles, tirées de ta table de classification (axe Ø10 + épaulement Ø20,
total20 / segments10+10) :

| Règle | Message | Ton cas couvert |
|---|---|---|
| `SEGMENT_CHAIN_UNDERCOTED` | « La pièce est sous-cotée sur X : segments non cotés : 10;10. » | `20` seul (total coté, segments non déterminables) |
| `SEGMENT_CHAIN_SURCOTED` | « La pièce est surcotée sur X, cotes en trop : 20;10;10. » | `20;10;10` (cote retirable sans perdre la détermination) |
| `OVERDIMENSIONED_CHAIN` (existant) | reformulé au même format avec l'axe | boucles fermées topologiques |

- **Toutes vues confondues** (pool de cotes linéaires réelles ; les références
  entre parenthèses ne comptent **plus** — `show_parenthesis` n'était pas honoré,
  correctif inclus, zéro impact corpus).
- **7/7 de ta table validés** sur fixture : `10`/`10+(20)ref`/`20`/`∅` → sous
  (dont les2 premiers via le hors-tout manquant) ; `20;10` et `10;10+(20)ref` →
  ok (dérivation autorisée) ; `20;10;10` → surcoté listant20;10;10.
- **Dédoublonnage** : un segment non coté n'émet plus aussi « profondeur Z »
  (le message de chaîne prime) ; chaîne topologique et chaîne de valeurs
  fusionnées (un seul finding).
- **Corpus72 plans : +1 finding seulement** — **4121 à trancher** :
  « La pièce est surcotée sur Z, cotes en trop : 20;10;10;10. »
  Analyse : plaque20 (cote20 en vue de mise en plan) ; la vue en coupe A-A
  porte **deux cotes de10** (les deux moitiés autour du pas à Z=10) + un10 du
  détail E → la chaîne Z {10;10} est mesurée trois fois en plus du total →
  **surcoté vrai** (à confirmer : le20 en trop est le candidat naturel).
- **Limites assumées** : la direction d'une cote n'est pas extraite — le
  rattachement se fait par **valeur** (une cote d'un autre axe de même valeur
  peut rejoindre la chaîne ; validé sur72 plans, seul4121 remonte) ; repères =
  **épaules partagées** de faces non-trous (une se termine + une commence) ;
  axe du message = **axe modèle** de la chaîne.

---

## 8. Notes techniques

- **Alice (LLM) peut reformuler/dropper des lignes** : toujours se fier aux findings du moteur.
- **Bug d'affichage images de la plateforme** : `plans_png/M-260061-4141.png` a servi3 fois
  la mauvaise image (celle de4163) alors que le fichier disque est bon (vérifié par crop du
  cartouche : « Mat de bridage / M-260061-4141 »). **Tous les PNG ont été re-rendus** depuis
  `plans_pdf/` ; adjudication faite via le **texte des PDF** (fiable, contient toutes les cotes).
- **5111** : pas de PDF/PNG — non vérifiable par image (JSON seulement).
- `raw_json\<plan>.json` écrit à chaque run ; `Rapport-Alice-1/` = tes JSON + avis poussés sur la branche.
