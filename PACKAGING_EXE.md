# Alice — vrai logiciel `.exe` (packaging PyInstaller)

Le code est prêt pour être compilé en exécutable Windows autonome
(`Alice.exe`, icône = logo d'Alice). La compilation se fait **sur ton PC**
(Windows + Python 3.11 + SolidWorks y sont déjà) : mon environnement de
développement est Linux et ne peut pas produire un `.exe` Windows testé.

## Build en 1 clic

Double-clique **`build_exe.bat`** à la racine du dépôt (ou dans PowerShell :
`.\build_exe.ps1`). Le script :

1. installe/met à jour `pyinstaller`, `customtkinter`, `pillow`, `pywin32` ;
2. lance `py -3.11 -m PyInstaller --clean --noconfirm alice.spec` ;
3. produit le dossier **`dist\Alice\`** (mode onedir : `Alice.exe` + `_internal`, fenêtre graphique, icône logo).

Prérequis : Python 3.11 64 bits (`py -3.11`) fonctionnel — c'est déjà celui
qui fait tourner l'extracteur aujourd'hui (COM SolidWorks via pywin32).

## Ce que l'exe contient

- L'app complète : sélection d'un `.SLDDRW` ou d'un dossier, extraction
  SolidWorks en lecture seule (COM embarqué via pywin32), analyse par les
  38 règles, résumé par Ollama **local**.
- Les données embarquées : `regles_matiere_traitement.csv`, le logo
  (`alice.ico` pour l'icône de l'exe, `logo_application_round.png` pour
  l'en-tête de la fenêtre), les assets customtkinter.
- En mode gelé, la GUI relance sa propre copie pour l'extraction et l'analyse
  (`--alice-extract` / `--alice-analyze`) : aucun fichier `.py` externe requis.

## À savoir

- **Ollama n'est pas embarqué** (comme aujourd'hui) : il doit être installé
  et le modèle téléchargé sur le PC, sinon seul le résumé LLM manque
  (les findings déterministes restent produits et affichés/exportables…
  en fait le résumé retombe sur le texte brut du rapport).
- **Mode onedir par défaut** : le build produit le dossier `dist\Alice\`
  (exe + `_internal`) et non un fichier unique. C'est voulu : en mode
  fichier unique, PyInstaller extrait les DLL dans `%TEMP%\_MEI` à chaque
  lancement, et si l'antivirus bloque un fichier pendant l'extraction, le
  lancement échoue (« Failed to load Python DLL »). En onedir, le démarrage
  est direct et plus rapide. Windows Defender peut quand même signaler un
  `.exe` non signé la première fois (« Plus d'infos » → « Exécuter quand
  même ») : c'est un exécutable PyInstaller maison, pas un produit signé.
- **`raw_json\`** est créé **à côté de `Alice.exe`** (donc dans
  `dist\Alice\` en mode onedir), persistant comme en mode script : c'est
  là que vivent les JSON d'extraction réutilisables.
- **Règles matière modifiables sans rebuilder** : place un
  `regles_matiere_traitement.csv` modifié **à côté de `Alice.exe`**
  (dans `dist\Alice\`) — il prendra le pas sur la copie embarquée.
- Variante : `ONEFILE = True` dans `alice.spec` produit un fichier unique
  `dist\Alice.exe` — extraction temporaire au lancement, sensible aux
  antivirus ; déconseillé sauf besoin d'un fichier unique à distribuer.

## Régénérer l'icône (optionnel)

`alice.ico` est générée depuis `logo_application_round.png` (16→256 px) :

```powershell
py -3.11 -c "from PIL import Image; im=Image.open('logo_application_round.png').convert('RGBA'); im.save('alice.ico', format='ICO', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"
```

## Ce qui a été validé avant livraison

Mécanique « gelée » testée sur l'environnement de développement :
dispatch `--alice-analyze` via le futur exe (7 findings sur la pièce test 2-5,
sans charger la GUI), chargement du CSV via `_MEIPASS` (mode exe) **et** via
surcharge à côté de l'exe, comportement non-gelé inchangé (corpus 18=18 zéro
delta, plaque prismatique delta zéro). Le build de fumée Linux n'a pas pu aboutir dans le bac à sable de
développement (libpython absente de cet environnement Linux ; le Python
3.11 Windows standard inclut sa DLL) : le spec est vérifié
syntaxiquement et la mécanique gelée testée en processus ; le build
Windows se lance sur ton PC (2–4 minutes), seul endroit où
SolidWorks/COM existent réellement. **Build Windows réussi le
2026-12-21** (PyInstaller 6.22.3, Python 3.11.9 : `dist\Alice.exe`
produit, icône copiée, hooks pywin32/customtkinter/PIL validés ;
seul warning : `AppKit.framework` de darkdetect, macOS uniquement).
**Depuis le correctif onedir (déc. 2026)**, le build produit
`dist\Alice\Alice.exe` (voir « À savoir ») au lieu du fichier unique.
