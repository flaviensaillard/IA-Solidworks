# Plan de construction de l'agent

**Version de travail : 20 décembre 2026.** Ce plan transforme l'objectif du projet en étapes vérifiables. L'interface finale reste ouverte jusqu'à ce que l'extraction SolidWorks soit validée.

**Cible confirmée par l'utilisateur : SolidWorks 2023 SP5.0.** Un noyau d'analyse Python v0.1 fonctionne sur des digest JSON synthétiques. Les exécutions natives antérieures ont trouvé 30 attachements sur 31 dimensions et 98 polylignes sur cinq vues, toutes de style/police `Visible`, sans capturer de trait pointillé. Le BE confirme que `RD19` et `RD4` cotent le même alésage dans deux vues et constituent la redondance recherchée ; les axes extraits coïncident. Les 44 comparaisons concluent à des faces persistantes différentes, sans contredire ce lien fonctionnel. Voir [le compte rendu](VALIDATION-SOLIDWORKS-2023-SP5.md).

Le rapport natif directionnel du commit `c4d2fc4` avait de grands résidus sous les trois variantes. Le rapport suivant (`0167a26`) exporte les échantillons bruts et permet un recalcul hors ligne : l'application directe de `ModelToViewTransform.ArrayData`, puis la normalisation XY par l'inverse de `GetXform`, ramène huit des douze courbes silhouette à moins de 0,001 mm de leur polyligne de même indice; les quatre autres trouvent une polyligne différente à la même précision, sans appariement bijectif. Les contrôles visibles s'alignent aussi beaucoup mieux, mais des outliers demeurent. Cela désigne l'ancienne voie `IMathPoint.MultiplyTransform` comme une probable erreur d'application du transform, sans valider universellement le repère ou l'association des courbes. La sonde applique maintenant `ArrayData` directement; le prochain rapport natif ciblé doit recalculer les candidates d'arêtes de face et vérifier les correspondances géométriques. Les 12 classifications restent `source_model_entity_unavailable`; aucun lien topologique ni preuve de rendu des pointillés n'est déduit. Voir [le compte rendu](VALIDATION-SOLIDWORKS-2023-SP5.md).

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

- année/service pack confirmé : SolidWorks 2023 SP5.0 ; poste Windows disponible et utilisé pour plusieurs exécutions de la sonde, dont des collectes de géométrie de vue et des comparaisons ciblées HLV ;
- modèle de lancement envisagé : add-in, application compagnon locale ou MCP ; ce choix peut attendre le résultat de la preuve technique ;
- édition normative configurée sur les plans, règles internes et sources autorisées ;
- disponibilité des fichiers modèle référencés par les `.SLDDRW` ;
- politique de confidentialité souhaitée pour un appel éventuel à Gemini.

Préparer quelques plans d'essai autorisés, avec modèle associé et résultat attendu. Le plan courant fournit déjà un cas confirmé par le BE : `RD19`/`RD4` sont le même alésage coté dans deux vues, tandis que `RD3` est un contrôle négatif de même diamètre mais d'axe distinct. Compléter avec une indication de motif, des tolérances générale/individuelle plus large/égale/plus serrée, une cote remplacée manuellement et une annotation devenue orpheline.

**Sortie de phase :** une liste de cas de test décrits par un ingénieur, avec les défauts attendus et les cas qui doivent rester « à vérifier ».

## Phase 1 — Prototype d'extraction SolidWorks

Établir une preuve de faisabilité Windows qui ouvre le plan et, si nécessaire, son modèle lié en lecture seule via l'API SolidWorks. Utiliser un unique propriétaire de la session COM/STA et journaliser explicitement les données non accessibles. Une première sonde Python/pywin32 existe (`tools/solidworks_probe.py`) pour vérifier l'accès aux annotations et références ; elle est expérimentale et ne remplace pas le futur extracteur de production.

Prouver d'abord les éléments indispensables :

- feuille, vue, unités, échelle et modèle/configuration de référence ;
- identifiant d'annotation, texte affiché, valeur numérique réelle, type de cote, tolérance individuelle et position dans la feuille ;
- cadres géométriques, datums, notes et repères accessibles ;
- lien d'une cote à son entité ou caractéristique physique dans le modèle, si l'API le fournit ;
- identité native stable, ou faisceau de preuves explicite validé par le BE, pour rapprocher une caractéristique entre vues. Une face persistante, une empreinte, une valeur, un axe/rayon ou un trait projeté pris isolément ne suffit pas ; en l'absence de lien démontré, conserver « à vérifier ».

