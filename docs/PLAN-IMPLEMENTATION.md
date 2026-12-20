# Plan de construction de l'agent

**Version de travail : 20 décembre 2026.** Ce plan transforme l'objectif du projet en étapes vérifiables. L'interface finale reste ouverte jusqu'à ce que l'extraction SolidWorks soit validée.

**Cible confirmée par l'utilisateur : SolidWorks 2023 SP5.0.** Un noyau d'analyse Python v0.1 fonctionne déjà sur des digest JSON synthétiques. Il n'y a pas encore d'extracteur SolidWorks réel ni de vérification sur des fichiers de l'utilisateur. Le bac à sable de développement actuel étant Linux, les appels COM/SolidWorks devront être testés sur son poste Windows.

## Architecture cible

```text
SolidWorks 2023 SP5.0 sous Windows
    │
    ▼
Extracteur .NET/C# sur l'API COM, un seul thread STA, lecture seule
    │
    ▼
DrawingDigest JSON versionné
    ├── Noyau Python de règles déterministes, versionné et testé
    └── Orchestrateur IA en lecture seule
           Ollama local par défaut ; Gemini seulement sur activation explicite
    │
    ▼
Rapport avec preuves, lien vers les annotations, gravité et incertitude
```

L'agent ne recevra pas un accès COM arbitraire. Il aura des fonctions bornées telles que `extraire_plan`, `lire_reference_geometrique`, `verifier_tolerances` et `produire_rapport`. Aucune fonction de correction ou d'enregistrement n'est exposée au modèle dans le MVP.

## Phase 0 — Cadrage et jeu d'essai

Confirmer les paramètres qui conditionnent les règles et les appels SolidWorks :

- année/service pack confirmé : SolidWorks 2023 SP5.0 ; le poste Windows de développement reste à vérifier ;
- modèle de lancement envisagé : add-in, application compagnon locale ou MCP ; ce choix peut attendre le résultat de la preuve technique ;
- édition normative configurée sur les plans, règles internes et sources autorisées ;
- disponibilité des fichiers modèle référencés par les `.SLDDRW` ;
- politique de confidentialité souhaitée pour un appel éventuel à Gemini.

Préparer quelques plans d'essai autorisés, avec modèle associé et résultat attendu. Les cas essentiels sont : une même caractéristique de diamètre cotée deux fois (la valeur est libre), une caractéristique distincte cotée au même diamètre si possible, une indication de motif, des tolérances générale/individuelle plus large/égale/plus serrée, une cote remplacée manuellement et une annotation devenue orpheline.

**Sortie de phase :** une liste de cas de test décrits par un ingénieur, avec les défauts attendus et les cas qui doivent rester « à vérifier ».

## Phase 1 — Prototype d'extraction SolidWorks

Écrire un petit programme de test Windows/.NET qui ouvre le plan et, si nécessaire, son modèle lié en lecture seule via l'API SolidWorks. Utiliser un unique propriétaire de la session COM/STA et journaliser explicitement les données non accessibles.

Prouver d'abord les éléments indispensables :

- feuille, vue, unités, échelle et modèle/configuration de référence ;
- identifiant d'annotation, texte affiché, valeur numérique réelle, type de cote, tolérance individuelle et position dans la feuille ;
- cadres géométriques, datums, notes et repères accessibles ;
- lien d'une cote à son entité ou caractéristique physique dans le modèle, si l'API le fournit ;
- identité persistante ou empreinte géométrique permettant de reconnaître le même trou depuis plusieurs vues.

**Test de sortie obligatoire :** l'extracteur doit distinguer une même caractéristique de diamètre cotée deux fois d'une caractéristique distincte cotée au même diamètre, si ce contrôle négatif est disponible. La valeur du diamètre n'est pas fixée. Si le lien géométrique n'est pas stable ou disponible, le résultat devra rester « doublon possible » avec la limite clairement affichée : l'IA ne devra pas inventer le lien.

L'extracteur MIT de `dsh-slddrw-review` et les exemples CodeStack peuvent accélérer cette phase, après vérification des versions API et conservation des notices de licence en cas de reprise de code.

## Phase 2 — Modèle de données et règles déterministes

**Déjà commencé :** le schéma `DrawingDigest 0.1.0` et un noyau Python de comparaison existent. Le digest de démonstration est synthétique ; le noyau reçoit la référence générale déjà résolue et ne calcule pas encore les tables ISO. Seize tests unitaires vérifient actuellement les doublons sur un repère exact, les valeurs/tolérances contradictoires et les comparaisons plus permissive/égale/plus serrée.

Définir et stabiliser le `DrawingDigest` JSON versionné, indépendant du fournisseur IA. Chaque cote doit conserver au minimum : identifiant SolidWorks, feuille/vue, texte, valeur réelle, valeur affichée, type, tolérance, repère géométrique lié, statut d'extraction et éventuelle ambiguïté. Normaliser les unités et ne jamais perdre le texte d'origine.

Créer un moteur de règles où chaque règle a un identifiant, son édition/source, son périmètre, ses données requises, son résultat, sa preuve, sa gravité et son niveau de confiance.

Premiers contrôles déterministes proposés :

