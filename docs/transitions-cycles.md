# Régler la transition d’un cycle lié

Un projecteur peut rejoindre une couleur en 35 % du pas, tandis que son
voisin saute à la même couleur. Tous deux gardent le même motif `PATTERN`.
Chaque réglage appartient à l’affectation `CYCLE` d’un appareil, d’un
attribut et d’une couche absolue ou relative.

**Le premier réglage actif peut déplacer la lumière immédiatement.** Le
cycle passe alors aux transitions entrantes. Le retrait du dernier réglage
actif rétablit les fondus sortants d’origine. Pour préparer le geste sans
agir sur le direct, utiliser le programmeur en aveugle.

## Au pupitre

1. Sélectionner les projecteurs puis **Phaser Steps** et **Abs** ou **Rel**.
   Choisir **Transition**. Les flèches parcourent les pas sans arrêter
   le temps. Toucher **Step** entre les flèches pour saisir un numéro,
   aller au premier ou au dernier pas et confirmer avec **Please**.
2. La plage va de 1 au plus grand nombre de pas des attributs visibles
   sur le premier appareil. La roue montre le motif, la courbe et le
   réglage lu sur ce premier appareil. Un pas absent reste indisponible.
   Contrôler la feuille pour une sélection hétérogène.
3. Ouvrir la roue ou choisir un raccourci du Dimmer. Le pavé indique la
   valeur commune **All** et les exceptions. Une étoile marque un pas
   mémorisé au-delà de la longueur actuelle. **Auto** garde le rapport
   de fondu du motif. **Off** retire le réglage du pas sélectionné.
