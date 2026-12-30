# Retrouver les conditions entre blocs après un échange MVR

**Conserve le GDTF original et coche « Conserver les ID numériques du MVR » à l’import.** Pour reprendre une [projection entre blocs](gdtf-projection.md) M2, M3 direct, M4 ou M5, rouvre ensuite ce même GDTF, choisis son mode et vérifie les ID de la sélection. Renommer le fichier convient. Le recomprimer change son empreinte.

Le MVR exporté contient toujours un GDTF générique par type. Un logiciel tiers peut lire les adresses, les canaux et les placements sans connaître les conditions du fabricant. Le MVR ne contient ni le GDTF original ni son chemin. Il peut contenir **l’empreinte SHA-256 complète** de cette archive. Deux exports peuvent ainsi révéler qu’ils utilisent la même source.

## Lire l’aperçu avant d’ajouter le patch

Le bandeau **Liaisons GDTF entre blocs** apparaît si le plan qui conserve les ID permet de retrouver au moins une référence. Il compte les appareils concernés, une fois par ancre. Une ligne marquée **GDTF entre blocs** peut donc couvrir plusieurs pixels. Le bouton du bandeau passe d’un appareil concerné au suivant. Le détail rappelle l’ID de l’ancre dans le MVR et les douze premiers caractères de l’empreinte du GDTF. Ils servent à repérer le fichier. La vérification utilise l’empreinte entière.

| Indication | Conséquence du choix actuel |
| --- | --- |
| Renumérotation · liens perdus | Le premier ID saisi crée un patch générique, même s’il coïncide avec l’ID d’origine. |
| ID conservés · reprise possible | Les références peuvent être reprises à l’ajout. Garder les GDTF originaux pour reprogrammer les appareils. |
| Plan d’ID bloqué | Corriger les ID avant l’ajout. |

Changer d’option actualise l’aperçu sans envoyer de commande. Les autres appareils d’une scène mixte restent génériques. Le bandeau décrit le fichier déjà lu. Il ne confirme ni la présence du GDTF original ni l’ajout du patch. Après une coupure, contrôler le patch dans la session retrouvée avant de relancer l’ajout.

Pour vérifier cet écran sans moteur ni appareil, lancer `python3 -B tests/gdtf_mvr_preview.py -v` dans une session graphique. Les fenêtres Tk restent retirées.

## Quand l’association revient

L’export reconnaît une ancre de projection et son ensemble complet de blocs. Il faut avoir gardé les noms et les poses d’origine, sans métadonnées personnelles supplémentaires. Un réadressage cohérent dans Lanterne avant l’export est permis. Les [appareils génériques ordinaires](mvr-type-generique.md) gardent leur numérotation et leurs métadonnées.

À la relecture, l’aperçu décrit les appareils génériques du MVR. Avec les ID conservés, l’import peut remplacer les seules métadonnées générées automatiquement par la référence d’origine. Il reconstruit les appareils à partir des canaux, départs, noms et poses effectivement lus. Avant toute programmation, la [vérification des cibles](gdtf-cibles.md) reste obligatoire. Elle confronte ces appareils au GDTF ouvert, à la sélection et à la révision du patch. Une empreinte seule ne donne aucune autorisation.

## Quand le patch reste générique

- L’attribution d’un premier ID, même identique au numéro original, laisse les métadonnées MVR intactes.
- Une ancienne archive, une réécriture par un tiers, une modification du XML de scène ou d’un GDTF référencé peuvent faire perdre l’association de toute la scène. Les retouches valides sont importées. Les collisions et les débordements restent refusés.
- Si un UUID explicite occupe déjà une identité que l’export devait créer, il garde la priorité. L’export omet le témoin et crée des UUID ordinaires. Deux UUID explicites identiques restent une erreur.
- Une cellule déplacée par rapport au corps ou un libellé ajouté sur l’ancre rendent cet appareil générique. Pour rétablir les liens, comparer d’abord le patch et les placements avec une nouvelle projection du GDTF original.

## Format et contrôle

MVR 1.6 réserve un emplacement facultatif `UserData/Data` aux applications et avertit que les réécritures peuvent l’omettre. [Spécification officielle, tables 3 à 5](https://github.com/mvrdevelopment/spec/blob/main/mvr-spec.md#node-definition-userdata)

Le [schéma MVR 1.6, lignes 10 à 32](https://github.com/mvrdevelopment/tools/blob/main/mvr.xsd#L10-L32) place `UserData` avant `Scene` et ne déclare sur `Data` que `provider` et `ver`. Lanterne utilise un commentaire XML dans `Data` avec `provider="Lanterne"` et `ver="1"`. Ce choix local laisse le contenu de l’élément vide au sens du schéma.

Le témoin occupe au plus 36 490 octets pour 512 ancres et 1 024 ID développés. Il est omis s’il ferait franchir 4 Mio ou 50 000 éléments de scène. Le contrôle de cohérence couvre les octets XML hors témoin, les noms et empreintes des GDTF génériques référencés et la liste triée des ID et empreintes sources. Les UUID synthétiques et les champs de l’ancre sont contrôlés séparément. Ces calculs publics ne garantissent ni la provenance du fichier ni la fiabilité de son auteur.

Depuis la racine, lancer `python3 -B tests/gdtf_mvr_blocs.py -v`. Le banc vérifie notamment deux passages successifs sur cinq montages, les ID extrêmes, 32 départs, les octets fins inversés et les propositions `SETCELLS` sans émission. En complément, [le lecteur tiers](mvr-lecture-tierce.md) pymvr 1.0.7 a lu les cinq montages sans avertissement. Deux réécritures successives de la scène avec les GDTF embarqués intacts ont conservé le patch générique et les poses. Elles ont supprimé le témoin. Pour reproduire les dix réécritures hors ligne avec les deux archives vérifiées du banc tiers, lancer `python3 -I -S -B tests/interop_mvr/interblocks.py "$LECTEURS"`.
