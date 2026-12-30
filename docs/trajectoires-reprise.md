# Reprendre un axe pendant deux mouvements

**La pause conserve le temps joué. Modifier les pas d’un motif partagé peut quand même déplacer les appareils en pause.** Avant de confirmer dans **Édition de cycle**, vérifier le numéro du motif et les autres lectures qui l’utilisent. Pour reprendre seulement le panoramique d’un appareil, sélectionner son ID, relire le motif et conserver les pas. Choisir PAN et l’horloge souhaitée. La confirmation porte sur un axe de cette sélection.

## Après le rattachement

1. Rouvrir le même dossier et vérifier la continuité du moteur. Dans les [exécuteurs](wing.md), relire les niveaux et les cibles avant de reprendre les faders. Les anciens contacts ne restent pas armés.
2. Dans **Trajectoires Pan / Tilt**, lire les deux affectations sur la sélection. Une horloge sous PAN et « Sans lien ici » sous TILT peuvent coexister avec deux axes encore en lecture dans une cue. [Reprendre la paire](relecture-trajectoires.md) refuse dans ce cas de reconstruire une trajectoire liée. Le brouillon reste intact.
3. Pour voir la contribution de la cue, consulter la ligne jouée dans les parties. Pour identifier la source retenue, contrôler l’attribut dans les priorités. Si le programmeur prend PAN et conserve les mêmes pas, la cue sous-jacente continue sa progression. Retirer cette affectation peut rendre la main à une valeur différente.
4. Refaire la confirmation si la sélection, les pas ou l’affectation changent. Un aller-retour PAN → TILT → PAN pendant la question invalide l’accord, tout comme un arrêt général, un détachement ou la fermeture de l’éditeur. La sonde graphique reste locale. La relecture d’une paire vérifie encore les deux motifs et la sélection. Le moteur refuse une écriture sur une ancienne révision.

Cette reprise suppose que le processus de lecture est resté actif. Le [chargement d’une sauvegarde](temps-conduite.md) repart à l’arrêt. L’essai ci-dessous superpose un axe de programmeur à une cue. Pour la rupture puis la reconstitution d’une paire FREE du programmeur, voir [Changer un seul axe](trajectoire-partielle.md).

## Contrôle sur moteur privé

Le parcours automatisé utilise deux pupitres Tk masqués, l’un après l’autre. Le premier lance les cues 23:10 et 7:5 depuis deux exécuteurs. Des contacts synthétiques simultanés traversent les valeurs affichées de deux faders. Chaque fader envoie son niveau de capture, puis sa destination. Les codes DIM passent de 32 896 à 48 830 sur la séquence 23 et de 16 448 à 7 710 sur la séquence 7. PAN et TILT continuent au même rythme.

| Cue | ID en ordre de sélection | Univers et départs | Phases de départ |
| --- | --- | --- | --- |
| 23:10 | 2, 1 | 1.011, 1.001 | 15°, 105° |
| 7:5 | 4, 3 | 3.507, 3.001 | 75°, 165° |

Chaque axe parcourt deux rampes linéaires de 180 ms. PAN va de 1 000 à 11 800 puis revient. TILT va de 2 000 à 9 200 puis revient. Dans la première paire de trames simultanées, les deux TILT décalés de 90° donnent une phase unique pour chaque séquence à la milliseconde près. Le test vérifie cette propriété sur les 360 positions, y compris aux sommets. Il prédit ensuite les octets des deux univers à partir des seuls écarts de date moteur. Les six octets de chaque appareil sont dans l’ordre DIM fort, PAN fin, TILT fort, PAN fort, DIM fin, TILT fin. Le dernier atteint l’adresse 512.

Le PAN du seul ID 2 passe au programmeur sur SYNC2, gelé à l’origine avant toute affectation. Il vaut 1 900. Le pupitre se détache pendant une autre confirmation, avec les rails réactivés et deux contacts présents avant la capture. Le suivant retrouve le même processus, les mêmes ordres de départ 1 et 2 et des temps de lecture qui ont avancé. La revue et les contacts ont disparu. Le banc compte deux GO et quatre MOVE au total, en émission et dans les accusés. Aucun n’est réexpédié.

## Exemple mesuré en pause

La pause est commandée depuis le deuxième pupitre. Les positions exactes varient à chaque essai. Sur ce passage, le moteur a indiqué 2 150 ms pour la séquence 23 et 2 309 ms pour la 7. Les groupes d’octets sont en hexadécimal.

| Révision et geste | ID 2, univers 1, adresses 11 à 16 | ID 4, univers 3, adresses 507 à 512 |
| --- | --- | --- |
| 6 à 8, reprise puis changements de sélection | `BE 6C 08 07 BE 98` | `1E C8 1D 23 1E 10` |
| 9, les deux niveaux du motif PAN augmentent de 29 000 | `BE B4 08 78 BE 98` | `1E 10 1D 95 1E 10` |
| 10, annuler | `BE 6C 08 07 BE 98` | `1E C8 1D 23 1E 10` |
| 11, rétablir | `BE B4 08 78 BE 98` | `1E 10 1D 95 1E 10` |
| 12, annuler de nouveau | `BE 6C 08 07 BE 98` | `1E C8 1D 23 1E 10` |
| 13, effacer le programmeur synthétique | `BE 14 08 05 BE 98` | `1E C8 1D 23 1E 10` |

Pour le 2, assembler les octets 14 et 12 donne successivement 1 900, 30 900 puis, après retour et effacement, 1 300. Cette dernière valeur est celle de la cue à la position tenue. Le TILT reste à 2 200. Pour le 4, le PAN passe de 9 160 à 38 160 et le TILT garde 7 440. Chaque contrôle vérifie les 1 024 octets ainsi que les douze contributions de `PLAYTRACK`, leur temps local dans `RATEVIEW` et les propriétaires et valeurs de `TRACE`. Les deux conflits de sélection sont provoqués avant confirmation de la paire puis juste avant une édition PAN. La première tentative s’arrête à la relecture, la seconde reçoit un refus du moteur. Les deux laissent le mouvement intact.

## Reproduire

Avec le moteur optimisé déjà construit dans `target/release`, depuis la racine du projet, exécuter les commandes suivantes.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -B tests/trajectoires_reprise.py -v
```

Le test emploie le transport local du superviseur et un dossier de spectacle jetable. Les témoins échantillonnent les trames internes du moteur. Cette vérification ne mesure ni la continuité de chaque paquet sur un réseau, ni la réponse d’un écran tactile ou d’un appareil réel.
