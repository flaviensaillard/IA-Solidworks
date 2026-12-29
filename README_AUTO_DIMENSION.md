# Cotation automatique SolidWorks 2023 — prototype

Ce prototype cible **Windows 64 bits + SolidWorks 2023 SP5.0 + pywin32**. Il accepte les documents **`.SLDDRW`** et **`.SLDPRT`**, pas les assemblages `.SLDASM`.

> **Important :** ce n’est pas encore un livrable certifié « cotation complète sans sous-cotation ni sur-cotation ». L’API automatique ne connaît pas l’intention de fabrication et peut avoir besoin de datums ou d’options spécifiques. Par défaut, le programme crée une copie et fournit un rapport de contrôle ; le mode direct est uniquement un choix explicite pour un test jetable. **L’inspection dans SolidWorks reste obligatoire**. Aucun `.exe` n’a été compilé ou testé dans le conteneur Linux.
>
> **Version 0.1.5 — build de diagnostic non validé :** les versions v4 et v5 ont échoué sur le PC Windows avec `AutoDimension` statut `1`; la v6 a ensuite échoué pendant l’activation avec `PyIUnknown` sans `ActivateDoc2`. Ce build utilise `All=1`, évite le repli sur le `PyIUnknown` brut, essaie le wrapper `ISldWorks` ou un véritable `IDispatch`, et propose un mode direct explicite pour le fichier de test. Les tests Python et la compilation ne valent pas validation COM. Il faut refaire un essai sur SolidWorks 2023 SP5.0 avant de considérer le prototype comme fonctionnel.

## Fichiers

- `auto_dimension_app.py` : petite interface Tkinter, sans CustomTkinter ni Ollama.
- `auto_dimension_cli.py` : entrée en ligne de commande pour les tests Windows.
- `solidworks_auto.py` : connexion COM, copie par défaut ou mode direct explicite, appel des API 2023, sauvegarde et rapport.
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

### Commande PowerShell 5.1 pour le fichier de test

Après extraction du ZIP `CotationAutoSolidWorks2023_v7.zip` dans `C:\Users\flavien.saillard\Documents\IA-Solidworks-v7`, ouvrir **PowerShell 5.1** et utiliser le Python 64 bits déjà installé sur le PC SolidWorks :

```powershell
$script = "C:\Users\flavien.saillard\Documents\IA-Solidworks-v7\auto_dimension_cli.py"
$source = "C:\Users\flavien.saillard\Desktop\Entrainement IA 2\pièce test 3.SLDDRW"
& py -3-64 $script $source --in-place --scheme baseline
```

Si le lanceur `py` n’est pas dans le `PATH`, remplacer `py -3-64` par le chemin complet du `python.exe` **64 bits**, par exemple `& "C:\chemin\vers\python.exe" $script $source --in-place --scheme baseline`. Le fichier doit être fermé dans SolidWorks avant cet essai. Le mode direct modifie `pièce test 3.SLDDRW` lui-même : **aucune copie et aucune sauvegarde de secours ne sont créées**. Ne pas utiliser cette option sur un document important. L’option `--direct` est un alias de `--in-place`.

Fermez le document source dans SolidWorks avant de lancer le programme. Le moteur refuse de réutiliser un document déjà ouvert afin de ne pas mélanger ses sélections ou modifications avec le traitement. Il exige aussi la révision API `31.5.0`, correspondant à SolidWorks 2023 SP5.0 selon `ISldWorks.RevisionNumber` ; une autre version ou un autre service pack est refusé avant toute copie.

Par défaut, la sortie est une nouvelle copie nommée `nom_cote_auto.SLDPRT` ou `nom_cote_auto.SLDDRW`. Un nom de sortie existant n’est jamais écrasé. En mode copie, le fichier source n’est pas ouvert pour édition et son empreinte SHA-256 est comparée avant/après. En mode direct, `--output` est refusé ; le rapport indique `mode = in_place` et, après un enregistrement réussi, `source_unchanged = false` est attendu.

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
- Ouverture de la copie (ou du source en mode direct) avec `OpenDoc6`, puis activation avec `ActivateDoc3` et vérification de `ActiveDoc`. Le wrapper `ISldWorks` ou un `IDispatch` valide est utilisé ; le `PyIUnknown` brut n’est jamais appelé.
- Activation de la feuille et de chaque vue avec `ActivateSheet`/`ActivateView`, puis sélection avec `SelectByID2(..., "DRAWINGVIEW", ...)`.
- Lecture de `ActiveDrawingView` et, lorsqu’elle est disponible, de `GetSelectedObjectsDrawingView2` pour détecter une mauvaise vue avant l’appel de cotation.
- Appel à `IDrawingDoc.AutoDimension` avec `swAutodimEntitiesAll` (`All=1`) et les constantes lues dans la bibliothèque `swconst` 2023. Une seule tentative est faite par vue pour éviter les doubles cotations.
- Schéma au choix : `baseline`, `ordinate` ou `chain` ; placement horizontal au-dessus et vertical à droite.
- Nombre de cotes affiché mesuré avant/après avec `IView.GetDisplayDimensionCount`, reconstruction puis nouvelle lecture de la vue.
- Tout statut `AutoDimension` différent de `swAutodimStatusSuccess` (`0`) bloque l’enregistrement, y compris le statut `1` (`BadOptionValue`). Un statut `0` avec une vue initialement sans cote qui reste à `0/0` bloque également. Les autres cas d’absence de gain ou de compteurs indisponibles sont signalés comme avertissements à contrôler manuellement.
- Sans datum sélectionné, SolidWorks utilise ses datums par défaut (entités les plus à gauche et en bas). Les noms de vues dupliqués sont refusés car la sélection serait ambiguë.

