# Cotation automatique SolidWorks 2023 — prototype

Ce prototype cible **Windows 64 bits + SolidWorks 2023 SP5.0 + pywin32**. Il accepte les documents **`.SLDDRW`** et **`.SLDPRT`**, pas les assemblages `.SLDASM`.

> **Important :** ce n’est pas encore un livrable certifié « cotation complète sans sous-cotation ni sur-cotation ». L’API automatique ne connaît pas l’intention de fabrication et peut avoir besoin de datums ou d’options spécifiques. Le programme crée une copie et fournit un rapport de contrôle ; **l’inspection dans SolidWorks reste obligatoire**. Aucun `.exe` n’a été compilé ou testé dans le conteneur Linux.

## Fichiers

- `auto_dimension_app.py` : petite interface Tkinter, sans CustomTkinter ni Ollama.
- `auto_dimension_cli.py` : entrée en ligne de commande pour les tests Windows.
- `solidworks_auto.py` : connexion COM, copie du document, appel des API 2023, sauvegarde et rapport.
- `dimension_quality.py` : contrôles déterministes indépendants des codes de succès SolidWorks.
- `solidworks_probe.py` : extracteur natif existant, réutilisé pour les plans.
- `build_auto_dimension_exe.py` : construction PyInstaller sous Windows.
- `test_dimension_quality.py`, `test_solidworks_auto.py` : tests unitaires hors SolidWorks.

## Utilisation sans build

Sur le PC SolidWorks, avec Python 64 bits :

```bat
python -m pip install pywin32
python auto_dimension_app.py
```

Ou en console :

```bat
python auto_dimension_cli.py "C:\chemin\piece.SLDPRT"
python auto_dimension_cli.py "C:\chemin\plan.SLDDRW" --scheme baseline
```

Fermez le document source dans SolidWorks avant de lancer le programme. Le moteur refuse de réutiliser un document déjà ouvert afin de ne pas mélanger ses sélections ou modifications avec le traitement. Il exige aussi la révision API `31.5.0`, correspondant à SolidWorks 2023 SP5.0 selon `ISldWorks.RevisionNumber` ; une autre version ou un autre service pack est refusé avant toute copie.

Par défaut, la sortie est une nouvelle copie nommée `nom_cote_auto.SLDPRT` ou `nom_cote_auto.SLDDRW`. Un nom de sortie existant n’est jamais écrasé. Le fichier source n’est pas ouvert pour édition et son empreinte SHA-256 est comparée avant/après.

## Construction du petit `.exe`

À faire **sur le PC Windows cible**, avec le Python 64 bits de développement :

```bat
python -m pip install pywin32 pyinstaller
python build_auto_dimension_exe.py
```

Le résultat est `dist\CotationAutoSolidWorks2023.exe`. PyInstaller est exécuté en mode one-file/windowed et inclut pywin32. Le build et un test avec un vrai document SolidWorks 2023 SP5.0 restent à effectuer sur ce PC.

Avant de construire l’`.exe`, il faut faire un essai de bout en bout sur Windows avec au moins un `.SLDPRT` et un `.SLDDRW` représentatifs, puis ouvrir la copie dans SolidWorks et contrôler visuellement les cotes, les datums et le rapport JSON. Les tests Python ne prouvent pas ce comportement COM réel.

## Comportement des deux types de documents

### Plans `.SLDDRW`

- Énumération des vues modèles via `IDrawingDoc.GetViews`.
- Activation et sélection de chaque vue avec `ActivateView` et `SelectByID2(..., "DRAWINGVIEW", ...)`.
- Appel à `IDrawingDoc.AutoDimension` avec les constantes lues dans la bibliothèque `swconst` 2023.
- Schéma au choix : `baseline`, `ordinate` ou `chain` ; placement horizontal au-dessus et vertical à droite.
- Sans datum sélectionné, SolidWorks utilise ses datums par défaut (entités les plus à gauche et en bas). Les noms de vues dupliqués sont refusés car la sélection serait ambiguë.

### Pièces `.SLDPRT`

- Obtention du schéma de configuration active avec `DimXpertManager` puis `IDimXpertPart`.
- `GetAutoDimSchemeOption`, `ScopeAllFeature = True` et `FeatureFilters = 8191` (toutes les features, valeur documentée dans l’API 2023).
- Appel à `AutoDimensionScheme`, puis activation de `ShowToleranceStatus`.
- Les autres options DimXpert (type de pièce, type de tolérance, motifs) restent celles du document ; elles ne sont pas devinées.
- Les pièces nécessitant des datums ou des références fonctionnelles particuliers peuvent refuser le schéma. Le prototype ne choisit pas arbitrairement trois faces : il abandonne la copie plutôt que de créer une cotation potentiellement incorrecte.

## Contrôles et limites

Le rapport JSON contient les cotes lues avant/après, les features DimXpert, les options utilisées, les avertissements et les empreintes des fichiers. Les contrôles indépendants signalent notamment :

- candidats de doublons dans la même vue ;
- répétitions entre vues, classées comme avertissements ;
- chaînes dont la somme des valeurs coïncide avec une autre cote, à vérifier manuellement ;
- features DimXpert non supprimées mais sans annotation appliquée ;
- cotes dont l’identité des entités attachées est indisponible.

Un doublon possible dans la même vue bloque l’enregistrement par défaut. Les autres alertes ne sont pas des preuves de non-conformité. Même sans alerte, le statut de sortie est `copie_creee_a_verifier`, pas une certification.

Les contrôles ne peuvent pas garantir exhaustivement l’absence de sous-cotation ou de sur-cotation pour tout modèle. Un test sur des plans et pièces représentatifs, avec les datums fonctionnels validés, est indispensable avant usage de production.

## Tests hors SolidWorks

```bat
python -m unittest -v test_dimension_quality.py test_solidworks_auto.py
```

Ces tests ne remplacent pas le test COM/SolidWorks. Dans le conteneur Linux de développement, ils vérifient la logique déterministe et la protection des chemins, sans ouvrir SolidWorks.

## Références API 2023

- `IDrawingDoc.AutoDimension` : https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~Solidworks.Interop.sldworks.IDrawingDoc~AutoDimension.html
- Exemple de sélection d’une vue : https://help.solidworks.com/2024/English/api/sldworksapi/Autodimension_Selected_Drawing_View_Example_VB.htm
- `IDimXpertPart.AutoDimensionScheme` : https://help.solidworks.com/2023/english/api/swdimxpertapi/SOLIDWORKS.Interop.swdimxpert~SolidWorks.Interop.swdimxpert.IDimXpertPart~AutoDimensionScheme.html
- Options DimXpert et filtre `8191` : https://help.solidworks.com/2023/english/api/swdimxpertapi/SOLIDWORKS.Interop.swdimxpert~SolidWorks.Interop.swdimxpert.IDimXpertAutoDimSchemeOption~FeatureFilters.html
