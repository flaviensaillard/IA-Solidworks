# Application desktop et revue déterministe par lot

## Lancer sous Windows

Depuis la racine du dépôt, avec Python 3.11 installé avec Tcl/Tk :

```powershell
.\tools\Launch-SolidWorksReviewDesktop.ps1
```

L'application est en code source Python/Tkinter et ne lance pas SOLIDWORKS. Elle ne nécessite pas de dépendance Python tierce; elle doit toutefois être exécutée sur un poste Windows disposant de Python et Tcl/Tk. Si le lanceur `py` n'est pas installé, on peut utiliser directement l'interpréteur Python 3.11 en définissant le chemin source :

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
python -m solidworks_review.desktop
```

L'application ne requiert pas le paquet de l'extracteur COM; elle consomme les JSON que celui-ci a déjà produits. Le workflow GitHub Actions `Build Windows desktop executable` compile un `SolidWorksReview.exe` x64 autonome, exécute les tests Windows et publie l'artefact `SolidWorksReview-windows-x64` pour 30 jours sur la page du run. Ce n'est pas un installateur, et le binaire n'est pas signé. L'interface Windows n'a pas encore été exécutée visuellement dans l'environnement de développement Linux; le workflow doit valider la compilation et les tests, puis le lancement graphique est à vérifier sur le poste Windows.

## Charger un lot

1. Place dans un dossier les rapports natifs JSON copiés depuis la sortie de l'extracteur. Pour vérifier l'intégrité du lot, conserve aussi `solidworks-extractor-batch-manifest.json` dans ce dossier.
2. Dans l'application, choisis ce dossier, puis clique sur **Analyser le lot**.
3. Le rapprochement au manifeste se fait par empreinte SHA-256 du contenu exact, pas par le nom local ni par le chemin Windows inscrit dans le manifeste. Les chemins absolus d'un autre poste ne sont jamais ouverts.
4. Les exports précédents au format `solidworks_review_batch` sont ignorés par le sélecteur de dossier. Les autres fichiers JSON présents sont traités comme entrées; un JSON sans rapport natif pris en charge donnera une erreur et empêchera le statut d'intégrité `verified`.
5. Sélectionne un dessin, puis un constat pour lire ses preuves, sa référence normative et ses limites. La vue montre le SHA-256 du rapport et la déclaration de lecture seule consignée par l'extracteur.
6. **Exporter la revue JSON** écrit un nouveau résultat ou demande confirmation avant de remplacer un export existant. L'application interdit explicitement de choisir comme sortie un rapport source ou le manifeste, y compris un lien dur vers le même fichier.

Les fichiers sources sont lus sans modification. Un export est une analyse distincte et ne doit pas être confondu avec une preuve supplémentaire du dessin.

## Interpréter les états

- `verified` : les rapports fournis correspondent par SHA-256 aux entrées terminées du manifeste, les comptes de lot concordent et aucune entrée supplémentaire ou erreur de traitement n'a été trouvée. **Cela vérifie l'intégrité de la copie, pas l'exactitude d'une norme, la complétude d'un plan ni sa conformité géométrique.**
- `partial_or_mismatched` : rapport attendu absent, fichier supplémentaire, contenu modifié, contenu dupliqué, manifeste incohérent ou erreur d'import/analyse. Consulter `manifest` et `analysis_errors` dans l'export; ne pas utiliser ce résultat comme lot complet.
- `not_checked` : aucun manifeste n'a été fourni. Les rapports valides peuvent être analysés, mais leur correspondance au lot d'extraction n'est pas établie.

Chaque constat conserve le statut `review_required` et ses éléments de preuve. Une tolérance explicite plus large que le défaut général est à examiner, pas automatiquement inutile ou non conforme. Les liens cote–feature restent limités aux relations directement établies; l'outil n'infère pas une identité fonctionnelle. Il n'invente pas de cotes manquantes, de redondance fonctionnelle ou de conformité géométrique lorsque les preuves sont insuffisantes. Les 46 côtés courts angulaires non résolus dans le lot historique restent non résolus.

## Assistant Ollama facultatif

Le modèle choisi est appelé uniquement via `http://127.0.0.1:11434/api/generate`; le module n'utilise pas les proxys d'environnement et ne suit pas de redirection HTTP. Le serveur Ollama est donc censé fonctionner sur le même poste. L'interface n'installe ni Ollama ni le modèle. Pour utiliser la valeur par défaut, installer le modèle dans sa propre installation Ollama, par exemple avec `ollama pull qwen2.5:3b`, puis démarrer Ollama avant de cliquer sur **Demander à Ollama**.

Seul un résumé borné du dessin sélectionné et de ses constats est transmis au service local; les chemins du système de fichiers présents dans le manifeste et les métadonnées de chemin du rapport ne sont pas inclus. Des chaînes d'annotation/constat peuvent être reprises dans les preuves; elles peuvent contenir des informations sensibles, mais l'appel reste adressé à la boucle locale. Le prompt rappelle que les textes du JSON sont des données non fiables; l'IA sert à expliquer, pas à ajouter des preuves ni à décider d'une conformité. L'appel est facultatif : le chargement de lot, le détail des preuves et l'export déterministe fonctionnent sans Ollama. Aucun service distant n'est intégré.

## Interface en ligne de commande

La commande console `solidworks-review-batch` est déclarée dans `pyproject.toml`. Depuis la racine du dépôt, sans installer le projet :

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
py -3.11 -m solidworks_review.batch_cli 'C:\chemin\vers\rapports' --output 'C:\chemin\vers\revue.json'
```

Le manifeste présent au nom attendu est détecté automatiquement; `--manifest` permet d'en choisir un explicitement. Le fichier de sortie doit être nouveau; le CLI échoue sans le remplacer s'il existe déjà. Le statut de sortie est non nul si la revue est partielle ou comporte une erreur d'analyse. Sans manifeste, les fichiers peuvent être analysés mais la sortie porte `not_checked`.

La commande individuelle historique reste disponible :

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
py -3.11 -m solidworks_review 'C:\chemin\vers\rapport.json' --output 'C:\chemin\vers\analyse.json'
```

## Tests locaux

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m py_compile src/solidworks_review/batch_review.py src/solidworks_review/batch_cli.py src/solidworks_review/local_ai.py src/solidworks_review/desktop.py
```

Les tests d'interface vérifient les fonctions sans créer de fenêtre Tk; ils ne remplacent ni un lancement sur Windows ni une validation native SOLIDWORKS/COM. Cette application de revue n'ouvre pas SolidWorks et ne modifie pas les dessins.
