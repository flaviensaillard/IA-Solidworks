# Cotation SolidWorks 2023 — guidage des plans et DimXpert des pièces

Prototype cible **Windows 64 bits + SolidWorks 2023 SP5.0 + pywin32**.

> **Statut : non validé sur SolidWorks.** Les tests Python vérifient la logique et les gardes-fous, pas les appels COM réels. La sortie v8 (`pièce test 3_v8-20261229_141842.SLDDRW`) a été rejetée pour surcotation : **ne l'envoyez pas en fabrication et ne reprenez pas son mode automatique**. Le mode de plan `All=1` est désactivé. Le mode guidé ci-dessous produit seulement un **aperçu en mémoire**, sans enregistrement automatique et sans certification de l'intention de fabrication.

## Principes de sécurité des plans

- Le plan `.SLDDRW` doit être **déjà ouvert** dans SolidWorks 2023 SP5.0. Le guidage ne démarre pas une nouvelle instance SolidWorks et ne choisit pas un document à votre place.
- La sélection doit contenir **exactement une vue de mise en plan**, les entités à coter et les datums. Tous les autres éléments sélectionnés doivent recevoir un rôle explicite ; une sélection étrangère ou illisible bloque l'opération.
- Les entités et les datums sont choisis par l'utilisateur. Leur rôle fonctionnel n'est **pas deviné** à partir de leur nom, de leur type ou de la géométrie.
- Il faut fournir un datum horizontal et un datum vertical, **ou** un datum origine. Les datums par défaut de SolidWorks ne sont pas utilisés implicitement par ce prototype.
- `swAutodimEntitiesSelected` est le seul mode d'entités utilisé pour le plan. `All=1` et `BasedOnPreselect` ne sont jamais des replis, notamment lorsque aucune entité n'est marquée.
- Les marques sont attribuées avec `SetSelectedObjectMark`, relues avec `GetSelectedObjectMark`, puis vérifiées avec les comptes par marque, les associations de vue et l'identité des objets (`IsSame` ou `IsSamePersistentID`). La vue elle-même reste sans marque.
- Avant chaque attribution de marque et juste avant `AutoDimension`, le chemin du document actif est comparé à celui du plan ouvert au début. Un changement de document bloque l'opération.
- `AutoDimension` est appelé une seule fois, après confirmation. Après cette confirmation, le rapport signale que le document peut être modifié en mémoire, même si une attribution de marque échoue ensuite. Le document n'est jamais enregistré ni fermé par le mode guidé. Un rapport JSON est écrit à côté du plan, mais ce n'est pas une sauvegarde du `.SLDDRW`.
- **Validation manuelle obligatoire** : examiner les cotes, les datums, leur placement et les avertissements dans SolidWorks. Enregistrer manuellement seulement après cette inspection, idéalement dans une nouvelle copie. Un statut de contrôle à zéro alerte ne prouve pas l'absence de surcotation.

## Fichiers

- `guided_dimension.py` : lecture de la sélection, validation des rôles, marques COM, vérifications et aperçu guidé sans sauvegarde.
- `guided_dimension_cli.py` : interface console `inspect` et `run` pour les plans.
- `solidworks_auto.py` : session COM et cotation DimXpert des **pièces** ; refuse les plans dans l'ancien moteur automatique.
- `auto_dimension_cli.py` : ancien moteur réservé aux pièces `.SLDPRT` ; une entrée `.SLDDRW` est refusée avec une redirection vers le guidage.
- `auto_dimension_app.py` : interface Tkinter des pièces ; elle redirige les plans vers les scripts guidés.
- `dimension_quality.py` : contrôles indépendants et avertissements, jamais une certification.
- `test_guided_dimension.py` : faux COM et tests de sécurité du guidage.
- `test_solidworks_auto.py`, `test_dimension_quality.py` : tests des pièces, des chemins et des contrôles qualité.

## Prérequis

Sur le PC SolidWorks, avec Python 64 bits :

```bat
python -m pip install pywin32
```

Vérifiez que SolidWorks indique la révision API **31.5.0** (2023 SP5.0). Le programme refuse une autre révision avant de modifier un document. Les scripts doivent être lancés depuis le dossier qui contient les fichiers Python.

## Workflow guidé pour un plan

### 1. Préparer une copie jetable

Faites une copie du plan dans Windows Explorer et ouvrez cette copie dans SolidWorks. Ne travaillez pas directement sur le plan de fabrication. La copie v8 déjà produite reste un fichier rejeté, pas une base à enregistrer comme validée.

Dans la vue de mise en plan choisie, sélectionnez :

1. la vue elle-même ;
2. uniquement les entités que vous voulez coter ;
3. un datum horizontal et un datum vertical, ou un sommet/point d'esquisse pour le datum origine.

Les entités et datums doivent appartenir à la même vue. Ne laissez pas d'autre objet sélectionné sans rôle. Le type et l'orientation exacts des datums sont validés par SolidWorks ; le prototype ne les devine pas.

### 2. Lire la sélection sans la modifier

```bat
python guided_dimension_cli.py inspect
```

La commande affiche les indices commençant à 1, le type, la marque actuelle, la vue associée et les informations lisibles de l'objet. Elle ne change ni les marques ni les cotes. Notez les indices pour l'étape suivante.

### 3. Lancer l'aperçu

Mode interactif recommandé : la commande relit la sélection et demande les rôles après l'avoir affichée.

```bat
python guided_dimension_cli.py run --scheme baseline
```

