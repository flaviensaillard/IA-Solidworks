# Recherche d'outils GitHub — revue de plans SolidWorks

**État de la recherche : 20 décembre 2026.** Recherche exploratoire dans GitHub Search/API par noms, descriptions, README, arborescences, licences déclarées et quelques fichiers sources. Termes explorés notamment : `SolidWorks API`, `SLDDRW`, `slddrw review`, `SolidWorks drawing checker`, `ISO 2768`, `ISO 2768-2`, `ISO 1101 GD&T`, `engineering drawing understanding`, `technical drawing OCR` et `dimension extraction engineering drawing`.

Ce relevé est une sélection pertinente des dépôts trouvés, pas un audit exhaustif de tout GitHub. Les dépôts et leurs licences peuvent évoluer. Aucun de ces projets n'a pu être exécuté ici dans une installation Windows/SolidWorks réelle ; les capacités ci-dessous sont évaluées à partir des éléments publics du dépôt. **Aucun code tiers n'a été copié dans ce projet.**

## Conclusion rapide

Un dépôt est particulièrement proche de l'objectif : [`MaGician330/dsh-slddrw-review`](https://github.com/MaGician330/dsh-slddrw-review). Il montre une approche utile — extraire les données du dessin avec l'API SolidWorks, appliquer d'abord des contrôles déterministes, puis demander au modèle d'examiner une checklist et produire un rapport. Il est toutefois construit pour DeepSeek Harness et une checklist GB/T, pas pour notre logiciel ni pour ISO 2768-mK.

Les autres dépôts apportent des briques : exemples de l'API SolidWorks, gestion de COM/STA et MCP, lecture partielle du format `.SLDDRW`, ou fonctions de calcul ISO 2768-1. **Aucun dépôt examiné ne couvre à lui seul** l'extraction SolidWorks complète, la revue des cotes par associations géométriques, un référentiel vérifié couvrant mK et les autres normes demandées, et l'interface destinée à l'utilisateur.

## 1. Outils de revue SolidWorks les plus pertinents

### [`MaGician330/dsh-slddrw-review`](https://github.com/MaGician330/dsh-slddrw-review) — meilleur prototype de flux à étudier

