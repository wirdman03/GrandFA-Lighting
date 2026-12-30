# Copier une correction entre projecteurs

Dans **Projecteurs → Calibration et cellules…**, la commande **Copier…** reprend la courbe, les bornes ou les deux pour un même attribut. Elle permet par exemple de reporter le réglage d’intensité d’un appareil de référence sur les autres appareils d’un pont.

**La calibration agit aussi sur le direct en mode aveugle.** Une fois la copie confirmée, la prochaine trame peut déjà changer la lumière ou la position. Vérifier l’identité physique des appareils et, pour PAN et TILT, le sens des courses. Des bornes inversées peuvent inverser le mouvement.

## Préparer les cibles

1. Dans la [fiche d’étalonnage](calibration-ui.md), saisir l’ID source, choisir l’attribut et cliquer sur **Lire les réglages**. La source est la correction appliquée dans le spectacle en mémoire. Aucune sauvegarde sur disque n’est nécessaire pour la consulter.
2. Cliquer sur **Copier…**. Si une courbe, un point ou des bornes sont en préparation, la fenêtre demande d’abord de régler ce brouillon. Pour le garder, terminer la saisie et appliquer les réglages voulus sur la source, ce qui peut déjà modifier le direct. Pour l’abandonner, relire la fiche et choisir de remplacer les saisies locales. Les réglages de repos, de parent et d’inhibition ne font jamais partie de la copie.
3. Saisir les ID des cibles, séparés par des espaces ou des virgules. Par exemple **4, 2, 10-12** désigne les cinq ID 4, 2, 10, 11 et 12 dans cet ordre. Une copie accepte 1 à 32 cibles distinctes entre 1 et 65 535. Exclure l’ID source, les zéros initiaux et les plages décroissantes.
4. Choisir **Courbe** pour garder les bornes de chaque cible, **Bornes** pour garder sa courbe, ou **Courbe et bornes** pour remplacer les deux. **Défaut** désigne une droite sans points personnalisés. Copier un réglage par défaut retire une correction existante pour la composante choisie.
5. Cliquer sur **Aperçu**. L’ouverture, la frappe, la sonde et l’aperçu n’envoient aucun niveau aux projecteurs.

## Lire la comparaison

Dans la colonne **Différence**, chaque ligne indique les composantes qui changeraient, une identité ou un obstacle. Deux courbes ayant autant de points peuvent être différentes. Choisir une ligne pour comparer les valeurs exactes. Les points sont donnés sous la forme entrée → sortie, sur 0 à 65 535. Les listes avant et après défilent ensemble par rang. Deux points sur la même ligne peuvent avoir des abscisses différentes.

Le graphe montre la correction totale sur l’ID choisi, en doré avant et en vert après. L’entrée augmente de gauche à droite et la sortie de bas en haut. Les bornes sont appliquées après la courbe. La **Sonde locale** calcule un résultat théorique pour l’entrée choisie après mélange et masters. Elle ne relève aucune adresse réelle. Elle indique les codes DMX en 8 bits ou les deux octets fort et fin en 16 bits. Un DIM virtuel module les couleurs additives sans octet de gradateur propre.

Par exemple, avec une entrée de 65 535, une courbe se terminant à 32 768 et des bornes de 0 à 32 768, la correction donne 16 384. Le code sur 8 bits vaut alors 64. Sur 16 bits, le couple fort et fin vaut 64 et 0.

Un ID absent, un attribut manquant, une différence de DIM virtuel, de largeur ou de mode bloque **tout le lot**. Les placements importés font aussi l’objet d’un contrôle de compatibilité. **Retirer la ligne** modifie uniquement la liste des cibles proposée. Demander un nouvel aperçu après chaque changement. Si tout est identique, aucune copie n’est possible. Si les corrections dépassent les 4 096 octets d’un lot, les répartir en lots plus petits. Chacun formera une édition indépendante.

## Confirmer et contrôler

- **Vérifier la copie…** affiche la source, l’attribut, les composantes demandées et les seuls ID qui changeraient. Le tableau et la sonde restent consultables. **Annuler** ou **Échap** abandonne la proposition sans modifier le spectacle.
- **Confirmer la copie** transmet le lot une seule fois. Le moteur contrôle la révision et la liste ordonnée, puis remplace ensemble les corrections. La lecture en cours continue. Les autres attributs, les liens entre cellules et les groupes restent en place. Une seule annulation ou un seul rétablissement porte sur toute l’édition.
- Le panneau ne réutilise aucun aperçu après modification des champs, changement de fiche, expiration de deux minutes, arrêt général ou rupture de liaison. **Relire la fiche** permet de repartir des valeurs appliquées. Après toute copie, vérifier les cibles avec leur ID dans la fiche.
- Un ordre déjà envoyé peut avoir abouti, même si son accusé manque après cinq secondes. Contrôler le résultat avant tout nouvel essai. Une alerte de suspension de la sauvegarde automatique après application indique qu’une commande a déjà pris effet. Vérifier la correction et sauvegarder le spectacle.

## Vérification sans matériel

Les essais Tk couvrent les refus et les confirmations périmées. Les essais sur le moteur vérifient notamment le DIM virtuel, les octets PAN inversés, les 32 cibles, les trames en aveugle, la concurrence, l’historique et la sauvegarde. Toutes les fenêtres restent masquées et les données sont synthétiques. Le [contrat du moteur](calibration-lots.md) détaille les contrôles des profils et du lot.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2
cargo build --locked --offline --release
python3 -B tests/calibration_batch_ui.py
python3 -B tests/calibration_batch_live.py
python3 -B tests/calibration_ui.py --pipes
~~~
