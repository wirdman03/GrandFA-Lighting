# Régler les deux pas d’une onde dans le programmeur

Sur une onde absolue `PHASER`, **Width** répartit la durée du tour entre
les deux pas. **Transition** règle la part du pas qui sert à rejoindre son
niveau, avant de le maintenir.

**Le premier réglage de Transition peut changer immédiatement le niveau
du direct.** Il fait passer les deux pas en transition entrante. La suppression
du dernier réglage rétablit le sens historique. Pour essayer sans modifier
le direct, travailler en aveugle.

## Depuis les encodeurs

1. Sélectionner les appareils portant l’onde, puis choisir **Absolute** et
   **Phaser Steps**. Passer à **Transition** ou **Width**. Si la lecture
   **Single Step** est déjà figée, la relâcher pour retrouver l’édition.
2. Les flèches autour de **Step 1 / 2** changent la cible du réglage.
   Toucher le numéro pour saisir le pas et valider avec **Please**.
   Le mouvement continue. **Hold Step…** ouvre
   l’écoute manuelle de 64 positions. En direct, cette écoute peut figer
   les niveaux sur scène.
3. Tourner la roue, toucher le nom de l’attribut ou utiliser une valeur
   rapide de Dimmer. Le pavé montre la cible et le mode Live ou Blind.
   Pour régler les deux transitions à la même valeur, activer **All**.
   Le raccourci **All** à droite du numéro ouvre directement une saisie vide.
   **Off** reprend le réglage de la source. Valider par **Please** ou
   annuler avec Échap. Une même action sur la roue prépare le nombre
   et attend aussi la confirmation. Aucun arrondi automatique n’est
   envoyé si la largeur affichée est fractionnaire.
4. Dans la feuille, choisir **Width** ou **Transition**, puis **Steps**.
   **Both** présente les deux pas dans l’ordre 1/2, **Step 1** et
   **Step 2** isolent la valeur en pourcentage. Cette lecture est
   indépendante du choix sur la barre. Un nom de courbe signale
   une transition native. **Width** donne la part du battement.

Le réglage **Link Phaser** est partagé avec Phaser Overall. Le filtre
**MultiStep Only** vise les cycles liés et ne s’applique pas à une
onde PHASER. Pour les motifs de 2 à 64 pas, voir les [transitions de cycles](transitions-cycles.md).
Choisir le premier appareil de la sélection pour la lecture
de la roue. La feuille montre les autres appareils. Si la sélection,
le spectacle ou la révision change pendant la saisie, rouvrir le pavé.

La disposition reprend la [barre d’encodeurs du manuel grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/ws_eb_encoder_toolbar.html).
Le choix du partage à durée fixe, les deux sens d’interpolation et
la confirmation des gestes sont propres à Lanterne. Pour régler la pente
au départ et à l’arrivée, voir [Accel et Decel](pentes-ondes.md).

## Lire la différence sur une seconde

L’onde de cet exemple compte deux battements à 120 BPM. Ses niveaux sont
0 et 60 000, sa phase est nulle et le premier pas dure 250 ms. Le second
dure donc 750 ms.

| Instant | SMOOTH source | Transition du pas 2 à 10 % |
| --- | ---: | ---: |
| 0 ms | 0 | 60 000 |
| 125 ms | 30 000 | 30 000 |
| 250 ms | 60 000 | 0 |
| 325 ms | 54 000 | 60 000 |
| 625 ms | 30 000 | 60 000 |
| 1 000 ms | 0 | 60 000 |

Sur l’onde historique, `SMOOTH` va du niveau du pas courant au niveau
suivant. `CHASE` tient le niveau du pas courant. Ces comportements restent
inchangés tant que les deux transitions sont sur **Off**, y compris après
une modification de largeur.

En mode entrant, le premier pas va du niveau du deuxième vers le sien.
Le deuxième va du niveau du premier vers le sien. À 10 %, il rejoint sa
cible pendant les 75 premières ms et la tient pendant les 675 ms restantes.
**0 %** atteint la cible immédiatement. **100 %** utilise toute la durée.
Un pas resté sur **Off** prend alors 100 % pour une source `SMOOTH`, 0 %
pour une source `CHASE`. Les interpolations sont linéaires.

