# Prog Time en conduite

**Prog Time** règle la durée des prochaines saisies sur le programmeur
en direct. À 750 ms, une saisie du gradateur de 10 000 à 50 000 atteint
30 000 après 375 ms. Une seconde saisie à cet instant reprend 30 000.
Un enregistrement de cue effectué juste avant la seconde saisie retient
la première cible, soit 50 000.

Le [manuel Time Control 2.5](https://help.malighting.com/grandMA3/2.5/HTML/masters_grand_time.html)
décrit le réglage des temps du programmeur et les exceptions des roues
et des temps individuels. Le détail du calcul, des couches, des priorités
et des commandes ci-dessous décrit le comportement de Lanterne.

## Au pupitre

Dans la barre d’encodeurs, touche **Prog Time**. Choisis **On** puis une
durée en secondes. Par exemple, tape `0,75` ou `0.75` pour 750 ms. Les
touches **−0.1 s** et **+0.1 s** ajustent la valeur par dixième. **Clear**
efface la saisie. Appuie sur **Please** pour valider ou **Cancel** pour
ne rien modifier. **Off** garde la durée pour le prochain usage.

Quand le temps est actif, le bouton passe au vert et montre la durée. Le
petit point jaune signale une lecture en attente. Attends le retour avant
de conclure que la modification a pris effet. Les gestes sur les roues
restent directs. Une saisie au pavé suit le temps du programmeur, sauf
quand un temps individuel s'applique.

Un autre écran peut modifier les temps pendant une saisie. Le pupitre
affiche alors le brouillon et désactive la confirmation. **↻** abandonne
la saisie et relit le moteur. C’est aussi la conduite à tenir si un reçu
tarde. Une perte de liaison ne déclenche aucune nouvelle écriture. **Stop
All** désactive aussi les deux commandes de temps.

## Réglage

Par défaut, le bouton est désactivé. La durée va de 0 à 10 000 ms incluses.
Le bouton et sa durée sont communs au moteur local. La sélection, la cue
active et la participation de la séquence à [Exec Time](temps-exec.md)
restent indépendantes.

```text
TIMEVIEW ticket séquence
TIMEEDIT ticket révision génération séquence PROG ON|OFF ms
```

Exemple sur un nouveau moteur, avant création de la première séquence.

```text
TIMEVIEW 1 1
OK TIMEVIEW #1 revision=0 generation=0 seq=1 exists=0 use=1 exec=0 exec_ms=0 prog=0 prog_ms=0 blind=0
TIMEEDIT 2 0 0 1 PROG ON 750
OK TIMEEDIT #2 revision=0 generation=1 seq=1 exists=0 use=1 exec=0 exec_ms=0 prog=1 prog_ms=750 blind=0
```

Les champs, bornes, erreurs et gardes sont ceux d’Exec Time. Chaque
édition admise avance la génération commune, y compris une remise à la
même valeur. Une lecture simultanée ou une ancienne commande ne peut
donc pas rétablir les réglages précédents. Après changement de moteur,
perte de liaison ou absence de reçu, relire les réglages avant de les
modifier. Une édition de Prog Time conserve une préparation `LOADCUE`.

## Saisie et reprise

- Avec **Prog Time** activé, chaque écriture de niveau utilise en priorité
  le fondu individuel `PTIME FADE` s’il existe, sinon la durée du bouton.
  Le délai vient de `PTIME DELAY` et vaut zéro en son absence. Ces deux
  champs sont indépendants. Le programmeur peut donc garder un délai
  individuel suivi d’un saut, ou un fondu individuel malgré un bouton
  actif réglé à zéro. Un bouton désactivé rend les prochaines saisies
  immédiates, y compris avec des temps individuels préparés pour la cue.
- Le moteur capture le niveau de départ, le délai et la durée à la
  validation. Changer les temps ensuite laisse finir le mouvement lancé.
  Répéter une même cible fixe ou le même lien de preset sous Prog Time
  conserve la progression. Les couches absolue et relative ont chacune
  leur propre origine et leur propre enveloppe.
- La saisie simple, les remplissages `THRU`, `ALIGN`, les paires, les
  valeurs liées, les rappels de presets, palettes et couleurs RGB suivent
  le réglage. Une édition groupée `BATCH` prend les cibles finales à
  l’instant de la publication validée. Une erreur dans le groupe préserve
  la conduite. Une seule annulation fait revenir le groupe.
- L’aveugle garde ses valeurs et ses temps individuels. Une édition de
  cet espace ne déplace aucune enveloppe de la scène. La scène continue
  de progresser pendant le travail en aveugle.
- `CLEAR ACTIVE` retire les marques d’activité et laisse les niveaux suivre
  leur cours. `RESET`, `ADJUST … OFF`, `LINKVALUE … OFF` et la suppression
  effective des valeurs par `CLEAR` rendent immédiatement la main aux
  autres sources. La correction finale `REL`, les masques, les courbes,
  les faders et les ordres de lecture gardent leur fonctionnement propre.
- `STOP ALL` désactive les deux boutons. Les valeurs déjà saisies sur le
  programmeur terminent leur mouvement. `RELEASE` global impose une
  relecture des gardes en conservant la conduite. L’annulation et le
  rétablissement sur le même moteur conservent les mouvements inchangés.
  Les cibles modifiées suivent le réglage en vigueur au retour.

## Roues et encodeurs

Le pilote d’une roue utilise explicitement `PROGEDIT révision DIRECT`
suivi d’un seul `SET`, `SETPAIR`, `ADJUST`, `LINKVALUE` ou `ALIGN`.
L’action conserve les bornes et la validation de la commande intérieure.
Elle est immédiate, même en présence d’un délai individuel, et interrompt
seulement les mouvements des attributs et couches touchés. Le déplacement
relatif de la roue `SET DIM BY` se calcule sur la cible écrite au
programmeur. Il nécessite un gradateur fixe déjà renseigné.

```text
PROGEDIT 34 DIRECT SET DIM BY -500
OK SET DIM BY -500
```

Le reçu et le journal contiennent la commande intérieure. Le préfixe
`DIRECT` est réservé à l’édition locale protégée par la révision du
spectacle. Il n’ouvre aucune commande de restitution. Les saisies
numériques et les éditions groupées gardent leur forme habituelle.
Une saisie du sélecteur de couleur validée au relâchement suit ainsi
Prog Time.

## Calcul, restitution et limites

L’interpolation est linéaire en millisecondes entières. L’arrondi des
demi-unités s’éloigne de zéro, y compris en relatif. Un délai et un fondu
individuels peuvent chacun atteindre 4 294 967 295 ms. Le moteur cumule
les temps sur 64 bits. Le niveau final respecte les bornes DMX.

Pour la première prise de main, le moteur reprend le niveau des sources
ordinaires, votes, relâchements, Flash, vidéo et entrées compris. Un
masque `SUPER` conserve la priorité. Le mouvement progresse sous ce masque
depuis les sources ordinaires. Une correction déjà appliquée par le master,
un calibrage ou un parcage ne sert pas de nouveau point de départ.

Les liens vers les presets et les phasers restent actifs. Le niveau visé
est évalué à l’instant courant. Modifier la définition partagée d’un preset
ou d’un motif peut donc modifier immédiatement sa contribution. L’édition
de la forme, de la phase ou de la vitesse ne constitue pas une nouvelle
saisie de niveau. L’audition **Single Step** donne le niveau exact du pas
dynamique demandé et laisse le temps de l’enveloppe s’écouler.

`ENCVIEW` distingue le signal calculé et les données du programmeur.
`SURFLAYER DMX` suit les octets de la sortie. La cue mémorise la cible,
ses liens et les temps individuels demandés. Les boutons et les enveloppes
en cours restent locaux. Une ouverture de fichier ou une nouvelle réplique
du journal retrouve les cibles enregistrées avec les boutons désactivés.
La synchronisation du journal ne garantit donc pas l’identité des niveaux
intermédiaires entre deux moteurs.

Le moteur conserve au plus une enveloppe par clé et par couche du
programmeur direct. Après la fin de tous les mouvements d’une couche,
son rendu évite les recherches dans la table. Les rappels RGB de plus de
512 appareils avec Prog Time actif réservent la table absolue sur le fil
de l’éditeur avant validation. Le moteur prélève les origines réelles lors
de la publication. Le coût de cette prise de main dépend des sources et de
la sélection. Un remplacement issu d’un lot ou de l’historique compare les
deux programmeurs pour préserver les mouvements inchangés. Ces bornes ne
garantissent pas un temps de trame sur une machine donnée.

## Vérification sans installation

```sh
cargo test --locked --offline -j2 --test prog_time --test exec_time
cargo test --locked --offline -j2 --bin lanterne -- control::time_masters control::universal
```
