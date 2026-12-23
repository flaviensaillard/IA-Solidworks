# Rapport d'adjudication — batch M-260061 (36 plans / 20 min)

Statut : **vague 1 terminée** (4 plans tranchés ligne à ligne, 4 lus en anticipation,
correctifs majeurs livrés). Vague 2 en attente du **re-run après `git pull`**.

---

## 1. Correctifs livrés sur la branche (pull requis avant re-run)

| Commit | Contenu |
|---|---|
| `90df4fb` | **Fix A** (plan médian), **Fix B** (cercle de diamétrage), élassion « L'usinage », hoist des cotes Ø/R |
| `7866642` | `alice_app.py` conserve désormais les JSON d'extraction dans **`raw_json/`** (gitignoré) |

```powershell
cd "C:\Users\flavien.saillard\Documents\IA-Solidworks"
git pull origin arena/905b3414-ia-solidworks
py -3.11 alice_app.py
```

- **Fix A** : une fonction exactement sur le plan médian du bbox (dist au centre ≤ 0,05 mm)
  est positionnée par l'axe de symétrie/centre — elle **passe sans consommer de cote**.
  → tue la classe « tourné coaxial + motifs centrés » (4113 : « 53 et 53 », 4112 : M4 sur l'axe).
- **Fix B** : une fonction à rayon ≈ Ø/2 (ou ≈ R) du centre du bbox, dans le plan perpendiculaire
  à son axe, est positionnée par la **cote diamétrale** (cercle de pas) — les 2 axes passent,
  rien n'est consommé. → tue la classe « motif sur cercle » (4112 : M8 sur Ø88, 4113 : Ø9 sur Ø88).
  Les listes Ø et R sont séparées : un Ø88 ne peut jamais valider un trou à rayon 88.
- Validation : 13 tests de fumée OK (claiming hors-centre, paires centrées, cercle/R, split Ø/R,
  rainure « both missing », exemption de bord, élassion, 4111 = 0 erreur) ;
  régression sur 14 JSON vs `e70267f` et `1989712` : **tous les retraits attribués à A ou B**,
  ajouts = commutations de groupe sur `checked_pos_diams` (même ou moins d'erreurs),
  delta `debug_4111` = harvest de filetage M20 (`1340372`, voulu).

---

## 2. Plans adjudiqués (sortie Alice conservée + PNG vérifié)

### === M-260061-4112 — Disque d'indexage ===
| Ligne Alice | Verdict |
|---|---|
| `Ø3.3 … manque 135` | **Faux positif** — M4 sur l'axe médian, le datum-0 unique par axe est déjà consommé → **corrigé par Fix A** |
| `Ø6.8 … manque 97.89 et 111.36` | **Faux positif** — M8 sur cercle de pas Ø88 + angle 57,5° (pas de cote linéaire) → **corrigé par Fix B** |
| `longueur usinage 88 / 94.8` | **Non vérifiable sur l'image** (aucune rainure visible de ces longueurs) → confirmer avec le JSON (`raw_json/` désormais conservé) ou le modèle |

### === M-260061-4113 — Axe de rotation ===
| Ligne Alice | Verdict |
|---|---|
| Groupe « 53.00 et 53.00 » (Ø45/50/106/35/30/42/4.2) | **Faux positif massif** — pièces tournées coaxiales, positionnées par concentricité/axe, aucune cote linéaire n'existe → **corrigé par Fix A** |
| `Ø9 … 21.89 ×2` | **Faux positif** — motif sur Ø88 → **corrigé par Fix B** |
| Profondeurs 74.24 / 21.88 / 64.5 | **Suspectes** — valeurs qui sentent la longueur de boîte de face, pas une profondeur de conception → confirmer sur JSON avant de conclure |
| Cote hors-tout 184 | **Vrai positif probable** — aucune cote générale 184 visible sur le plan |
| Slot 53 / 83 | À confirmer (fourche visible ?) |

### === M-260061-4162 — Positionneur droit ===
| Ligne Alice | Verdict |
|---|---|
| `Ø6.6 … manque 50` | Non tranchable sur image (pas de Ø6.6 visible — trous cachés ?) → JSON |
| `L'usinage Ø15 … manque 0.00` | **Faux positif + suggestion incohérente** — extrémité R7.5 (=Ø15) d'une rainure posée sur un bord (dist 0) → le message « 0.00 mm » est absurde. Fix A ne couvre pas (bord ≠ centre) — correction de suggestion à prévoir |
| `Ø10 … manque 50 et 13` | **Faux positif** — Ø10 H7 sur l'axe de la vue → **corrigé par Fix A** |
| `Ø3.3 … manque 8.50` | **Faux positif probable** — paire M4 positionnée par les cotes 12/30/38 de la vue droite |
| `profondeur (11.50) du perçage borgne Ø3.30` | **Faux positif probable** — le callout porte `↧8` (profondeur de filetage) ; le modèle a 11,5 (perçage débouchant dans la poche) → conflit règle profondeur vs callout — à confirmer sur JSON |
| `longueur usinage 68 / 78` et `68 / 84` | **Oublis possibles** (2 rainures) — à confirmer : les cotes 68/78/84 ne sont pas sur l'image |

### === M-260061-4121 — Plateau rotatif ===
| Ligne Alice | Verdict |
|---|---|
| `Ø420 … 210 et 210`, `Ø70 … 210 et 210`, `Ø5 … 210` | **Faux positifs** — fonctions coaxiales/centrées du plateau (demi-boîte 420) → **corrigé par Fix A** |
| `Ø5.5 … 193.88 / 184.70`, `Ø8 … 141.60 / 172.66`, `Ø3.3 … 107.50 / 175.18`, `Ø2.5 … 172` | Motifs (Ø5.5, 4×Ø8, M6, 8×M3) — candidats **Fix B** si un Ø/R de cercle correspond ; à confirmer sur JSON (rayons calculés non concordants avec les Ø visibles) |
| `Ø43 … 141.60 / 194.84`, `Ø10 … 156.80`, `Ø30 … 80 et 120`, `Ø6 … 101.50` | Non tranchables sans JSON (le Ø30 a pourtant des cotes 130/90 sur l'image — incohérence de cadre à investiguer) |
| `profondeur (11.50) du Ø3.3` | Suspecte (même classe que 4162) |
| 5× `longueur usinage` (140/183, 390/395, 161/176, 110/112, 260/290) | **Oublis possibles** — aucun n'apparaît sur l'image → très probablement des longueurs d'arêtes calculées, pas des rainures dessinées → confirmer sur JSON |

---

## 3. Plans lus (anticipation — lignes Alice non conservées après condensation)

| Plan | Lecture image | Observation |
|---|---|---|
| 4114 Fermeture bloc (pente simple) | ✓ | M5 sur axe médian : positions **propres même avant A/B** (10, 12.5, 27, 52), tap M5 supprimé. Flag probable = profondeur du 2ᵉ M5 (callout sans ↧) — à confirmer |
| 4115 Fermeture bloc (pente double) | ✓ | `2×M5 ↧8` axe médian : positions propres (10, 15, 80). Flag probable = classe longueur d'usinage (arêtes cachées centrales) |
| 4131 Embase soutien produit | ✓ | Cotation **datum 0** (55.5/50.5/25.5/0… + 15/10/0/10/15) : toutes les positions sont cotes. Flag probable = profondeur **M12 sans ↧** ou face-box des contre-perçages |
| 4140 S-A Bridage (assemblage) | ✓ | NPI BOM seulement, aucune cote pièce → « Aucune erreur » **légitime**, aucun oublis possible |

---

## 4. En attente (vague 2)

- **12 plans signalés non lus** : 4122, 4124, 4132, 4133, 4141, 4143, 4154, 4161, 4163, 4171, 4172, 4173.
- **15 plans propres à scanner pour oublis** (PNG disponibles) : 4100, 4110, 4111, 4116, 4120,
  4123, 4130, 4142, 4150, 4151, 4152, 4153, 4155, 4160, 4170.
- **5111** : aucun PDF/PNG → non vérifiable par image (à confirmer autrement).
- Sorties Alice des 15 autres plans signalés : **perdues dans la condensation de contexte** —
  seule la re-exécution après `pull` les régénère (et les lignes A/B disparues seront éliminées
  d'elles-mêmes).

---

## 5. Demande

1. `git pull origin arena/905b3414-ia-solidworks` puis relancer le batch (≈20 min).
2. Coller à nouveau la sortie complète → je termine l'adjudication ligne à ligne des 12 plans
   restants + le scan d'oublis des 15 propres, en m'appuyant aussi sur `raw_json/` (les JSON
   sont désormais conservés sur ta machine pour tout tranchage géométrique).