Exemple non interactif, **en remplaçant les indices par ceux de votre sélection** :

```bat
python guided_dimension_cli.py run --scheme baseline --entities 2,3 --horizontal-datum 4 --vertical-datum 5 --yes
```

Pour un datum origine, utilisez par exemple :

```bat
python guided_dimension_cli.py run --scheme baseline --entities 2,3 --origin-datum 5 --yes
```

Les options `--horizontal-datum` et `--vertical-datum` sont alors omises. `--yes` est une confirmation explicite ; sans `--yes`, une confirmation interactive est exigée avant toute marque ou cote. La sélection relue au moment de `run` est toujours affichée. Si elle a changé depuis `inspect`, arrêtez, refaites `inspect` et mettez à jour les indices.

Le schéma `baseline`, `ordinate` ou `chain` est appliqué aux schémas horizontal et vertical ; le placement horizontal est au-dessus et le vertical à droite. Ces choix restent à relire dans l'aperçu.

### 4. Vérifier les marques et l'aperçu

Avant l'appel, le programme vérifie la vue, les associations, les identités, les marques et les nombres d'éléments marqués. Les cinq arguments transmis à `IDrawingDoc.AutoDimension` sont dans l'ordre officiel :

```text
entities, schéma horizontal, placement horizontal, schéma vertical, placement vertical
```

Le premier argument est `swAutodimEntitiesSelected`. Aucun appel de repli `All=1` ou `BasedOnPreselect` n'est effectué.

À la fin, le rapport JSON indique notamment le statut, les arguments, les marques, les compteurs de cotes, les avertissements et l'empreinte du fichier source. Le champ `save_performed` reste `false` et `output` reste vide. Le plan reste ouvert en mémoire pour inspection.

**Ne considèrez pas le rapport comme une validation fabrication.** Contrôlez visuellement chaque cote et chaque datum. Si une erreur survient après l'appel à `AutoDimension`, le document peut avoir été modifié en mémoire : ne l'enregistrez pas et ne l'utilisez pas pour la fabrication sans inspection. Le mode guidé ne tente aucune sauvegarde de secours et ne ferme pas le document.

Codes de sortie de `guided_dimension_cli.py run` :

- `0` : aperçu produit sans candidat de doublon bloquant, inspection toujours obligatoire ;
- `2` : aperçu avec candidats de surcotation/doublons, ne pas utiliser pour la fabrication ;
- `1` : erreur, annulation ou résultat non vérifiable.

## Pièces `.SLDPRT`

Le workflow DimXpert existant des pièces est conservé séparément :

```bat
python auto_dimension_app.py
python auto_dimension_cli.py "C:\chemin\piece.SLDPRT"
```

Par défaut, le moteur crée une copie. Les options `--in-place` / `--direct` sont réservées à un test jetable explicite sur une **pièce**, jamais sur un plan. Elles ne créent pas de sauvegarde de secours. Les contrôles DimXpert et les rapports restent des aides, pas une certification de l'intention de fabrication.

L'`exe` construit par `build_auto_dimension_exe.py` couvre cette interface de pièces. Les aperçus guidés des plans s'exécutent avec les scripts Python ci-dessus ; aucun `.exe` n'a été construit dans le conteneur Linux.

## Tests hors SolidWorks

```bat
python -m unittest -v test_dimension_quality.py test_solidworks_auto.py test_guided_dimension.py
python -m py_compile guided_dimension.py guided_dimension_cli.py solidworks_auto.py auto_dimension_cli.py auto_dimension_app.py
```

Les faux COM vérifient notamment l’absence de sauvegarde/fermeture, le refus des rôles ambigus, la détection d’un changement d’identité ou de vue, et l’absence de statut `1` toléré. Ils ne remplacent pas un essai réel sur SolidWorks 2023 SP5.0.

## Protocole de validation sur le PC Windows

1. Travailler sur une copie jetable et conserver le plan original intact.
2. Faire `inspect`, vérifier visuellement la sélection, puis faire `run` avec des rôles explicites.
3. Contrôler dans SolidWorks les entités marquées, les datums, les cotes créées et leur placement. Relire le JSON et ses avertissements.
4. Vérifier que le `.SLDDRW` n'a pas été enregistré automatiquement et que son empreinte reste celle de la copie avant l'aperçu, sauf modification manuelle volontaire.
5. Tester au moins un cas avec datums horizontal/vertical et un cas avec datum origine sur des plans représentatifs. Ne pas déclarer le prototype « validé pour fabrication » avant ces essais et une revue humaine complète.

## Références API 2023

- `IDrawingDoc.AutoDimension` : https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~Solidworks.Interop.sldworks.IDrawingDoc~AutoDimension.html
- `ISelectionMgr.GetSelectedObjectCount2` : https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.ISelectionMgr~GetSelectedObjectCount2.html
- `ISelectionMgr.GetSelectedObjectMark` : https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.ISelectionMgr~GetSelectedObjectMark.html
- `ISelectionMgr.SetSelectedObjectMark` : https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.ISelectionMgr~SetSelectedObjectMark.html
- `ISelectionMgr.GetSelectedObjectsDrawingView2` : https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.ISelectionMgr~GetSelectedObjectsDrawingView2.html
- `ISldWorks.IsSame` : https://help.solidworks.com/2023/english/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SolidWorks.Interop.sldworks.ISldWorks~IsSame.html
- Exemple officiel de cotation sur sélection : https://help.solidworks.com/2024/English/api/sldworksapi/Autodimension_Selected_Drawing_View_Example_VB.htm
