# IA-Solidworks

Assistant d'aide à la revue de plans mécaniques SolidWorks (`.SLDDRW`), destiné à relire un plan avant validation par un responsable de bureau d'études.

> **État : première chaîne de données réelle en place, revue encore partielle.** Le moteur Python analyse des `DrawingDigest` JSON synthétiques et peut importer un rapport natif JSON pris en charge par la sonde SolidWorks. Sur le rapport v4 archivé (produit avant l'ajout de la lecture des notes et tolérances), 31 dimensions sont importées; 30 ont des entités attachées retournées et une a un retour `None`. Une exécution native récente sous SOLIDWORKS 2023 SP5 a confirmé la lecture de notes et deux cas d'affichage de tolérance individuelle (`swTolBILAT` et `swTolSYMMETRIC`), sans valider tous les types. Le code conserve les notes brutes; il ne résout ni les profils généraux ni les tables ISO, et aucune identité physique exacte ou chaîne d'affichage complète n'est déduite. **Un rapport sans constat n'est donc pas une preuve que le plan est conforme.**
>
> Le BE confirme que `RD19` et `RD4` cotent le même alésage dans deux vues, tandis que `RD3`, de même valeur, est un contrôle négatif d'axe distinct. Cette vérité terrain n'est pas transformée en règle spéciale ni en identité géométrique automatique. La recherche distincte sur le lien des sources silhouette à une `IEdge` est clôturée : la calibration n'a pas validé de repère réutilisable et les classifications restent non résolues. Elle ne permet aucune conclusion sur la présence ou l'absence des pointillés cachés. Voir le [compte rendu SolidWorks](docs/VALIDATION-SOLIDWORKS-2023-SP5.md).

## Objectif

Repérer les erreurs probables d'un plan, les cotes redondantes ou surabondantes, les cotations possiblement manquantes et les incohérences de tolérances — avec des éléments de preuve liés au plan. La cible initiale est **ISO 2768-mK, édition 1989** (partie 1, classe `m`, et partie 2, classe `K`), édition confirmée par l'utilisateur. Les sources autorisées pour valider les tables et les règles internes applicables restent à préciser.

L'IA doit assister la revue, pas se substituer à l'approbation d'un ingénieur. Les vérifications numériques et normatives seront faites par des règles déterministes et traçables ; le modèle servira surtout à expliquer les résultats et à examiner les cas ambigus.

## Documents du projet

- [Objectif produit et périmètre](docs/OBJECTIF.md)
- [Recherche GitHub et proposition de combinaison](docs/RECHERCHE-GITHUB.md)
- [Plan de construction de l'agent](docs/PLAN-IMPLEMENTATION.md)
- [Sonde SolidWorks en lecture seule](tools/README.md)
- [Compte rendu de validation SolidWorks 2023 SP5.0](docs/VALIDATION-SOLIDWORKS-2023-SP5.md)

## Prototype actuel

Le cœur déterministe prend un `DrawingDigest` JSON v0.1. La commande `solidworks-review` accepte aussi le JSON d'un rapport natif de type `solidworks_drawing_attachment_diagnostic` : elle le normalise, lance les règles et peut enregistrer le digest intermédiaire.

L'import est volontairement conservateur : il ne transforme pas les empreintes d'entités attachées en identité de caractéristique physique et ne reconstruit pas le texte complet à partir des fragments. Une validation native SOLIDWORKS 2023 SP5 confrontée à l'affichage a confirmé les écarts signés pour un cas bilatéral et la lecture du maximum positif pour un cas symétrique. Pour `swTolSYMMETRIC` (code 4), l'import reflète ce maximum en borne basse uniquement si `GetMaxValue2` est valide (code 0) et `GetMinValue2` renvoie le statut invalide attendu (code 1) ; la méthode de normalisation est conservée dans le digest. Les autres types requièrent deux bornes valides et leur sémantique n'est pas extrapolée à partir de ces deux cas ; l'ambiguïté de l'alias FIT/METRIC reste visible. Les notes restent brutes, sans interprétation normative, et aucune tolérance générale n'est calculée. Les avertissements et la couverture incomplète paraissent dans le rapport. Les règles de redondance ne s'exécutent que si un digest fournit une référence physique marquée exacte.

L'exemple `examples/digest-synthetic.json` est **entièrement synthétique** : les valeurs normatives qui y figurent servent aux tests et ne constituent pas un référentiel ISO validé.

Pour exécuter les tests et l'exemple depuis le dépôt :

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m solidworks_review examples/digest-synthetic.json
```

Pour importer le rapport natif v4 archivé, enregistrer le digest normalisé et le rapport d'analyse :

```sh
PYTHONPATH=src python3 -m solidworks_review \
  reports/solidworks-probe-24-019-5298-2026-12-20-v4-line-sources-extended.json \
  --digest-output /tmp/drawing-digest.json \
  --output /tmp/drawing-review.json
```

Le JSON source n'est jamais modifié; pour l'import natif, le programme exige que le rapport indique `read_only: true`, et les chemins de sortie ne peuvent pas remplacer l'entrée. Sous PowerShell, définir d'abord `$env:PYTHONPATH = 'src'`.

La prochaine étape du MVP est d'exécuter la sonde mise à jour sous SOLIDWORKS 2023 SP5 et de vérifier les notes, les statuts et la sémantique des bornes de tolérance individuelle; il faudra ensuite identifier une source autorisée pour les profils généraux et les tables ISO 2768-mK:1989. L'API ne fournit pas nécessairement le texte d'affichage complet; les fragments ne seront pas assemblés en texte supposé. Aucun modèle IA ni changement automatique du dessin n'est activé.

## Principes

- Lire les informations structurées avec l'API SolidWorks autant que possible, plutôt que de déduire les cotes depuis une image ou un PDF.
- Fonctionner en lecture seule par défaut ; ne jamais modifier ou enregistrer le dessin lors d'une revue.
- Afficher la preuve, la référence normative et le niveau d'incertitude pour chaque constat ; dire « à vérifier » lorsque les données ne suffisent pas.
- Privilégier l'exécution locale via Ollama ; tout envoi à un modèle distant devra être explicite.
- Valider chaque règle contre une édition identifiée de la norme et des cas de test avant de la présenter comme un contrôle fiable.

## Modèles envisagés

- Qwen 2.5 3B via Ollama, en local.
- Gemini 3.5 Flash Lite, en option distante selon la confidentialité souhaitée.

Ces modèles ne seront pas considérés comme la source de vérité des normes : ils recevront des données extraites et des règles vérifiées, et ne calculeront pas seuls les tolérances.
