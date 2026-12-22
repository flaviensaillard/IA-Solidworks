# IA-Solidworks

Assistant d'aide à la revue de plans mécaniques SolidWorks (`.SLDDRW`), destiné à relire un plan avant validation par un responsable de bureau d'études.

> **État : l'extracteur natif 1.0.0 et le post-traitement des 19 dessins sont livrés dans le dépôt.** Les tests locaux COM simulés passent, mais la version 1.0.0 (notamment les nouveaux liens `IFace2.GetFeature`) n'a pas encore été exécutée sous Windows/SOLIDWORKS sur ces 19 fichiers. Les 24 cotes FIT/METRIC sont résolues à partir des CSV fournis; les règles ISO 2768-2 classe K sont traitées selon le CSV utilisateur, non vérifié indépendamment contre une copie officielle. La conformité géométrique demeure `indeterminate` sans liens fonctionnels exacts et mesures réelles. **Un rapport sans constat n'est pas une preuve que le plan est conforme.**
>
> Le BE confirme que `RD19` et `RD4` cotent le même alésage dans deux vues, tandis que `RD3`, de même valeur, est un contrôle négatif d'axe distinct. Cette vérité terrain n'est pas transformée en règle spéciale ni en identité géométrique automatique. La recherche distincte sur le lien des sources silhouette à une `IEdge` est clôturée : la calibration n'a pas validé de repère réutilisable et les classifications restent non résolues. Elle ne permet aucune conclusion sur la présence ou l'absence des pointillés cachés. Voir le [compte rendu SolidWorks](docs/VALIDATION-SOLIDWORKS-2023-SP5.md).

## Cadrage retenu pour l'extracteur final

Le périmètre demandé est désormais : fichiers natifs `.SLDDRW` avec leurs `.SLDPRT`/`.SLDASM` référencés, cible initiale SolidWorks 2023 SP5.0, profils ISO 2768-1:1989 `m` / ISO 2768-2:1989 `K` et ISO 286:2010 avec les CSV fournis et désignations FIT actuellement confirmées (`E8`, `H7`, `g6`). Les associations exactes cote/cadre → caractéristique peuvent être fournies par sidecar vérifié par le BE. L'option « le plus simple » est interprétée comme une vérification de cohérence **nominale plan–CAO**, pas la certification d'une pièce fabriquée.

Ce périmètre ne promet pas qu'un plan arbitraire, toute norme future ou toute annotation inconnue sera résolue automatiquement. Aucun rapprochement n'est deviné : si une preuve, une édition, un lien ou une donnée nécessaire manque, le résultat doit rester incomplet/indéterminé jusqu'à une résolution manuelle traçable. Un modèle CAO nominal seul ne fournit pas les écarts de fabrication nécessaires à une conformité réelle.

## Objectif

Repérer les erreurs probables d'un plan, les cotes redondantes ou surabondantes, les cotations possiblement manquantes et les incohérences de tolérances — avec des éléments de preuve liés au plan. La cible héritée confirmée est **ISO 2768-mK:1989**. Le moteur implémente le profil dimensionnel `m`, les désignations ISO 286 FIT observées (`E8`, `H7`, `g6`), la limite `swTolMIN` explicitement confirmée pour son cas exact, et la résolution des règles/applicabilités de la classe géométrique K. Il ne revendique pas de conformité géométrique sans caractéristique et mesure modèle reliées.

L'IA doit assister la revue, pas se substituer à l'approbation d'un ingénieur. Les vérifications numériques et normatives sont faites par des règles déterministes et traçables ; le modèle servira surtout à expliquer les résultats et à examiner les cas ambigus.

## Documents du projet

