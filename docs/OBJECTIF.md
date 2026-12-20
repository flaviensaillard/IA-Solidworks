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

## 4. Normes et source de vérité

La cible exprimée est **ISO 2768-mK**. Le programme devra traiter séparément les parties dimensionnelles et géométriques de cette désignation, ainsi que leurs conditions d'application. Il faudra confirmer avant développement :

- l'édition des normes visée et les mentions exactes présentes sur les plans de l'utilisateur ;
- les normes de cotation, de tolérancement géométrique, de datums et de tolérances dimensionnelles requises en complément ;
- les règles internes de l'entreprise qui peuvent compléter ou remplacer une règle générale ;
- les droits d'utilisation des textes, tableaux et extraits normatifs qui seraient consultés ou redistribués.

Les normes ne seront pas « mises dans la tête » d'un modèle en comptant sur sa mémoire. Les contrôles normatifs devront reposer sur un **référentiel versionné, testé et traçable** : norme/édition, domaine d'application, règle ou tableau consulté, conditions, exceptions et jeux de tests. Le modèle de langage ne devra pas inventer une valeur normative ni transformer une absence de données en conformité.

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
