# Régler le tour et la largeur des pas

Dans **Vues → Édition de cycle**, lire le motif ou un numéro libre. Préparer les niveaux et les courbes dans le [tableau des pas](cycles-ui.md), puis ouvrir **Durée et largeurs…**. Si un pas est en cours de saisie, le valider avec **Ajouter** ou **Modifier**, ou abandonner sa saisie avec Échap.

Le panneau part du **brouillon local**, y compris ses modifications déjà validées. Il change la durée propre d’un motif absolu ou relatif de 2 à 64 pas. Il laisse intacts les niveaux signés ou absolus, les courbes, l’ordre, la phase, l’écart entre rangs, l’horloge et les vitesses de groupe.

## Préparer un chenillard

1. Sur un numéro libre, choisir le modèle **Chenillard**. Le pas haut de 250 ms et le pas bas de 750 ms totalisent 1 000 ms.
2. Dans **Durée et largeurs…**, choisir **Tempo en BPM**, saisir **120** et choisir **4 temps**. Le tour vaut désormais 2 000 ms à vitesse nominale. **Proportions actuelles** propose 500 puis 1 500 ms.
3. Sélectionner la première ligne puis **Fixer un pas en %** et saisir **12,5**. Le premier pas dure maintenant 250 ms et le second 1 750 ms. Les deux fondus restent nuls. Le changement de niveau reste instantané.
4. Comparer les tracés. La courbe or représente le brouillon d’origine, la verte la proposition, et le fond éclairci repère le pas sélectionné. Chaque tracé occupe un tour complet à phase nulle. Ils peuvent donc se superposer quand la vitesse seule change. La durée chiffrée au-dessus du tableau fait foi.
5. Choisir **Reporter dans le brouillon…**, puis confirmer. Aucune commande ne part. Dans l’éditeur, vérifier les différents rangs avec la sonde. **Annuler le dernier geste** restaure toutes les durées en une fois. Le bouton **Annuler** et Échap dans le panneau abandonnent la proposition avant le report.

Seul l’enregistrement séparé dans l’éditeur change le spectacle. **Modifier un motif partagé peut changer les lectures en cours, même en aveugle.** Vérifier son numéro et la confirmation de remplacement. Pour préserver les autres usages, lire un numéro libre en conservant les pas locaux puis enregistrer cette copie.

## Choisir la durée

- **Millisecondes** accepte un entier jusqu’à 4 294 967 295. Chaque maintien ou fondu positif doit garder au moins 1 ms. Un cycle de 64 pas avec un maintien et un fondu à chaque pas exige donc au moins 128 ms.
- **Tempo en BPM** accepte de 30 à 300 avec trois décimales au plus. Le point et la virgule sont admis. Le menu reprend les divisions de [Tempo par frappes](frappe.md), d’un quart de temps à 32 temps par tour. Choisir **1 temps** si chaque pulsation doit lancer un tour.
- Le calcul exact donne `60 000 × temps par tour / BPM`. Le tour est ensuite arrondi à la milliseconde la plus proche, une demi-milliseconde vers le haut. À 128 BPM sur deux temps, 937,5 ms devient 938 ms. Le panneau signale un retard de 0,5 ms par tour à 100 %.

La durée demandée s’entend toujours **à 100 %**. Sous SYNC, le panneau indique aussi le temps du tour pour la vitesse saisie dans l’éditeur. À 150 %, un tour de 900 ms prend 600 ms. À 0 %, l’aperçu est gelé. Une vitesse indiquée « en préparation » peut différer du groupe en lecture. Pour agir sur la vitesse de tous les motifs du groupe, utiliser séparément **Appliquer la vitesse**. Sous TC, l’aperçu suppose une progression régulière du timecode.

## Répartir les millisecondes

La largeur d’un pas est la somme de son maintien et de son fondu vers le pas suivant. Le dernier rejoint le premier. Le tableau indique les largeurs avant et après, puis les **maintien et fondu proposés en ms**, et la part du tour, arrondie pour l’affichage. Choisir une ligne au clic ou avec les flèches pour voir ses anciennes durées sous le tableau.

| Répartition | Calcul |
| --- | --- |
| Proportions actuelles | Chaque pas reçoit une part proportionnelle à sa largeur dans le brouillon d’origine. |
| Pas égaux | Chaque pas a le même poids. Les largeurs finales diffèrent d’au plus 1 ms. |
| Fixer un pas en ms | La ligne sélectionnée reçoit exactement la durée saisie. Le reste se répartit au prorata des autres pas. |
| Fixer un pas en % | La part de la ligne sélectionnée va de 0,01 à 99,99 %. Sa largeur est arrondie à la milliseconde la plus proche, demi vers le haut, puis fixée comme ci-dessus. |

Une seule ligne se fixe à la fois. Changer de ligne déplace la contrainte. Chaque essai repart des durées initiales du panneau, sans cumuler les arrondis. Les champs en ms et en % gardent chacun leur saisie. Si la ligne fixée ou le reste du tour manque de place, le panneau indique les durées possibles et bloque le report.

Les pas dont la part exacte tombe sous leur minimum reçoivent d’abord ce minimum. Le calcul reprend sur les pas restants. Pour finir, les parts entières sont attribuées et les millisecondes restantes vont aux plus grands restes fractionnaires. En cas d’égalité, le premier pas du tableau est prioritaire. Trois pas de même poids sur 8 ms donnent 3, 3 et 2 ms.

Dans chaque pas, le maintien reprend son ancienne proportion arrondie à la milliseconde la plus proche, demi vers le haut. Le fondu reçoit le complément. Toute durée nulle reste nulle. Si un segment positif disparaîtrait par arrondi, le calcul lui réserve 1 ms. **Proportion arrondie** signale un changement de rapport dans la ligne choisie. Les motifs PATTERN ont des durées entières, à la différence des frontières fractionnaires du [PHASER historique](phaser.md).

## Contrôles et limites

Un pas de moins de 25 ms à la vitesse choisie peut passer entre deux trames à 40 Hz. Le tracé est un aperçu local. Les priorités, les plafonds et l’encodage de la sortie continuent de s’appliquer dans le moteur.

L’éditeur suspend lecture et enregistrement pendant la comparaison. Une modification du motif ou de la révision, ou la perte de liaison, invalide la proposition. Relire le motif si nécessaire. Une confirmation modifiée entre-temps ou ouverte depuis au moins 60 secondes doit être reprise. Aucun geste n’est répété automatiquement. Le report fait partie des 32 gestes locaux annulables de l’éditeur. Après enregistrement accepté, utiliser l’annulation du spectacle.

L’éditeur réduit le tracé et resserre ses commandes quand l’espace disponible diminue. Le panneau garde au minimum la place réclamée par les contrôles du thème. Des polices agrandies ou une surface utile réduite par les barres du système peuvent imposer plus de place que les dimensions nominales.

Le banc tests/cycle_width.py emploie des fenêtres masquées et un spectacle temporaire. Il vérifie notamment les bornes, les durées nulles, les confirmations interrompues, le redimensionnement et les 512 octets de chaque trame de contrôle d’un motif relatif de 64 pas. Après construction du moteur optimisé, depuis la racine du projet, lancer les commandes suivantes.

```sh
mkdir -p .tmp
TMPDIR="$PWD/.tmp" python3 -B tests/cycle_width.py
TMPDIR="$PWD/.tmp" python3 -B tests/pattern_ui.py --pipes
TMPDIR="$PWD/.tmp" python3 -B tests/tap_ui.py
```
