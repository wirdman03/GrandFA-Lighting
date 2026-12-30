# Contrôler une tête conditionnelle sur plusieurs départs M5

**Le catalogue local v2 est nécessaire pour lier ces plages.** Avant de confirmer l’association, vérifie que les postes de travail et de secours proposent « tête conditionnelle M5 en lecture seule, catalogue local v2 » dans le bilan d’import. Conserve une copie du spectacle et du catalogue précédent. L’ajout du patch M5 seul garde le format de spectacle existant.

## Préparer et relire

1. Choisis le GDTF ou le MVR. Vérifie le nombre de départs, de pixels et d’ID. Dans **Départs DMX…**, contrôle la tête du premier départ et les références de chaque pixel. Le GDTF demande les bases restantes, le MVR les fournit. Un même numéro d’adresse peut exister dans plusieurs univers.
2. Dans **Voir les plages DMX**, sélectionne l’attribut dépendant. Pour le cas ci-dessous, compare les recherches `32767:128` et `32768:128`. Les valeurs sont dans l’ordre maître puis canal dépendant.
3. Coche la proposition de catalogue après ajout ou choisis **Associer au patch existant…**. L’association exige le même appareil complet, les mêmes identités, tous les ID et les mêmes bases sur tous les départs. Vérifie la proposition puis confirme **Lier…**. Cette confirmation porte sur la fiche locale.
4. Dans **Plages GDTF**, choisis la tête. Le détail indique **B1 · Commun**. Le sélecteur lit les codes du maître et du canal dépendant dans la même trame locale. Après association, tu peux [préparer la paire](gdtf-conditions.md#préparer-les-deux-valeurs) sur les ID communs du même mode. La saisie isolée de ces deux attributs reste bloquée. Les commandes ordinaires du programmeur gardent leur fonctionnement.
5. Choisis ensuite un pixel. Contrôle son nom, son rang, son numéro de départ et son univers. La capture suit l’univers de l’ID consulté. Deux captures successives ne garantissent pas un instant commun.
6. Après déplacement d’un seul départ, la fiche entière devient périmée. **Retirer…** sur un pixel ou sur la tête retire toute l’association après confirmation, sans toucher aux niveaux ni au patch. Reprends le fichier source avec les adresses actuelles.

## Cas vérifié

| ID | Bloc | Base | Adresses à vérifier |
|---:|---|---|---|
| 41 | Portique, commun | 3.500 | COLOR 503 puis 500, GOBO 501 |
| 42 | Ouest, B1 | 3.500 | DIM 508 puis 506, R 507, G 509 puis 510, B 512 puis 511 |
| 43 | Est 2, B2 | 9.498 | DIM 508 puis 506, R 507, G 509 puis 510, B 512 puis 511 |
| 44 | Est 1, B2 | 9.498 | DIM 500 puis 498, R 499, G 501 puis 502, B 504 puis 503 |

La tête réserve 3.500 à 3.503, y compris le trou 3.502. L’adresse 3.504 reste disponible. Les ID suivent le numéro de départ puis l’ordre XML. À GOBO 128, la tête lit `FF 80 00 7F` puis `00 80 00 80` en ordre croissant d’adresse. Les valeurs du maître sont 32 767 et 32 768. La fonction passe de Fixe à Mobile. Au même moment dans la cue, l’ID 42 garde le DIM 4 660 et l’ID 43 le DIM 48 879. Le test compare les 512 octets de chacun des deux univers avec un tableau indépendant pour les deux cues.

## Interprétation et limites

Le lien de condition part du mode. Les références fournissent le départ des canaux `Overwrite`. La base physique est décalée de `DMXOffset − 1`. [GDTF 1.2, tableaux 48, 49 et 58 à 60](https://gdtf-share.com/help/developers/gdtf_1_2/file-format-definition/index.html)

Le lecteur reprend la [convention M5 de Lanterne](gdtf-tete-pixels.md) avec les départs GDTF 1 à N associés aux clés MVR 0 à N−1. Chaque clé doit être unique dans l’appareil. [MVR 1.6, Addresses et Address](https://gdtf-share.com/help/developers/mvr_1_6/file-format-definition/index.html)

- GDTF 1.2, références directes et explicites sur 2 à 32 départs consécutifs, au moins un pixel par départ. Une seule géométrie commune sur le premier départ, avec au moins un octet en position 1. Les branches statiques sont limitées à Geometry et Beam. Un seul modèle de pixel avec canaux Overwrite et une seule géométrie portant ces canaux.
- Les [conditions communes](gdtf-commun-conditionnel.md) restent sur la tête. La [tête unique](gdtf-cascades-communes.md) et chaque [pixel](gdtf-pixels-conditionnels.md) peuvent avoir des cascades indépendantes. Lanterne refuse les références entre pixels, les attributs répétés entre tête et modèle de pixel et les modules imbriqués. Les deux octets d’un attribut conservent leur ordre déclaré. Le mode développé reste limité à 512 canaux.
- Les [têtes répétées sur plusieurs départs](gdtf-tetes-departs.md) utilisent le catalogue v3. Les [pixels conditionnels sans tête](gdtf-pixels-conditionnels.md) en M3 ou M4 utilisent la v4. Les autres modes à plusieurs départs gardent leurs règles de patch et restent hors catalogue. Un lot MVR contenant un tel mode ne propose pas d’association partielle. L’export générique conserve les profils, les adresses et les placements. Garde le GDTF ou MVR original pour les fonctions et les conditions.

## Versions et copie

Le fichier local conserve le nom `lanterne-catalogue-gdtf-v1.json`. En l’absence de fiches v3 ou v4, la version du contenu passe à **2** lors de l’enregistrement d’une fiche M5 conditionnelle et revient à **1** après retrait de la dernière. Le lecteur doit prendre en charge la version la plus élevée du catalogue entier. Les fiches M2 et simples gardent leur représentation. Les entrées M5 ajoutent les numéros de départ du mode et les bases vérifiées de l’appareil. Chaque relecture contrôle à nouveau les blocs, les conditions et les réservations. Un fichier inconnu ou modifié entre lecture et enregistrement bloque l’écriture.

La [copie intégrée des réglages](reglages-copie.md) exclut le catalogue. Pour conserver l’association sur un second poste, garder le journal et le catalogue ensemble, après sauvegarde et fermeture du spectacle, dans un dossier neuf. Sinon, refaire l’association depuis l’original. La capture ne prouve aucune réception physique.

Depuis une copie de travail avec moteur privé dans `target/release`, lancer `TMPDIR="$PWD/.tmp" python3 -B tests/gdtf_multicommon.py -v`. Les données sont synthétiques. Les contrôles couvrent aussi la copie dans un dossier neuf, le chargement du journal, l’export générique et sa réimportation, le mélange M2 et M5, les bornes et le pupitre Tk masqué.
