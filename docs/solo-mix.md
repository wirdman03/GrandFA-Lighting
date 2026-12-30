# SOLO, FLASH et niveau réellement envoyé

**SOLO agit sur la couche des impulsions DIM.** Un projecteur hors de la sélection peut rester éclairé si FLASH le vise, si la vidéo ou le programmeur reprend son intensité, si une correction supérieure ajoute du niveau ou si un maintien est actif. Avant de conclure à un problème de patch, consulter `TRACE 1 DIM` en remplaçant 1 par l’ID concerné. Pour le diagnostic d’une cellule, consulter aussi le DIM de ses parents.

## Lire la trace

Exemple dans le scénario de vérification ci-dessous, pendant FLASH.

```text
OK TRACE 1 DIM owner=EXEC:2 value=30600 base=40000 priority=100 mode=HTP release=false adjust=-1000 adjust_owner=SEQ:2 adjust_release=false trim=0
```

- `owner=EXEC:2` identifie la case 2 qui fournit l’intensité. La trace ne donne ni sa page ni son geste. Si deux cases de même numéro sont tenues depuis des pages différentes, vérifier leurs affectations et les appuis en cours. La fenêtre [Exécuteurs](wing.md) relâche ses propres touches au changement de page. Une commande distincte de changement de page peut laisser d’autres appuis en cours.
- `value=30600` est le résultat sur 16 bits après corrections et gains applicables. En 8 bits, on lit 119, soit `77` en hexadécimal. En 16 bits, les octets sont `77` et `88`, même si le plan du projecteur les sépare.
- `base`, `priority` et `mode` décrivent ici la lecture absolue masquée. `adjust` et `adjust_owner` décrivent la correction signée de lecture. La correction de −1 000 reste visible dans la trace pendant FLASH. Le FLASH contient déjà les 54 000 et la correction de −3 000 de sa propre cue. L’inhibiteur à 60 % donne 30 600. Ajouter encore −1 000 au calcul donnerait un résultat erroné.
- `release` et `adjust_release` signalent les fondus de restitution des deux couches. Une lecture peut continuer son fondu de STOP sous la touche. Le relâchement dévoile le niveau courant. `trim` indique la correction de sortie `REL`.

## Pourquoi une touche peut sembler sans effet

1. Vérifier que la cue contient du DIM absolu. Les appuis prennent aussi sa correction DIM. Le fader de la séquence de cette cue peut être à zéro. Les faders et [masters de lecture](priorites.md) restent actifs sur les séquences lancées par GO.
2. Pour un même appareil, la valeur la plus forte parmi les impulsions qui le visent gagne. Si au moins une touche SOLO est tenue, les autres appareils reçoivent zéro sur cette couche. Le panoramique reste indépendant. Une correction SUPER seule peut encore ajouter 10 000 à un voisin dont le SOLO a ramené la base à zéro.
3. Rechercher `VIDEO`, `VIDEO:ARTNET:5` ou `PROGRAMMER` dans `owner`. Une [entrée déléguée](routes.md) peut garder la main pendant son fondu de retour. La destination est recalculée si une touche est libérée entre-temps. Une valeur absolue SUPER peut masquer ces sources et les touches. Vérifier aussi les [maintiens et le repérage](reperage.md).
4. Lire les inhibiteurs, le grand master et la calibration. Le plus strict des inhibiteurs de l’appareil s’applique. `EXEMPT` retire uniquement le grand master. Un SOLO sur une cellule peut éteindre son parent. Le DIM de la cellule vaut alors zéro malgré `owner=EXEC:…`. Ses canaux de couleur additifs soumis au DIM virtuel peuvent aussi tomber à zéro.

## Repères du scénario isolé

Les séquences 9 et 2 sont lancées dans cet ordre. À rang 100, le HTP de la 9 donne 40 000 et la 2 fournit la correction de −1 000. Les projecteurs 1 et 2 appartiennent à deux groupes inhibés à 80 % et 60 %, le 3 uniquement au premier. Les trois colonnes indiquent les niveaux `value` après gains.

| Situation | ID 1 | ID 2 | ID 3 |
|---|---:|---:|---:|
| Lectures seules | 23 400 | 23 400 | 31 200 |
| FLASH page 1, case 2 | 30 600 | 30 600 | 31 200 |
| SOLO page 2, case 6, FLASH toujours tenu | 30 600 | 30 600 | 50 720 |
| Entrée vidéo à 34 817 sur le premier appareil | 20 890 | 30 600 | 50 720 |
| Après retour vidéo, rang 180 sur la 2 et grand master à 47 100 | 21 992 | 21 992 | 36 452 |
| FLASH relâché, SOLO maintenu | 0 | 0 | 36 452 |
| Désaffectation du SOLO, la 2 LTP de rang 180 reprend la main | 5 318 | 5 318 | 7 091 |

L’ID 1 utilise les adresses 509 et 512 de l’univers 1. L’ID 2 utilise l’adresse 1 sur 8 bits et l’ID 3 les adresses 2 et 3 sur 16 bits. L’entrée de l’univers 2 est un paquet ArtDmx construit en mémoire. Son maintien de 250 ms et son retour de 500 ms sont vérifiés sur les dates de trame du moteur. Le scénario annule la désaffectation, appuie de nouveau sur SOLO et relâche l’ancien geste. Le nouvel appui reste actif jusqu’au rétablissement de la désaffectation. La sauvegarde manuelle garde les réglages et l’affectation finale, sans les appuis ni les échantillons externes.

## Reproduire les contrôles

Depuis la racine avec les outils de développement du projet.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test -j2 --locked --offline --test solo_mix
cargo build -j2 --locked --offline --release
python3 -B tests/solo_mix_protocol.py
```

Le test à temps imposé complète les [comparaisons de priorités](oracle-priorites.md). Son tableau principal combine dix cas de lecture, six états du programmeur, cinq réglages de gains et dix-huit instants. Il compare au total 43 200 lignes TRACE et contrôle les deux univers complets à chacun des 5 400 instants. Les cas complémentaires vérifient les cellules, le STOP masqué, les contacts distants simulés et le même calcul avec huit puis neuf lectures absolues.

Le test du processus utilise le moteur optimisé et un dossier éphémère. Il observe les trames du moteur sur sa sortie texte. Ces deux contrôles fonctionnent sans port ouvert, sans MadMapper externe et sans projecteur. Ils ne mesurent ni le signal sur un câble DMX, ni la lumière produite.