- **Licence déclarée : MIT.** Code notamment dans [`scripts/SldExtract.cs`](https://github.com/MaGician330/dsh-slddrw-review/blob/main/scripts/SldExtract.cs), [`index.js`](https://github.com/MaGician330/dsh-slddrw-review/blob/main/index.js) et [`standards/gbt-drawing.json`](https://github.com/MaGician330/dsh-slddrw-review/blob/main/standards/gbt-drawing.json).
- D'après le README et le code, l'extracteur C# utilise l'API COM de SolidWorks et rassemble feuilles, vues, dimensions et tolérances, annotations, GD&T, datums, tableaux, propriétés et certaines informations du modèle lié. Le programme construit ensuite des pré-alertes déterministes, consulte une checklist JSON et génère un résultat JSON/Markdown. Il ne passe pas par l'OCR d'images.
- La checklist est remplaçable, et le README mentionne les fournisseurs de modèles locaux compatibles avec l'environnement DeepSeek Harness, dont Ollama-style. C'est donc un bon **exemple de séparation extraction → faits → checklist → modèle → rapport**.
- **Limites à reprendre en compte :** le produit est un plugin DeepSeek Harness, sa checklist par défaut vise des règles GB/T et la shop-floor review, et certains éléments du cartouche ne sont pas extraits. Dans l'implémentation consultée, le relevé des « valeurs dimensionnelles dupliquées » compte des valeurs numériques répétées : ce n'est pas une preuve que deux cotes définissent la même géométrie. Le README indique aussi que certaines conclusions, comme les cotes véritablement manquantes, restent approximatives ou à vérifier.
- **Utilisation proposée :** étudier, puis éventuellement réutiliser sous MIT l'extracteur et les idées de pré-alertes après audit et tests dans notre environnement. Remplacer l'intégration DSH, la checklist GB/T et les heuristiques de doublons par nos propres modules. Conserver les notices et obligations MIT si du code est repris.

### [`xarial/codestack`](https://github.com/xarial/codestack) et [`codestackdev/solidworks-api-examples`](https://github.com/codestackdev/solidworks-api-examples) — références de l'API

- Licences déclarées MIT.
- CodeStack regroupe de nombreux exemples et tutoriels SolidWorks API, notamment pour parcourir les dimensions et manipuler des documents de mise en plan ; voir par exemple [parcours de dimensions](https://github.com/xarial/codestack/tree/master/solidworks-api/document/dimensions/traverse-all).
- Les exemples CodeStack/SwEx sont utiles pour vérifier comment appeler et gérer l'API dans un add-in, une macro ou une application. Ce sont des exemples d'automatisation, pas un moteur de contrôle normatif.
- **Utilisation proposée :** source de techniques API et de cas d'usage ; vérifier la compatibilité avec la version de SolidWorks visée et préserver la licence lors de toute reprise de code.

### [`just1step/solidworks-mcp`](https://github.com/just1step/solidworks-mcp) — pont local SolidWorks/MCP

- **Licence déclarée : MIT.** Serveur Windows local, application .NET, SolidWorks piloté par COM ; son architecture documentée confie la session COM/STA à un hub partagé et relie les clients MCP via un proxy.
- Apport intéressant pour les questions de cycle de vie de la session, sérialisation des appels COM, logs et exposition de fonctions à un agent. Le projet se présente surtout comme un serveur d'automatisation CAD, pas comme un vérificateur de cotation ISO.
- **Utilisation proposée :** reprendre les principes de gestion d'une session SolidWorks si l'on décide de passer par MCP. Ne pas lancer simultanément plusieurs propriétaires indépendants de COM sans organiser leur partage ; un seul service d'extraction est préférable.

### Autres ponts ou wrappers

- [`dshworks/dsh-solidworks`](https://github.com/dshworks/dsh-solidworks) (**MIT**) expose 21 outils MCP pour piloter SolidWorks, avec lecture seule par défaut et un pont COM/STA. Il sait ouvrir un `.SLDDRW`, lire les dimensions du modèle et créer/exporter des dessins ; dans la liste d'outils examinée, il ne fournit pas d'extracteur des annotations et tolérances d'un plan existant. Bon exemple de pont et de garde-fous, mais pas de moteur de revue normative.
- [`deloarts/pyswx`](https://github.com/deloarts/pyswx) (**MIT**) fournit une enveloppe Python typée autour de l'API SolidWorks. Son README la décrit comme beta, réservée à Windows/SolidWorks et encore incomplète. Option à surveiller si le prototype est écrit en Python, mais pas le chemin le plus éprouvé pour toute l'API de dessin.
- [`eyfel/mcp-server-solidworks`](https://github.com/eyfel/mcp-server-solidworks) (**AGPL-3.0**, dépôt archivé selon son README) est un exemple historique de lien entre un modèle et SolidWorks, y compris la reconstruction à partir d'un plan. À étudier pour ses idées seulement ; licence AGPL et statut archivé en font un mauvais candidat par défaut pour constituer le socle.
- [`Codyte/SolidWorks-CLI`](https://github.com/Codyte/SolidWorks-CLI) est présenté comme un CLI JSON propriétaire dont le code n'est pas distribué dans le dépôt. Les descriptions de fonctions peuvent inspirer une interface d'outils, mais il ne s'agit pas d'une base de code réutilisable.

## 2. Lecture directe du format `.SLDDRW`

### [`cehaho/OpenSW`](https://github.com/cehaho/OpenSW)

- **Licence : AGPL-3.0.** Lecteur sans installation SolidWorks, écrit pour inspecter les fichiers SolidWorks et afficher notamment la géométrie, les textes, les vues et les dimensions de dessin.
- Le README dit que les dessins peuvent fournir des valeurs de dimensions, des tolérances de longueur, du texte, des tables et une image de feuille. Il précise aussi des manques importants pour notre besoin : le lecteur ne détermine pas quelles arêtes sont mesurées par une cote et ne lit pas les tolérances angulaires ; d'autres éléments de dessin ne sont pas encore montrés.
- **Utilisation proposée :** référence de faisabilité ou éventuel outil secondaire de prévisualisation/fallback. Pas une preuve suffisante pour analyser les redondances ou les cotes manquantes. Vérifier l'impact de l'AGPL avant toute incorporation de code.

### [`schwitters/openswx`](https://github.com/schwitters/openswx)

- **Licence déclarée : MIT.** Bibliothèque C++ qui lit certains éléments des fichiers SolidWorks sans COM ; son README mentionne, pour un dessin, les feuilles, aperçus et références de vues.
- Cette portée documentée ne comprend pas l'extraction des cotes et tolérances nécessaires à la revue. Le fait qu'un dépôt lise `.SLDDRW` ne signifie donc pas qu'il sait interpréter sémantiquement les dimensions.
- **Utilisation proposée :** pas de rôle essentiel pour le premier contrôle ; peut servir plus tard à comparer métadonnées ou aperçus hors SolidWorks.

## 3. Fonctions de normes et de tolérancement

### [`ottonic/standards-mcp-server`](https://github.com/ottonic/standards-mcp-server)

- **Licence déclarée : MIT.** Propose des outils de consultation et de calcul pour ISO 2768-1 et ISO 286, avec édition annoncée, conditions d'application et tests. Le README indique explicitement que le module ISO 2768 couvre les tolérances générales dimensionnelles de la partie 1 et non un avis d'acceptabilité de conception.
- Le module source [`src/domain/iso2768.ts`](https://github.com/ottonic/standards-mcp-server/blob/main/src/domain/iso2768.ts) documente le domaine et les conditions appliquées ; des tests sont présents.
- **Limite :** cela ne constitue pas le moteur géométrique de classe K ni un référentiel complet d'ISO 1101/GD&T. Les règles et leur source doivent être vérifiées indépendamment avant toute utilisation industrielle.
- **Utilisation proposée :** meilleur candidat parmi les calculateurs étudiés pour examiner une séparation « fonction pure + tests + limites explicites », et éventuellement réutiliser/adapter une partie ISO 2768-1 après validation.

### [`moersberger-cmd/iso-2768-cnc`](https://github.com/moersberger-cmd/iso-2768-cnc)

- **Licence déclarée : MIT.** Fonctions Python et JavaScript sans dépendance pour certaines tolérances générales ISO 2768-1, avec tests ; voir [`iso2768.py`](https://github.com/moersberger-cmd/iso-2768-cnc/blob/main/iso2768.py).
- **Limite :** pas de traitement de la classe géométrique K ni de GD&T ; les fonctions annexes de planification CNC ne concernent pas notre revue. Toute table réutilisée devra être confrontée à une édition autorisée de la norme et à des cas de test indépendants.
- **Utilisation proposée :** comparaison secondaire pour des tests et des fonctions simples, pas référentiel normatif complet.

### Macros et manuels trouvés : à ne pas reprendre sans vérification juridique et technique

- [`korush951/ISO2768_Tolerance_Allocator-Solidworks-Macro`](https://github.com/korush951/ISO2768_Tolerance_Allocator-Solidworks-Macro) annonce l'application de tolérances ISO 2768-1/-2, mais le dépôt consulté contient une macro `.swp` binaire et ne déclare pas de licence réutilisable ; son fonctionnement n'a donc pas pu être audité.
- [`exuva/macro-iso2768-sdw`](https://github.com/exuva/macro-iso2768-sdw) décrit une macro française qui renseigne une propriété de classe ISO 2768 dans SolidWorks. Le dépôt consulté ne déclare pas de licence ; ce n'est pas un outil de revue du plan.
- [`thefhiter/tolerance-handbook`](https://github.com/thefhiter/tolerance-handbook) annonce un manuel hors ligne bilingue EN/FR couvrant notamment ISO 2768 et des tolérances géométriques, mais aucune licence n'était déclarée dans les métadonnées consultées. Ne pas copier son code ou ses tables sans clarification des droits.
- [`xallace/iso22081-profile-lab`](https://github.com/xallace/iso22081-profile-lab) propose une expérience interactive comparative autour d'ISO 22081 et d'ISO 2768-2. Le dépôt ne déclare pas de licence, et son README marque lui-même plusieurs interprétations comme non vérifiées contre le texte de la norme. À garder comme sujet de veille, jamais comme référence normative.

**Conséquence :** les moteurs trouvés ne dispensent pas de choisir la bonne édition, de confirmer la portée des règles et d'obtenir les droits nécessaires pour les textes et tables. L'IA ne doit pas transformer un dépôt communautaire ou sa mémoire en source normative.

## 4. OCR, DXF, compétences d'agents et compréhension visuelle

- [`mozman/ezdxf`](https://github.com/mozman/ezdxf) (**MIT**) est une bibliothèque Python mature pour les fichiers DXF. Elle peut être utile en complément après export, mais un DXF ou un PDF exporté ne garantit pas la conservation des liens entre une annotation et la géométrie SolidWorks d'origine. Elle ne remplace pas l'API pour une revue sémantique de `.SLDDRW`.
- [`Lee-haerang/engineering-drawing-ai-rag`](https://github.com/Lee-haerang/engineering-drawing-ai-rag) (**MIT**) est un prototype de vision/OCR, graphe et RAG pour des documents de dessin au sens large. Il ne fournit pas une extraction complète des annotations SolidWorks ni un moteur de tolérancement mécanique prêt à l'emploi.
- [`skritosss/engineering-drawing-ocr`](https://github.com/skritosss/engineering-drawing-ocr) présente un démonstrateur de prétraitement de dessins synthétiques. Son README indique que le dépôt public ne contient ni poids OCR entraînés ni jeu de dessins industriels annotés ; il ne remplace pas l'extraction structurée native.

**Conséquence :** conserver l'OCR comme solution de secours pour des textes statiques ou des dessins numérisés, pas comme source principale quand SolidWorks fournit déjà les objets et valeurs.

## 5. Architecture recommandée en combinant les briques

```text
.SLDDRW + modèle référencé (si disponible)
        │
        ▼
Extracteur SolidWorks en lecture seule (Windows, API COM, un propriétaire STA)
        │   inspiration : dsh-slddrw-review + exemples CodeStack
        ▼
Digest JSON versionné : feuilles, vues, cotes, valeurs affichées/réelles,
tolérances, cadres, datums, liens géométriques, coordonnées, couverture/erreurs
        │
        ├──► moteur déterministe maison + profils de règles testés
        │      ISO 2768-1 / 2768-mK d'abord ; étendre après choix des éditions
        │      examineurs possibles : ottonic + iso-2768-cnc comme comparaisons,
        │      pas comme autorités normatives autonomes
        │
        └──► adaptateur IA facultatif
               Ollama local en priorité ; Gemini uniquement sur activation explicite
               l'IA explique les faits et traite les ambiguïtés, sans inventer les calculs
                        │
                        ▼
Rapport de revue : preuve + emplacement + règle/édition + gravité + incertitude
```

### Ordre de réutilisation conseillé

1. **Étudier l'extracteur de `dsh-slddrw-review`** et produire notre propre digest neutre, ou en reprendre sélectivement le code MIT après audit. Remplacer son hôte DeepSeek Harness et sa checklist GB/T. Vérifier les appels API dans la version de SolidWorks de l'utilisateur.
2. **S'appuyer sur CodeStack** pour les détails et cas particuliers de l'API SolidWorks. Garder la lecture dans un seul processus/service COM/STA ; `dshworks/dsh-solidworks` et `just1step/solidworks-mcp` sont deux options d'infrastructure MCP à évaluer si l'utilisateur veut piloter SolidWorks depuis un agent, pas des moteurs de revue. N'en utiliser qu'un seul comme propriétaire de la session COM.
3. **Écrire les règles métier nous-mêmes sous forme de modules versionnés**, avec tests unitaires et provenance. Examiner le code ISO 2768-1 d'Ottoref et d'iso-2768-cnc pour accélérer les tests comparatifs, mais valider chaque résultat sur la source normative autorisée. Ajouter séparément les règles géométriques et la classe K ; aucun dépôt examiné ne couvre cela de manière suffisamment vérifiée pour être utilisé tel quel.
4. **Passer au modèle uniquement des faits structurés utiles**. Utiliser Qwen/Ollama localement par défaut ; fournir une passerelle de fournisseur permettant Gemini sur demande. Garder les noms des modèles et les paramètres configurables.
5. **Afficher la revue dans une interface qui renvoie aux objets du dessin**. Les constats établis sont séparés des hypothèses ; l'utilisateur décide des corrections.
6. **Ne considérer OpenSW ou DXF/OCR qu'en second chemin**, avec leurs limites de sémantique et de licence explicitées.

## 6. Risques à traiter dès le prototype

- Pour le doublon visé ici, il faut prouver que les deux annotations pointent vers le **même repère physique**, puis vérifier qu'elles portent la même information dimensionnelle. La valeur numérique n'est pas fixée : deux repères distincts portant la même valeur ne sont pas un doublon. Une même valeur n'est donc ni suffisante ni nécessaire à elle seule.
- Un modèle géométrique peut aider à repérer des dimensions globales manquantes, mais ne révèle pas à lui seul les exigences fonctionnelles ou la stratégie de fabrication. Sans contexte, présenter une hypothèse.
- La tolérance générale ne s'applique qu'aux éléments qui entrent dans son domaine et ne portent pas déjà une spécification individuelle. Il faut parser la note générale et les exceptions, pas appliquer un tableau indistinctement à toutes les annotations.
- Une tolérance individuelle plus large que la générale remplace celle-ci pour la cote concernée et **élargit la plage autorisée**. Pour 12 mm linéaires en classe m, l'exemple `±0,5` contre `±0,2` (édition/table applicables à confirmer) doit donc déclencher un constat « plus permissive que la générale / à justifier », avec la suggestion de supprimer l'indication si l'élargissement n'était pas voulu. Si les plages sont égales, l'indication peut être redondante ; si l'individuelle est plus serrée, elle peut être intentionnelle. La norme seule ne permet pas de conclure à l'intention.
- Une application SolidWorks dépend de Windows et de la session COM. Les appels doivent être sérialisés et les échecs de lecture visibles dans le rapport.
- Les dessins peuvent être confidentiels : local-first, aucun envoi distant implicite, journaux locaux minimisés.
- Textes et tableaux normatifs : vérifier les droits de consultation, transformation et redistribution avant d'inclure du contenu dans un dépôt ou un logiciel distribué.

## 7. Dernier sondage ciblé et limites actuelles

La cible est SolidWorks 2023 SP5.0 et toute exploration native reste strictement en lecture seule. La documentation de `GetPolylines7` et `GetVisibleEntities2` ne certifie pas l'extraction des pointillés effectivement rendus en HLV. Le rapport ciblé face/courbe conserve les contrôles positifs et les 38/38 appariements des sources mappables. Pour les 12 sources non mappées des vues 3 et 4, `GetView` correspond à la vue source ; `GetFace` retourne une face et `GetCorrespondingEntity2` mappe cette face dans les 12 cas. `GetCurve` et `ICurve.Identity` retournent également dans les 12 cas, avec le code brut `3001`. Le mapping de la face ne prouve pas celui de l'arête : les enregistrements demeurent `source_model_entity_unavailable`. Aucune interprétation de `3001` ni conclusion sur les pointillés n'est permise. `IEntity.GetType`, `IEdge.GetTwoAdjacentFaces2` et `IDispatch.GetTypeInfoCount` ne révèlent toujours pas l'entité arête sous-jacente. La sonde n'écrit pas dans `HiddenEdges`, ne change pas le mode, ne force pas `ViewZoomtofit2` et n'enregistre pas le dessin. `RD19`/`RD4` constituent le cas positif confirmé par le BE, tandis que `RD3` est le contrôle négatif de même valeur mais d'axe distinct. Le rapport natif de calibration du commit `7389ff0` confirme le chemin du dessin et l'exécution en lecture seule. Les contrôles positifs couvrent 38 arêtes mappées (10, 13 et 15 selon la vue), mais leurs écarts courbe-polyligne restent de plusieurs centimètres sous les trois variantes testées : brut, `ModelToViewTransform`, puis ce dernier suivi de l'inverse XY de `GetXform`. Les 12 `GetCurve` silhouette et les deux courbes de face par silhouette ont aussi été comparées à leurs polylignes sources ; aucune candidate ne passe le seuil exploratoire dans aucune variante, et les 12 sources demeurent `source_model_entity_unavailable`. Comme les contrôles ne valident pas la chaîne de repère, ce résultat ne confirme ni n'exclut une hypothèse de repère, une identité d'arête ou le rendu caché. Le diagnostic de travail suivant ajoute les deux déviations dirigées courbe-échantillons→polyligne et polyligne→courbe-échantillons pour distinguer une couverture partielle d'un désaccord de repère; il attend une nouvelle exécution native ciblée.

## 8. Validation technique de l'accès aux entités attachées

La documentation API a guidé la sonde : l'extraction des polylignes v3 et l'extraction étendue v4 des sources de traits ont été exécutées sous SolidWorks 2023 SP5.0 ; les observations natives et leurs limites sont consignées dans le compte rendu de validation. Les points utiles sont :

- [`IAnnotation.GetAttachedEntities3`](https://github.com/streetartist/solidworks-automation/blob/3513f70e0c30fe3db8f15641b8d350ccdb7367f1/docs/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IAnnotation~GetAttachedEntities3.md) renvoie un tableau hétérogène (faces, arêtes, sommets, segments, silhouettes, etc.). [`GetAttachedEntityTypes`](https://github.com/streetartist/solidworks-automation/blob/3513f70e0c30fe3db8f15641b8d350ccdb7367f1/docs/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IAnnotation~GetAttachedEntityTypes.md) fournit les types correspondants. Une valeur nulle peut signifier une référence détachée ou non prise en charge ; il faut conserver cette incertitude.
- Le document API indique qu'une même dimension de modèle peut être affichée plusieurs fois dans un dessin : les `IDisplayDimension` sont distincts des `IDimension` sous-jacentes. Il faut donc parcourir les affichages par feuille/vue et préserver les deux identifiants.
- Le prototype exploratoire [`Chirag860/detectTOL`](https://github.com/Chirag860/detectTOL) (Apache-2.0, testé par son mainteneur avec SolidWorks 2026) rapporte des dimensions de dessin attachées à des arêtes de vue et utilise `IEdge.GetTwoAdjacentFaces2` pour retrouver leurs faces adjacentes. C'est un précédent de faisabilité, pas une preuve sur SolidWorks 2023 ni sur notre fichier ; aucun code n'a été copié.
- Pour une arête circulaire, une face adjacente cylindrique peut servir d'élément de comparaison. La sonde récupère les références avec [`GetPersistReference3`](https://github.com/streetartist/solidworks-automation/blob/3513f70e0c30fe3db8f15641b8d350ccdb7367f1/docs/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IModelDocExtension~GetPersistReference3.md), puis les compare avec [`IsSamePersistentID`](https://github.com/streetartist/solidworks-automation/blob/3513f70e0c30fe3db8f15641b8d350ccdb7367f1/docs/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IModelDocExtension~IsSamePersistentID.md), seulement dans le même modèle et la même configuration. Les octets de référence ne sont pas utilisés comme clé, car leur représentation interne n'est pas une identité stable à comparer directement.
- Un résultat `same_persistent_face` établit que SolidWorks reconnaît la même face cylindrique persistante ; l'ingénieur doit encore confirmer que cette face correspond à la caractéristique fonctionnelle visée. `different_persistent_faces` n'établit pas que les caractéristiques sont différentes : une même caractéristique peut comporter plusieurs faces.
- Pour examiner la projection des lignes dans les vues, [`IView.GetPolylines7`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetPolylines7.html) renvoie les polylignes projetées et les entités source avec les données de style. La sonde les capture en lecture seule avec `--include-view-lines`. La documentation associe `LineStyle != -1` à `IDrawingDoc.GetLineFontName` et `LineStyle == -1` à `LineFont` + `IDrawingDoc.GetLineFontName2`; aucun de ces champs n'est assimilé à `swLineStyles_e`. [`IView.GetViewXform`](https://help.solidworks.com/2023/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetViewXform.html) expose la rotation, translation et échelle modèle-vue ; le mode d'affichage courant est enregistré sans être modifié. Selon l'aide, certains modes (Shaded, Shaded with Edges, Draft Quality, Fast HLR/HLV) ne renvoient pas de polylignes ; après modification du modèle, la génération peut aussi être limitée à la zone visible à l'ouverture. La sonde ne force pas `ViewZoomtofit2`. La documentation précise aussi que `GetPolylines7` ne renvoie pas les segments d'esquisse ajoutés à une vue : si les pointillés viennent du sketch de vue, examiner séparément [`IView.GetSketch`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetSketch.html) ou [`IView.GetLines4`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetLines4.html).
- Pour séparer les sources graphiques, la sonde étendue lit le getter [`IView.HiddenEdges`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IView~HiddenEdges.html) uniquement, parcourt [`IView.GetCenterLines`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetCenterLines.html) et [`IView.GetCenterMarks`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetCenterMarks.html) jusqu'à [`IAnnotation.GetDisplayData`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IAnnotation~GetDisplayData.html)/[`IDisplayData.GetLineCount`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IDisplayData~GetLineCount.html)/[`GetLineAtIndex3`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IDisplayData~GetLineAtIndex3.html), et capture les lignes/arcs d'esquisse par [`IView.GetLines4`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetLines4.html)/[`GetArcs4`](https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IView~GetArcs4.html). L'aide indique que ces deux dernières méthodes concernent les éléments ajoutés par l'utilisateur à la vue, pas la géométrie projetée ; les codes sont accompagnés des noms des énumérations [`swLineStyles_e`](https://help.solidworks.com/2023/english/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swLineStyles_e.html) et [`swLineWeights_e`](https://help.solidworks.com/2023/english/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swLineWeights_e.html). Le résultat du getter `HiddenEdges` est conservé séparément et ne doit pas être assimilé à l'ensemble des arêtes occultées visibles en HLV. Ces chemins ont des tests simulés et un rapport natif v4 : cinq annotations centerline sont remontées, mais `HiddenEdges` et `GetCenterMarks` retournent `None` dans toutes les vues, et les getters d'esquisse ne retournent aucune ligne ni aucun arc. Le rapport ne permet donc pas de conclure à l'absence des pointillés en HLV.

Une sonde générique et strictement en lecture seule est disponible dans `tools/solidworks_probe.py`. Depuis le rapport natif v4, le mode `--view-edge-visibility-only` y a été ajouté pour l'essai exploratoire ciblé : ses collecteurs de géométrie sont limités à `GetPolylines7`, `GetVisibleComponents` et `GetVisibleEntities2` en HLV, sans dimensions ni les autres catégories de traits. Il lit aussi les métadonnées de vue, les styles/fonts et les références persistantes nécessaires à l'appariement. Les tests de contrat utilisent des interfaces simulées, en complément des tests du moteur déterministe. Après correction du typage COM, un essai réel sous SolidWorks 2023 SP5.0 a extrait les entités et faces cylindriques ; les 44 comparaisons n'ont trouvé aucune face persistante commune. Le BE confirme que `RD19` et `RD4` cotent le même alésage dans deux vues ; leurs axes/rayons extraits concordent malgré leurs faces persistantes différentes. `RD3` a une valeur `Ø 8.1` identique mais un axe distinct. Le rapport v3 ajoute 98 polylignes sur cinq vues, toutes de style/police `Visible` ; aucune polyligne pointillée/`Hidden` n'est exposée, même si trois vues sont en mode Hidden Lines Visible. Les centres des cercles projetés de rayon 4.05 mm corroborent les projections des axes, sans établir l'identité physique. Le rapport v4 reste la dernière exécution native de la sonde étendue (`--include-view-lines`) : il confirme les centerlines mais ne récupère pas les références `HiddenEdges` ni les pointillés HLV. Les essais natifs ciblés après `f796645` et après `3d94a03` sont résumés dans `docs/VALIDATION-SOLIDWORKS-2023-SP5.md` ; leurs JSON ne sont pas conservés dans le dépôt. Le dernier valide les contrôles positifs pour 38 entités mappables et laisse 12 retours `None` non résolus. Les quatre rapports v1-v4 archivés restent dans `reports/`.
