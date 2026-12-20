# IA-Solidworks

Assistant d'aide à la revue de plans mécaniques SolidWorks (`.SLDDRW`), destiné à relire un plan avant validation par un responsable de bureau d'études.

> **État : prototype du moteur d'analyse.** Le noyau Python vérifie des digest JSON synthétiques. Sous SolidWorks 2023 SP5.0, la sonde en lecture seule a extrait 31 dimensions, 30 attachements et 10 faces cylindriques. Le BE confirme que `RD19` et `RD4` cotent le même alésage dans deux vues et constituent la redondance recherchée ; leurs axes extraits concordent même si leurs faces persistantes diffèrent. `RD3` est un cas négatif de même diamètre mais d'axe distinct. La légende du plan distingue les axes (traits mixtes fins bleus) des arêtes cachées (pointillés noirs fins). Le rapport v4 étendu renvoie cinq annotations `ICenterLine`, mais `IView.HiddenEdges` retourne `None` dans les cinq vues et les 98 polylignes restent `Visible` ; cela ne prouve pas l'absence de pointillés noirs. Les lignes/arcs d'esquisse de vue sont vides via les getters testés. Un mode exploratoire ciblé `--view-edge-visibility-only` compare maintenant les polylignes aux entités retournées comme visibles en HLV ; ses résultats seraient seulement des candidates et le mode n'a pas encore été exécuté nativement. Il ne récupère pas d'arêtes cachées confirmées. Voir [le compte rendu](docs/VALIDATION-SOLIDWORKS-2023-SP5.md) et le rapport v4 archivé.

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