## Largeur et mesure

Le manuel grandMA3 2.5 exprime la largeur en pourcentage d’un battement
et la transition en pourcentage du pas. [Phasers](https://help.malighting.com/grandMA3/2.5/HTML/phaser.html)
et [Measure](https://help.malighting.com/grandMA3/2.5/HTML/keyword_measure.html)
décrivent ces unités et le lien entre les pas et la mesure.

Lanterne conserve la durée du tour. Avec une [mesure](mesure-programmeur.md)
de M battements, les deux largeurs totalisent 100 × M. La saisie accepte
un entier entre 0 et ce total. L’autre pas prend le complément. **Off**
sur l’un des pas remet les deux au partage d’origine. Le paramètre
historique de `PHASER` reste la part du premier pas en pourcentage du tour.

- Avec deux battements, une largeur de 75 % sur le pas 2 laisse 125 %
  au pas 1. Ce dernier dure 625 ms à 120 BPM.
- Après passage à trois battements, la part de chaque pas reste identique.
  Le premier garde 5/8 du tour, soit 187,5 % d’un battement et 937,5 ms.
  Le moteur garde la fraction exacte jusqu’au calcul du niveau.
- Un pas de largeur nulle est franchi immédiatement. En mode entrant, son
  niveau sert de point de départ au pas suivant, qui peut lui aussi
  rejoindre sa cible immédiatement. Les deux largeurs ne peuvent pas être
  nulles en même temps. La sortie physique peut manquer un passage plus
  court que son intervalle entre trames.
- [Single Step](pas-programmeur.md) permet toujours d’examiner le niveau brut
  de chaque pas, même si sa largeur est nulle. Le pas de l’édition est
  donné explicitement. La consultation manuelle, la phase et l’horloge
  restent indépendantes de cette cible.

## Commandes du pupitre

```text
PROGEDIT révision PSTEP ABS attribut 1|2 WIDTH entier|OFF [FEATURE|FILTER liste] [ACTIVE]
PROGEDIT révision PSTEP ABS attribut 1|2|ALL TRANSITION entier|OFF [FEATURE|FILTER liste] [ACTIVE]
```

Le moteur applique un geste à la sélection courante, y compris après
rappel d’un groupe. La commande intérieure tient en 512 octets.
Les [liaisons de la phase](phase-programmeur.md) s’appliquent. Les nombres
s’écrivent sans signe ni zéro initial. Chaque geste accepté produit une
seule révision et une entrée du journal.

- La source doit exister sur chaque appareil. Les valeurs fixes, presets
  et attributs vides sont ignorés. Les affectations inactives gardent
  leur état. `ACTIVE` limite aux valeurs actives.
- L’opération entière est refusée si un motif `CYCLE` figure parmi les
  cibles filtrées, si une mesure est trop courte pour la largeur choisie,
  si la révision est périmée ou si aucune onde ne convient.
- La couche relative reste intacte. Utiliser `PCSTEP` pour les transitions
  de `CYCLE` et le filtre `MULTI`. `THRU`, `ACCEL` et `DECEL` restent
  indisponibles avec `PSTEP`. Les courbes
  et fondus sortants des motifs restent accessibles dans
  [Phaser Editor](phaser-surface.md). Une commande `PSTEP` ne peut être
  insérée dans une macro ou un `BATCH`.

Exemple de réglage de la largeur du second pas puis de sa transition sur
l’appareil 1. Les révisions et la sélection sont à relire avant le geste.

```text
PROGEDIT 3 PSTEP ABS DIM 2 WIDTH 75
OK PSTEP ABS DIM 2 WIDTH 75
PROGEDIT 4 PSTEP ABS DIM 2 TRANSITION 10 ACTIVE
OK PSTEP ABS DIM 2 TRANSITION 10 ACTIVE
PSTEPVIEW 16 5 1 1 ABS DIM
OK PSTEPVIEW #16 5 1 1 0 ABS DIM@H@1@25@SMOOTH@2@125@2@-@10
```

## Relire depuis une surface

```text
PSTEPVIEW ticket révision premier nombre ABS attribut [attribut …]
OK PSTEPVIEW #ticket révision premier nombre aveugle ABS cellule …
ERR PSTEPVIEW #ticket motif
```

Même contrôle de ticket et de révision que [PSPEEDVIEW](vitesse-programmeur.md).
La requête tient en 128 octets et vise un à cinq attributs distincts du
premier appareil. Vérifier aussi la sélection, le processus, la banque et
le mode aveugle avant d’utiliser la réponse. Le premier appareil ne garantit
pas que les autres utilisent sa mesure ou le même sens de transition.

```text
attribut@H@activité@largeurSource@modeSource@M@n@Mref@T1@T2
```

- L’activité vaut 1 pour une valeur active et 2 pour une valeur inactive.
  La largeur source vaut 1 à 99 en pourcentage du tour. Le mode source
  vaut `SMOOTH` ou `CHASE`. M vaut 1 à 64 battements.
- Si une largeur a été réglée, Mref vaut 1 à 64 et n vaut 0 à 100 × Mref.
  Le moteur enregistre toujours le pas 1, même après réglage du pas 2.
  Sa largeur effective en pourcentage d’un battement vaut n × M / Mref.
  Sans réglage, n et Mref valent tous deux `-` et la largeur effective
  vaut largeurSource × M.
- T1 et T2 valent chacun `-` pour Off ou un entier de 0 à 100. Le mode
  entrant s’applique dès qu’une valeur est explicite.
- Les autres formes sont `attribut@Cnuméro@activité` pour un motif,
  `attribut@S@activité` pour une valeur statique, `attribut@-@0` pour une
  case vide et `attribut@-` si le profil ne fournit pas cet attribut.

La feuille demande `SURFLAYER WIDTHINFO`. Une largeur d’origine de 25 %
du tour sur deux battements se lit `1:H:W25/1:2`. Elle donne deux
valeurs de 50 et 150 % du battement. La vue historique `WIDTH` garde
`1:H:25` dans ce cas.

Dans `SURFLAYER WIDTH`, un partage explicite s’écrit `1:H:W125/2:4` pour
n = 125, Mref = 2 et M = 4. Dans `SURFLAYER TRANSITION`, `1:H:IN100/10`
indique les deux durées effectives en mode entrant. Le premier chiffre est
l’activité. Les formes historiques restent inchangées pour les réglages
absents.

## Sauvegarde et preuve de recette

`STORE` et `UPDATE` conservent les réglages actifs. Les cues existantes et
les définitions de motifs partagés restent intactes. Une nouvelle onde
repart des paramètres de sa source. Le moteur relit les anciens journaux.
Un moteur antérieur à `PSTEP` ne peut pas rejouer une telle édition.

Pour une onde éditée, `COOKPROOF` encode
`Hniveau1:niveau2:période:phase:Qxxxxxxxx` puis les suffixes habituels de
vitesse et de mesure. Les huit caractères après Q suivent l’alphabet
Base64 URL de la RFC 4648 avec `-` et `_`, sans remplissage. Ils codent six
octets en conservant la taille maximale des anciennes lignes.

| Octet | Valeur |
| --- | --- |
| 0 | Largeur source de 1 à 99, bit de poids fort à 1 pour SMOOTH |
| 1 | Mref de 1 à 64 ou 0 pour Off |
| 2 et 3 | n sur 16 bits non signés, octet de poids fort en premier |
| 4 et 5 | T1 et T2 de 0 à 100 ou 255 pour Off |

Le lecteur rejette une longueur ou un alphabet incorrect, une valeur hors
plage, n supérieur à 100 × Mref et le cas où Mref est nul et les deux
transitions valent 255. Ce dernier cas impose la signature historique.
`QmQIAAP__` conserve une largeur explicitement nulle sur deux battements.
`QmQIAff8K:B12050:M4` conserve le partage de l’exemple, le tempo de
120,5 BPM et une mesure passée à quatre battements.
