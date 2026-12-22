# Plan de construction de l'agent

**État au 20 décembre 2026.** Ce plan transforme l'objectif du projet en étapes vérifiables. L'interface finale reste ouverte jusqu'à ce que l'extraction SolidWorks soit validée.

**Cible confirmée par l'utilisateur : SolidWorks 2023 SP5.0.** Le noyau Python v0.1 traite les digests synthétiques et un importeur convertit maintenant les rapports natifs pris en charge en `DrawingDigest`. Le rapport v4 contient 31 dimensions ; 30 retours d'entités attachées ont abouti et un est `None`. Les liens physiques exacts et les profils/tolérances absents restent non résolus. Le BE confirme le cas métier `RD19`/`RD4` et le contrôle négatif `RD3`. Voir [le compte rendu](VALIDATION-SOLIDWORKS-2023-SP5.md).

### Cadrage utilisateur retenu — 20 décembre 2026

- Entrées : `.SLDDRW` et fichiers modèles `.SLDPRT`/`.SLDASM` référencés; la cible initiale est la version 2023 SP5.0 déjà utilisée par les essais natifs.
- Normes : ISO 2768-1:1989 classe `m`, ISO 2768-2:1989 classe `K`, ISO 286:2010 et les CSV fournis; FIT limité aux désignations et plages couvertes par les tables actuelles.
- « Le plus simple » est interprété comme cohérence nominale entre plan et CAO, pas certification d'une pièce fabriquée. Un modèle nominal seul n'apporte pas les écarts d'une pièce réelle.
- Les liens ambigus peuvent être déclarés manuellement via `--feature-link-input`; le sidecar exige un localisateur exact, le fichier/configuration de modèle, un identifiant de caractéristique et une provenance. Aucun lien géométrique n'est deviné.
- L'extracteur natif 1.0.0 est livré avec un point d'entrée `solidworks_extractor.py`, des empreintes SHA-256 des dessins et modèles référencés, les configurations et des liens API directs face attachée → `IFeature` lorsqu'ils sont retournés. Il reste à exécuter cette version sous SOLIDWORKS sur les 19 dessins; les liens retournés ne prouvent pas à eux seuls une caractéristique fonctionnelle. Les angles sans côté court directement établi restent non résolus. Si une donnée ou une norme est hors périmètre, l'état demeure indéterminé, pas « conforme ».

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

**État actuel :** le schéma `DrawingDigest 0.1.0`, le noyau de règles et l'importeur SolidWorks en lecture seule sont en place; les valeurs brutes, preuves de provenance et avertissements sont conservés, sans inférer de lien physique non démontré. Le lot natif v0.4.7 couvre 19 plans, 377 cotes et 54 cadres GTol. Le post-traitement Python résout les 24 désignations FIT/METRIC observées (`E8`, `H7`, `g6`) depuis les CSV ISO 286 fournis, exclusivement avec un getter de caractéristique non ambigu et les plages tabulaires; les zéros API invalides restent en preuve brute. Il traite aussi le seul cas explicitement confirmé `swTolMIN` de `24-019-4122.SLDDRW` / `RD2` comme limite minimale inclusive de 7 mm, avec provenance liée au dessin et à l'annotation et borne opposée non spécifiée. Les 20 règles K fournies sont résolues avec conditions et références, mais la conformité géométrique reste indéterminée sans liens physiques et mesures. La suite Python passe; le post-traitement actuel doit encore être validé de bout en bout sous Windows/SOLIDWORKS.

Le résolveur reconnaît `ISO 2768 mK` comme le profil de projet `ISO 2768-mK:1989`. Il calcule la classe linéaire `m` sur la plage de 0,5 à 4000 mm et les tolérances angulaires seulement si la longueur du côté le plus court est explicitement fournie. Il exige une lecture démontrant l'absence de tolérance individuelle, ignore les cotes de référence et laisse les autres données insuffisantes non résolues; les rayons et chanfreins restent hors périmètre. Pour `K`, le post-traitement charge les 20 règles du CSV ISO 2768-2 fourni (15 seuils numériques, 5 règles conditionnelles/indirectes/non chiffrées), avec références et applicabilité. Il relie les symboles GTol observés uniquement lorsque le mapping est explicite, conserve les valeurs XML/unités brutes et maintient la conformité `indeterminate` sans identité de caractéristique et mesure modèle. Le résolveur ISO 286 reste limité à `E8`, `H7`, `g6` et aux plages des CSV fournis. Les données tabulaires des CSV et les valeurs de partie 1 issues des sources secondaires n'ont pas été vérifiées indépendamment contre le texte officiel ISO. Le rapport v4 ne comporte aucune note, et le rapport v2 utilisateur avait `standard_note: null`; aucun des deux ne constitue à lui seul un test positif de détection. Voir [le compte rendu de validation](VALIDATION-SOLIDWORKS-2023-SP5.md) et la section « Prototype actuel » du README.

