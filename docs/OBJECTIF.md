# Objectif produit — Assistant IA de revue de plans SolidWorks

## 1. Vision

Créer un petit logiciel qui agit comme un **responsable de bureau d'études mécaniques relisant le plan d'un technicien avant validation**. L'utilisateur termine sa mise en plan dans SolidWorks, puis lance une revue de son fichier `.SLDDRW`.

L'outil doit aider à trouver, expliquer et localiser les défauts qui risquent d'entraîner une mauvaise compréhension, une fabrication incorrecte ou un contrôle métrologique impossible. Il formule des constats argumentés ; **la décision de corriger et l'approbation finale restent humaines**.

## 2. Cible fonctionnelle

À terme, l'assistant doit pouvoir :

1. **Contrôler la cohérence générale du plan** : informations du cartouche, vues et repères, lisibilité, annotations orphelines ou incohérentes, cohérence des informations présentes dans le dessin et le modèle référencé.
2. **Analyser les cotes** : signaler les doublons possibles, les chaînes de cotes surabondantes, les cotes en conflit, les cotes possiblement manquantes et les valeurs affichées qui ne correspondent pas à la valeur réelle.
3. **Relire les tolérances dimensionnelles** : distinguer tolérance individuelle et tolérance générale, détecter les incohérences et évaluer l'application des classes déclarées, en commençant par la cible demandée **ISO 2768-mK**.
4. **Relire les tolérances géométriques** : examiner les cadres, références/datum, références croisées et cohérence des symboles, selon le jeu de normes et l'édition effectivement applicables au plan.
5. **Expliquer chaque constat** avec sa localisation (feuille, vue, annotation ou cote), les données utilisées, la règle appliquée, la référence normative lorsque disponible, une proposition d'action et un niveau de confiance.

## 3. Distinguer les types de constats

Le logiciel ne doit pas confondre des situations qui se ressemblent visuellement :

- **Doublon de valeur** : plusieurs annotations portent le même nombre. Cela ne prouve pas qu'elles mesurent la même caractéristique.
- **Même cote répétée sur le même repère physique** : par exemple, une même caractéristique circulaire reçoit deux annotations de diamètre identiques. La valeur numérique n'est pas imposée : le cas visé est la répétition sur le même repère, quelle que soit la taille. Le logiciel doit relier les annotations à la même caractéristique, puis comparer leur rôle et leur contenu. Deux repères distincts portant la même valeur ne sont pas des doublons ; une indication de motif telle que `4× Ød` doit aussi être traitée séparément.
- **Redondance géométrique / surabondance** : une caractéristique ou une relation est déjà entièrement définie par d'autres cotes, ou une cote supplémentaire ferme une chaîne et crée une contrainte redondante. Il faut comparer les entités référencées et le rôle de la cote, pas seulement son texte ou sa valeur.
- **Cote potentiellement manquante** : une caractéristique du modèle ou une exigence de fabrication semble ne pas être définie. Sans modèle lié, exigences fonctionnelles et contexte de fabrication, ce constat doit rester une hypothèse à vérifier.
- **Tolérance individuelle plus permissive que la tolérance générale** : une cote explicitement tolérancée remplace normalement la tolérance générale pour cette cote. Si elle autorise une plage plus large, le logiciel doit signaler que la cote est moins restrictive que le défaut général et que cela mérite confirmation. Exemple à valider pour l'édition et le domaine applicables : une cote linéaire de 12 mm avec `±0,5` face à la classe `m` d'ISO 2768-1, qui donne `±0,2` dans la plage 6–30 mm pour la table linéaire concernée. L'annotation explicite élargit alors la plage autorisée ; elle n'est pas silencieusement remplacée par `±0,2`.
- **Tolérance individuelle égale ou plus stricte que la générale** : une valeur égale peut être une indication redondante ; une valeur plus stricte peut être fonctionnelle. Dans les deux cas, le logiciel peut la signaler, mais ne doit pas déclarer une tolérance « inutile » sans examiner le besoin de conception et les règles internes.

Les résultats devront employer des états tels que **défaut établi**, **incohérence probable**, **à vérifier** et **conforme au contrôle effectué**, plutôt qu'un verdict binaire artificiellement certain.

