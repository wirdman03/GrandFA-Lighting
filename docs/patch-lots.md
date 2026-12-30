# Déplacer plusieurs univers de projecteurs

Depuis **Projecteurs → Plan de patch**, ouvre **Lots…**. Le déplacement conserve les ID, les modes et les références du spectacle, y compris les groupes et les cues. Il peut modifier les canaux de sortie dès la confirmation, même pendant une lecture. Avant de l’appliquer, vérifie les univers physiques, les adresses des appareils et les éventuels renvois.

## Préparer un lot

1. Attends la lecture du patch et des routes. Le bandeau indique le nombre d’appareils, les univers d’entrée et la révision. L’univers de la capture DMX du pupitre reste indépendant.
2. Choisis **Par ID** pour indiquer les appareils, par exemple `1-16, 32, 51-55`. **Par univers** prend tous les appareils des univers indiqués. Chaque plage est croissante et inclusive. Les doublons, les ID absents et les lots vides ou de plus de 1 024 appareils sont refusés.
3. Pour composer le lot dans le tableau, choisis un **Univers du patch** puis des lignes. **Prendre les lignes** remplace la saisie par les ID choisis. **Ajouter au lot** les réunit avec ceux déjà saisis. Change d’univers pour compléter la liste. Ces deux boutons prennent les matrices entières. **Sélection du patch** recopie les ID sélectionnés dans la fenêtre du plan de patch. Aucun de ces gestes ne change la sélection du programmeur.
4. Renseigne **Vers U**, **Canal** et **Jusqu’à U**. Le canal, de 1 à 512, s’applique au premier univers. Les univers vont de 1 à 32 768. La dernière borne est incluse.
5. Ajoute si besoin des **Réserves**. Par exemple, `3, 4.1-32, 5.512` exclut l’univers 3, les 32 premiers canaux du 4 et le dernier canal du 5. Les réserves qui se recouvrent se cumulent. Elles restent dans cette fenêtre pour les propositions suivantes et ne créent aucune réservation dans le spectacle.
6. Clique **Vérifier**. Contrôle le nombre d’ID modifiés, les deux adresses et le mode de chaque ligne. Clique une ligne pour voir l’univers d’arrivée. Le bleu indique les emplacements fixes, l’or les réserves, le vert l’ensemble du lot et le vert clair l’empreinte de l’ID choisi. Le tableau distingue les lignes déplacées de celles qui restent à leur adresse.
7. Après vérification par le moteur, **Appliquer…** demande une dernière confirmation. La réponse par défaut est **Non**. **Annuler l’aperçu** revient au tableau des univers. Modifier la saisie retire aussi l’aperçu.

## Choisir la règle de placement

| Règle | Placement |
|---|---|
| Compacter par adresse | Ordre des univers, puis des adresses de départ et des ID. |
| Compacter par ID | Ordre croissant des ID, quelle que soit leur position actuelle. Une matrice prend le rang de son ancre. |
| Garder les écarts | Le premier bloc par adresse rejoint la destination exacte. Tous les autres reçoivent le même décalage en comptant 512 canaux par univers. Le premier conflit bloque le lot entier. |

Le calcul libère ensemble les anciennes empreintes des appareils choisis. Les autres appareils, les univers occupés par une entrée routée et les réserves de la fenêtre sont indisponibles. La vérification finale du moteur contrôle aussi le routage, notamment les risques de boucle.

En compactage, le premier emplacement contigu assez large à partir du curseur reçoit le bloc. Le curseur avance immédiatement après ce bloc. Une empreinte qui ne tient plus passe à l’univers suivant, à partir du canal 1. Les petits espaces sautés restent libres. Aucun bloc n’est découpé et la recherche s’arrête au dernier univers autorisé. Si le lot ne tient pas ou si tous les ID gardent leur adresse, aucune écriture n’est proposée.

**Exemple.** Trois projecteurs WASH de 11 canaux commencent à `1.495`. L’univers 2 est réservé à une entrée. Un autre appareil occupe `3.005-009`. Les nouvelles adresses sont `1.495`, `3.010` et `3.021`. Le deuxième appareil évite à la fois la fin de l’univers 1, l’entrée et l’appareil déjà en place.

### Modes et matrices

