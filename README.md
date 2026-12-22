# IA-Solidworks

Assistant d'aide à la revue de plans mécaniques SolidWorks (`.SLDDRW`), destiné à relire un plan avant validation par un responsable de bureau d'études.

> **État : résolveur ISO 2768-1:1989 classe m ajouté, revue encore partielle; classe K non calculée.** Le moteur Python analyse des `DrawingDigest` JSON synthétiques et peut importer un rapport natif JSON pris en charge par la sonde SolidWorks. Le rapport v4 archivé (produit avant l'ajout de la lecture des notes et tolérances) contient 31 dimensions, mais aucune note ni preuve de tolérance individuelle; il ne démontre donc pas une application positive du nouveau profil. Une validation native SOLIDWORKS 2023 SP5 a confirmé la lecture de notes et deux cas de tolérance individuelle (`swTolBILAT` et `swTolSYMMETRIC`), sans valider tous les types. L'analyse expose maintenant l'inventaire brut des cadres GTol et marque explicitement la classe K `not_evaluated`. **Un rapport sans constat n'est pas une preuve que le plan est conforme.**
>
> Le BE confirme que `RD19` et `RD4` cotent le même alésage dans deux vues, tandis que `RD3`, de même valeur, est un contrôle négatif d'axe distinct. Cette vérité terrain n'est pas transformée en règle spéciale ni en identité géométrique automatique. La recherche distincte sur le lien des sources silhouette à une `IEdge` est clôturée : la calibration n'a pas validé de repère réutilisable et les classifications restent non résolues. Elle ne permet aucune conclusion sur la présence ou l'absence des pointillés cachés. Voir le [compte rendu SolidWorks](docs/VALIDATION-SOLIDWORKS-2023-SP5.md).

## Objectif

Repérer les erreurs probables d'un plan, les cotes redondantes ou surabondantes, les cotations possiblement manquantes et les incohérences de tolérances — avec des éléments de preuve liés au plan. La cible héritée confirmée est **ISO 2768-mK:1989**. Le résolveur numérique implémente la partie 1, classe dimensionnelle `m`; pour la partie 2, classe géométrique `K`, seul un inventaire de preuves brutes est produit, sans résolution de table ni verdict.

L'IA doit assister la revue, pas se substituer à l'approbation d'un ingénieur. Les vérifications numériques et normatives sont faites par des règles déterministes et traçables ; le modèle servira surtout à expliquer les résultats et à examiner les cas ambigus.

## Documents du projet

- [Objectif produit et périmètre](docs/OBJECTIF.md)
- [Recherche GitHub et proposition de combinaison](docs/RECHERCHE-GITHUB.md)
- [Plan de construction de l'agent](docs/PLAN-IMPLEMENTATION.md)
- [Sonde SolidWorks en lecture seule](tools/README.md)
- [Compte rendu de validation SolidWorks 2023 SP5.0](docs/VALIDATION-SOLIDWORKS-2023-SP5.md)

## Prototype actuel

Le cœur déterministe prend un `DrawingDigest` JSON v0.1. La commande `solidworks-review` accepte aussi le JSON d'un rapport natif de type `solidworks_drawing_attachment_diagnostic` : elle le normalise, résout les profils couverts, lance les règles et peut enregistrer le digest intermédiaire.

Le résolveur reconnaît la désignation de projet `ISO 2768 mK` ainsi que les formes avec tiret et édition explicite (`ISO 2768-mK:1989`). Le raccourci sans année est ramené à l'édition 1989 choisie pour ce projet. Pour les rapports natifs de ce projet, si aucune déclaration ISO exploitable n'est extraite, la configuration de projet fournit la valeur par défaut `ISO 2768 mK`; le digest la marque `standard_note_source: project_default` et précise qu'elle n'a pas été lue dans ce rapport. Une déclaration ISO explicite mais contradictoire ou ambiguë, ou une autre note qui annonce explicitement une tolérance générale, bloque ce repli. Les entrées synthétiques ne reçoivent pas ce défaut. La table linéaire de classe `m` s'applique aux dimensions linéaires, diamètres et profondeurs en mm, de 0,5 à 4000 mm, uniquement quand l'absence de tolérance individuelle et le rôle de la cote sont établis. `IDimension.DrivenState = 1` ne suffit pas, à lui seul, à qualifier une cote de référence. Pour le rôle, `IDisplayDimension.IsReferenceDim` et `IDimension.IsReference` sont conservés comme preuves indépendantes. Une valeur sémantique `false` sans marqueur positif contraire peut établir `driving`. Le motif répété et vérifié sur plusieurs PDF natifs — les deux API sémantiques à `true`, `ShowParenthesis=false` et aucune parenthèse dans le dessin — est désormais classé `driving` par règle générique; il est tracé dans `role_evidence.method: reference_consensus_with_parentheses_disabled`. Une valeur sémantique `true` avec `ShowParenthesis=true` ou des parenthèses détectées peut établir `reference`. Les fragments `GetText` vides ne prouvent pas à eux seuls l'absence de parenthèses; dans les cas hors du motif vérifié, le rôle reste `unknown`. Un désaccord entre les API, ou entre un `false` sémantique et un marqueur positif, reste `unknown`. `IDisplayDimension.ShowParenthesis` décrit la mise en forme : `false` ne suffit pas seul; la règle `driving` ci-dessus exige aussi le consensus des deux API sémantiques. L'écart est conservé dans `semantic_flags_differ_from_parenthesis_setting`. `ShowParenthesis=true` ou un marqueur textuel positif peut établir `reference` lorsque les API sémantiques sont indisponibles. Les fragments `GetText` vides, nuls ou indisponibles sont marqués `unavailable` et ne prouvent pas l'absence de parenthèses. `DrivenState` seul ne qualifie jamais une cote de référence. Une tolérance individuelle de type BASIC exclut la tolérance dimensionnelle générale, mais ne signifie pas que la cote est informative : son contrôle géométrique reste à examiner séparément. Lorsqu'une tolérance individuelle valide existe, la table générale peut être conservée comme référence de comparaison, avec `applies_to_dimension: false`; elle ne remplace pas la tolérance effective. Les rayons, chanfreins, cotes de référence, types hors périmètre et la classe géométrique `K` ne sont pas résolus par ce module. Une cote sous 0,5 mm, au-dessus de 4000 mm, ou dont les données requises manquent reste explicitement non résolue.

### État de la lettre K et des cadres géométriques

La partie 2 visée pour les plans hérités est **ISO 2768-2:1989, classe K**. Le [catalogue officiel ISO](https://www.iso.org/standard/7749.html) indique que cette édition est retirée et remplacée par [ISO 22081:2021](https://www.iso.org/standard/72514.html); cela ne rend pas les deux référentiels interchangeables pour les plans existants. Le texte normatif des tables de 1989 n'a pas été vérifié : aucune valeur K provisoire issue des sources secondaires n'est donc encodée comme règle.

La sonde v0.4.7 ajoute les noms documentés des types d'entités attachées (`swSelSKETCHSEGS`, `swSelEXTSKETCHSEGS`, `swSelCTHREADS`, `swSelCENTERLINES`) et lit les désignations textuelles `GetHoleFitValue`/`GetShaftFitValue` pour les tolérances FIT/METRIC. Ces chaînes restent brutes : elles ne fournissent pas de limites numériques, et les bornes API invalides ne sont pas normalisées. Une entité nulle de type `swSelNOTHING` reste ambiguë entre référence détachée et type non pris en charge. La v0.4.7 a depuis été exécutée nativement sur le lot ciblé de 19 plans sous SolidWorks, révision rapportée `31.5.0` : le manifeste compte 19/19 rapports terminés, zéro échec, et les empreintes SHA-256 des 19 rapports concordent. Les 19 rapports contiennent 377 cotes et 620 références d'entités attachées. L'import et la validation des 19 digests réussissent sans erreur. Cette exécution valide la collecte native et les retours API observés, pas l'interprétation normative : l'analyse K reste `not_evaluated`/`not_assessed` faute de texte ISO officiel vérifié, d'applicabilité établie et de priorité des tolérances individuelles implémentée. Voir [`docs/VALIDATION-SOLIDWORKS-2023-SP5.md`](docs/VALIDATION-SOLIDWORKS-2023-SP5.md) pour les comptages et réserves.

La sonde v0.4.6 consigne aussi `IModelDoc2.GetUnits` dans `document_units_evidence` — les cinq valeurs de formatage et le code `swLengthUnit_e` — sans convertir les cadres GTol. L'import conserve cette preuve dans `source_report`. Le champ de longueur décrit les unités du document; il ne prouve pas l'unité associée aux chaînes numériques du XML GTol. Les valeurs et symboles restent des fragments bruts.

Le rapport d'analyse inclut `geometric_tolerance_review`: il résume les symboles, valeurs et lettres de datum bruts des XML de cadre, avec leurs localisateurs feuille/vue/annotation, et expose la couverture du parcours. Son `status` reste `not_evaluated`, son `normative_table_status` signale l'absence de vérification normative et `compliance_status` vaut `not_assessed`. Il ne compare pas un cadre individuel à K, ne remplace pas une tolérance individuelle et ne déclare pas qu'une caractéristique non cotée est conforme. L'application d'une tolérance générale nécessite au minimum le type de caractéristique, ses dimensions de référence et la confirmation qu'aucune indication individuelle ne gouverne la caractéristique. La résolution chiffrée attend donc un texte ISO officiel vérifié et des preuves géométriques suffisantes, avec règles et tests séparés.

Sur les 19 rapports d'audit fournis, cet inventaire a retrouvé 54 cadres GTol et 54 XML analysables : position 42, symétrie 5, angularité 4, circularité 1, perpendicularité 1 et parallélisme 1. Ces fichiers antérieurs ne portent pas la nouvelle lecture `GetUnits`; l'unité documentaire et l'unité des valeurs GTol restent donc non établies dans ce lot. Aucun seuil K ni verdict n'en est tiré.

Le statut `no_title_block` indique que `ISheet.TitleBlock` a retourné `None`; il ne prouve pas l'absence d'une note visible au cartouche. Pour les rapports natifs de ce projet, le défaut `ISO 2768 mK` s'applique quand aucune déclaration ISO exploitable n'est extraite; le digest marque `standard_note_source: project_default` et conserve sa provenance, sans le présenter comme une lecture API. Le sidecar ci-dessous n'est donc pas nécessaire dans le flux normal du projet; il reste disponible pour fournir une provenance explicite, travailler hors de ce projet ou documenter une exception confirmée.

```json
{
  "schema_version": "0.1.0",
  "standard_note": "ISO 2768 mK",
  "source": "Mention confirmée au cartouche; API SolidWorks: no_title_block"
}
```

Passer ce sidecar avec `--standard-note-input`. Le rapport marque alors la note comme `provided`, conserve sa provenance et distingue cette information d'une note lue par l'API.

Quand l'interprétation de mesure visible sur le plan contredit les codes/types bruts de l'API, la correction doit être explicite et traçable, jamais déduite du nom de la cote. Le sidecar [`schemas/provided-dimension-interpretations-0.1.schema.json`](schemas/provided-dimension-interpretations-0.1.schema.json) exige le nom du dessin et applique les corrections par `annotation_id` exact; l'exemple [`examples/24-019-5298-dimension-interpretations.json`](examples/24-019-5298-dimension-interpretations.json) ne s'applique qu'à `24-019-5298-copie.SLDDRW` et corrige `Feuille1/Vue de mise en plan3/RD2` en cote linéaire de 135 mm, confirmée par l'utilisateur à partir du PDF. L'import conserve séparément l'interprétation initiale (`135 deg` d'après `system_value=2.356… rad` et `model_dimension_type_code=1`), les codes bruts, la valeur fournie et sa provenance. Ce sidecar ne change ni le rôle ni les preuves de tolérance; le rôle reste calculé par la règle générale. Pour le motif API validé `IsReferenceDim=true`, `IsReference=true`, `ShowParenthesis=false`, il est classé `driving` et l'écart entre signaux reste consigné dans `role_evidence`.

Une interprétation visuelle de rôle n'est autorisée que séparément, explicitement et pour le dessin nommé : contrat [`schemas/provided-dimension-roles-0.1.schema.json`](schemas/provided-dimension-roles-0.1.schema.json), option `--dimension-role-input`. Elle ne s'applique que par `annotation_id` exact aux rôles extraits `unknown`, enregistre sa provenance dans `role_interpretation_evidence` et conserve intégralement les preuves API dans `role_evidence`. L'exemple [`examples/24-019-5233-dimension-roles.json`](examples/24-019-5233-dimension-roles.json) applique seulement à `24-019-5233.slddrw` l'interprétation visuelle autorisée depuis le PDF joint; ce n'est ni une règle globale ni une modification du fichier SolidWorks.

Pour les angles, la table est choisie selon la **longueur explicitement fournie du côté le plus court**, jamais selon la seule valeur de l'angle. La sonde actuelle n'a pas de voie d'extraction native démontrée et validée pour cette longueur; la déduire des entités attachées ou de l'angle serait incertain. La voie recommandée est un sidecar JSON indépendant, dont le contrat est [`schemas/angular-shorter-side-input-0.1.schema.json`](schemas/angular-shorter-side-input-0.1.schema.json) :

```json
{
  "schema_version": "0.1.0",
  "angular_shorter_side_lengths": [
    {
      "annotation_id": "ID_EXISTANT_DE_LA_COTE",
      "value": 40.0,
      "unit": "mm",
      "source": "mesure vérifiée sur feuille 1, vue A"
    }
  ]
}
```

Remplacer `ID_EXISTANT_DE_LA_COTE` par l'`annotation_id` exact du rapport natif. La provenance non vide est nécessaire à la résolution; si elle manque, l'import continue et laisse l'angle non résolu. La valeur et sa provenance sont conservées dans le digest et le rapport; le programme ne vérifie pas l'exactitude de la mesure ni du texte de provenance, qui restent à confirmer par le BE. La commande accepte ce fichier par `--angular-shorter-side-lengths`; les entrées sont rattachées par identifiant, sans modifier le rapport natif ni le sidecar. Une tolérance individuelle ou une lecture API inconnue bloque aussi la substitution par une tolérance générale.

Les valeurs tabulaires du résolveur sont des données numériques normalisées et les deux pages secondaires sélectionnées par l'utilisateur concordent; elles **n'ont pas été vérifiées contre un exemplaire officiel du texte ISO**. Aucun texte intégral de norme n'est embarqué. L'import reste conservateur : il ne transforme pas les empreintes d'entités attachées en identité de caractéristique physique et ne reconstruit pas le texte complet à partir des fragments. Une validation native SOLIDWORKS 2023 SP5 confrontée à l'affichage a confirmé les écarts signés pour un cas bilatéral et la lecture du maximum positif pour un cas symétrique. Pour `swTolSYMMETRIC` (code 4), l'import reflète ce maximum en borne basse uniquement si `GetMaxValue2` est valide (code 0) et `GetMinValue2` renvoie le statut invalide attendu (code 1) ; la méthode de normalisation est conservée dans le digest. Les autres types requièrent deux bornes valides et leur sémantique n'est pas extrapolée à partir de ces deux cas ; l'ambiguïté de l'alias FIT/METRIC reste visible.

L'exemple `examples/digest-synthetic.json` est **entièrement synthétique** : les valeurs et références qu'il contient servent de fixture et ne constituent pas une validation officielle de la norme.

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

Pour ajouter des longueurs angulaires explicitement vérifiées sans modifier le rapport natif :

```sh
PYTHONPATH=src python3 -m solidworks_review /chemin/vers/solidworks-probe.json \
  --standard-note-input /chemin/vers/provided-standard-note.json \
  --dimension-interpretation-input /chemin/vers/provided-dimension-interpretations.json \
  --dimension-role-input /chemin/vers/provided-dimension-roles.json \
  --angular-shorter-side-lengths /chemin/vers/angular-side-lengths.json \
  --digest-output /tmp/drawing-digest.json \
  --output /tmp/drawing-review.json
```

Le JSON source et le sidecar ne sont jamais modifiés; pour l'import natif, le programme exige que le rapport indique `read_only: true`, et les chemins de sortie ne peuvent pas remplacer l'entrée ni le sidecar. Sous PowerShell, définir d'abord `$env:PYTHONPATH = 'src'`.

La prochaine validation utile est une exécution SolidWorks récente avec la note générale et les preuves des types de tolérance individuels, puis un cas angulaire fournissant la longueur du côté le plus court. Le rapport v2 mentionné pendant le développement a `standard_note: null`, donc il ne valide pas la détection positive du profil. L'API ne fournit pas nécessairement le texte d'affichage complet; les fragments ne seront pas assemblés en texte supposé. Aucun modèle IA ni changement automatique du dessin n'est activé.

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
