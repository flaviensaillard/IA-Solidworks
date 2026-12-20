# Sonde SolidWorks en lecture seule

`solidworks_probe.py` est une **sonde de faisabilité**, pas encore l'extracteur de production. Elle parcourt les feuilles et les cotes d'un `.SLDDRW`, consigne les entités attachées et compare les références persistantes des faces cylindriques adjacentes aux arêtes de cote.

## Prérequis

- Windows avec SOLIDWORKS **2023** installé ; la sonde cible la bibliothèque de types COM 31.0.
- Python 64 bits compatible avec l'installation SolidWorks.
- `pywin32` dans cet environnement Python.

Installation de la dépendance, si nécessaire :

```powershell
py -3.11 -m pip install pywin32
```

Exécution dans PowerShell (remplacer le chemin par le dessin voulu) :

```powershell
py -3.11 tools\solidworks_probe.py "C:\chemin\vers\plan.SLDDRW" --out "$env:TEMP\solidworks-probe.json"
```

La sonde convertit explicitement les objets COM `IUnknown` en `IDispatch` avant d'appeler les interfaces typées SolidWorks. Si une ancienne copie renvoie `AttributeError: 'PyIUnknown' object has no attribute 'InvokeTypes'`, mettez à jour le dépôt sur la branche de travail et relancez la commande.

Le fichier d'entrée est un paramètre ; aucun nom de pièce, de cote, de fonction ou de vue n'est intégré aux règles.

## Garanties et limites

- La sonde ne possède aucune fonction de modification, de recalcul forcé ou d'enregistrement. Si elle ouvre le plan, elle demande à SolidWorks de l'ouvrir silencieusement en lecture seule, puis ferme uniquement ce document qu'elle a ouvert. Si le plan était déjà ouvert, elle le réutilise et le laisse ouvert.
- Elle rapporte les textes affichés par fragments, les noms de dimensions SolidWorks, la valeur système (mètres pour les longueurs, radians pour les angles), la vue et la position, les types d'entités attachées, ainsi que les faces adjacentes cylindriques et leurs paramètres.
- Les comparaisons utilisent `IModelDocExtension.IsSamePersistentID` et sont limitées au même modèle référencé et à la même configuration. L'empreinte SHA-256 des octets d'une référence n'est qu'une trace de cette lecture, **pas une clé d'identité**.
- `same_persistent_face` signifie que SOLIDWORKS reconnaît la même face cylindrique persistante attachée aux deux cotes. Un ingénieur doit encore vérifier que cette face correspond bien à la caractéristique fonctionnelle concernée. À l'inverse, `different_persistent_faces` ne prouve pas que deux cotes concernent des caractéristiques distinctes : une caractéristique peut comporter plusieurs faces.
- Une entité absente, une silhouette, un modèle/configuration indisponible ou une comparaison non prise en charge reste non résolue. La sonde n'utilise pas une valeur répétée pour conclure à un doublon.
- Le JSON local peut contenir des noms de cotes, de configuration et des mesures de CAO. Ne pas le publier ni le transmettre à un service distant sans autorisation.

Les tests unitaires sur objets COM simulés couvrent notamment les retours `PyIUnknown`, la conversion en interfaces typées, l'accès aux entités, les erreurs d'API et les cas `face partagée malgré des valeurs différentes`, `faces distinctes de même rayon`, `comparaison non prise en charge`, `configuration différente ou absente`, `face non cylindrique` et `référence manquante`. Ils **ne remplacent pas** une exécution avec SOLIDWORKS 2023 SP5.0.

Deux exécutions réelles ont été faites sur le plan fourni. La première, avant correction, n'a extrait aucune entité et n'était pas concluante. Après typage explicite des interfaces COM, la seconde a parcouru 31 dimensions : 30 ont des entités retournées, 10 candidats cylindriques ont été décrits et 44 comparaisons ont toutes retourné `different_persistent_faces`. Aucune face commune n'est donc confirmée. `RD19` et `RD4` partagent toutefois le même axe et le même rayon calculés ; comme leurs faces persistantes diffèrent, leur identité de caractéristique doit être vérifiée par le BE. Un seul retour `None`, des silhouettes et certains types d'entité non traités restent non résolus. Les empreintes SHA-256 des références du JSON ne sont pas discriminantes dans cette exécution ; ne pas les utiliser comme preuve. Le compte rendu et les deux JSON autorisés sont dans [`docs/VALIDATION-SOLIDWORKS-2023-SP5.md`](../docs/VALIDATION-SOLIDWORKS-2023-SP5.md) et `reports/`.

Depuis la racine du dépôt, les tests sont lancés avec :

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