**Test de sortie obligatoire :** l'extracteur doit préserver le cas positif confirmé `RD19`/`RD4` et distinguer le contrôle négatif `RD3`, qui a la même valeur mais un axe distinct. La validation BE de `RD19`/`RD4` sert de vérité terrain ; une géométrie, une valeur ou une face similaire ne doit pas créer seule l'identité. Si le lien géométrique n'est pas stable ou disponible, le résultat devra rester « candidat / à vérifier » avec la limite clairement affichée : l'IA ne devra pas inventer le lien.

**Essai préliminaire non natif (20 décembre 2026) :** un lecteur exploratoire a trouvé trois groupes de texte candidats `Ø8,1 F8`, sans restituer les liens annotations-arêtes ; il signalait aussi des symboles GD&T, vues et arêtes non décodés. Ce résultat était incomplet et est supersédé pour le cas `RD19`/`RD4` par la sonde SolidWorks et la confirmation BE consignées ci-dessous ; il ne constitue toujours pas une validation complète du plan.

La sonde Python/pywin32 recueille les objets attachés via `IAnnotation.GetAttachedEntities3`, récupère les faces adjacentes et compare les faces cylindriques avec `IModelDocExtension.IsSamePersistentID`, dans le même modèle/configuration. Après une première exécution COM non concluante, la version corrigée a été exécutée sur SolidWorks 2023 SP5.0 : 30 dimensions sur 31 exposent des entités, et 10 faces cylindriques candidates ont été relevées. Les 44 comparaisons entre annotations donnent `different_persistent_faces`, aucune `same_persistent_face`. Le BE confirme que `RD19` et `RD4` désignent le même alésage dans deux vues ; leurs axes/rayons extraits concordent même si les faces persistantes diffèrent. `RD3` et la cote en coupe `RD2` ont des axes distincts. Les arêtes silhouette, un retour `None`, ainsi que les types `24`, `39` et `103` demeurent à traiter ou non résolus. Les empreintes d'octets observées ne sont pas discriminantes et ne sont pas des clés. L'option `--include-view-lines`, basée sur `IView.GetPolylines7`, a été exécutée dans une troisième session : 98 polylignes ont été renvoyées sur cinq vues, toutes de style/police `Visible`, sans trait pointillé identifié. La projection de cercles de rayon 4.05 mm concorde avec les axes de `RD19`/`RD4`, mais ne constitue pas à elle seule une preuve d'identité et ne remplace pas l'analyse des traits cachés. Voir les trois rapports autorisés et l'analyse dans `docs/VALIDATION-SOLIDWORKS-2023-SP5.md` et `reports/`.

L'extracteur de `dsh-slddrw-review` et les exemples CodeStack peuvent aider à approfondir l'API, après vérification des versions et conservation des notices de licence en cas de reprise de code.

## Phase 2 — Modèle de données et règles déterministes

**Déjà commencé :** le schéma `DrawingDigest 0.1.0` et un noyau Python de comparaison existent. Le digest de démonstration est synthétique ; le noyau reçoit la référence générale déjà résolue et ne calcule pas encore les tables ISO. Soixante et un tests unitaires couvrent 16 cas des règles déterministes et 45 cas simulés de la sonde, dont le typage des retours COM `PyIUnknown`, l'extraction des sources de traits, le mapping de références, l'application directe de `IMathTransform.ArrayData` avec échelle et le repli COM, la calibration diagnostique sur une arête connue, les repères de `GetCurve` contre sa polyligne, les écarts dirigés et l'export des coordonnées. Les candidates de correspondance silhouette restent non acceptées sans validation native du repère et de la tolérance. Le rapport natif `0167a26` a fourni des échantillons suffisants pour recalculer hors ligne; le code de travail applique maintenant `ArrayData` directement. La prochaine exécution ciblée doit recalculer les comparaisons transformées des arêtes de face et permettre de revérifier les associations courbe/polyligne, sans changer les 12 classifications non résolues.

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

## Décisions restantes et prochaine action

Déjà confirmés : SolidWorks 2023 SP5.0 comme cible, une paire réelle `.SLDDRW`/`.SLDPRT` autorisée pour les essais, l'exécution locale privilégiée, et le lien métier entre `RD19`/`RD4` (même alésage coté dans deux vues, donc cotation redondante). Cette paire devient le cas positif de référence ; `RD3` (`Ø 8.1`, axe distinct) est un contrôle négatif contre les rapprochements fondés sur la valeur seule.