4. Pour remplacer le réglage de tous les pas et supprimer les exceptions,
   activer **All** dans le pavé ou utiliser le [raccourci du bandeau](encodeurs-ecran.md#choisir-un-pas-du-phaser).
   Vérifier le mode d’entrée puis valider avec **Please**.
   **All** et **Off** ensemble rétablissent la transition source partout.
   **Annuler** ou Échap laisse la programmation intacte.
5. Pour isoler les cycles actifs d’une même famille d’attributs, maintenir
   **Link Phaser** et choisir **Feature** puis **MultiStep Only**.
   Le moteur contrôle toute la sélection avant de modifier une valeur.

**Width** ajuste localement les durées sur [les cycles liés](largeurs-cycles.md)
et [les ondes](pas-ondes.md). Pour modifier les durées du motif partagé
à la source, ouvrir [Phaser Editor](phaser-surface.md).

Le choix du pas à éditer suit le principe de la [barre des encodeurs](https://help.malighting.com/grandMA3/2.5/HTML/ws_eb_encoder_toolbar.html).
[Single Step](pas-programmeur.md) et **Hold Step…** servent à immobiliser
la lecture. Une modification de cette préécoute, de la sélection ou de
la révision pendant une saisie impose de rouvrir le pavé.

## Lire la durée d’un pas

Le pourcentage décrit la fraction du pas utilisée pour rejoindre son niveau.
Le reste du pas maintient ce niveau. C’est la convention présentée dans
[Transition](https://help.malighting.com/grandMA3/2.5/HTML/keyword_transition.html)
et [Phasers](https://help.malighting.com/grandMA3/2.5/HTML/phaser.html)
du manuel MA. La page générale Phasers porte le repère 2.4 dans cette
édition du manuel 2.5. Les règles de conservation ci-dessous sont propres
à Lanterne.

Exemple avec `PATTERN 9 0:300:100 60000:400:0 30000:0:200`. Le cycle
dure 1 000 ms à son tempo d’origine. Les trois pas commencent aux mêmes
instants avant et après l’édition. Choisir **All à 35 %**, puis **Off sur
le pas 1**.

| Pas | Début | Comportement sortant d’origine | Comportement entrant après le geste |
| --- | --- | --- | --- |
| 1 | 0 ms | Maintien à 0 durant 300 ms puis montée en 100 ms | De 30 000 à 0 en 100 ms puis maintien durant 300 ms |
| 2 | 400 ms | Maintien à 60 000 durant 400 ms | De 0 à 60 000 en 140 ms puis maintien durant 260 ms |
| 3 | 800 ms | Descente de 30 000 à 0 en 200 ms | De 60 000 à 30 000 en 70 ms puis maintien durant 130 ms |

- **Off** conserve la fraction native exacte de ce pas, même sous All.
  Le pas 1 retrouve ainsi 100/400 de fondu. Une fraction telle que 1/3
  reste exacte. **0 %** donne un saut immédiat. **100 %** consacre tout
  le pas au fondu.
- Chaque pas garde la courbe de sa définition, y compris si le fondu
  source était nul. Les courbes sont `LIN`, `IN`, `OUT`, `EASE` et `SINE`.
  Le dernier niveau est le point de départ du premier pas en mode entrant.
- Le motif conserve ses niveaux, ses durées et ses références. Les
  réglages de phase, vitesse, horloge et mesure restent indépendants.
  [Single Step](pas-programmeur.md) continue de présenter les niveaux
  bruts. Les [ondes à deux pas](pas-ondes.md) utilisent toujours `PSTEP`.
- La largeur d’un pas du motif reste définie dans
  [Phaser Editor](phaser-surface.md). Ce geste ne règle ni largeur locale,
  ni accélération, ni décélération.

## Appliquer un geste

```text
PROGEDIT révision PCSTEP ABS|REL attribut i|ALL TRANSITION 0..100|OFF [FEATURE|FILTER liste] [ACTIVE] [MULTI]
```

Le programmeur actif, direct ou aveugle, détermine les valeurs visées.
Les numéros et pourcentages sont des entiers décimaux sans signe ni
zéro initial. La commande intérieure tient en 512 octets.

- Un pas i entre 1 et 64 doit exister sur **tous** les cycles visés.
  L’édition n’utilise jamais le numéro de pas modulo la longueur du motif.
- **All** remplace l’ensemble du réglage, exceptions comprises.
  **All Off** efface tout. Sur un seul pas, réinscrire la valeur de All
  libère son exception. Sous All Off, inscrire Off sur le pas la libère.
- Chaque affectation conserve au maximum quatre exceptions. Un cinquième
  numéro distinct provoque le refus de toute l’opération. Remplacer une
  exception existante reste possible. Le contrôle précède toute écriture,
  même si le conflit se trouve sur le dernier appareil.
- Une modification du motif source conserve les exceptions par numéro.
  Si le motif raccourcit, les exceptions hors plage restent en mémoire
  et occupent leur emplacement. Elles redeviennent effectives si le pas
  revient. All couvre aussi les futurs pas. Pour supprimer les réglages
  hors plage sans rallonger le motif, utiliser All en tenant compte de
  l’effacement de **toutes** les exceptions.
- La [portée des paramètres](phase-programmeur.md) s’applique.
  L’attribut source doit exister sur chaque appareil. Les cases vides,
  presets et valeurs fixes sont ignorés. Une onde `PHASER` parmi les
  cibles entraîne un refus. `ACTIVE` limite aux valeurs actives.
  `MULTI` limite aux cycles actifs et exclut les ondes. Le geste conserve
  les états d’activation et exige au moins un cycle compatible.

Le mode est entrant dès qu’au moins un pas actuel a un pourcentage
explicite. Quand tous les pas présents sont sur Off, seuls les fondus
sortants s’appliquent. Une extension du motif peut donc aussi changer
le mode. Une nouvelle affectation `CYCLE` repart des valeurs source.

## Relire le premier projecteur

```text
PCSTEPVIEW ticket révision premier nombre ABS|REL i attribut [attribut …]
OK PCSTEPVIEW #ticket révision premier nombre aveugle banque i cellule …
ERR PCSTEPVIEW #ticket motif
```

Requête de 128 octets au plus, ticket positif sur 64 bits, révision
strictement inférieure au maximum sur 64 bits, un à cinq attributs
distincts et i de 1 à 64. La sélection doit correspondre au premier
identifiant et à l’effectif annoncés. Contrôler aussi le processus,
le spectacle, la révision, la couche, l’aveugle, le pas et le ticket.
Lors d’un changement de génération `PROGCLOCK`, l’interface doit
actualiser le contexte avant de reprendre un geste. Une lecture ne fait
avancer ni le transport ni un départ vidéo en attente.

```text
PROGEDIT 4 PCSTEP ABS DIM ALL TRANSITION 35
OK PCSTEP ABS DIM ALL TRANSITION 35
PROGEDIT 5 PCSTEP ABS DIM 1 TRANSITION OFF
OK PCSTEP ABS DIM 1 TRANSITION OFF
PCSTEPVIEW 7 6 1 1 ABS 1 DIM
OK PCSTEPVIEW #7 6 1 1 0 ABS 1 DIM@C9@1@3@3@1000@300@100@LIN@35@1:-@IN
```

Une cellule de cycle a douze champs.

```text
attribut@Cmotif@activité@N@M@P@maintien@fondu@courbe@All@exceptions@mode
```

- L’activité vaut 1 ou 2 pour une valeur active ou inactive. N vaut 2
  à 64 pas et M désigne la [mesure effective](mesure-programmeur.md) de
  1 à 64 battements. P est la période native en ms sur 32 bits non signés.
- Les trois champs suivants décrivent le pas i dans la source. Si i
  dépasse N, ils valent `-@-@-`. Sinon la largeur, en pourcentage d’un
  battement, vaut `100 × M × (maintien + fondu) / P`. La transition native
  vaut `100 × fondu / (maintien + fondu)` en pourcentage du pas.
- All vaut `-` pour Off, sinon 0 à 100. La liste des exceptions se lit
  par numéro croissant, par exemple `1:-,3:20`. Une liste vide vaut `-`.
  Une exception hors plage demeure présente dans la réponse. Le dernier
  champ vaut `IN` ou `OUT` pour le cycle entier.
- En absolu, une onde conserve les champs de [PSTEPVIEW](pas-ondes.md),
  par exemple `R@H@1@25@CHASE@2@-@-@-@-`. Une seule lecture suffit
  pour les roues qui mêlent ondes et cycles. Une valeur statique donne
  `G@S@2`, une case vide `B@-@0` et un attribut absent du profil `W@-`.

Le premier appareil ne prouve ni l’état des autres ni leur capacité.
Sur la feuille `SURFLAYER TRANSITION` ou `TRANSITIONREL`, le code
`1:C9:IN35` indique une valeur commune sans exception. `1:C9:INMIX`
indique le mode entrant avec exceptions et `1:C9:OUTKEEP` le mode
sortant avec réglages conservés. Une affectation sans réglage conserve
le nom de courbe historique, `CUT` ou `MIXED`. La lecture
`PATTERNVIEW MOTION` annonce `MIXED` dès qu’une réaffectation ordinaire
perdrait un réglage, même dormant. La liaison des axes reste conservée.

## Sauvegarde et comparaison de recettes

Une édition acceptée crée une seule révision et une seule ligne `PCSTEP`
dans le journal. Les macros et `BATCH` ne peuvent pas l’insérer. Le
journal antérieur reste lisible. Pour relire une édition, chaque moteur
doit connaître `PCSTEP`. `STORE` et `UPDATE` capturent les réglages actifs.
Les cues antérieures gardent leurs affectations et continuent de suivre
les modifications de leur motif source. Une annulation de transition
seule conserve l’origine et le décalage fractionnaire du cycle libre
si la même affectation est encore présente.

Les preuves `COOKPROOF` gardent les expressions X historiques pour les
affectations sans réglage. Sinon la forme compacte est
`Xmotif:angle:base:écart:Qabcdefghijklmnopqrst`, sans suffixe. Les
20 caractères après Q encodent 15 octets dans l’alphabet Base64 URL
de la RFC 4648, sans remplissage. Les entiers sont non signés et
l’octet de poids fort vient en premier.

| Octets | Contenu |
| --- | --- |
| 0 | 0 pour FREE, 1 pour TC, 2 à 17 pour SYNC1 à SYNC16 |
| 1 à 2 | Taux partagé de 0 à 1 600, obligatoirement nul pour FREE ou TC |
| 3 à 5 | Centièmes de BPM de 1 à 6 000 000, ou 0 pour le tempo natif |
| 6 | Mesure explicite de 1 à 64, ou 0 pour la mesure automatique |
| 7 à 14 | Réglages de transition sur huit octets |

Le bit 63 vaut zéro. Les bits 62 à 56 codent All. Quatre champs de
14 bits suivent, aux décalages 42, 28, 14 et 0. Dans chaque champ, les
sept bits de poids fort codent le numéro et les sept autres le réglage.
Le code 0 signifie Off. Les codes 1 à 101 représentent 0 à 100 %.

Le lecteur vérifie alphabet, longueur, limites et forme canonique.
Un emplacement libre vaut zéro dans ses 14 bits. Les emplacements libres
sont à la fin. Les exceptions ont des numéros strictement croissants de
1 à 64 et un code différent de All. Le mot de huit octets entièrement nul
impose la forme historique. Les données des pas sont toujours lues
séparément, une seule fois par motif.

| Réglages | Champ de preuve |
| --- | --- |
| FREE natif, All 35, pas 1 Off et pas 3 à 20 % | `QAAAAAAAAACQCABlQAAAA` |
| SYNC16 à 1 600 %, 60 000 BPM, M 64, All 100, pas 1 et 64 Off, pas 2 à 0 % et pas 63 à 99 % | `QEQZAW42AQGUCABAX-SAA` |
| TC, 0,01 BPM, mesure automatique, seul pas 64 à 0 % | `QAQAAAAABAACABAAAAAAA` |
