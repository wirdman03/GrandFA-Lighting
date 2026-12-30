# Phase globale du programmeur

La phase décale un mouvement qui existe déjà dans la sélection. Sur quatre
appareils avec un cycle absolu de DIM, cette commande distribue un tour à
partir de 0° si la révision courante est 42.

```text
PROGEDIT 42 PPHASE ABS DIM 0 THRU 360
OK PPHASE ABS DIM 0 THRU 360
```

L’édition s’applique au programmeur courant, direct ou aveugle. Le cycle
conserve son numéro, son horloge et son origine. Une onde `PHASER` conserve
ses niveaux, sa forme, sa largeur et sa période. Les motifs, presets, temps
individuels, valeurs de l’autre couche et cues existantes restent intacts.
Un nouveau `STORE` capture les phases des valeurs actives.

## Au pupitre

1. Choisir les projecteurs qui portent un phaser. Dans la barre compacte, toucher **Phaser Overall**. Le pupitre rappelle la dernière couche globale utilisée, initialement **Phase**. Choisir **Phase** au besoin pour lire le premier appareil de la sélection. Les couches [Speed et Speed Master](vitesse-programmeur.md) restent indépendantes. **Absolute** et **Relative** ciblent des programmations indépendantes.
2. Choisir la famille, par exemple Position. Toucher le nom de l’attribut ou sa roue. **Phase** ouvre le premier attribut disponible de la banque. Le champ accepte un angle entier entre 0 et 360°. Le bouton **180°** remplace le champ en cours.
3. Pour répartir les angles, choisir **Thru** puis saisir la deuxième borne. Les deux touches fléchées du pavé préparent un tour complet dans le sens choisi. **Please** valide toute la répartition en une fois. **Annuler** ou Échap abandonne la saisie.
4. Sur Dimmer, les six raccourcis sous les encodeurs appliquent directement leur valeur. À la roue, glisser vers la droite ou le haut pour avancer. Avec Maj ou la bague extérieure, dix pixels font un degré. Une valeur fixe n’a pas de phase à décaler. Une modification de sélection, de banque ou de spectacle rend le geste caduc.
5. Dans la feuille Fixture, choisir **Phase** ou **PhaseRel** pour contrôler la répartition réelle. **Values and Timings** rend les encodeurs aux niveaux. **Editor…** ou un second appui sur **Phaser Overall** ouvre l’éditeur de mouvement.

Maintenir **Link Phaser** ou glisser depuis le bouton pour choisir les attributs liés. Ces préférences sont indépendantes de **Link Timing** et de **Link Values**. Le filtre lui-même est celui du pupitre. Le statut Blind reste visible dans la saisie.

