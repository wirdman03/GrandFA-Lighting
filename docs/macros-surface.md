# Macros du pupitre et Xkeys

La grille affiche les numéros de macros du spectacle et le nombre d’actions. La
plage en tête permet de choisir le premier numéro. Les flèches avancent du nombre
de cases visibles. Les touches 291 à 298 reprennent les huit premiers numéros,
puis 191 à 198 les huit suivants, même sur une grille étroite. Les numéros libres
gardent leur place. Le moteur ne communique aucun nom pour une macro mémorisée.
Le nom d’un modèle local appartient au fichier de l’Atelier.

Toucher une case libre prépare ce numéro dans un nouvel Atelier. Un Atelier
déjà ouvert conserve son brouillon, sa cible et son opération. En mode aveugle,
les raccourcis sont inactifs et la grille renvoie vers l’Atelier.

## Relire avant d’exécuter

1. Choisir la case occupée ou la touche associée. L’aperçu présente la sélection
   initiale, les actions, leur portée et les canaux DMX modifiés. Les sélections de
   plus de 16 projecteurs indiquent les 16 premiers et l’effectif total.
2. Lire les écarts du programmeur à 0 ms sur deux copies du journal. Ce calcul
   porte sur l’univers affiché. Les lectures en cours et entrées extérieures
   peuvent changer le rendu réel. Une macro sans écart visible peut encore
   modifier des mémoires, des appels vidéo ou d’autres univers.
3. Choisir **Annuler**, **Atelier…** pour approfondir la lecture, ou **Exécuter
   la macro**. Le contrôle expire au bout de 60 secondes. Un changement de
   cible, de révision ou de processus impose un nouvel aperçu. Après une perte
   de liaison ou de réponse, vérifier le spectacle avant toute nouvelle demande.

## Intégration

- Instancier `MacroPool(v)` et appeler `tick(time.monotonic())` depuis le cycle
  du pupitre. La lecture exige une vue à jour et soit `v.keys`, soit une grille
  visible selon `v.screen.uses("macro")`. L’index utilise exclusivement
  `desk.poll_display("ACTIONVIEW 0 <début> <tag>")`, avec début multiple de
  64 entre 0 et 65 472 et tag positif sur 64 bits. Les pages contiennent les
  macros triées. Une recherche dichotomique résout les numéros éloignés.
- Appeler `draw(p, box)` pour la grille. `shortcut(code)` renvoie un objet
  immuable avec `number`, `caption`, `detail`, `tip`, `key`, `enabled` et
  `selected`. Mémoriser la clé active à l’appui et lui appliquer `action(key)`
  au relâchement validé. Les clés du module commencent par `xkey:`.
- Transmettre les lignes à `receive(line)` avant les autres dialogues. Un retour
  vrai consomme la réponse privée. Les réponses `ACTIONEDIT` suivent le circuit
  habituel du bureau pour l’historique, les alertes et les sauvegardes.
- La lecture ciblée passe par `ACTIONVIEW`, puis `ACTIONDIFF`. La confirmation
  lance `ACTIONCHECK` pour comparer le contenu relu à celui affiché. Un seul
  `ACTIONEDIT <révision> <tag> RUN <numéro>` peut suivre. Le moteur vérifie
  encore cette révision avant l’écriture. Aucun renvoi automatique après 10 s
  sans réponse.
- L’aperçu possède un cadre Tk enfant de la racine et réserve `v.modal == "macro"`.
  Ne pas dessiner de fenêtre générique par-dessus. Appeler `cancel()` sur Échap
  ou perte de focus réelle de la racine, et `reset()` à la fermeture ou au
  remplacement du moteur.

Le test `python3 -B tests/surface_macros.py` utilise Tk masqué, le binaire de
production local et des spectacles temporaires dans `.tmp`.
