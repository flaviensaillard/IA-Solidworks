# Règles du dépôt — à lire avant toute modification

1. Chaque type de cotation est une FAMILLE indépendante : tournage, fraisage,
   tôlerie, mécano-soudure, etc.
2. Une famille a ses propres seuils et heuristiques. Aucun réglage partagé ne se
   modifie pour faire marcher une famille.
3. `tests/golden/` contient les résultats de référence. Ils ne se modifient
   JAMAIS sans accord explicite de l'utilisateur.
4. Avant de rendre une modification : `python tests/run_regression.py` doit être
   vert. Si ce n'est pas vert, la modification est refusée.
5. Si le tournage se met à échouer, c'est une casse, pas une référence périmée.
6. Ne jamais rendre un test plus permissif, ni supprimer un test, pour le faire
   passer.
7. Un commit = un chantier. Jamais une correction de règle et une modification
   d'infrastructure dans le même commit.
8. Si un plan relève de plusieurs familles (pièce tournée avec un méplat fraisé,
   par exemple), le signaler au lieu de deviner.
9. Chaque réponse commence par une ligne d'état, avant toute autre chose :
   `[Famille: X] [Référence: N/N vert le JJ/MM] [Étape: k/n]`
   Si la ligne ne peut pas être remplie avec certitude, le dire.
10. Chaque nouvelle famille de cotation arrive avec ses propres plans de
    référence dans `tests/golden/` et sa ligne dans `FAMILLES.md`.
11. Fin de session : mettre `ETAT.md` à jour, avec la sortie brute de la
    vérification (pas un résumé).