Exemple sur quatre rangs de même écart, avec la convention de tour du [guide de prise en main](https://help.malighting.com/grandMA3/2.5/HTML/qsg_phasers.html).

| Saisie | Premier | Deuxième | Troisième | Dernier |
|---|---:|---:|---:|---:|
| 0 Thru 360 | 0° | 90° | 180° | 270° |
| 360 Thru 0 | 0° | 270° | 180° | 90° |
| 0 Thru 359 | 0° | 120° | 239° | 359° |

Les essais `tests/surface_phase.py` lancent le pupitre masqué avec un moteur isolé. Ils vérifient la couche, les filtres, les angles, le rappel et le départ refusé sur sélection périmée. Les commandes suivantes détaillent le dialogue interne.

## Choisir les cibles

```text
PROGEDIT révision PPHASE ABS|REL attribut départ [THRU arrivée] [FEATURE|FILTER liste] [ACTIVE] [MULTI]
```

- `ABS` vise les ondes et les motifs absolus. `REL` vise les motifs relatifs.
- L’attribut de départ doit exister sur chaque projecteur sélectionné. Seul
  cet attribut est visé par défaut. `FEATURE` élargit la cible à sa famille
  parmi PAN/TILT, PANSPEED/TILTSPEED, C/M/Y ou R/G/B/W/LIME/A/UV.
- `FILTER` remplace la cible par la liste du filtre At. Écris les noms en
  ordre alphabétique, sans doublon ni espace, par exemple `FILTER B,G,R`.
- Les entrées statiques et les cases vides restent intactes. Sans option
  supplémentaire, une valeur inactive peut recevoir une phase et reste
  inactive. `ACTIVE` ne retient que les valeurs actives de la couche visée.
  `MULTI` ne retient que les motifs actifs de 2 à 64 pas. Les ondes
  synthétiques ne possèdent pas de pas programmés.
- L’absence de cible admissible, une syntaxe incorrecte ou une révision
  périmée font échouer toute l’opération. La commande intérieure tient en
  512 octets. Le journal contient un seul `PPHASE`, annulable et rétablissable
  en un geste. Le pupitre doit toujours passer par `PROGEDIT`. La commande
  intérieure seule sert à la relecture du journal. Les macros et `BATCH`
  ne peuvent pas l’appeler.

## Répartir les degrés

Départ et arrivée acceptent les entiers de 0 à 360 inclus. La lecture
renvoie 0 pour 360. La grille conserve ses rangs, y compris sur coordonnées
négatives, avec trous, blocs, ailes, décalage ou inversion. Les positions
écartées par un filtre ne resserrent pas la répartition. Sur un seul rang
la phase est celle du départ.

| Saisie | Quatre rangs consécutifs |
| --- | --- |
| `360` | 0, 0, 0, 0 |
| `0 THRU 360` | 0, 90, 180, 270 |
| `360 THRU 0` | 0, 270, 180, 90 |
| `0 THRU 359` | 0, 120, 239, 359 |
| `360 THRU 120` | 0, 280, 200, 120 |

Un tour complet exclut sa borne finale, les autres rampes l’incluent.
Le moteur interpole chaque rang séparément et arrondit au degré le plus
proche, les demis vers le haut, avant de réduire modulo 360. Au-delà de
360 positions, certains degrés se répètent. Pour une paire PAN/TILT,
`PATTERNVIEW … MOTION` restitue le départ et l’écart entiers lorsqu’ils
représentent exactement la rampe. Pour un tour sur sept rangs, les angles
0, 51, 103, 154, 206, 257 et 309 imposent des écarts différents. La vue
commune les indique comme `MIXED`. Deux affectations FREE indépendantes
restent indépendantes.

## Relire une banque

```text
PPHASEVIEW ticket révision premier nombre ABS|REL attribut [attribut …]
PPHASEVIEW 84 43 1 4 ABS DIM PAN TILT R G
OK PPHASEVIEW #84 43 1 4 0 ABS DIM@0@C17@1 PAN@90@H@2 TILT@-@S@1 R@-@-@0 G@-
```

La requête de 128 octets maximum porte sur un à cinq attributs distincts du
premier projecteur. Le ticket est un entier non nul sur 64 bits. La révision
est un entier sur 64 bits inférieur au maximum. Les entiers s’écrivent en
décimal sans signe ni zéro initial superflu. Le moteur vérifie la révision,
le premier identifiant et le nombre de projecteurs. La réponse reprend ces
champs, puis le témoin d’aveugle (0 direct, 1 aveugle), la couche et les
attributs dans l’ordre demandé.

Chaque cellule indique `attribut@degrés@nature@activité`. La nature vaut
`C` suivie du numéro du motif, `H` pour une onde, `S` pour une valeur
statique ou `-` pour une case vide. L’activité vaut 1 pour une valeur
active, 2 pour une inactive et 0 pour une case vide. Le tiret dans le
champ des degrés signale l’absence de phase. La forme courte `attribut@-`
signale un attribut indisponible sur ce profil.

Une erreur renvoie `ERR PPHASEVIEW #ticket motif`, avec `#0` si le ticket
est illisible ou la ligne trop longue. Le lecteur vérifie aussi le processus
d’origine et les champs de contexte avant d’utiliser la réponse. La lecture
ne change ni le journal ni l’horloge et ne consomme aucun départ de cue.
Une lecture du premier appareil ne décrit pas les autres rangs. Les couches
`PHASE` et `PHASEREL` de `SURFLAYER` détaillent les valeurs par appareil.

## Repères

Le [manuel grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/ws_eb_encoder_toolbar.html)
décrit les modes de liaison des encodeurs. Le [mot-clé Phase](https://help.malighting.com/grandMA3/2.5/HTML/keyword_phase.html)
illustre le tour de 0 à 360°. Les règles d’arrondi et de lecture ci-dessus
sont celles de Lanterne, cohérentes avec son [éditeur de phasers](phaser-surface.md).
