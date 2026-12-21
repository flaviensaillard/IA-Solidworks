# IA-Solidworks

Assistant d'aide à la revue de plans mécaniques SolidWorks (`.SLDDRW`), destiné à relire un plan avant validation par un responsable de bureau d'études.

> **État : prototype du moteur d'analyse.** Le noyau Python vérifie des digest JSON synthétiques. Le BE confirme que `RD19` et `RD4` cotent le même alésage dans deux vues ; `RD3`, de même diamètre mais d'axe distinct, reste un contrôle négatif. L'essai ciblé natif du commit `3d94a03` a réussi les contrôles positifs dans les trois vues HLV : les 38 entités source mappables ont toutes été appariées aux arêtes de `GetVisibleEntities2`, avec zéro candidate absente. Douze sources (six dans chacune des vues 3 et 4) n'ont pas été mappées par `GetCorrespondingEntity2` et restent non résolues. Les polylignes HLV sont toutes de police `Visible`. **Ces résultats ne prouvent ni la présence ni l'absence des pointillés cachés.** Voir [le compte rendu](docs/VALIDATION-SOLIDWORKS-2023-SP5.md) ; le JSON ciblé fourni par l'utilisateur n'est pas archivé dans le dépôt.

Le rapport natif ciblé face/courbe confirme que les 38 sources mappables s'apparient et qu'aucune candidate absente n'est produite. Pour les 12 sources restantes, `GetFace` retourne une face qui se mappe au modèle dans les 12 cas ; `GetCurve` et `ICurve.Identity` retournent aussi, avec le code brut `3001`. Toutes restent `source_model_entity_unavailable`. Le rapport ciblé de calibration du commit `7389ff0` compare les 38 contrôles positifs mappés aux polylignes `GetPolylines7` et les 12 `GetCurve` silhouette à leurs polylignes sources, en trois variantes de repère. Aucune variante ne rapproche les contrôles de zéro déviation; les 12 silhouettes produisent zéro candidate dans chaque variante et restent non résolues. Comme les contrôles eux-mêmes ne valident pas la chaîne de repère, ces résultats ne confirment ni n'excluent une hypothèse de repère, une identité d'arête ou le rendu caché. Le diagnostic de travail suivant rapporte aussi les deux déviations dirigées pour distinguer une couverture partielle d'un désaccord de repère; il attend une nouvelle sonde native ciblée.

## Objectif

Repérer les erreurs probables d'un plan, les cotes redondantes ou surabondantes, les cotations possiblement manquantes et les incohérences de tolérances — avec des éléments de preuve liés au plan. La cible initiale comprend les tolérances générales **ISO 2768-mK**, sous réserve de confirmer l'édition et les règles applicables au dossier.

L'IA doit assister la revue, pas se substituer à l'approbation d'un ingénieur. Les vérifications numériques et normatives seront faites par des règles déterministes et traçables ; le modèle servira surtout à expliquer les résultats et à examiner les cas ambigus.

## Documents du projet

- [Objectif produit et périmètre](docs/OBJECTIF.md)
- [Recherche GitHub et proposition de combinaison](docs/RECHERCHE-GITHUB.md)
- [Plan de construction de l'agent](docs/PLAN-IMPLEMENTATION.md)
- [Sonde SolidWorks en lecture seule](tools/README.md)
- [Compte rendu de validation SolidWorks 2023 SP5.0](docs/VALIDATION-SOLIDWORKS-2023-SP5.md)

## Prototype actuel

Le noyau analyse un `DrawingDigest` JSON, sans SolidWorks ni dépendance externe. Il sait repérer une cote répétée seulement si deux annotations ont le même repère physique marqué exact, comparer une tolérance individuelle avec une référence générale déjà résolue, et signaler la couverture/les données manquantes.

L'exemple `examples/digest-synthetic.json` est **entièrement synthétique** : les valeurs normatives qui y figurent ne sont pas calculées par le programme et ne constituent pas un référentiel ISO validé.

Pour exécuter les tests et l'exemple depuis le dépôt :

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m solidworks_review examples/digest-synthetic.json
```

Sous PowerShell, définir d'abord `$env:PYTHONPATH = 'src'`.

## Principes envisagés

- Lire les informations structurées avec l'API SolidWorks autant que possible, plutôt que de déduire les cotes depuis une image ou un PDF.
- Fonctionner en lecture seule par défaut ; ne jamais modifier ou enregistrer le dessin lors d'une revue.
- Afficher la preuve, la référence normative et le niveau d'incertitude pour chaque constat ; dire « à vérifier » lorsque les données ne suffisent pas.
- Privilégier l'exécution locale via Ollama ; tout envoi à un modèle distant, tel que Gemini, devra être explicite.
- Valider chaque règle contre une édition identifiée de la norme et des cas de test avant de la présenter comme un contrôle fiable.

## Modèles envisagés

- Qwen 2.5 3B via Ollama, en local.
- Gemini 3.5 Flash Lite, en option distante selon la confidentialité souhaitée.

Ces modèles ne seront pas considérés comme la source de vérité des normes : ils recevront des données extraites et des règles vérifiées, et ne calculeront pas seuls les tolérances.
