# Exec Time en conduite

**Exec Time** règle le fondu de base des prochains départs de cue. La
valeur va de 0 à 10 secondes, par millisecondes entières. La commande est
désactivée au démarrage. Un bouton sur Off conserve la durée choisie.
Elle ne change pas la valeur du grand master.

Le [manuel Time Control 2.5](https://help.malighting.com/grandMA3/2.5/HTML/masters_grand_time.html)
décrit les deux commandes de temps, les exceptions de lecture et l’option
de participation des séquences. Les choix de durée par partie, de garde
locale et de reprise décrits ici sont propres à Lanterne.

## Au pupitre

Dans la barre d’encodeurs, touche **Exec Time**. Le panneau **Global**
règle le temps commun. Choisis **On**, saisis la durée de 0 à 10 secondes
avec trois décimales au plus et valide par **Please**. **Off** redonne
aux prochains départs leurs temps enregistrés. Les fondus déjà partis
gardent leur durée.

Pour écarter une séquence, sélectionne-la, puis ouvre **Exec Time** et
touche **Use Exec Time** à côté de son numéro. Choisis **Off** dans cette
seconde fenêtre et confirme. Les autres séquences participantes gardent
le réglage global. Si la séquence n’existe pas encore, seul le temps
commun est réglable. Quand une exclusion s’applique, le bouton de la
barre le signale en jaune.

Le temps commun et la participation de la séquence se valident séparément.
Le bouton **↻** abandonne la saisie pour relire. **Cancel** ne modifie
rien. Les autres garde-fous sont communs avec [Prog Time](temps-prog.md).
La commande **Cue Parts** reste accessible dans la feuille Dimmer.

## Portée

- Une séquence participe par défaut. Retirer sa participation lui rend ses
  durées mémorisées pour les prochains départs. Changer la durée ou le
  bouton pendant une lecture laisse le fondu en cours se terminer.
- Chaque départ ordinaire capture son propre temps, y compris `GO`,
  `NEXT`, `BACK`, les gestes de l’exécuteur et du pupitre, un départ
  vidéo associé, une cue préparée, un enchaînement ou un repère de
  timecode. L’absolu et le relatif suivent la même règle.
- Quand **Exec Time** est actif sur une séquence participante, seule la
  durée de fondu de la source `CUE` change. Le délai reste celui de la cue.
  Une partie `PART` ou un temps individuel `KEY` garde son couple de temps
  complet, même si un des deux champs est hérité. Un fondu à 0 conserve
  donc le délai. `FAST` reste instantané, y compris sur les parties, et
  ignore les deux temps.
- L’attente `FOLLOW` enregistrée commence à la fin de la transition
  effective la plus longue, délai compris. La vitesse locale, sa fraction,
  la pause et la reprise continuent d’agir sur cette horloge. Les repères
  de timecode conservent leur date. Ils peuvent interrompre un long fondu.
- `HOLDVIEW`, `RATEVIEW` et `DESKVIEW` montrent la transition réellement
  lancée. Les feuilles de programmation et `PARTS` conservent les valeurs
  enregistrées. Les projections hors ligne, les preuves de recettes et
  l’aperçu issu du journal utilisent les valeurs mémorisées.
- Les priorités, les faders, HTP, LTP, SUPER, Flash et Solo, le relâchement
  et les départs vidéo ou MIDI gardent leurs règles propres. La commande
  de temps seule ne lance aucune cue et ne consomme aucun reçu.

## Dialogue local

```text
TIMEVIEW ticket séquence
TIMEEDIT ticket révision génération séquence EXEC ON|OFF ms
TIMEEDIT ticket révision génération séquence USE ON|OFF
```

Les entiers sont décimaux canoniques, sans signe ni zéro initial. Le
ticket est positif sur 64 bits. La séquence vaut 1 à 65 535 et la
durée 0 à 10 000. Limite de 96 octets par requête. `TIMEVIEW` et
`EXEC` restent accessibles sans séquence créée. `USE` demande une
séquence existante. La lecture est passive. La réponse indique à la
fois l’état global et la participation de la séquence demandée.

```text
TIMEVIEW 10 1
OK TIMEVIEW #10 revision=0 generation=0 seq=1 exists=0 use=1 exec=0 exec_ms=0 prog=0 prog_ms=0 blind=0
TIMEEDIT 11 0 0 1 EXEC ON 750
OK TIMEEDIT #11 revision=0 generation=1 seq=1 exists=0 use=1 exec=1 exec_ms=750 prog=0 prog_ms=0 blind=0
TIMEEDIT 12 0 0 1 EXEC OFF 750
ERR TIMEEDIT #12 temps modifiés, relire TIMEVIEW
```

`exists` indique la présence de la séquence, `use` sa participation,
`blind` l’espace actif du programmeur. Le champ `seq` ne désigne aucune
cible de lecture automatique. Une écriture reprend les deux compteurs
de sa lecture. Contrôler aussi l’identité de la session locale avant de
réutiliser une réponse. Chaque écriture admise, même identique, avance la
génération commune des temps sans modifier la révision du spectacle.
Un aller-retour On, Off, On ne valide jamais une ancienne saisie.
Une révision ou une génération épuisée interdit toute écriture.
Un refus est sans effet. Un ticket illisible ou une ligne trop longue
peut recevoir `#0`. Après un refus, une interruption ou un reçu absent,
relire l’état sans renvoyer le geste.

Une modification admise d’Exec Time ou de Use invalide la préparation
`LOADCUE`. La reprendre après relecture. Un simple relevé ou une édition
refusée laisse sa garde valable. Les gestes `FAST` restent indépendants.

## Reprise et portée locale

Ces réglages ne sont jamais écrits dans le journal, l’autosauvegarde ou
l’historique d’annulation. Une annulation adjacente conserve les réglages
de conduite et les exclusions des séquences encore présentes. Une
séquence recréée après disparition reprend la participation par défaut.
Un chargement du spectacle ou un nouveau moteur repart désarmé.

`RELEASE` sans numéro invalide les saisies en attente. Une reconnexion au
même moteur retrouve les réglages actifs, afin que la conduite poursuive
ses enchaînements. `RELEASE` d’une seule case ne change rien aux temps.
`STOP ALL` désactive les deux boutons et garde les valeurs et exclusions
pour une éventuelle remise en service explicite.

Les répliques du journal et les nœuds d’une répétition `CLUSTER`
travaillent sur leurs propres relectures du spectacle. Ils n’acceptent
aucune édition de ces temps par un ordre répliqué. Un journal synchronisé
garantit ici le spectacle mémorisé. Une conduite locale avec des temps
temporaires peut produire d’autres niveaux pendant la transition.
Comparaison et reprise ne doivent jamais supposer ces boutons armés.

## Vérification

Les horaires de `tests/exec_time.rs` sont simulés. Le jeu de tests
compare les niveaux DMX 16 bits, les votes, les transitions, les départs
et les octets du journal sans sortie physique.

```sh
cargo test --locked --offline -j2 --test exec_time --test fast
cargo test --locked --offline -j2 --lib --bin lanterne time_masters
```
