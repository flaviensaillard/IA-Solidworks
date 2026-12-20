# Validation de la sonde — SolidWorks 2023 SP5.0

**État : exécution COM réelle réussie, extraction des liens géométriques non concluante.**

**Essai :** 20 décembre 2026, plan `24-019-5298.SLDDRW` et pièce référencée `24-019-5298.SLDPRT`.

## Autorisation et traçabilité

L'utilisateur, technicien de bureau d'études et chargé du développement du projet, déclare disposer des autorisations nécessaires et donne son accord explicite pour analyser les fichiers fournis et consigner le résultat avec le projet. Le rapport brut est conservé dans [`reports/solidworks-probe-24-019-5298-2026-12-20-initial.json`](../reports/solidworks-probe-24-019-5298-2026-12-20-initial.json), conformément à ce feu vert.

- Version SolidWorks rapportée par l'API : `31.5.0` ; la cible du poste est SolidWorks 2023 SP5.0.
- Le plan a été ouvert par la sonde : `opened_by_probe: true`.
- Lecture seule demandée et rapportée : `read_only: true`, `opened_readonly_by_probe: true`.
- Empreinte SHA-256 du rapport : `10898cbe290074f11528a25c1afc69db6d2cb3ca15ebdf0c309e8a4ce51747af`.

## Résultat de la première exécution

- 31 dimensions affichées ont été parcourues dans cinq vues : 18 dans `Vue de mise en plan1`, 1 dans `Vue de mise en plan2`, 4 dans `Vue de mise en plan3`, 6 dans `Vue de mise en plan4` et 2 dans `Vue en coupe A-A`.
- Les valeurs système et plusieurs fragments de texte ont été lus. Trois annotations diamétriques affichent `Ø 8.1` : `RD19` dans `Vue de mise en plan1`, puis `RD3` et `RD4` dans `Vue de mise en plan3`.
- Pour les 31 dimensions, le tableau `attached_entities` est vide et une alerte locale signale l'absence d'entité retournée. `cylindrical_face_comparisons` est vide. Le tableau global `warnings` est vide, ce qui ne neutralise pas les alertes présentes sur chaque dimension.
- `annotation_name` et `position_mm` sont également nuls dans les 31 entrées.

## Interprétation et limites

Cette exécution confirme la connexion COM à SolidWorks, l'ouverture du plan en lecture seule, le parcours des vues/dimensions et la lecture de valeurs/textes. Elle **ne valide pas** l'extraction des entités géométriques ni l'identification d'un même repère physique. Les trois occurrences `Ø 8.1` ne prouvent donc pas un doublon.

La combinaison `annotation_name`/`position_mm` nuls et de tableaux d'attache vides est cohérente avec un problème de conversion des retours COM de `IDisplayDimension.GetAnnotation()` vers `IAnnotation`. Dans la version ayant produit ce rapport, certains appels optionnels pouvaient échouer silencieusement et apparaître comme des tableaux vides. C'est une hypothèse technique étayée par le rapport, **pas la preuve** que les cotes sont réellement détachées.

La sonde a depuis été corrigée pour convertir explicitement les interfaces retournées (`IDisplayDimension`, `IAnnotation`, `IDimension`) et pour distinguer une lecture en erreur, un retour `None` et un tableau effectivement vide. Il faut relancer cette version sur le même poste Windows avant de tirer une conclusion géométrique.

## Reprise de l'essai

Depuis la racine du clone Windows, mettre à jour la branche active puis relancer :

```powershell
git pull --ff-only
py -3.11 .\tools\solidworks_probe.py ".\24-019-5298.SLDDRW" --out "$env:TEMP\solidworks-probe.json"
```

Vérifier dans le nouveau JSON `attachment_status`, `attached_entities`, `cylindrical_face_comparisons` et les avertissements par dimension. Une comparaison `same_persistent_face` restera une preuve de face partagée, pas à elle seule une décision de conception sur le doublon.

Les 26 tests automatisés actuels (16 règles déterministes et 10 cas de sonde simulés) passent. Ils ne remplacent pas cette seconde exécution réelle sous SolidWorks.