1. **Même caractéristique cotée plusieurs fois** : regrouper par identité du repère physique, puis comparer le type de cotation, la valeur et l'information tolérancée. Ne pas signaler deux caractéristiques distinctes de même diamètre comme doublon. Traiter séparément les indications de motifs (par exemple `4× Ød`).
2. **Tolérance individuelle contre tolérance générale** : identifier le profil du plan et la dimension à laquelle il s'applique ; calculer la plage autorisée selon le type et la valeur nominale ; comparer les intervalles, pas simplement les chaînes de texte.
   - Si la tolérance individuelle est **plus large** que la générale, signaler qu'elle rend la cote plus permissive et demander confirmation. Exemple de la table linéaire ISO 2768-1:1989 : à 12 mm, classe `m` = `±0,2 mm` ; `12 ±0,5` élargit donc la plage autorisée si ce profil et ce domaine s'appliquent. Suggestion : supprimer l'annotation individuelle si l'élargissement n'était pas voulu.
   - Si les plages sont **égales**, signaler une annotation probablement redondante avec la tolérance générale, sans présumer qu'elle est accidentelle.
   - Si la tolérance individuelle est **plus serrée**, la conserver comme exigence spécifique ; ne pas la qualifier d'inutile sans règle métier ou intention fonctionnelle.
3. Faits objectifs complémentaires : valeur affichée remplacée, références d'annotations perdues, note générale illisible ou absente, inconsistances mesurables entre données extraites.
4. Contrôles géométriques de classe K et de datums : les ajouter comme module distinct, avec leurs propres conditions d'application et jeux de tests.

Les détections de cotes manquantes et de chaînes surabondantes fondées sur la géométrie seront développées après validation de la Phase 1. Ce sont des contrôles plus complexes, car la géométrie seule ne porte pas toujours l'intention fonctionnelle ou l'exigence de fabrication.

## Phase 3 — Référentiel normatif

Construire des profils de normes sélectionnables par dessin, avec éditions et conditions explicites. Commencer par la cible demandée ISO 2768-mK, sans fusionner les règles dimensionnelles `m` et géométriques `K`. Ajouter ensuite les normes de cotation, de GD&T et de tolérancement dimensionnel réellement requises par l'utilisateur.

Chaque résultat numérique doit être reproductible sans modèle de langage. Les valeurs, exceptions et plages de la norme sont à confronter à une source autorisée ; les jeux de tests couvriront les bornes d'intervalle, les unités, les types de cotes et les cas non pris en charge. Le logiciel doit refuser de conclure quand le profil est absent, ambigu ou hors domaine.

## Phase 4 — Agent IA et modèles

Brancher l'agent seulement après que l'extraction et les premières règles soient stables. Le modèle reçoit un digest et des résultats vérifiés, jamais le fichier CAO brut par défaut.

- Qwen 2.5 3B via Ollama : parcours local par défaut, utile pour résumer et expliquer les constats.
- Gemini 3.5 Flash Lite : option distante explicitement activée, avec données minimisées et avertissement de confidentialité.
- Réponse structurée validée par schéma : état, preuve utilisée, explication, suggestion, incertitude. Un résultat de règle déterministe ne peut pas être annulé par le texte libre du modèle.
- Banc de comparaison : exécuter les deux modèles sur les mêmes cas de test, mesurer erreurs factuelles, faux positifs, respect des incertitudes et temps de réponse. Ne pas choisir une architecture multi-agent avant d'avoir démontré qu'elle améliore réellement la revue.

## Phase 5 — Interface et rapport

Une fois l'extracteur validé, choisir l'interface la plus adaptée : panneau SolidWorks via un add-in, application locale séparée, ou outils MCP. Le rapport doit relier chaque constat à une feuille/vue/annotation, afficher la valeur comparée et la règle/édition appliquée, et distinguer « défaut établi », « à confirmer » et « conforme au contrôle effectué ».

Le premier rapport peut être JSON + Markdown ; le surlignage direct dans SolidWorks peut suivre. Les corrections automatiques restent hors périmètre initial.

## Phase 6 — Validation avant usage réel

- Constituer une suite de plans de test synthétiques ou autorisés, couvrant les doublons par repère physique, les tolérances et les limites de table, les cas d'annotations ambiguës et les données manquantes.
- Vérifier les résultats contre SolidWorks et un réviseur mécanique ; consigner les faux positifs et faux négatifs.
- Tester la ou les versions SolidWorks visées, la lecture seule, les erreurs de session COM, les fichiers liés absents et les plans multifeuilles.
- Garder les fichiers d'essai confidentiels hors Git sauf autorisation explicite.
- N'activer le mode distant qu'après validation de la minimisation des données.

## Décisions à prendre pour lancer la Phase 1

Les informations les plus utiles pour démarrer sont :

1. version de SolidWorks ;
2. présence habituelle des `.SLDPRT`/`.SLDASM` liés avec les plans ;
3. un exemple d'essai (ou un dessin anonymisé) où une même caractéristique de diamètre est cotée deux fois, plus son modèle si possible ; la valeur est libre ;
4. l'édition ou le profil ISO 2768 appliqué dans l'entreprise ;
5. préférence initiale entre add-in SolidWorks et application locale — on peut commencer sans trancher en faisant l'extracteur de preuve.
