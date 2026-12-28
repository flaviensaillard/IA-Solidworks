# Recherche — Quelle est la meilleure façon de coter automatiquement sur SolidWorks ?

*Recherche documentaire réalisée pendant le test terrain du §84 (aucun code modifié).
Sources : aide API officielle SolidWorks, CodeStack (XCAD), GitHub, forums, éditeurs d'add-ins.
Date : 21/12/2026.*

---

## Résumé exécutif

1. **Notre maillon faible n'est pas le planner, c'est le picking.** Sélectionner des arêtes par coordonnées feuille (`SelectByID2`) est documenté comme la méthode instable par excellence (CodeStack, aide officielle). Un projet indépendant testé sur SolidWorks 2026 rapporte qu'en A2, `SelectByID2(EDGE)` sélectionne **la vue elle-même** au lieu de l'arête.
2. **Il existe un chemin par « handles » d'entités** : énumérer les arêtes réellement visibles d'une vue (`IView.GetVisibleEntities2`), les sélectionner par objet (`IView.SelectEntity` / `Entity.Select4`), puis créer les cotes. C'est la méthode fiable, utilisée par le projet de référence (§5.1).
3. **Il existe un appel natif d'auto-cotation oublié** : `IDrawingDoc.AutoDimension(...)` — on présélectionne les entités (avec des *marks* de sélection pour les bases), SolidWorks place lui-même les cotes linéaires en schéma baseline/chaîne/ordonnées en **un seul appel**. Aucun code existant repéré ne s'en sert comme moteur principal.
4. **L'import natif « Model Items »** (`InsertModelAnnotations3`) peut insérer en une passe toutes les cotes du modèle (marquées ou non, vues optimales choisies par SW, doublons éliminés, appels HoleWizard inclus) — à condition que le modèle ait des cotes d'esquisse exploitables. Sur les 5 pièces terrain, à mesurer.
5. **Recommandation** : hybride en 3 temps — (a) import Model Items natif pour le socle, (b) sélection par entités + `AutoDimension` pour les schémas linéaires manquants, (c) appels ciblés `AddDiameterDimension2`/chanfrein/appel de perçage pour Ø, rayons, chanfreins, filetages — en gardant notre planner comme cerveau et notre validation par relecture comme garde-fou. Trois spikes de mesure (§7) permettent de décider sur chiffres avant de réécrire quoi que ce soit.

---

## 1. Cadre : ce que « bien coter » doit garantir chez nous

Contraintes héritées du terrain (non négociables) :

- **Générique** : aucune valeur, aucun nom de vue/pièce en dur ; règles géométriques adaptables à tout plan fourni.
- **Paramétrique** : si la 3D change (cote, profondeur, forme), le plan déjà coté doit suivre automatiquement. → Interdiction des textes littéraux (`SetText(0)`). Précision importante : une cote de plan créée par `Add*Dimension2` est une cote *driven* (référence) attachée aux arêtes — sa **valeur est recalculée depuis la géométrie**, elle suit donc la 3D. « Driven » ≠ « figé » ; figé = texte écrasé en littéral. Les cotes importées par Model Items sont les cotes *pilotantes du modèle* affichées sur le plan — également paramétriques.
- **Ne jamais dégrader l'existant** : Alice ne réécrit/supprime/repose pas les dimensions pilotantes déjà présentes sur un plan coté ; elle complète ce qui manque (d'où l'analyseur différentiel).
- **Complet et non redondant** : une cote par caractéristique, schéma lisible (chaîne/baseline au choix du planner, pas au hasard des coordonnées).
- **Rapide** : référence terrain §84 — 35 min pour 2 plans jugées inacceptables ; objectif ~1 min/plan nominal.

Repère de coût actuel (journaux du run avant §84, durées mesurées par le code) :
test1 52 s, test2 113 s, test3 60 s, test4 304 s, test5 161 s de pose cumulée mesurée — concentrées sur les échecs de sélection répétés. Le §84 a borné le temps (budget 20 s/cote) ; la présente recherche cherche la cause racine → la sélection.

---

## 2. Notre approche actuelle (référence de comparaison)

Pipeline Alice : extraction géométrie 3D du modèle (probe) → **planner déterministe** (règles : overalls, Ø, positions, chaînes…) → **pose** : pour chaque cote, projection des points 3D en coordonnées feuille, sélection `SelectByID2(EDGE/VERTEX)` aux coordonnées, création `Add*Dimension2`, relecture de la valeur (±0,05 mm sinon suppression), nettoyage de texte (Ø parasite…).

Forces (convergentes avec l'état de l'art, cf. §5.1) : planner explicite et auditable, validation par valeur relue indépendante du choix d'arête, journal honnête, budgets anti-broyage.

