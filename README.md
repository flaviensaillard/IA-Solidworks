# IA-Solidworks

Assistant d'aide à la revue de plans mécaniques SolidWorks (`.SLDDRW`), destiné à relire un plan avant validation par un responsable de bureau d'études.

> **État : prototype du moteur d'analyse.** Le noyau Python vérifie des digest JSON synthétiques. Sous SolidWorks 2023 SP5.0, la sonde en lecture seule a extrait 31 dimensions, 30 attachements et 10 faces cylindriques. Le BE confirme que `RD19` et `RD4` cotent le même alésage dans deux vues et constituent la redondance recherchée ; `RD3` est un cas négatif de même diamètre mais d'axe distinct. Le rapport v4 ne prouve pas l'absence des pointillés noirs. Le mode exploratoire `--view-edge-visibility-only` a maintenant été exécuté nativement : en trois vues HLV, 38 entités source à référence disponible n'ont pas été appariées aux arêtes de `GetVisibleEntities2`, tandis que 12 références source échouent dans deux vues et deux vues HLR sont ignorées. Toutes les polylignes rapportées ont la police `Visible`. Ces non-correspondances ne confirment pas des arêtes cachées et ne permettent pas de conclure à leur absence. Le rapport après `23ac7e0` confirme que les erreurs `IEntity.GetComponent` ont disparu ; les 12 erreurs `GetPersistReference3` et les 38 non-correspondances persistent, sans confirmer d'arête cachée. Voir [le compte rendu](docs/VALIDATION-SOLIDWORKS-2023-SP5.md) ; le JSON ciblé fourni par l'utilisateur n'est pas archivé dans le dépôt.

Le code local ajoute maintenant l'audit de contexte manquant : en vue de pièce, il convertit les entités de `GetPolylines7` **et** `GetVisibleEntities2` en entités du modèle via `GetCorrespondingEntity2`, puis compare les références dans l'extension de la pièce. Il exige aussi un contrôle positif croisé (au moins une arête API connue visible doit s'apparier à une entité source) avant d'étiqueter une absence dans `GetVisibleEntities2` pour le composant comme candidate. Les tests simulés couvrent ce chemin ; aucune nouvelle exécution native n'a encore validé ce correctif.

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