### Principe transversal — aucun cas particulier codé en dur

Le logiciel doit raisonner à partir de la sémantique des cotes, des références géométriques, du profil normatif et des données extraites — **pas à partir d'exemples figés**. Une valeur telle que `Ø12`, un type de pièce particulier, un nom de fonction SolidWorks ou une vue ne doit pas déclencher une règle spéciale. Exception explicitement limitée : la confirmation utilisateur sur `24-019-4122.SLDDRW` / `Feuille1/Vue en coupe G-G/RD2` fixe la limite minimale `swTolMIN` à 7 mm; cette décision reste liée à ce dessin et à cette annotation avec sa provenance, et n'est ni extrapolée aux autres tolérances MIN ni transformée en règle générale. Les autres exemples du README, des tests et des plans d'essai illustrent le comportement attendu; ils ne définissent pas seuls les cas pris en charge.

Pour détecter une répétition de cote, la règle générique compare le type de mesure et l'identité du repère physique résolue par l'extracteur, quelle que soit la valeur nominale. Si cette identité n'est pas établie, le résultat doit rester incertain plutôt que de recourir à une heuristique cachée fondée sur une valeur identique. Les comparaisons de tolérances doivent elles aussi utiliser les intervalles et le profil normatif configuré, sans seuils propres à un seul dessin.

Les cas spécifiques à une entreprise ou à un client devront passer par des profils/configurations explicites, versionnés et documentés, jamais par des exceptions dissimulées dans le code. Les tests devront varier les valeurs, les repères, les types de caractéristiques et les cas négatifs afin d'éviter de surajuster le logiciel à un exemple unique.

## 4. Normes et source de vérité

La cible exprimée est **ISO 2768-mK, édition 1989**, confirmée par l'utilisateur : partie 1, classe dimensionnelle `m`, et partie 2, classe géométrique `K`. Le moteur couvre la partie 1 classe `m` pour les dimensions admissibles, ainsi qu'un résolveur ISO 286 distinct restreint aux seules désignations observées `E8`, `H7` et `g6` dans les plages des CSV fournis. La classe K charge les règles et références d'applicabilité du CSV fourni, mais ne revendique pas de conformité réelle faute de liens sûrs aux caractéristiques et de mesures géométriques. Si l'API n'expose pas la note de cartouche, une désignation confirmée peut être fournie dans un sidecar distinct, explicitement tracé comme `provided` plutôt que présentée comme extraite. Pour les angles, la longueur du côté le plus court doit être fournie avec sa provenance; la sonde ne la calcule pas, et l'absence de cette information laisse la cote non résolue. Les rayons/chanfreins et les désignations hors du périmètre ISO 286 restent non résolus.

Pour ce périmètre, l'utilisateur a choisi deux sources secondaires : [H7g6 — Les tolérances générales](https://www.h7g6.fr/data/article/35/les-tolerances-generales) et [Eurotools — Les bases de la norme de tolérance générale ISO 2768-mK](https://fr.eurotools.eu/dictionnaire-des-termes/les-bases-de-la-norme-de-tolerance-generale-iso-2768-mk/). Les valeurs numériques des tables étudiées concordent entre ces pages; elles ne constituent pas une vérification officielle du texte ISO. Les CSV ISO 286 et ISO 2768-2 classe K fournis par l'utilisateur sont embarqués avec empreintes SHA-256 et provenance, sans prétendre à une vérification indépendante du texte normatif officiel. Le code n'embarque pas de texte intégral de norme.

Restent à confirmer avant d'étendre le référentiel :

- les autres normes de cotation, de tolérancement géométrique et de datums requises ;
- les règles internes de l'entreprise qui peuvent compléter ou remplacer une règle générale ;
- une source officielle ou autorisée pour valider les extensions normatives, en particulier la classe géométrique `K`.

Les normes ne seront pas « mises dans la tête » d'un modèle en comptant sur sa mémoire. Les contrôles normatifs reposent sur un **référentiel versionné, testé et traçable** : norme/édition, domaine d'application, règle ou tableau consulté, conditions, exceptions et jeux de tests. Le modèle de langage ne doit pas inventer une valeur normative ni transformer une absence de données en conformité.

