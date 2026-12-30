# Changer de référence pendant un fondu

**Une reprise de lecture doit conserver jusqu’à la fraction de battement.**
Pour deux frappes espacées de 333 ms, le transport joue 500 ms en 333 ms.
Après 1 ms de lecture, une pause puis 332 ms de reprise, le repère à 500 ms
doit partir une seule fois dès ce dernier rendu.

## Les trois horloges du pupitre

| Réglage | Ce qui progresse | Ce qui se passe à la reprise |
| --- | --- | --- |
| `RATESEQ`, `HOLDSEQ` | Délais, fondus de la séquence, `PHASER` et cycles `FREE` | La position locale est conservée au centième de milliseconde. Un GO lève la pause et reprend le taux courant. Après un STOP de la séquence, le départ suivant revient à 100 %. |
| `SPEED 3` | Affectations `SYNC3` des couches absolues et relatives | Zéro fige la phase de ce groupe. Le prochain taux s’applique depuis la position acquise. Une pause locale de la séquence ne fige pas le groupe. |
| `TC` | Cycles affectés à la frise, niveaux de piste et position des repères | Le transport suit la position corrigée de la référence. La perte gèle cette position. Une correction peut replacer un motif immédiatement. |

Le fondu vers une cible animée suit le temps local de la séquence. La cible
elle-même est évaluée à l’heure de son horloge. Le niveau peut donc changer
pendant une pause locale si la cible utilise `SYNC3` ou `TC`. Pour distinguer
les deux mouvements, lire `RATEVIEW`, `TC STATUS` et `TRACE`. Les temps de
[la séquence](vitesse-sequence.md) et les règles du [tempo](tempo.md)
s’appliquent séparément.

`PSMASTER` choisit l’horloge de l’affectation dans le programmeur. Passer
d’une source à une autre peut y repositionner le mouvement. Modifier le
maître dans une cue source avec `UPDATE` change le prochain rappel de la
valeur héritée. Le fondu déjà lancé garde son affectation. Le GO suivant
prélève les deux couches à l’instant du départ, puis rejoint les nouvelles
cibles. Voir [la vitesse du programmeur](vitesse-programmeur.md).

## Deux pertes de référence

Les exemples utilisent des temps simulés. La cue 41:1.25 hérite de
41:1.001. Le premier gradateur associe un cycle absolu `SYNC3` à
123,45 BPM sur trois temps et une correction `TC`. Le deuxième associe
un absolu `TC` à une correction `SYNC3` à 51,99 BPM. Le troisième porte
un `PHASER` local à 193,50 BPM. Dans l’univers 23, les deux octets du
premier gradateur sortent aux canaux 512 et 509.

| Temps moteur | Événement | Position TC | Gradateur 1 | Gradateur 2 | Gradateur 3 |
| ---: | --- | ---: | ---: | ---: | ---: |
| 121 ms | Pause de la séquence | 808 | 1 605 | 2 599 | 6 150 |
| 250 ms | Perte LTC après une étiquette à 650 ms corrigée de +37 ms | 937 | 2 669 | 3 838 | 6 150 |
| 271 ms | Reprise locale à 223 % | 937 | 3 022 | 3 762 | 6 150 |
| 300 ms | Nouvelle étiquette LTC à 700 ms | 737 | 4 002 | 2 518 | 10 200 |
| 320 ms | Repli volontaire en lecture interne à 90 BPM après retrait | 750 | 5 256 | 2 655 | 10 944 |
| 550 ms | ArtTimeCode à 1 100 ms corrigé de −31 ms | 1 069 | 28 722 | 20 279 | 29 407 |
| 950 ms | Nouvelle perte après une étiquette à 1 110 ms | 1 329 | 15 134 | 41 135 | 27 617 |

Une étiquette répétée ne prolonge pas le délai de 250 ms. Le retour de
937 à 737 ms replace les cycles TC immédiatement. Le repère à 790 ms,
déjà joué, ne repart pas au rattrapage. Après le retrait du maître,
`TC PLAY` reprend depuis la position déjà compensée. `TC STOP` réarme
la frise à zéro et laisse jouer les séquences lancées.

En marche arrière, à la position 1 200 ms le repère à 1 200 ms est encore
actif. À 1 199 ms le précédent reprend. Sous le premier repère, les lectures
confiées à la frise s’arrêtent. Un retour en avant les réarme. À position
égale, la séquence 41 part avant la 52. Voir [les corrections de position](latence.md)
et [la reprise externe](reprise-externe.md).

## Le repère à la limite de perte

Deux `TC BEAT` à 0 et 333 ms puis `TC PLAY` à 333 ms règlent la cadence
à 500/333. Un second `TC PLAY` à 334 ms ne doit pas décaler le repère.
À 999 ms moteur, deux périodes sans battement sont écoulées. La frise se
fige à **1 000 ms**, le repère à 1 000 est exécuté une fois et l’état
devient `LOST`. À la reprise, la première impulsion rend la main à la
dernière cadence. La suivante mesure la nouvelle période.

Auparavant, chaque commande tronquait un reste de division. La position
pouvait se figer à 999 ms et le départ rester en attente. Le transport
conserve désormais ce reste entre commandes, y compris pendant une pause
et un passage par `BPM` ou `RATE`. Une recherche, une nouvelle référence
de position ou un arrêt de la frise remplace la position. Le spectacle et
son format restent inchangés.

## Vérification hors ligne

```sh
cargo test --offline --locked -j2 --test tempo_reference -- --test-threads=1
cargo test --offline --locked -j2 --lib timecode:: -- --test-threads=1
```

Les huit essais calculent les phases sans
arrondir la période à la milliseconde, puis les niveaux des deux couches
avant addition. Ils contrôlent les 512 octets, les propriétaires, l’ordre
des départs, les liens vidéo simulés, les refus de commandes périmées,
l’annulation et la relecture du journal à froid. Le contrôle des frappes
fractionne chacune des 1 801 périodes de 200 à 2 000 ms. Le dernier
repère doit partir à 900 500 ms.

Ces essais injectent les références après décodage et ne mesurent ni un
signal physique, ni la latence d’une sortie, ni la cadence d’un projecteur.
