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

Pour la comparaison exploratoire ciblée des arêtes de vue, sans extraire de dimensions ni les autres catégories de lignes :

```powershell
py -3.11 tools\solidworks_probe.py "C:\chemin\vers\plan.SLDDRW" --view-edge-visibility-only --out "$env:TEMP\solidworks-hlv-edge-candidates.json"
```

Cette dernière commande compare uniquement en HLV les entités sources de `GetPolylines7` aux arêtes de `GetVisibleEntities2`. Elle produit des candidates non retournées comme visibles, **pas** une extraction confirmée des arêtes cachées rendues. N'exécutez pas la commande générale v4 à la place pour cette vérification.

La sonde convertit explicitement les objets COM `IUnknown` en `IDispatch` avant d'appeler les interfaces typées SolidWorks. Si une ancienne copie renvoie `AttributeError: 'PyIUnknown' object has no attribute 'InvokeTypes'`, mettez à jour le dépôt sur la branche de travail et relancez la commande.

Le fichier d'entrée est un paramètre ; aucun nom de pièce, de cote, de fonction ou de vue n'est intégré aux règles.

## Garanties et limites

- La sonde ne possède aucune fonction de modification, de recalcul forcé ou d'enregistrement. Si elle ouvre le plan, elle demande à SolidWorks de l'ouvrir silencieusement en lecture seule, puis ferme uniquement ce document qu'elle a ouvert. Si le plan était déjà ouvert, elle le réutilise et le laisse ouvert.
- Elle rapporte les textes affichés par fragments, les noms de dimensions SolidWorks, la valeur système (mètres pour les longueurs, radians pour les angles), la vue et la position, les types d'entités attachées, ainsi que les faces adjacentes cylindriques et leurs paramètres.
- `--include-view-lines` appelle plusieurs API de lecture sans changer le mode d'affichage : `IView.GetPolylines7` pour la géométrie projetée, le **getter seulement** de `IView.HiddenEdges`, `GetCenterLines` et `GetCenterMarks` avec `IAnnotation.GetDisplayData`/`IDisplayData.GetLineAtIndex3` pour les axes/repères annotés, puis `GetLines4`/`GetArcs4` pour les éléments esquissés par l'utilisateur dans la vue. Ces sources restent dans des champs JSON distincts. Pour les polylignes, les champs de style/font sont résolus par l'API documentée (`GetLineFontName` pour `LineStyle` autre que `-1`; `GetLineFontName2` avec `LineFont` quand `LineStyle == -1`), sans assimiler `LineStyle` à `swLineStyles_e`. Les lignes et arcs esquissés donnent les codes et noms reconnus de `swLineStyles_e`/`swLineWeights_e`, la couleur, le calque et les coordonnées de vue ; la couleur par défaut `0`/`-1` n'est pas devinée. Cette extraction peut augmenter la taille du JSON.
- `--view-edge-visibility-only` limite les collecteurs de géométrie à la comparaison `GetPolylines7` / `GetVisibleComponents` / `GetVisibleEntities2`. Il lit aussi les métadonnées de vue, les styles/fonts et les références persistantes nécessaires à l'appariement. Il n'appelle pas `HiddenEdges`, `GetCenterLines`, `GetCenterMarks`, `GetLines4` ou `GetArcs4`, ne parcourt pas les dimensions, et ne change pas le mode d'affichage, ne zoome pas, ne sélectionne pas d'entités et n'enregistre pas le dessin. La comparaison ne s'exécute qu'en HLV ; les entités source non retournées dans l'inventaire visible restent des candidates, pas des arêtes cachées confirmées. Les correspondances par composant ou référence non résolues sont signalées comme telles. Dans une vue de pièce, le comparateur évite `IEntity.GetComponent` et utilise le composant retourné par `GetVisibleComponents` uniquement si l'inventaire contient une entrée unique ; dans une vue d'assemblage, il conserve l'identification via le propriétaire de l'entité.
- `GetPolylines7` décrit la géométrie projetée exposée dans le mode courant et ne renvoie pas les segments d'esquisse ajoutés à la vue ; il peut aussi ne renvoyer aucune donnée pour certains modes (notamment Shaded, Shaded with Edges, Draft Quality ou Fast HLR/HLV). La documentation signale qu'après modification des pièces/assemblages, les polylignes peuvent être limitées à la zone visible au moment où le dessin a été ouvert. La sonde ne passe pas une vue en mode « hidden lines visible » et ne force pas `ViewZoomtofit2`. Le guide API 2023 indique que `GetPolylines7` retourne également des polylignes partiellement ou complètement obscurcies, mais sa page détaillée décrit les données de toutes les arêtes solides « visibles » sans préciser si les arêtes cachées effectivement dessinées en HLV sont toujours incluses ou comment elles sont étiquetées. Dans le rapport v4, trois vues HLV ont renvoyé des polylignes, toutes résolues en police `Visible` ; cette observation ne prouve pas que les pointillés sont absents. `IView.GetVisibleEntities2` ne retourne que les entités qui ne sont pas complètement obscurcies et ne remplace donc pas un inventaire des arêtes cachées. `IView.HiddenEdges` est une autre API : son tableau est rapporté séparément, et son absence ne permet pas de conclure à l'absence d'arêtes cachées dessinées en HLR/HLV. Aucune de ces lectures, prise seule, ne classe définitivement un trait graphique ni ne prouve l'identité d'une caractéristique physique.
- Les comparaisons utilisent `IModelDocExtension.IsSamePersistentID` et restent dans le modèle/configuration de la vue. Pour l'appariement exploratoire, l'empreinte SHA-256 sert uniquement à ordonner les essais ; chaque identité est décidée par `IsSamePersistentID`, jamais par les octets du hash. Un plafond d'appels par vue laisse le dépassement non résolu.
- `same_persistent_face` signifie que SOLIDWORKS reconnaît la même face cylindrique persistante attachée aux deux cotes. Un ingénieur doit encore vérifier que cette face correspond bien à la caractéristique fonctionnelle concernée. À l'inverse, `different_persistent_faces` ne prouve pas que deux cotes concernent des caractéristiques distinctes : une caractéristique peut comporter plusieurs faces.
- Une entité absente, une silhouette, un modèle/configuration indisponible ou une comparaison non prise en charge reste non résolue. La sonde n'utilise pas une valeur répétée pour conclure à un doublon.
- Le JSON local peut contenir des noms de cotes, de configuration et des mesures de CAO. Ne pas le publier ni le transmettre à un service distant sans autorisation.

