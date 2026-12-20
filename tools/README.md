# Sonde SolidWorks en lecture seule

`solidworks_probe.py` est une **sonde de faisabilité**, pas encore l'extracteur de production. Elle parcourt les feuilles et les cotes d'un `.SLDDRW`, consigne les entités attachées et compare les références persistantes des faces cylindriques adjacentes aux arêtes de cote. Une option facultative capture aussi les polylignes projetées des vues pour examiner les traits cachés.

## Prérequis

- Windows avec SOLIDWORKS **2023** installé ; la sonde cible la bibliothèque de types COM 31.0.
- Python 64 bits compatible avec l'installation SolidWorks.
- `pywin32` dans cet environnement Python.

Installation de la dépendance, si nécessaire :

```powershell
py -3.11 -m pip install pywin32
```

Exécution standard dans PowerShell :

```powershell
py -3.11 tools\solidworks_probe.py "C:\chemin\vers\plan.SLDDRW" --out "$env:TEMP\solidworks-probe.json"
```

Pour extraire également les polylignes projetées et les styles de lignes de chaque vue modèle :

```powershell
py -3.11 tools\solidworks_probe.py "C:\chemin\vers\plan.SLDDRW" --include-view-lines --out "$env:TEMP\solidworks-probe-lines.json"
```

La sonde convertit explicitement les objets COM `IUnknown` en `IDispatch` avant d'appeler les interfaces typées SolidWorks. Si une ancienne copie renvoie `AttributeError: 'PyIUnknown' object has no attribute 'InvokeTypes'`, mettez à jour le dépôt sur la branche de travail et relancez la commande.

Le fichier d'entrée est un paramètre ; aucun nom de pièce, de cote, de fonction ou de vue n'est intégré aux règles.

## Garanties et limites

- La sonde ne possède aucune fonction de modification, de recalcul forcé ou d'enregistrement. Si elle ouvre le plan, elle demande à SolidWorks de l'ouvrir silencieusement en lecture seule, puis ferme uniquement ce document qu'elle a ouvert. Si le plan était déjà ouvert, elle le réutilise et le laisse ouvert.
- Elle rapporte les textes affichés par fragments, les noms de dimensions SolidWorks, la valeur système (mètres pour les longueurs, radians pour les angles), la vue et la position, les types d'entités attachées, ainsi que les faces adjacentes cylindriques et leurs paramètres.
- `--include-view-lines` appelle plusieurs API de lecture sans changer le mode d'affichage : `IView.GetPolylines7` pour la géométrie projetée, le **getter seulement** de `IView.HiddenEdges`, `GetCenterLines` et `GetCenterMarks` avec `IAnnotation.GetDisplayData`/`IDisplayData.GetLineAtIndex3` pour les axes/repères annotés, puis `GetLines4`/`GetArcs4` pour les éléments esquissés par l'utilisateur dans la vue. Ces sources restent dans des champs JSON distincts. Pour les polylignes, les champs de style/font sont résolus par l'API documentée (`GetLineFontName` pour `LineStyle` autre que `-1`; `GetLineFontName2` avec `LineFont` quand `LineStyle == -1`), sans assimiler `LineStyle` à `swLineStyles_e`. Les lignes et arcs esquissés donnent les codes et noms reconnus de `swLineStyles_e`/`swLineWeights_e`, la couleur, le calque et les coordonnées de vue ; la couleur par défaut `0`/`-1` n'est pas devinée. Cette extraction peut augmenter la taille du JSON.
- `GetPolylines7` décrit la géométrie projetée exposée dans le mode courant et ne renvoie pas les segments d'esquisse ajoutés à la vue ; il peut aussi ne renvoyer aucune donnée pour certains modes (notamment Shaded, Shaded with Edges, Draft Quality ou Fast HLR/HLV). La documentation signale qu'après modification des pièces/assemblages, les polylignes peuvent être limitées à la zone visible au moment où le dessin a été ouvert. La sonde ne passe pas une vue en mode « hidden lines visible » et ne force pas `ViewZoomtofit2`. `IView.HiddenEdges` est une autre API : son tableau est rapporté séparément, et son absence ne permet pas de conclure à l'absence d'arêtes cachées dessinées en HLR/HLV. Aucune de ces lectures, prise seule, ne classe définitivement un trait graphique ni ne prouve l'identité d'une caractéristique physique.
- Les comparaisons utilisent `IModelDocExtension.IsSamePersistentID` et sont limitées au même modèle référencé et à la même configuration. L'empreinte SHA-256 des octets d'une référence n'est qu'une trace de cette lecture, **pas une clé d'identité**.
- `same_persistent_face` signifie que SOLIDWORKS reconnaît la même face cylindrique persistante attachée aux deux cotes. Un ingénieur doit encore vérifier que cette face correspond bien à la caractéristique fonctionnelle concernée. À l'inverse, `different_persistent_faces` ne prouve pas que deux cotes concernent des caractéristiques distinctes : une caractéristique peut comporter plusieurs faces.
- Une entité absente, une silhouette, un modèle/configuration indisponible ou une comparaison non prise en charge reste non résolue. La sonde n'utilise pas une valeur répétée pour conclure à un doublon.
- Le JSON local peut contenir des noms de cotes, de configuration et des mesures de CAO. Ne pas le publier ni le transmettre à un service distant sans autorisation.

