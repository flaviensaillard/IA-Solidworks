# Rapport d'adjudication consolidé — corpus M-260061 (36 plans)

**État** : branche `arena/905b3414-ia-solidworks`, sorties Alice + **36 JSON fournis**
(`Rapport-Alice-1/`), adjudication **ligne à ligne** sur les4 plans restants à voir +
texte des PDF (`plans_pdf/`) pour tous les autres.

---

## 1. Correctifs livrés sur cette arc (6 commits)

| Commit | Contenu |
|---|---|
| `90df4fb` | Fix A (plan médian), Fix B (cercle de diamétrage), élassion « L'usinage », hoist Ø/R |
| `7866642` | `raw_json\` conservé à chaque run (gitignoré) |
| `91781cc` | Partage de cote (repère+valeur+axe), datum origine, suggestion de bord, multi-trous≠rainure, prof via callout `↧` même Ø |
| `2dbd877` | Prof ignorée sur tournages `Rev*` ; callouts de filetage exclus du pool linéaire |
| `c8028cb` | Rainure =2 extrémités à sections miroir (fbox identique) |
| `e822a5f` | **Prof : boss exclus, composite spot+bore traversant, motif hérité du through ; Ø taraudé implicite via designatif M** |

**Bilan corpus : 36 → 29** findings err/warn ; plans propres **22 → 23** (4131 rejoint).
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
findings déterministes = **29** ci-dessous. Le récapitulatif Alice complet est dans
`Rapport-Alice-1/avis_alice_M-260061-4100.txt`.

---

## 3. Les29 findings restants — chacun tranché

### ✅ VRAI (2) — à ajouter sur le plan
| Plan | Finding | Preuve |
|---|---|---|
| 4113 | hors-tout **184** | chaîne du plan 15+17+70+17+3 = 122 ; le fork n'est pas coté en longueur |
| 4171 | hors-tout **98** | aucune cote directe (dérivable 83+2×R7,5 — à défaut, reste un vrai manque de cote de contrôle) |

### ✅ VRAI probable (1)
| Plan | Finding | Preuve |
|---|---|---|
| 4121 | prof Ø3.3 = **11.50** | callout `4 x M4 - 6H` **sans ↧**, trou borgne 11.5 dans plaque 20 |

### ℹ️ Avertissements informatifs (3) — comportement voulu « à vérifier »
4124 (45 = 10+35 : les deux cotes sont bien sur le plan, chaîne probable ✓ message correct),
4171 (26 = 8+18, 20 = 10+10 : sommes indicatives à confirmer manuellement).

### ❓ À CONFIRMER avec toi (2)
| Plan | Finding | Doute |
|---|---|---|
| 4113 | prof Ø40 = **74.24** | le plan a « 70 » dans la chaîne ; écart 4.24 = pointe de foret gonflée (FP) ou écart réel modèle/plan ? |
| 4121 | position Ø6 = **101.50** | Extru.25 en (108.5,−62)/(108.5,13) ; cotes du détail non alignées — vrai manque ou repère de détail non mappé ? |

### 🔄 INCOHÉRENCE / convention modèle↔plan (5) — Questions Q4/Q5
| Plan | Finding | Fait |
|---|---|---|
| 4121 | Ø5.5 ×141.60&172.66 | plan a **172.5 et 142** → écarts 0.16 / 0.4 mm (Q4) |
| 4121 | Ø8 ×141.60&172.66 | idem (trous jumeaux du Détail F) |
| 4133 | prof Ø4.13 = **12.40** | plan : `M5` + cote **10** = prof de filet ; modèle = prof de perçage 12.4 (Q5) |
| 4143 | prof Ø4.13 = **12.40** | idem (tige130 mm) |
| 4163 | prof Ø2.5 = **12.50** | plan : `M3` + cote **10** ; modèle 12.5 (Q5) |

### ❓ Q3 — positions définies par CHAÎNE de cotes (6)
Le plan définit la position **somme de cotes**, jamais en direct :
- **4114** Ø4.2 ×12.50 : plan `12,5` (trou A) + `27` → trou B = 39.5 = 12,5+27 (vérifié frame par frame : le12,5 est ancré à gauche, le trou B est à droite).
- **4161** Ø4 ×20.50 et Ø4.5 ×8.50 : `8` + `48.5` / `8` + `60.5` (depuis le bord bas) → 77−56.5 = 20.5 et 77−68.5 = 8.5. *Tout colle exactement — aucun écart modèle.*
- **4132** slot 170 : extrémités cotées `35.5` et `205.5` → 170 = différence.
- **4122** slot 154 : extrémités cotées `37` et `191` → 154 = différence.
- **4141** Ø5 ×22.50 : `10` (bord→Ø6) + `12,5` (Ø6→M6) → 22.5.

### ❓ Q2 — positions définies par ANGLES / RAYONS / TANGENCE (9)
- **4121** Ø43 position + **slot 140.13** : rainure en arc définie par **R21.5 + 57.5°/30° + 179**.
- **4122** Ø45 position : idem (angles 12,5°/60° sur le cache plateau).
- **4122** Ø5.5 ×15.00 : motif **60°** + x=97.5 → R195 dérivé, rien en direct.
- **4141** Ø26 ×23&23 : le boss Ø46 est **tangent aux bords** gauche ET haut + `R23` → centre (0.5,166) = 23/23 sans cote.
- **4141** Ø10 ×30.00 : position via `45`/`20`/`15` (entraxes des Ø10) — indirecte.
- **4171** Ø8/Ø5.5/Ø15 ×7.50 : position par **entraxe 83 + R7,5 + symétrie** (les yeux sont concentriques aux R7,5 : 7.5 d'arête n'est jamais coté).

### ❓ Q1 — encoche posée sur le bord (1)
- **4162** Ø15 ×100.00 : l'encoche R7.5 est **dans le bord** (X=0 du bord, Y=16.75 ✓) ; la règle « usinage =2 cotes explicites » la signale. Conforme à la règle actuelle → à valider : exemption « encoche en bord » ?

---

## 4. Questions ouvertes (décisions requises)

1. **Q1 — encoche en bord** (4162) : exempter ?
2. **Q2 — définitions indirectes** (angles, rayons, tangence, entraxe) : accepter comme positions valides ?
3. **Q3 — chaînes de cotes** : accepter les positions définies par somme/différence de cotes ?
4. **Q4 — écarts modèle↔plan ≤0.4 mm** (4121 Détail F) : message « incohérence » dédié (tolérance ~0.5) plutôt que « manque » ?
5. **Q5 — profondeur de taraudage** (4133/4143/4163) : la cote **10** (prof de filet) suffit-elle, ou le plan doit-il aussi coter la prof de perçage 12.4/12.5 ?

*(Après réponses : implémentation + un dernier re-run → les29 tomberont à ~12 vrais/à-corriger.)*

---

## 5. Notes techniques

- **Alice (LLM) peut reformuler/dropper des lignes** : toujours se fier aux findings du moteur.
- **Bug d'affichage images de la plateforme** : `plans_png/M-260061-4141.png` a servi3 fois
  la mauvaise image (celle de4163) alors que le fichier disque est bon (vérifié par crop du
  cartouche : « Mat de bridage / M-260061-4141 »). **Tous les PNG ont été re-rendus** depuis
  `plans_pdf/` ; adjudication faite via le **texte des PDF** (fiable, contient toutes les cotes).
- **5111** : pas de PDF/PNG — non vérifiable par image (JSON seulement).
- `raw_json\<plan>.json` écrit à chaque run ; `Rapport-Alice-1/` = tes JSON + avis poussés sur la branche.