## 5. Fonctionnement envisagé

1. **Ouverture du dessin** `.SLDDRW` en lecture seule avec SolidWorks, et récupération du modèle référencé (`.SLDPRT` ou `.SLDASM`) lorsqu'il est disponible.
2. **Extraction structurée** des feuilles, vues, cotes, valeurs réelles et affichées, types et valeurs de tolérance, annotations, cadres géométriques, datums, notes, propriétés du document et associations géométriques disponibles. L'outil indiquera explicitement toute donnée qu'il n'a pas pu lire.
3. **Contrôles déterministes** : règles numériques, unités, champs requis et vérifications reproductibles contre le référentiel normatif configuré.
4. **Analyse assistée par IA** : le modèle reçoit un résumé structuré et les règles applicables, et aide à expliquer les cas ambigus. Il ne remplace pas les calculs déterministes ni la source normative.
5. **Rapport de revue** consultable par l'utilisateur, avec résultats cliquables ou localisables dans le dessin, preuves, suggestions et incertitudes. Aucun changement du dessin n'est appliqué automatiquement.

## 6. Modèles et confidentialité

Les modèles envisagés par l'utilisateur sont **Qwen 2.5 3B avec Ollama** et **Gemini 3.5 Flash Lite**. L'architecture devra permettre de changer de fournisseur sans réécrire les règles.

Le mode local sera privilégié. L'utilisation d'un service distant devra être une option explicite, car les plans et modèles peuvent contenir des informations industrielles confidentielles. Dans la mesure du possible, le modèle distant ne recevra qu'un résumé minimal des faits nécessaires, et non le fichier CAO brut.

## 7. Premier périmètre proposé (MVP)

- Revue d'un dessin à la fois, ouvert et enregistré dans SolidWorks.
- Extraction via l'API SolidWorks ; le modèle 3D associé est utilisé lorsque nécessaire pour contrôler une dimension ou un encombrement.
- Détection fiable des faits objectifs accessibles à l'API, par exemple valeurs forcées/manuellement remplacées, annotations sans référence, absence de classe générale lisible ou tolérance incohérente.
- Premier jeu de règles centré sur la désignation **ISO 2768-mK** choisie par l'utilisateur, avec édition explicitement configurée et tests de frontière.
- Détection des doublons uniquement si les références géométriques permettent de l'établir ; les simples égalités de nombres seront des indices, pas des erreurs certaines.
- Pour les cotes manquantes et les tolérances dont la nécessité relève de l'intention de conception : signalement « à vérifier », avec la raison et les données manquantes.
- Rapport structuré JSON et rapport lisible (par exemple Markdown ou interface locale).
- Aucun enregistrement, modification ou correction automatique du dessin.

Le choix entre complément SolidWorks, outil de bureau séparé ou interface MCP reste ouvert. Il sera arrêté après un prototype d'extraction et selon la façon de travailler de l'utilisateur.

## 8. Critères de réussite

- Chaque constat important est relié à une preuve et à sa localisation dans le dessin.
- Les règles normatives indiquent leur édition et leur domaine d'application ; une valeur non prise en charge est refusée ou déclarée incertaine, jamais extrapolée silencieusement.
- Les faux positifs liés à des cotes de même valeur mais différentes sont évités.
- Les cotes manquantes et les besoins fonctionnels ne sont pas présentés comme certains si le fichier fourni ne contient pas les informations nécessaires.
- L'analyse reste non destructive et la confidentialité est maîtrisée.
- Les règles disposent de tests unitaires et de plans d'essai autorisés couvrant les cas limites.

## 9. Hors périmètre initial

- Certifier qu'un plan est conforme à toutes les normes ou engager la responsabilité d'un ingénieur.
- Distribuer les textes complets ou les PDF de normes sans les droits nécessaires.
- Corriger ou enregistrer automatiquement une mise en plan.
- Promettre une compréhension universelle de tout dessin à partir d'une capture d'écran ou d'un PDF. L'OCR pourra devenir un secours pour des éléments non structurés, mais ne sera pas la source de vérité lorsque les données SolidWorks sont accessibles.
- Déduire seul l'intention fonctionnelle, les priorités de fabrication ou la capacité réelle d'un atelier.