### Pièces `.SLDPRT`

- Obtention du schéma de configuration active avec `DimXpertManager` puis `IDimXpertPart`.
- `GetAutoDimSchemeOption`, `ScopeAllFeature = True` et `FeatureFilters = 8191` (toutes les features, valeur documentée dans l’API 2023).
- Appel à `AutoDimensionScheme`, puis activation de `ShowToleranceStatus`.
- Les autres options DimXpert (type de pièce, type de tolérance, motifs) restent celles du document ; elles ne sont pas devinées.
- Les pièces nécessitant des datums ou des références fonctionnelles particuliers peuvent refuser le schéma. Le prototype ne choisit pas arbitrairement trois faces : il abandonne la copie plutôt que de créer une cotation potentiellement incorrecte.

## Contrôles et limites

Le rapport JSON contient les cotes lues avant/après, les features DimXpert, les options utilisées, les avertissements et les empreintes des fichiers. Pour chaque vue, le rapport contient aussi le mode `All=1`, les cinq arguments, le statut, le nombre d’éléments sélectionnés et les identités de vue active/sélectionnée lorsqu’elles sont lisibles. Les contrôles indépendants signalent notamment :

- candidats de doublons dans la même vue ;
- répétitions entre vues, classées comme avertissements ;
- chaînes dont la somme des valeurs coïncide avec une autre cote, à vérifier manuellement ;
- features DimXpert non supprimées mais sans annotation appliquée ;
- cotes dont l’identité des entités attachées est indisponible.

Un doublon possible dans la même vue bloque l’enregistrement par défaut. En mode direct, le programme demande la fermeture sans enregistrement, vérifie l’empreinte du source et ne le supprime jamais ; le rapport indique alors `bloque_doublons`. Les autres alertes ne sont pas des preuves de non-conformité. Même sans alerte, le statut de sortie est `copie_creee_a_verifier` en mode copie, ou `document_modifie_a_verifier` en mode direct, pas une certification.

En cas d’erreur en mode direct avant enregistrement, le programme demande la fermeture sans enregistrement, vérifie l’empreinte et laisse le source présent. Si une erreur survient après un enregistrement, le rapport conserve le chemin du source modifié et signale l’absence de copie de secours ; il ne tente jamais de supprimer le source.

Les contrôles ne peuvent pas garantir exhaustivement l’absence de sous-cotation ou de sur-cotation pour tout modèle. Un test sur des plans et pièces représentatifs, avec les datums fonctionnels validés, est indispensable avant usage de production.

## Tests hors SolidWorks

```bat
python -m unittest -v test_dimension_quality.py test_solidworks_auto.py
```

Ces tests ne remplacent pas le test COM/SolidWorks. Dans le conteneur Linux de développement, ils vérifient la logique déterministe et la protection des chemins, sans ouvrir SolidWorks.

## Protocole de validation sur le PC Windows

1. Extraire le ZIP dans un dossier de test et fermer le document source dans SolidWorks.
2. Avec Python 64 bits et `pywin32`, lancer par exemple en mode copie :

   ```bat
   python auto_dimension_cli.py "C:\chemin\piece test.SLDDRW" --scheme baseline
   ```

   Pour le fichier de test choisi, utiliser la commande PowerShell 5.1 avec `--in-place` décrite plus haut. Ce mode ne crée aucune copie de secours.

3. Noter le code de sortie, le message et le chemin du rapport JSON. En cas d’erreur, conserver le rapport : il contient les arguments, les comptes de cotes et les diagnostics de sélection.
4. Fermer puis rouvrir le document traité dans SolidWorks 2023 SP5.0. Contrôler visuellement toutes les vues, les datums et l’absence de doublons. En mode copie, vérifier aussi que le SHA-256 du source est inchangé dans le rapport ; en mode direct, contrôler le source modifié et le rapport.
5. Ne pas utiliser le document pour la fabrication tant que cette inspection n’a pas été faite. Ce build ne doit pas être appelé « validé » avant le résultat de cet essai réel.

## Références API 2023

- `IDrawingDoc.AutoDimension` : https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~Solidworks.Interop.sldworks.IDrawingDoc~AutoDimension.html
- `ISldWorks.ActivateDoc3` : https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.ISldWorks~ActivateDoc3.html
- `IDrawingDoc.ActiveDrawingView` : https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.IDrawingDoc~ActiveDrawingView.html
- `ISelectionMgr.GetSelectedObjectsDrawingView2` : https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.ISelectionMgr~GetSelectedObjectsDrawingView2.html
- Exemple de sélection d’une vue : https://help.solidworks.com/2023/english/api/sldworksapi/Autodimension_Selected_Drawing_View_Example_VB.htm
- `IDimXpertPart.AutoDimensionScheme` : https://help.solidworks.com/2023/english/api/swdimxpertapi/SOLIDWORKS.Interop.swdimxpert~SolidWorks.Interop.swdimxpert.IDimXpertPart~AutoDimensionScheme.html
- Options DimXpert et filtre `8191` : https://help.solidworks.com/2023/english/api/swdimxpertapi/SOLIDWORKS.Interop.swdimxpert~SolidWorks.Interop.swdimxpert.IDimXpertAutoDimSchemeOption~FeatureFilters.html