Le rapport natif v4 de la sonde étendue est maintenant archivé. Sur les cinq vues, `IView.HiddenEdges` et `GetCenterMarks` retournent `None`; `GetLines4`/`GetArcs4` rapportent zéro, tandis que `GetCenterLines` remonte cinq annotations (type `swCenterLine`). Les 98 polylignes restent toutes de police `Visible`. Les cinq segments centerline sont minces et de type `swLF_CENTER`, mais leur couleur est par défaut et leur champ `line_style_code` vaut `swLineCONTINUOUS` : le rapport ne confirme pas explicitement le bleu et le trait mixte de la légende, et ne capte toujours pas les pointillés noirs.

Recherche documentaire de suivi (20 décembre 2026) : l'aide 2023 confirme que `GetPolylines7` fonctionne dans les vues HLV du v4 et que le guide le décrit comme retournant aussi des polylignes partiellement ou complètement obscurcies. Sa page détaillée parle toutefois des arêtes solides « visibles » sans garantir l'extraction des pointillés HLV effectivement rendus ; le v4 renvoie uniquement la police `Visible`. `GetVisibleEntities2` exclut les entités complètement obscurcies et ne résout pas cette ambiguïté. Le mode exploratoire `--view-edge-visibility-only`, strictement en lecture seule, a depuis été exécuté nativement après `f796645` : deux vues HLR ont été ignorées ; dans les trois vues HLV, 10, 13 et 15 références source disponibles n'ont correspondu à aucune des arêtes visibles de leur vue. Les deuxième et troisième vues HLV contiennent en plus chacune six erreurs `GetPersistReference3` (`-2147417851`), et les mêmes douze entrées ont eu `IEntity.GetComponent` en erreur « Membre introuvable » (`-2147352573`). Toutes les polylignes du rapport gardent la police `Visible`. Les 38 non-correspondances ne prouvent donc pas des pointillés cachés, et l'essai ne valide pas la qualité de l'appariement. Un essai natif après `23ac7e0` confirme que l'appel à `IEntity.GetComponent` a disparu des vues de pièce ; le repli sur le composant unique est utilisé. Les six erreurs `GetPersistReference3` par vue (vues 3 et 4) et les 38 non-correspondances restent inchangées, sans résultat concluant sur les pointillés. Le JSON ciblé fourni par l'utilisateur n'est pas archivé. Conserver séparément axes (traits mixtes fins bleus) et arêtes cachées (pointillés noirs fins) ; les `None` de `HiddenEdges` ou les polylignes `Visible` ne prouvent pas leur absence. Les axes analytiques et cercles projetés de `RD19`/`RD4` concordent, mais seule la confirmation BE établit l'identité fonctionnelle ; une ligne pointillée, une empreinte répétée ou une géométrie similaire ne suffit pas. **Mise à jour après `3d94a03` :** le contrôle positif natif d'identité passe dans les trois vues HLV et les 38 sources mappables sont appariées ; les 12 retours `None` restent `source_model_entity_unavailable`. L'essai après `3bfc0ab` a d'abord échoué car `GetType` était appelé sur le wrapper `IEdge`. Après correction via `IEntity`, le rapport natif donne le type `edge` (code 1) aux 38 sources mappées, mais « Membre introuvable » pour les 12 autres. Le rapport post-`ed2b73d` montre la même erreur pour `IEdge.GetTwoAdjacentFaces2` sur ces 12. Le rapport natif après `65bfd62` indique toujours `GetTypeInfoCount == 0` pour les 12 objets. Le rapport ciblé `solidworks-hlv-edge-silhouette-view-v4.json` apporte un indice indépendant : `ISilhouetteEdge.GetView` retourne la vue source attendue dans les 12 cas, sans erreur. Ces objets restent toutefois `source_model_entity_unavailable`, car `GetCorrespondingEntity2` ne retrouve toujours pas leur entité modèle. Le résultat ne prouve pas le rendu des pointillés. Le rapport ciblé suivant montre que `GetFace` et `GetCurve` retournent dans les 12 cas ; la face se mappe au modèle et `ICurve.Identity` vaut `3001`. Les arêtes restent toutefois `source_model_entity_unavailable`.

Restent à préciser pour les phases suivantes : l'édition/profil ISO 2768 effectivement appliqué et, après la preuve d'extraction, le choix entre add-in SolidWorks, application locale ou MCP.