Les tests unitaires sur objets COM simulés couvrent notamment les retours `PyIUnknown`, la conversion en interfaces typées, l'accès aux entités, les erreurs d'API, l'extraction optionnelle des polylignes, de `HiddenEdges` en lecture seule, des annotations d'axe/repère et des lignes/arcs d'esquisse, ainsi que le mode CLI ciblé, son filtrage HLV et l'étiquetage prudent des candidates absentes de `GetVisibleEntities2`. Ils vérifient que ces catégories restent séparées et couvrent aussi les cas `face partagée malgré des valeurs différentes`, `faces distinctes de même rayon`, `comparaison non prise en charge`, `configuration différente ou absente`, `face non cylindrique` et `référence manquante`. Ils **ne remplacent pas** une exécution avec SOLIDWORKS 2023 SP5.0.

Quatre exécutions réelles antérieures ont été faites sur le plan fourni. La première, avant correction, n'a extrait aucune entité et n'était pas concluante. Après typage explicite des interfaces COM, la seconde a parcouru 31 dimensions : 30 ont des entités retournées, 10 candidats cylindriques ont été décrits et 44 comparaisons ont toutes retourné `different_persistent_faces`. Aucune face persistante commune n'est confirmée. Le BE confirme néanmoins que `RD19` et `RD4` désignent le même alésage en deux vues ; les axes cylindriques extraits coïncident à la précision consignée. `RD3`, de même valeur, a un axe distinct et ne doit pas être fusionnée sur la valeur seule. La troisième exécution a renvoyé 98 polylignes sur cinq vues, toutes de style/police `Visible`. La quatrième, avec la sonde étendue, a de nouveau renvoyé ces 98 polylignes et capturé cinq annotations `ICenterLine` (type 15), mais le getter `IView.HiddenEdges` a retourné `None` dans les cinq vues ; `GetCenterMarks` a aussi retourné `None`, et les comptes de lignes/arcs d'esquisse sont nuls. Chaque segment centerline rapporte `swLF_CENTER`, poids mince et couleur par défaut, pas un RGB bleu explicite. La légende confirmée distingue les axes bleus des arêtes cachées pointillées noires ; le v4 ne démontre toujours pas si les pointillés sont présents ou absents. Les cercles projetés associés aux axes de `RD19`/`RD4` concordent avec leurs projections attendues, sans fournir à eux seuls une preuve d'identité. Les rapports v3 et v4 ont réutilisé un dessin déjà ouvert (`opened_by_probe: false`) ; `read_only: true` décrit le comportement de la sonde, mais aucun des deux ne dit qu'il a ouvert le document en lecture seule. Une cinquième exécution, avec le mode ciblé après `f796645`, a ignoré les deux vues HLR. En HLV, 10, 13 et 15 références disponibles n'ont trouvé aucune correspondance parmi les arêtes visibles de leurs vues (100 comparaisons dans la première vue) ; les deux dernières vues conservent chacune six erreurs `GetPersistReference3` (`-2147417851`). Les 12 mêmes appels à `IEntity.GetComponent` ont renvoyé `Membre introuvable` dans le rapport. Les 38 non-correspondances restent des candidates non confirmées, d'autant que toutes les polylignes étaient de police `Visible`. Une sixième exécution, après `23ac7e0`, a supprimé les erreurs `GetComponent` et conservé le mapping vers l'unique composant, y compris pour les références source illisibles. Elle n'a changé ni les 12 erreurs `GetPersistReference3`, ni les 38 non-correspondances, ni le compte de correspondances positives (zéro). Le correctif de résolution du composant est donc vérifié nativement ; l'appariement des arêtes et l'extraction des pointillés ne le sont pas. Le JSON ciblé fourni par l'utilisateur n'est pas archivé dans le dépôt. Le compte rendu des résultats est dans [`docs/VALIDATION-SOLIDWORKS-2023-SP5.md`](../docs/VALIDATION-SOLIDWORKS-2023-SP5.md) ; seuls les quatre premiers JSON sont dans `reports/`.

Depuis la racine du dépôt, les tests sont lancés avec :

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