Faiblesse structurelle : **la sélection par coordonnées** dépend de la tolérance de picking de SolidWorks, de la précision de projection (transformée de vue), et ne dit pas *quelle* arête a été prise quand plusieurs sont proches. Tout le §57–§84 (variantes, anti-grind, décalages ±0,8 mm, budget) est un pansement sur cette unique cause.

---

## 3. La boîte à outils officielle (API SolidWorks)

### 3.1 Création de cotes — les méthodes `Add*`

| Méthode | Rôle | Remarques terrain/aide |
|---|---|---|
| `IModelDoc2.AddHorizontalDimension2 / AddVerticalDimension2(x,y,z)` | Linéaires H/V | Préférer aux génériques : type explicite. |
| `AddDiameterDimension2(x,y,z)` | Ø sur cercle sélectionné | Notre Ø classique. |
| `AddRadialDimension2(x,y,z)` | Rayon | — |
| `AddDimension2(x,y,z)` | « Smart dimension » (SW devine) | L'aide conseille `AddDimension` ( `IModelDocExtension.AddDimension(x,y,z,dir 0..3)` ) quand des lignes de rappel sont nécessaires pour lever l'ambiguïté. |
| `IModelDocExtension.AddSpecificDimension(x,y,z, type, err)` | Type forcé : angulaire, **chanfrein (10)**, diamètre, linéaire diamétral/radial, ordonnée… | Nous l'utilisons déjà pour le chanfrein natif. |
| `IDrawingDoc.AddChamferDim(x,y,z)` + `GetSystemChamferValues()` | **La** cote de chanfrein native de plan | Utilisée par le projet §5.1 après sélection de l'arête de chanfrein + voisine. Alternative à évaluer face à `AddSpecificDimension(10)`. |
| `AddHoleCallout2` (via sélection d'arête de perçage) | Appel HoleWizard natif | Nous l'utilisons ; dialogue modal (OK utilisateur). L'import Model Items peut offrir la même chose sans dialogue (§3.3). |
| Notes : `InsertNote`, `InsertCenterLine2/3`, `InsertCenterMark3`… | Traits d'axe, marques de centre | L'auto-insertion des marques de centre est un toggle (189) à maîtriser pour ne pas les multiplier. |

**Piège documenté (CodeStack)** : désactiver le toggle `swInputDimValOnCreate` (10) avant tout `Add*`, sinon un dialogue « entrer la valeur » interrompt le script et attend l'utilisateur. (Nous le gérons déjà ; c'est la cause n°1 des macros qui « attendent » en silence.)

### 3.2 Sélection — le sujet central

L'aide CodeStack (« Performing entity selection using SOLIDWORKS API ») hiérarchise les méthodes :

1. **Par nom ou par coordonnées** (`SelectByID2`) : « *usually used in macro recording… introduces potential issues and usually a reason for macro instability and inconsistency and should be avoided.* » L'aide officielle confirme : si un nom est passé, les coordonnées sont ignorées ; les coordonnées feuille dépendent de l'état de la vue.
2. **Par handle d'objet** (méthodes `SelectX` directes de l'entité) : « *preferable… consistent and not dependent on the view's orientation.* »
3. **Par rayon** (`IModelDocExtension.SelectByRay`) : cylindre de rayon donné le long d'une direction ; c'est l'appel que SolidWorks **enregistre** quand `SelectByID2` repose sur les coordonnées — autrement dit la forme « robuste » du picking par point, avec un rayon de tolérance explicite. Limites : faces/arêtes/sommets seulement (pas de sketch, silhouettes, axes) ; pour les faces le rayon est ignoré.
4. **Par enumeration d'entités de vue** (détail §3.4) : la voie « handle » adaptée aux plans.

### 3.3 Import natif des cotes du modèle (« Model Items »)

- **`IDrawingDoc.InsertModelDimensions(option)`** (historique, simple) : 0 = toutes les cotes de la vue, 1 = composant sélectionné, 2 = feature sélectionnée, 3 = assemblage. Sans dialogue.
- **`IDrawingDoc.InsertModelAnnotations3(source, insertType, intoAllViews, eliminateDuplicates, hiddenFeatures, useSketchPlacement)`** (moderne) :
  - `source` : `swImportModelItemsFromEntireModel`, ou feature/composant sélectionné…
  - `insertType` (flags `swInsertAnnotation_e`) : cotes marquées pour le plan (`…MarkedForDrawing`), non marquées (`…NotMarkedForDrawing`), **localisations HoleWizard** (`swInsertHoleWizardLocationDimensions`), **appels HoleWizard** (`swInsertholeCallout`), cônes de fil
...[truncated 12097 chars]