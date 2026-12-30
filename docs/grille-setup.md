# Déplacer un bloc de projecteurs dans Selection Grid

## Un déplacement à l’écran

1. Sélectionne les appareils. Touche **Selection** pour afficher la grille à la place de la feuille. Touche **Setup** dans la barre de titre. Les cases occupées sont encadrées en orange et le bouton Selection porte un trait jaune pulsé.
2. Touche les ID à déplacer ou trace un rectangle en partant d’une case vide. **Lasso** permet de partir d’une case occupée. **Plan** marque tout le plan XY, y compris les appareils hors champ.
3. Glisse un appareil marqué pour déplacer le bloc. Un appareil non marqué se déplace seul. Une touche sur une case vide déplace le bloc en prenant comme référence le dernier appareil marqué. Après un lasso, la référence est le premier appareil marqué dans l’ordre de sélection.
4. Vérifie la destination en cyan. **ΔZ−** et **ΔZ+** proposent un changement de plan. Une collision avec un appareil extérieur au bloc, une coordonnée hors limites ou une répartition impossible désactivent **Appliquer**.
5. Touche **Appliquer**, puis laisse la fenêtre relire la sélection. Une seule opération est envoyée. **Undo** rétablit la grille entière. **Redo** remet le bloc en place.

Les flèches déplacent la vue. Depuis zéro, va vers la gauche pour atteindre X négatif ou vers le haut pour atteindre Y négatif. **ΔZ−** peut proposer un plan Z négatif. Avant de préparer la destination, tu peux aussi glisser avec le bouton secondaire. La molette change le grossissement. Touche le titre pour retrouver le repère. Les commandes **Z−** et **Z+** changent le plan affiché.

**Échap** interrompt le geste. Selon le contexte, les appuis suivants défont la proposition puis les marques. **Annuler** abandonne la préparation. Un changement de fenêtre, de sélection ou de version du spectacle peut aussi invalider le geste. Vérifie le relevé avant de recommencer. L’absence de confirmation ne provoque jamais un second envoi automatique.

## Ce qui est enregistré

La commande change les coordonnées de la sélection courante. Elle conserve les niveaux, l’ordre de sélection et les groupes déjà enregistrés. Pour rappeler ce nouveau dessin par un groupe, enregistre le groupe après avoir vérifié la grille. Les prochains [réglages Align](encodeurs-ecran.md) suivent les rangs de cette grille. En mode aveugle, l’édition porte sur la sélection aveugle.

Une grille incomplète ou en cours de modification ne permet pas de confirmer un déplacement. Le pupitre contrôle l’identité du moteur, la révision, le mode aveugle, les positions attendues et les règles de répartition avant d’afficher une confirmation.

## Les outils à gauche dans Preset

La [barre d’outils du manuel grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/selection-grid-tool-bar.html) sert de référence pour la position des gestes. Dans **2 Preset**, agrandis la fenêtre **Selection Grid** par son coin inférieur droit pour voir les quatre colonnes à la fois. En format compact, la touche **1/4** change de page. Les deux gestes **Lasso** et **Plan Z** ouvrent directement le mode Setup décrit plus haut.

Pour préparer un chenillard, affiche les appareils dans la grille puis choisis le sens de lecture. Vérifie les rangs et le premier projecteur dans l’aperçu. **Annuler** referme cet aperçu sans écrire. **Appliquer** demande au moteur une seule modification de la sélection, contrôlée par la révision courante. Une nouvelle lecture vérifie toutes les positions, l’ordre et la répartition. Un **Oops** permet de revenir à la situation précédente. Les commandes saisies dans la ligne du bas s’appliquent directement.

| Colonne | Gestes de haut en bas | Résultat dans Lanterne |
| --- | --- | --- |
| 1 | FID, flèches horizontales, flèches verticales | Range les projecteurs sur une ligne à l’origine. Trie respectivement par FID, par ligne ou par colonne. Le tri spatial parcourt les plans Z dans l’ordre croissant. Ce sont les trois outils qui changent l’ordre de sélection. |
| 1 | Rapprocher, origine | Supprime les coordonnées inoccupées sur chaque axe, ou translate l’ensemble pour ramener les trois minima à zéro. |
| 2 | Gauche, centre, droite | Déplace chaque rangée de chaque plan Z sans modifier ses espaces internes. L’axe X sert de référence. En cas de demi-case, le centre est arrondi vers la gauche. |
| 3 | Transposer, rotation droite ou gauche, deux miroirs | Échange X et Y, tourne de 90 degrés, ou inverse un axe sur toute la sélection. Une rotation conserve le coin supérieur gauche de l’enveloppe. |
| 4 | ×2, ÷2 | Modifie les écarts X autour du minimum. Une division arrondit vers le bas et échoue si deux appareils devaient partager une case. La ligne de commande accepte aussi un facteur de 1 à 65 535. |
| 4 | Symétrie, figer | Centre les rangées sans arrondir, en doublant au besoin les écarts X. Figer matérialise les rangs de la répartition courante en X. Deux appareils de même rang occupent deux lignes successives, dans l’ordre de sélection. |

La mise en ligne, la transposition, les rotations et le gel des rangs réinitialisent la répartition sur **ORDER**. Les autres gestes conservent les paramètres de répartition et refusent une géométrie incompatible. **Figer** utilise les rangs calculés par Lanterne, y compris les blocs, groupes et ailes. L’effet des outils sur plusieurs plans ou sur une demi-case reste à confronter aux mêmes gestes sur une console.

Exemple hors ligne sur huit FID déjà patchés. La sélection commence par le 8. Les trois premières commandes changent les positions sans changer les niveaux. La dernière place les appareils en ligne par FID croissant pour un nouveau rappel.

```text
SELECT 8 THRU 1
GRID FIT 4 2
Grid "Multiply" 2
Grid "Linearize" "Numerical"
```

## Référence de conduite

Les gestes de sélection s’appuient sur le [mode Setup de Selection Grid](https://help.malighting.com/grandMA3/2.5/HTML/selection-grid-window-settings.html) et les [méthodes de sélection](https://help.malighting.com/grandMA3/2.5/HTML/operate_selection.html) du manuel MA 2.5. Ici le lasso marque un plan à la fois. Lanterne accepte les [coordonnées entières négatives](grille-signee.md) et demande une validation explicite. Chaque axe conserve jusqu’à 65 536 positions consécutives, trous compris.