Un mode personnalisé comme `DIM=1,PAN=5+3` occupe cinq canaux, y compris les trous 2 et 4. Les octets fins gardent leur position. Une matrice MVR identifiée par les métadonnées M2 forme un seul bloc, depuis son origine jusqu’au dernier canal de ses cellules. Les intervalles entre cellules et l’éventuel espace avant la première cellule font partie de cette enveloppe. Le tableau affiche l’ID d’ancre et le décalage en canaux depuis l’origine. Une matrice ancrée à l’ID 63 dont les adresses relatives sont 1, 5 et 11 apparaît avec les décalages +0, +4 et +10.

Une saisie manuelle partielle est refusée et indique les ID à prendre. L’ancre, le nombre de cellules, leurs rangs, leurs noms, l’univers commun et les décalages sont contrôlés sur le patch complet, même si les lignes sont réparties entre deux pages. Les appareils sans métadonnées de cellule ni de départ restent indépendants.

### Appareils sur plusieurs départs

Pour les [départs directs](gdtf-breaks.md) et les [groupes de pixels](gdtf-pixels-multibreak.md), la colonne de regroupement indique l’ID de l’ancre et le numéro du départ, par exemple **41 D2**. **Prendre les lignes** et **Ajouter au lot** incluent tous les ID de l’appareil, même si son autre départ se trouve dans un univers différent. La saisie manuelle par ID ou par univers doit inclure l’ensemble. Une saisie incomplète affiche les bornes à utiliser.

Chaque départ conserve sa base, ses décalages locaux et l’ordre de ses pixels. Le compactage réserve l’intervalle complet depuis cette base jusqu’au dernier octet du départ, y compris les trous. **Garder les écarts** translate les bases d’une même distance. Une adresse interdite, un conflit ou un dépassement bloque le lot.

Le nombre de déplacements indiqué dans la confirmation compte les ID qui changent d’adresse. Le moteur exige aussi, en une seule opération, les ID de l’appareil qui restent à leur adresse initiale. Le pupitre en annonce le nombre et vérifie le total reçu, puis relit l’identité, les adresses et les poses. Aucun déplacement partiel n’est réessayé automatiquement.

## Contrôler le résultat

Après acceptation, la fenêtre relit le patch et compare chaque ID, son mode, son univers, son adresse et les cellules au résultat attendu. **Annuler** ou **Rétablir** sur le pupitre agit sur une édition complète. L’historique est partagé avec les autres opérations du spectacle. Vérifie la dernière édition avant de l’annuler. Enregistre le spectacle pour conserver le nouvel adressage dans ta sauvegarde manuelle. Vérifie aussi les [profils optiques locaux](optique.md), liés à l’univers et à l’adresse.

Une interruption, une nouvelle révision ou un changement de moteur peut rendre le résultat incertain. Utilise **Relire le patch** avant de refaire une proposition. Après un message de sauvegarde en défaut indiquant que l’opération est appliquée, contrôle le spectacle et sa sauvegarde avant de poursuivre. L’éditeur ne répète jamais une écriture. Fermer la fenêtre après l’envoi ne retire pas une opération déjà transmise.

### Vérifications techniques

Les pages de `SCENEGET` et de `ROUTES` portent un numéro de requête distinct et doivent avoir la même révision. `PATCHCHECK` vérifie la proposition sur une copie. La confirmation transmet une seule commande `PATCHEDIT révision numéro MOVESET …`. Le moteur refuse une révision périmée même après la vérification. Seul le `MOVESET` canonique est conservé au journal. Le délai d’attente est de douze secondes par requête.

Depuis le projet disposant du moteur optimisé et du répertoire temporaire du laboratoire, lance les essais avec la commande suivante.

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/patch_bulk_ui.py
```

Les essais comparent le placement à une recherche canal par canal sur 85 patchs synthétiques. Le parcours Tk masqué déplace 1 024 appareils depuis 18 univers avec trois appareils fixes, des réserves, une matrice à cheval sur deux pages et 17 routes internes. Il compare les 512 octets des trames observées pendant la lecture et vérifie les conflits de révision, l’annulation, le rétablissement et la relecture des sauvegardes. Après rechargement, la modification d’un preset confirme que la cue garde sa référence. Aucun port physique ni aucune diffusion réseau ne sont utilisés.