Définir et stabiliser le `DrawingDigest` JSON versionné, indépendant du fournisseur IA. Chaque cote doit conserver au minimum : identifiant SolidWorks, feuille/vue, texte, valeur réelle, valeur affichée, type, tolérance, repère géométrique lié, statut d'extraction et éventuelle ambiguïté. Normaliser les unités et ne jamais perdre le texte d'origine.

Créer un moteur de règles où chaque règle a un identifiant, son édition/source, son périmètre, ses données requises, son résultat, sa preuve, sa gravité et son niveau de confiance.

Premiers contrôles déterministes proposés :

1. **Même caractéristique cotée plusieurs fois** : regrouper par identité du repère physique, puis comparer le type de cotation, la valeur et l'information tolérancée. Ne pas signaler deux caractéristiques distinctes de même diamètre comme doublon. Traiter séparément les indications de motifs (par exemple `4× Ød`).
2. **Tolérance individuelle contre tolérance générale** : identifier le profil du plan et la dimension à laquelle il s'applique ; calculer la plage autorisée selon le type et la valeur nominale ; comparer les intervalles, pas simplement les chaînes de texte.
   - Si la tolérance individuelle est **plus large** que la générale, signaler qu'elle rend la cote plus permissive et demander confirmation. Exemple de la table linéaire ISO 2768-1:1989 : à 12 mm, classe `m` = `±0,2 mm` ; `12 ±0,5` élargit donc la plage autorisée si ce profil et ce domaine s'appliquent. Suggestion : supprimer l'annotation individuelle si l'élargissement n'était pas voulu.
   - Si les plages sont **égales**, signaler une annotation probablement redondante avec la tolérance générale, sans présumer qu'elle est accidentelle.
   - Si la tolérance individuelle est **plus serrée**, la conserver comme exigence spécifique ; ne pas la qualifier d'inutile sans règle métier ou intention fonctionnelle.
3. Faits objectifs complémentaires : valeur affichée remplacée, références d'annotations perdues, note générale illisible ou absente, inconsistances mesurables entre données extraites.
4. Validation géométrique K à poursuivre : les règles et conditions du CSV fourni sont maintenant résolues et testées; il reste à vérifier indépendamment leur transcription contre une source normative autorisée, à établir des liens exacts entre cadres GTol et caractéristiques physiques, à obtenir les dimensions de référence et mesures modèle, puis seulement à comparer et statuer. L'inventaire actuel ne doit pas être présenté comme un verdict de conformité.

Les détections de cotes manquantes et de chaînes surabondantes fondées sur la géométrie seront développées après validation de la Phase 1. Ce sont des contrôles plus complexes, car la géométrie seule ne porte pas toujours l'intention fonctionnelle ou l'exigence de fabrication.

## Phase 3 — Référentiel normatif

**Tranche implémentée :** profil `ISO 2768-mK:1989`, partie 1 classe `m`, pour les cotes dimensionnelles couvertes, avec cotes angulaires résolues seulement si la longueur du côté le plus court est fournie en mm. Un profil absent, contradictoire, incomplet, d'une autre classe ou édition reste non résolu; aucune plage n'est extrapolée. Pour ISO 286, seules les désignations observées `E8`, `H7`, `g6` sont calculées à partir des lignes fournies et de leur provenance; les autres désignations restent non résolues. Le cas `swTolMIN` explicitement confirmé est une exception strictement liée à `24-019-4122.SLDDRW` / `RD2` et n'invente pas la borne opposée. Pour ISO 2768-2 classe `K`, les règles CSV sont chargées/résolues et les cadres GTol sont reliés prudemment aux règles; la conformité reste `indeterminate` tant que les caractéristiques physiques, dimensions de référence et mesures ne sont pas établies.