- [Objectif produit et périmètre](docs/OBJECTIF.md)
- [Recherche GitHub et proposition de combinaison](docs/RECHERCHE-GITHUB.md)
- [Plan de construction de l'agent](docs/PLAN-IMPLEMENTATION.md)
- [Revue de lot et application desktop Windows](docs/REVUE-DESKTOP.md)
- [Extracteur natif SolidWorks en lecture seule](tools/README.md)
- [Compte rendu de validation SolidWorks 2023 SP5.0](docs/VALIDATION-SOLIDWORKS-2023-SP5.md)

## Prototype actuel

Le cœur déterministe prend un `DrawingDigest` JSON v0.1. La commande `solidworks-review` accepte aussi le JSON d'un rapport natif de type `solidworks_drawing_attachment_diagnostic` : elle le normalise, résout les profils couverts, lance les règles et peut enregistrer le digest intermédiaire.

### Application desktop Windows et revue par lot

Une première interface de bureau Tkinter permet de choisir le dossier produit par l'extracteur, vérifier les JSON contre les SHA-256 du manifeste, examiner les constats et leurs preuves, puis exporter une revue JSON. Elle n'ouvre pas SOLIDWORKS et ne modifie aucun rapport source. Le détail de chaque dessin expose l'empreinte du rapport et la déclaration d'ouverture en lecture seule. Des exports précédents `solidworks_review_batch` sont ignorés lors du rechargement du même dossier.

Depuis PowerShell, à la racine du dépôt, lancer :

```powershell
.\tools\Launch-SolidWorksReviewDesktop.ps1
```

Le chemin `.\tools\Launch-SolidWorksReviewDesktop.ps1` est relatif au dossier courant : place-toi d’abord dans le dépôt (par exemple avec `Set-Location 'C:\chemin\vers\IA-Solidworks'`). Le workflow GitHub Actions **Build Windows desktop executable** construit un `SolidWorksReview.exe` x64 sous Windows et publie l’artefact `SolidWorksReview-windows-x64` pendant 30 jours; le binaire n’est pas committé dans le dépôt. Il n’est pas signé et Windows peut afficher un avertissement SmartScreen. Aucune validation visuelle native de l’UI Windows n’a été possible dans l’environnement Linux de développement.

Le traitement sans interface est disponible avec `solidworks-review-batch` (le manifeste placé dans le dossier est détecté automatiquement) :

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
py -3.11 -m solidworks_review.batch_cli 'C:\chemin\vers\rapports' --output 'C:\chemin\vers\revue.json'
```

La sortie doit être un nouveau fichier; un résultat existant n'est jamais remplacé. La revue par lot vérifie les empreintes du manifeste sans utiliser ses chemins locaux absolus. Un statut `partial_or_mismatched` ou une erreur d'analyse rend la commande non nulle. Le manifeste et les rapports sont laissés intacts.

L'assistant IA facultatif envoie au modèle Ollama uniquement le résumé de preuves du dessin sélectionné, au service local fixe `127.0.0.1:11434`; les proxys système et les redirections HTTP sont désactivés. L'utilisateur doit installer et démarrer Ollama séparément. Aucune requête à un modèle distant n'est intégrée. Le moteur déterministe reste la source des constats et l'IA n'est pas une autorité normative. Voir [la notice d'exécution détaillée](docs/REVUE-DESKTOP.md).

Le résolveur reconnaît la désignation de projet `ISO 2768 mK` ainsi que les formes avec tiret et édition explicite (`ISO 2768-mK:1989`). Le raccourci sans année est ramené à l'édition 1989 choisie pour ce projet. Pour les rapports natifs de ce projet, si aucune déclaration ISO exploitable n'est extraite, la configuration de projet fournit la valeur par défaut `ISO 2768 mK`; le digest la marque `standard_note_source: project_default` et précise qu'elle n'a pas été lue dans ce rapport. Une déclaration ISO explicite mais contradictoire ou ambiguë, ou une autre note qui annonce explicitement une tolérance générale, bloque ce repli. Les entrées synthétiques ne reçoivent pas ce défaut. La table linéaire de classe `m` s'applique aux dimensions linéaires, diamètres et profondeurs en mm, de 0,5 à 4000 mm, uniquement quand l'absence de tolérance individuelle et le rôle de la cote sont établis. `IDimension.DrivenState = 1` ne suffit pas, à lui seul, à qualifier une cote de référence. Pour le rôle, `IDisplayDimension.IsReferenceDim` et `IDimension.IsReference` sont conservés comme preuves indépendantes. Une valeur sémantique `false` sans marqueur positif contraire peut établir `driving`. Le motif répété et vérifié sur plusieurs PDF natifs — les deux API sémantiques à `true`, `ShowParenthesis=false` et aucune parenthèse dans le dessin — est désormais classé `driving` par règle générique; il est tracé dans `role_evidence.method: reference_consensus_with_parentheses_disabled`. Une valeur sémantique `true` avec `ShowParenthesis=true` ou des parenthèses détectées peut établir `reference`. Les fragments `GetText` vides ne prouvent pas à eux seuls l'absence de parenthèses; dans les cas hors du motif vérifié, le rôle reste `unknown`. Un désaccord entre les API, ou entre un `false` sémantique et un marqueur positif, reste `unknown`. `IDisplayDimension.ShowParenthesis` décrit la mise en forme : `false` ne suffit pas seul; la règle `driving` ci-dessus exige aussi le consensus des deux API sémantiques. L'écart est conservé dans `semantic_flags_differ_from_parenthesis_setting`. `ShowParenthesis=true` ou un marqueur textuel positif peut établir `reference` lorsque les API sémantiques sont indisponibles. Les fragments `GetText` vides, nuls ou indisponibles sont marqués `unavailable` et ne prouvent pas l'absence de parenthèses. `DrivenState` seul ne qualifie jamais une cote de référence. Une tolérance individuelle de type BASIC exclut la tolérance dimensionnelle générale, mais ne signifie pas que la cote est informative : son contrôle géométrique reste à examiner séparément. Lorsqu'une tolérance individuelle valide existe, la table générale peut être conservée comme référence de comparaison, avec `applies_to_dimension: false`; elle ne remplace pas la tolérance effective. Les rayons, chanfreins, cotes de référence et types hors périmètre ne sont pas résolus par ce module. Une cote sous 0,5 mm, au-dessus de 4000 mm, ou dont les données requises manquent reste explicitement non résolue. Les désignations ISO 286 FIT/METRIC ont un résolveur distinct, limité à `E8`, `H7` et `g6` et aux plages présentes dans les CSV fournis; il ne généralise pas à d'autres désignations ni aux valeurs d'API invalides. Seul le cas confirmé `24-019-4122.SLDDRW`, annotation `RD2`, `swTolMIN`, nominal 7 mm, reçoit la limite minimale de 7 mm; l'autre borne demeure non spécifiée et cette confirmation n'est pas généralisée.

### État de la lettre K et des cadres géométriques

La partie 2 visée pour les plans hérités est **ISO 2768-2:1989, classe K**. Le [catalogue officiel ISO](https://www.iso.org/standard/7749.html) indique que cette édition est retirée et remplacée par [ISO 22081:2021](https://www.iso.org/standard/72514.html); cela ne rend pas les deux référentiels interchangeables pour les plans existants. Les lignes K et références présentes dans les CSV fournis sont vérifiées contre leur empreinte SHA-256 et chargées avec plages, conditions et provenance. Il s'agit d'une vérification d'intégrité des données fournies, pas d'une validation indépendante du texte normatif officiel.

Les rapports natifs historiques v0.4.7 ont été exécutés sous SolidWorks, révision rapportée `31.5.0` : 19/19 terminés, zéro échec, empreintes SHA-256 concordantes; ils contiennent 377 cotes et 620 références d'entités attachées. Le post-traitement importe ces rapports antérieurs, résout 24/24 cotes FIT/METRIC et inventorie 54 cadres GTol. L'extracteur courant 1.0.0 ajoute une identité SHA-256 des sources dessin/modèle, l'état de sauvegarde du modèle, les liens API directs face attachée → `IFeature` et le statut explicite des longueurs angulaires non établies. **Ces nouveautés v1.0.0 n'ont pas encore été exécutées nativement**; l'exécution antérieure de la 0.4.7 ne les valide pas. Voir [`tools/README.md`](tools/README.md) pour lancer la cohorte des 19 dessins et [`docs/VALIDATION-SOLIDWORKS-2023-SP5.md`](docs/VALIDATION-SOLIDWORKS-2023-SP5.md) pour les résultats historiques.

La sonde v0.4.6 consigne aussi `IModelDoc2.GetUnits` dans `document_units_evidence` — les cinq valeurs de formatage et le code `swLengthUnit_e` — sans convertir les cadres GTol. L'import conserve cette preuve dans `source_report`. Le champ de longueur décrit les unités du document; il ne prouve pas l'unité associée aux chaînes numériques du XML GTol. Les valeurs et symboles restent des fragments bruts.

Le rapport d'analyse inclut `geometric_tolerance_review`: il résume les symboles, valeurs et lettres de datum bruts des XML de cadre, avec leurs localisateurs feuille/vue/annotation, et expose la couverture du parcours. Le résolveur joint à chaque cadre la règle K reconnue, le statut du lien, les conditions, unités et provenance disponibles. Son statut peut être `evaluated` pour la résolution des règles, mais `compliance_status` demeure `indeterminate`; cette résolution de table ne prouve pas que le cadre vise une caractéristique identifiée ni que la géométrie mesurée est dans la tolérance. Le sidecar `--feature-link-input` accepte des associations exactes, confirmées par le BE, entre cotes/cadres GTol et caractéristiques, en les rattachant à un localisateur natif précis et au modèle/configuration. Il ne remplace pas une mesure géométrique et ne déclare pas une caractéristique conforme. Les règles de circularité, coaxialité, battement circulaire/total, rondeur et parallélisme conservent les entrées supplémentaires requises ou l'indirection explicite dans les données de règle.

Sur les 19 rapports d'audit fournis, l'analyse retrouve 54 cadres GTol : position 42, symétrie 5, angularité 4, circularité 1, perpendicularité 1 et parallélisme 1. Sept cadres ont un symbole relié à une règle K, un est un candidat lexical pour la règle de rondeur et 46 symboles reconnus ne possèdent pas de règle K applicable dans les données fournies. Ce dernier nombre indique une couverture de règle absente, pas une non-conformité. Ces rapports antérieurs ne portent pas la lecture `GetUnits`; l'unité documentaire et celle des valeurs GTol restent non établies. Aucun verdict géométrique n'est tiré de ce lot.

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

Les valeurs d'ISO 2768-1:1989 classe `m`, normalisées à partir des deux sources secondaires choisies par l'utilisateur, concordent mais **n'ont pas été vérifiées contre un exemplaire officiel du texte ISO**. Les tables ISO 286 et ISO 2768-2 classe K sont des CSV fournis, conservés avec empreintes SHA-256 et provenance; elles ne sont pas non plus vérifiées indépendamment contre le texte officiel. Aucun texte intégral de norme n'est embarqué. L'import reste conservateur : il ne transforme pas les empreintes d'entités attachées en identité de caractéristique physique et ne reconstruit pas le texte complet à partir des fragments. Une validation native SOLIDWORKS 2023 SP5 confrontée à l'affichage a confirmé les écarts signés pour un cas bilatéral et la lecture du maximum positif pour un cas symétrique. Pour `swTolSYMMETRIC` (code 4), l'import reflète ce maximum en borne basse uniquement si `GetMaxValue2` est valide (code 0) et `GetMinValue2` renvoie le statut invalide attendu (code 1) ; la méthode de normalisation est conservée dans le digest. Les autres types requièrent deux bornes valides et leur sémantique n'est pas extrapolée à partir de ces deux cas. L'alias FIT/METRIC reste visible dans la preuve API brute; un intervalle n'est résolu que pour une désignation unique et un getter trou/arbre identifié parmi `E8`, `H7` et `g6` dans les plages fournies.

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

La sonde v0.4.7 a été exécutée nativement sur le lot des 19 plans; l'extracteur courant 1.0.0 ajoute désormais les identités de contenu, les liens directs aux features retournés par l'API et les statuts d'incertitude des côtés courts angulaires, mais reste à valider sous Windows/SOLIDWORKS. Aucun côté court n'est calculé à partir de la seule valeur angulaire. Le rapport v2 historique a `standard_note: null` et ne valide pas à lui seul la détection positive du profil. L'API ne fournit pas nécessairement le texte d'affichage complet; les fragments ne seront pas assemblés en texte supposé. Un assistant local Ollama est disponible en option pour expliquer les constats déterministes; aucun modèle distant ni changement automatique du dessin n'est activé.

## Principes

- Lire les informations structurées avec l'API SolidWorks autant que possible, plutôt que de déduire les cotes depuis une image ou un PDF.
- Fonctionner en lecture seule par défaut ; ne jamais modifier ou enregistrer le dessin lors d'une revue.
- Afficher la preuve, la référence normative et le niveau d'incertitude pour chaque constat ; dire « à vérifier » lorsque les données ne suffisent pas.
- Privilégier l'exécution locale via Ollama ; tout envoi à un modèle distant devra être explicite.
- Valider chaque règle contre une édition identifiée de la norme et des cas de test avant de la présenter comme un contrôle fiable.

## Assistant IA local optionnel

L'interface peut appeler le modèle indiqué par l'utilisateur, avec `qwen2.5:3b` comme valeur par défaut, via Ollama sur la boucle locale uniquement. Le module contourne les proxys système et refuse les redirections; aucune intégration distante n'est fournie. Le texte de cote et les autres chaînes du JSON sont traités comme des données non fiables dans le prompt.

L'assistant reçoit un résumé borné du dessin sélectionné et peut expliquer les constats existants. Il ne crée pas de résultat déterministe, n'établit pas de conformité, ne tranche pas une cote manquante ou une redondance fonctionnelle et ne modifie jamais le CAD. La revue humaine reste nécessaire.
