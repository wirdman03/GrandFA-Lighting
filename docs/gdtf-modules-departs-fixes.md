# Barres passives sur plusieurs départs GDTF

Un panneau peut réutiliser une même barre de pixels sur deux départs DMX. Chaque instance de la barre possède alors un décalage pour le départ 1 et un autre pour le départ 2. Lanterne suit le numéro du départ jusqu’au canal de chaque pixel. Une barre sans commande propre ne reçoit aucun ID.

Dans l’import GDTF, renseigner chaque base dans **Départs DMX…**. Pour une scène MVR, vérifier les adresses déjà renseignées. Dans **Voir les plages DMX…**, le nom composé identifie le pixel et les offsets tiennent déjà compte des décalages. Le catalogue local reste indisponible pour ces modes bruts à plusieurs départs.

Si le canal du modèle porte `DMXBreak="Overwrite"`, consulter [l’affectation par référence du pixel](gdtf-modules-departs-attribues.md).

## Exemple à contrôler

Une barre Nord et une barre Sud utilisent le même rail. Sur chaque barre, le pixel Chaud est câblé sur le départ 1, le pixel Froid sur le 2. Le gradateur de Chaud emploie les octets locaux 3 puis 1. Froid emploie 2 puis 4 pour son gradateur et 3 puis 1 pour son rouge. Le tableau donne le poids fort avant le faible.

| ID | Chemin | Départ et base | DMXOffset de la barre, du rail et du pixel | Début du pixel | DIM | Rouge |
|---|---|---|---|---|---|---|
| 41 | Nord / Rail / Chaud | 1 en 3.499 | 9, 2, 3 | 3.510 | 512, 510 | — |
| 42 | Sud / Rail / Chaud | 1 en 3.499 | 1, 2, 3 | 3.502 | 504, 502 | — |
| 43 | Nord / Rail / Froid | 2 en 9.496 | 2, 3, 1 | 9.499 | 500, 502 | 501, 499 |
| 44 | Sud / Rail / Froid | 2 en 9.496 | 12, 3, 1 | 9.509 | 510, 512 | 511, 509 |

Pour l’octet fort du premier gradateur, le calcul donne `499 + (9 − 1) + (2 − 1) + (3 − 1) + (3 − 1) = 512`. Un seul octet au-delà de 512 fait refuser l’import. Le canal 511 de cet univers est réservé même si le gradateur ne l’emploie pas.

Les ID suivent les départs croissants puis l’ordre des instances du fichier. Avec seulement la barre Nord, un pixel par départ suffit et le [placement M3](gdtf-references-breaks.md) commence à la base de chaque départ. Les décalages font alors partie du profil. Avec les deux barres, le [placement M4](gdtf-pixels-multibreak.md) conserve le début de chaque pixel et son profil local.

Pour déplacer les deux barres vers les bases 17.1 et 17.16, utiliser ensemble les quatre débuts de pixel. Le déplacement forme une opération annulable.

~~~text
MOVESET 41:17:12 42:17:4 43:17:19 44:17:29
~~~

## Ce que le lecteur peut déduire

Les [tables 48, 49 et 58 de la spécification GDTF 1.2](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html) décrivent les références aux géométries racines, les éléments Break associés aux différents départs et les numéros de départ fixes ou remplacés. La composition des décalages imbriqués suit la [convention de Lanterne](gdtf-cells.md). Un DMXOffset de 1 est neutre. À chaque niveau, seul le décalage du numéro du canal s’ajoute, diminué de 1. La spécification ne décrit pas toutes les combinaisons imbriquées. Comparer les résultats au plan DMX du fabricant.

- Cette extension exige des modules statiques sans commandes intermédiaires ni tête commune. Chaque référence énumère exactement les départs de ses descendants, un Break explicite par numéro en ordre croissant. Une branche peut couvrir le 1 et le 3 si une autre fournit le 2. Aucun numéro implicite ou réaffecté sur une référence.
- Tous les canaux d’un modèle de pixel portent le même numéro fixe. L’omission de DMXBreak sur un canal vaut 1. La feuille a un seul Break et conserve son numéro partout. Les [panneaux Overwrite](gdtf-panneaux.md) conservent leur fonctionnement. Un mélange des deux conventions est refusé.
- Seuls les gradateurs et couleurs additives simples, sur 8 ou 16 bits, sont admis dans ces nouveaux modes. Pas d’axe, de condition, de commande partagée, de signification physique déduite ou de substitution de numéro de départ.
- Limites par mode de 2 à 32 départs consécutifs à partir de 1, 16 niveaux de références, 512 blocs et 512 canaux développés. Les noms composés sont limités à 256 caractères. Chaque élément Break rencontré compte dans le budget de 131 072 visites, même si une barre est répétée. Les plafonds globaux de 32 768 blocs et 65 536 plages restent en vigueur.
- Le déplacement doit conserver tous les ID et les intervalles complets de chaque départ doivent rester disjoints. L’export générique conserve les offsets physiques et les poses. Garder le GDTF d’origine pour la structure d’assemblage et le journal pour les cues.