Les valeurs de la partie 1 sont tracées aux deux sources secondaires choisies par l'utilisateur (H7g6 et Eurotools), concordantes mais non vérifiées contre un texte officiel ISO. Les résolutions ISO 286 et K conservent les CSV fournis, leurs clés de lignes et SHA-256; l'intégrité du fichier est vérifiée, pas sa conformité indépendante à la norme. Ne pas copier de texte normatif intégral. La suite de tests couvre les frontières de plages, les unités, les provenances, les cas MIN strictement ciblés et les cas non pris en charge. Avant usage réel, réaliser la validation end-to-end du post-traitement actuel sous Windows/SOLIDWORKS et fournir des cas mesurés pour toute évaluation K ou des mesures de côté court pour les angles.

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

**État de la chaîne native → digest → analyse :** le rapport v4 archivé (31 cotes) reste antérieur à la lecture des notes et tolérances. La sonde v0.4.7 a produit le lot natif des 19 plans (377 cotes, 54 cadres GTol), validé séparément sous SolidWorks. L'extracteur courant 1.0.0 ajoute l'identité de contenu des dessins/modèles, l'état de sauvegarde des modèles et des liens API directs pour les faces attachées; il n'a pas encore été exécuté nativement. Le post-traitement Python importe les rapports précédents, résout 24/24 FIT/METRIC et le seul `swTolMIN` confirmé, puis charge les règles K fournies. Les preuves brutes et réserves restent conservées; aucun `physical_feature_ref` fonctionnel n'est inféré et la conformité K reste indéterminée. La suite Python passe à 216 tests après ajout des tests de l'extracteur et du précontrôle PowerShell 5.1; les tests COM simulés ne remplacent pas l'exécution end-to-end 1.0.0 sous Windows/SOLIDWORKS. Aucun côté court angulaire n'est estimé sans une mesure nominale exacte et sa provenance. Le rapport v2 historique à `standard_note: null` ne suffit pas à valider la détection positive du profil.

**Piste des silhouettes : clôturée.** Le parcours des arêtes du corps et la calibration finale sur des arêtes visibles connues n'ont pas établi de candidat ni de repère réutilisable pour les vues concernées. Aucune nouvelle recherche de cette identité ne sera lancée sans nouvelle source directe d'information. Les classifications restent non résolues et aucune conclusion n'est tirée sur le rendu caché. Les résultats détaillés sont dans [le compte rendu SolidWorks](VALIDATION-SOLIDWORKS-2023-SP5.md).

### Prochaines étapes

L'édition héritée ISO 2768-mK est confirmée par l'utilisateur : partie 1:1989, classe `m`, et partie 2:1989, classe `K`. Les règles K du CSV fourni sont maintenant chargées avec leurs références, conditions et provenance; la résolution est distincte d'une validation officielle du texte normatif, qui reste à faire. Les cadres GTol observés peuvent être reliés prudemment à une règle ou marqués comme candidats/non pris en charge, mais l'absence de liens aux caractéristiques et de mesures maintient la conformité géométrique indéterminée. ISO 286 est également résolu seulement pour les désignations observées et les plages des CSV fournis.

1. Le plan d'essai rapporte `note_view_evidence.status: no_title_block`, tandis que l'utilisateur confirme que `ISO 2768 mK` figure au cartouche. Traiter `no_title_block` comme une limite d'exposition API, pas comme une contradiction : pour les rapports natifs de ce projet, le défaut `project_default` est tracé dans le digest; conserver `--standard-note-input` pour une exception confirmée ou un autre projet et vérifier la distinction `provided`/`project_default`/`detected_notes`.
2. L'extracteur natif 1.0.0 n'estime pas le côté court des angles : conserver `angular_shorter_side_length: null`. Si le BE fournit ultérieurement une mesure exacte avec provenance, elle peut être introduite par le sidecar existant sans modifier le rapport natif; l'analyse ne doit l'accepter que par `annotation_id` exact.
3. Exécuter sous Windows/SOLIDWORKS l'extracteur 1.0.0 sur les 19 paires avec `tools/Invoke-SolidWorksExtractorUploaded19.ps1`; contrôler les empreintes des dessins/modèles référencés, les configurations, les `GetSaveFlag`, les liens directs `IFace2.GetFeature`, les inconnues et les erreurs du manifeste, puis comparer les résultats à l'audit antérieur. Avant toute conclusion de conformité K, vérifier indépendamment la transcription des tables et obtenir des liens fonctionnels exacts, les dimensions de référence et les mesures géométriques.
4. Choisir l'interface (application locale, add-in ou MCP) seulement après stabilisation de l'extraction et des premières règles.
