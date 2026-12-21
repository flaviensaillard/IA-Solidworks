# Plan de construction de l'agent

**État au 20 décembre 2026.** Ce plan transforme l'objectif du projet en étapes vérifiables. L'interface finale reste ouverte jusqu'à ce que l'extraction SolidWorks soit validée.

**Cible confirmée par l'utilisateur : SolidWorks 2023 SP5.0.** Le noyau Python v0.1 traite les digests synthétiques et un importeur convertit maintenant les rapports natifs pris en charge en `DrawingDigest`. Le rapport v4 contient 31 dimensions ; 30 retours d'entités attachées ont abouti et un est `None`. Les liens physiques exacts et les profils/tolérances absents restent non résolus. Le BE confirme le cas métier `RD19`/`RD4` et le contrôle négatif `RD3`. Voir [le compte rendu](VALIDATION-SOLIDWORKS-2023-SP5.md).

La piste des sources silhouette a été clôturée après une recherche bornée : le contrôle de repère sur les arêtes visibles connues n'a pas validé de variante réutilisable dans les vues concernées. Aucune nouvelle comparaison ou recherche d'arête n'est planifiée ; les 12 sources restent `source_model_entity_unavailable`, sans preuve d'identité topologique ni conclusion sur le rendu des pointillés. Voir [le compte rendu](VALIDATION-SOLIDWORKS-2023-SP5.md).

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

**État actuel :** le schéma `DrawingDigest 0.1.0`, le noyau de règles et un importeur de rapports SolidWorks sont en place. L'importeur accepte les rapports natifs en lecture seule, conserve les champs bruts utiles et les avertissements, et laisse non résolus les liens physiques non démontrés. Le rapport v4 archivé (31 dimensions normalisées, mètres → millimètres et radians → degrés) précède l'extraction des notes et tolérances ajoutée ensuite à la sonde. Une exécution native SOLIDWORKS 2023 SP5 a confirmé les notes et deux cas de tolérance : écarts signés pour un type bilatéral, et maximum valide servant de magnitude pour un type symétrique. L'importeur ne reflète ce maximum en borne basse que pour `swTolSYMMETRIC` avec le motif exact de validité observé; les autres types exigent deux bornes valides. Les autres types et l'alias FIT/METRIC restent à valider. Les notes textuelles ne sont pas interprétées comme profil ISO et aucune table ISO n'est calculée. Voir [le compte rendu de validation](VALIDATION-SOLIDWORKS-2023-SP5.md) et la section « Prototype actuel » du README.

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

Décisions confirmées : SolidWorks 2023 SP5.0 est la cible ; la paire réelle `.SLDDRW`/`.SLDPRT` est autorisée pour les essais ; l'exécution locale est privilégiée ; le BE confirme que `RD19` et `RD4` cotent le même alésage, et que `RD3` est un contrôle négatif d'axe distinct.

**État de la première chaîne native → digest → analyse :** l'importeur traite le rapport v4 archivé en lecture seule et normalise 31 valeurs. Ce fichier, produit avant les dernières extensions, contient 30 retours `entities_returned` et un `GetAttachedEntities3: None`, sans notes extraites ni preuves de tolérance individuelle. La sonde actuelle lit les fragments de texte disponibles, les notes des vues et des blocs-titres, ainsi que les écarts de tolérance avec leur statut API ; ces nouveaux chemins n'ont pas encore été vérifiés sur SolidWorks natif. L'importeur garde les notes en texte brut, n'applique aucune table ISO et laisse `physical_feature_ref` nul ; aucune règle de redondance ne peut donc conclure à partir de ces données. Le rapport expose explicitement ces lacunes au lieu de présenter zéro constat comme une conformité.

**Piste des silhouettes : clôturée.** Le parcours des arêtes du corps et la calibration finale sur des arêtes visibles connues n'ont pas établi de candidat ni de repère réutilisable pour les vues concernées. Aucune nouvelle recherche de cette identité ne sera lancée sans nouvelle source directe d'information. Les classifications restent non résolues et aucune conclusion n'est tirée sur le rendu caché. Les résultats détaillés sont dans [le compte rendu SolidWorks](VALIDATION-SOLIDWORKS-2023-SP5.md).

### Prochaines étapes

L'édition ISO 2768-mK est confirmée par l'utilisateur : partie 1:1989, classe `m`, et partie 2:1989, classe `K`. Les sources autorisées pour valider les tables et les mentions exactes des plans restent à préciser ; aucune valeur normative supplémentaire ne sera codée sans validation.

1. Exécuter la sonde mise à jour sur SolidWorks 2023 SP5 et vérifier les notes, les statuts d'extraction et l'interprétation des bornes signées de tolérance individuelle ; conserver tout retour non valide ou ambigu comme preuve brute seulement.
2. Identifier une source autorisée et vérifiable pour les tables de 1989, notamment pour la classe géométrique `K` de la partie 2 et la résolution du profil général depuis les notes.
3. Après validation native, ajuster les conversions si nécessaire, archiver un rapport de test autorisé et compléter les cas limites et tests de frontière. Une chaîne d'affichage complète ne sera pas reconstruite si l'API ne l'expose pas.
4. Choisir l'interface (application locale, add-in ou MCP) seulement après stabilisation de l'extraction et des premières règles.
