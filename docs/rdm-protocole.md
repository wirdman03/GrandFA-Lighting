# Découverte RDM sur DMX USB Pro

## Vérifier le boîtier seul

Dans **USB DMX**, choisis **USB Pro → Sortie**. Ouvre le port du boîtier,
laisse la liaison désarmée puis touche **Vérifier le boîtier**. Tu peux aussi
lancer cette lecture depuis **Menu → Patch → RDM**. Le port doit déjà être
ouvert. La réponse donne le firmware, les temporisations et la cadence
configurée. Une absence de réponse invite à vérifier le port et le modèle.

| Firmware du boîtier | Suite |
|---|---|
| 1.x | DMX seul. Choisis **Insert New Fixtures**, puis le modèle et le mode dans la bibliothèque. |
| 2.x | Le contrôleur accepte le RDM. Si la ligne et les projecteurs le permettent, choisis **Discover RDM**, puis confirme la recherche. |
| 3.x ou autre | Vérifie la fonction du boîtier. Le 3.x est destiné à l’analyse du RDM. |

Cette lecture utilise uniquement **Get Widget Parameters**, label 3.
Les valeurs Break et MAB sont arrondies à la microseconde à partir
d’unités de 10,67 µs. **Auto** indique un réglage de cadence à zéro.
La cadence affichée est le réglage du boîtier, en paquets par seconde.
La [fiche de l’API ENTTEC 70304, pages 2 et 3](https://cdn.enttec.com/pdf/assets/70304/70304_DMX_USB_PRO_API.pdf#page=2)
donne les versions et les unités. Une réponse cohérente signifie que le port
ouvert dialogue avec une interface compatible. Ce contrôle ne demande aucun
changement de réglage et n’émet ni niveau DMX ni découverte RDM. Il ne peut
pas identifier le PAR connecté au câble ou confirmer son allumage.

## Rechercher les appareils sur la ligne

La recherche recense les **UID RDM qui ont répondu sur une ligne**. Un projecteur DMX sans RDM, une liaison sans chemin de retour ou un appareil hors tension peuvent laisser la liste vide. Plusieurs ports peuvent appartenir au même boîtier. Deux appareils portant exactement le même UID et répondant à l’identique sont indiscernables.

Effectuer cette opération hors conduite, avec un seul contrôleur et une ligne réservée. Le dialogue RDM commute le sens du port et peut interrompre le flux DMX. La recherche ne règle aucun niveau et ne garantit aucun état lumineux pendant ou après son passage.

## Depuis le pupitre

1. Dans **USB DMX**, choisis **USB Pro → Sortie** et ouvre le port identifié en laissant la liaison désarmée. La recherche nécessite un contrôleur compatible RDM avec le firmware 2.x et une ligne bidirectionnelle.
2. Ouvre **Menu → Patch → RDM** ou sélectionne **RDM** dans **Insert New Fixtures**. Choisis l’univers logique auquel tu veux rattacher la ligne. **Discover RDM** demande une confirmation. **Annuler** interrompt la recherche.
3. Vérifie le fabricant, le modèle, le mode et le départ renvoyés. Une correspondance unique de la bibliothèque propose un mode. Si le modèle est inconnu, touche son mode et choisis un profil de la bonne empreinte. Une largeur identique ne garantit pas que les canaux sont dans le même ordre.
4. Sélectionne les lignes à conserver et vérifie les FID proposés. **Apply** crée les projecteurs en une modification annulable. Le pupitre ne change aucune adresse sur les appareils. En cas de conflit d’adresses ou de changement de spectacle, relis le patch avant de recommencer.
5. Pour un projecteur sans réponse, choisis **Insert New Fixtures**, saisis le nom du modèle puis reproduis son mode et son adresse affichés sur l’appareil.

La commande `USBRDM` distingue `WIDGET` pour lire le boîtier seul et `START` pour chercher les appareils. Les deux emploient `POLL` et `CANCEL`. Une réponse `WIDGET` ne peut jamais servir à ajouter des projecteurs. Le numéro de recherche, la génération USB et la révision du spectacle rattachent chaque relevé à sa ligne. Lors de `PATCHEDIT … RDMINSERT`, le moteur vérifie le relevé, chaque UID, son adresse et son empreinte. Le journal conserve les projecteurs ajoutés. La relecture du spectacle n’interroge aucun port.

## Lire le résultat

- Chaque ligne correspond à une réponse individuelle confirmée, triée par UID. Les renseignements concernent la racine. Aucun sous-appareil n’est sondé séparément.
- Une adresse de 1 à 512 et une empreinte positive donnent la plage déclarée. Une adresse nulle indique un départ non attribué ou inconnu. La valeur `0xffff` indique une racine sans canal DMX. Une plage qui dépasse 512 reste signalée dans les données et rend le relevé incomplet.
- Les champs texte sont facultatifs. Un fabricant, un modèle, un nom ou un mode vide reste inconnu. Les codes numériques à zéro seuls ne suffisent pas à établir une identité. Le descriptif de mode doit correspondre au numéro et à l’empreinte de la personnalité courante.
- **Incomplet** signale notamment un UID revenu après acquittement de sa mise en sourdine, une collision non résolue, des informations obligatoires absentes, une lecture en échec ou un plafond atteint. En cas de conflit, seul l’UID est conservé. En l’absence de `DEVICE_INFO`, les libellés indépendants encore disponibles restent lisibles. Un paramètre texte explicitement inconnu laisse le champ vide.
- Un relevé sans anomalie constatée ne prouve ni le nombre physique d’appareils ni l’absence d’erreur de câblage. Il n’attribue aucun projecteur au patch.

## Échanges et limites

Le protocole de `src/serial/rdm.rs` délègue le port et les délais au transport. La procédure suit [ANSI E1.20-2006, sections 5 à 7, 10.1, 10.5 et 10.6, annexes A et E](https://tsp.esta.org/tsp/documents/docs/E1-20RDM_2006.pdf#page=42). Elle cible ce sous-ensemble de l’édition 2006, avec identifiants de fabricant de `0001` à `7FFF`.

1. Un `DISC_UN_MUTE` général efface les sourdines de découverte antérieures. L’intervalle initial inclusif va de `0000:00000000` à `FFFF:FFFFFFFE`.
2. `DISC_UNIQUE_BRANCH` recherche les UID par intervalles. Une collision entraîne une subdivision. Une réponse isolée exige un `DISC_MUTE` individuel acquitté. La même branche est alors relue pour retrouver un éventuel second répondant. Cette sourdine ne concerne que les réponses de découverte.
3. Les seules requêtes de lecture sont `DEVICE_INFO`, `MANUFACTURER_LABEL`, `DEVICE_MODEL_DESCRIPTION`, `DEVICE_LABEL` et, si le numéro est connu, `DMX_PERSONALITY_DESCRIPTION`. La recherche n’émet ni `SET` ni `IDENTIFY_DEVICE`. Elle ne vide pas la file des messages différés. Les retours différés ou fragmentés restent non confirmés.
4. Un dernier `DISC_UN_MUTE` général est tenté même si le transport signale une annulation ou une erreur. Cette diffusion n’a pas d’acquittement. Un port perdu peut empêcher sa livraison. Le mécanisme ne restaure pas d’anciennes sourdines individuelles.

La limite est de 128 UID et 4 096 échanges, démutage final compris. L’exploration réserve les lectures des appareils déjà trouvés. Une branche silencieuse est sondée trois fois, un `MUTE` individuel au plus trois fois et une lecture au plus deux fois. Ces plafonds en nombre ne fixent aucun délai de réponse.

## Interface du transport

D’après l’[API ENTTEC DMX USB Pro v1.44, sections 7, 9, 13, 14 et page 6](https://cdn.enttec.com/pdf/assets/70304/70304_DMX_USB_PRO_API.pdf), le transport doit disposer d’un widget capable de fonctionner en contrôleur RDM. L’UID source contient `45 4E` puis les quatre octets du numéro de série du plus significatif au moins significatif.

- L’appel reçoit le label 11 pour les 38 octets de la recherche de branche, le label 7 pour les autres paquets. Les données vont du code de départ `CC` à la somme de contrôle incluse.
- Le transport délimite chaque transaction, vérifie puis retire l’octet de statut du label 5. Il réserve `None` au silence, `Some(Vec::new())` à une activité inexploitable ou une collision et livre les octets valides autrement. Il conserve les éventuels `FE`, le séparateur `AA` et les 16 octets masqués des réponses de branche. Une erreur de transport ou une annulation donne `Err`.
- Les réponses ordinaires doivent correspondre aux deux UID, à la transaction sur huit bits, à la racine, à la classe et au paramètre. La longueur, la taille des données et la somme sont contrôlées. Les réponses de branche n’ont pas de numéro de transaction. Le transport doit donc isoler les anciens paquets, borner l’attente et respecter les temporisations du tableau 3-2 de la norme.

### Lecture du widget

Le module `src/serial/widget.rs` attend un port déjà sélectionné et réservé, sur un fil de travail. Les opérations de lecture et d’écriture doivent rendre la main rapidement. Une lecture vide peut être temporaire. Le module ne vide aucune file par commande système et n’appelle pas `flush`.

Il attend d’abord 20 ms de calme en écartant au maximum 8 192 octets résiduels pendant 250 ms. Il demande les cinq octets de paramètres (label 3, charge `00 00`) et vérifie que le firmware est de la famille 2.x. Il lit ensuite les quatre octets BCD du numéro de série (label 10). Il ne change ni les paramètres, ni le logiciel du boîtier. Une réponse en double ou déjà disponible avant la fin de sa demande empêche de l’utiliser.

L’édition du 27 janvier 2012 précise le rôle du label 12 vide, introduit avec le firmware 2.4. Seul, il marque une absence de réponse RDM. Après un retour de branche, il peut terminer une réponse valable. Après un retour de lecture `GET`, il signale au contraire un doute et oblige à reprendre la lecture. [Spécification ENTTEC archivée, section 15, page 8](https://device.report/m/ece04d907d380dec3f2b5a234b5a658e98b3c8c9a70038476ee14a7d3b5dd61e.pdf#page=8)

Après observation de ce marqueur, le silence du port USB pendant toute une branche rend le bilan incomplet, même si une autre branche aboutit. Une nouvelle réponse sur le même intervalle peut lever le doute pendant les tentatives prévues. Avec un ancien firmware sans marqueur, les silences isolés ne permettent pas toujours de distinguer une coupure USB d’une absence de réponse sur la ligne. Un silence total pendant les recherches de branche reste signalé comme incomplet.

Le budget de recherche est de 120 s. Une écriture dispose de 80 ms, une réponse de contrôle de 500 ms et une réponse RDM de 80 ms. En cas d’annulation, le transport tente de terminer toute trame commencée dans sa limite, puis réserve au démutage final jusqu’à 150 ms. Si une panne laisse une trame partiellement écrite, aucune nouvelle commande ne lui est accolée. Ces budgets supposent un port non bloquant et restent soumis à l’ordonnancement du système.

## Rejouer sans interface USB

Depuis la racine, ces essais utilisent uniquement des répondants synthétiques en mémoire.

```sh
mkdir -p .tmp/rdm163
export TMPDIR="$PWD/.tmp"
rustc --test --edition=2021 -D warnings src/serial/rdm.rs -o .tmp/rdm163/tests
.tmp/rdm163/tests --test-threads=1
```

Avec le transport et une horloge simulée, ajouter le banc suivant.

```sh
cat > .tmp/rdm163/bridge.rs <<'RS'
#[path="../../src/serial/rdm.rs"] mod rdm;
#[path="../../src/serial/widget.rs"] mod widget;
RS
rustc --test --edition=2021 -D warnings .tmp/rdm163/bridge.rs -o .tmp/rdm163/bridge-test
.tmp/rdm163/bridge-test --test-threads=1
```