Les tests unitaires sur objets COM simulés couvrent notamment les retours `PyIUnknown`, la conversion en interfaces typées, l'accès aux entités, les erreurs d'API, l'extraction optionnelle des polylignes, de `HiddenEdges` en lecture seule, des annotations d'axe/repère et des lignes/arcs d'esquisse. Ils vérifient que ces catégories restent séparées et couvrent aussi les cas `face partagée malgré des valeurs différentes`, `faces distinctes de même rayon`, `comparaison non prise en charge`, `configuration différente ou absente`, `face non cylindrique` et `référence manquante`. Ils **ne remplacent pas** une exécution avec SOLIDWORKS 2023 SP5.0.

Trois exécutions réelles ont été faites sur le plan fourni. La première, avant correction, n'a extrait aucune entité et n'était pas concluante. Après typage explicite des interfaces COM, la seconde a parcouru 31 dimensions : 30 ont des entités retournées, 10 candidats cylindriques ont été décrits et 44 comparaisons ont toutes retourné `different_persistent_faces`. Aucune face persistante commune n'est confirmée. Le BE confirme néanmoins que `RD19` et `RD4` désignent le même alésage en deux vues ; les axes cylindriques extraits coïncident à la précision consignée. `RD3`, de même valeur, a un axe distinct et ne doit pas être fusionnée sur la valeur seule. La troisième exécution, avec `--include-view-lines`, a renvoyé 98 polylignes sur cinq vues, toutes de style/police `Visible` ; aucun trait pointillé ou nom de police `Hidden` n'apparaît. Les cercles projetés associés aux axes de `RD19`/`RD4` concordent avec leurs projections attendues, sans fournir à eux seuls une preuve d'identité. Cette troisième sonde a réutilisé un dessin déjà ouvert (`opened_by_probe: false`) ; `read_only: true` décrit le comportement de la sonde, mais le rapport ne dit pas que celle-ci a ouvert le document en lecture seule. La légende confirmée distingue les axes bleus des arêtes cachées pointillées noires. Le code étend maintenant la sonde pour capturer ces catégories par des getters/méthodes dédiés, sans écrire dans `HiddenEdges`, mais aucun rapport SolidWorks natif issu de cette nouvelle version n'est encore disponible. Un retour `None`, des silhouettes et certains types d'entité restent non résolus. Les empreintes SHA-256 des références du JSON ne sont pas discriminantes ; ne pas les utiliser comme preuve. Le compte rendu et les trois JSON antérieurs sont dans [`docs/VALIDATION-SOLIDWORKS-2023-SP5.md`](../docs/VALIDATION-SOLIDWORKS-2023-SP5.md) et `reports/`.

Depuis la racine du dépôt, les tests sont lancés avec :

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
