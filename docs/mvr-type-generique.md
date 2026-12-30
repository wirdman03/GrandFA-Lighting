# Retrouver le même type de projecteur après un aller-retour MVR

**Garde le MVR et le GDTF d’origine** si tu dois retrouver les ressources,
les autres modes et les fonctions du fabricant. Lanterne enregistre le patch
et les placements pris en charge. À l’export, il construit un GDTF générique
du mode retenu. Le journal suffit à recréer ce type même sans le MVR source.
L’archive exportée peut donc changer de taille et d’empreinte.

## Que comparer au retour ?

- Identifie l’appareil par son UUID de scène. Dans les quatre montages
  à deux départs, l’ancre conserve aussi le numéro 41, le libellé
  `F41`, le numéro d’unité et les groupes parents. Le nom du fichier
  `Lanterne_001.gdtf` dépend de l’ordre des types dans l’export.
- Vérifie les bases des départs puis, pour chaque attribut, les adresses
  dans l’ordre poids fort et poids faible. Le passage aux bases 17.1 et
  17.16 conserve le `FixtureTypeID`. Déplacer un pixel par rapport au corps
  change le type générique tout en gardant l’UUID de l’appareil.
- Pour savoir si le descriptif est identique, compare l’empreinte SHA-256
  du `description.xml` décompressé. Une archive reconstruite peut inverser
  deux octets de gradateur et garder le même UUID de type en entrée. Le
  fichier reste lisible si la nouvelle affectation est valide. Lanterne
  réexporte alors ce câblage modifié sous une nouvelle identité générique.

Quand un groupe est en miroir, le calcul de la pose locale peut produire
des zéros négatifs. L’export écrit désormais chaque zéro de la matrice
comme un zéro positif, y compris pour le calcul du type. Un ancien générique
avec des zéros négatifs peut donc changer une fois de `FixtureTypeID`.
Aucun arrondi supplémentaire ne s’applique aux déplacements non nuls.

## Retrouver le libellé et le numéro d’unité

Pour retrouver les numéros de scène au retour, coche **Conserver les ID
numériques du MVR**. Par exemple, un appareil intitulé `Face éclairée`,
numéroté 37 et d’unité `027`, garde ces trois valeurs si tu le déplaces
vers un autre univers. Si tu lui attribues le numéro 501, les deux champs
d’identification deviennent `501` et l’unité reste `027`.

Chaque appareil exporté prend ses valeurs sur sa seule ancre, même pour
une matrice dont le premier pixel commence après les autres en DMX.

- `FixtureIDNumeric` contient toujours l’ID actuel de l’ancre.
- Le texte `FixtureID` reste présent si le numéro source désigne encore
  l’ancre. Lanterne lit `FixtureIDNumeric`, puis `FixtureID` seulement si
  le premier champ est vide ou vaut `0`. Il faut un entier de 1 à 65 535
  écrit avec un à neuf chiffres ASCII. Si le numéro manque, change ou
  contredit un libellé composé uniquement de chiffres, ou si le libellé
  manque, l’export écrit l’ID actuel à la place du libellé.
- `UnitNumber` garde ses chiffres et son signe éventuel, y compris les
  zéros de tête. Une unité absente reprend l’ID actuel. Sur un seul départ,
  le même repli s’applique aux anciennes unités qui ne contiennent pas
  un à 255 chiffres ASCII précédés éventuellement de `+` ou `-`. Sur
  plusieurs départs, une unité renseignée mais invalide bloque l’échange.

Ces valeurs viennent des métadonnées du spectacle. Réexporter depuis un
journal qui les conserve suffit. Un ancien fichier MVR qui les a déjà
remplacées par l’ID ne permet pas de les reconstituer.

## Rejouer le contrôle

Depuis la racine, avec Python 3.10 ou supérieur, Tk pour les imports et
le moteur local dans `target/release`, lance les contrôles de
type et de numérotation.

```sh
python3 -X utf8 -B tests/mvr_gdtf.py
python3 -X utf8 -B tests/mvr_labels.py
```

Quatre montages M3 et M4 à [départs fixes](gdtf-modules-departs-fixes.md)
ou [attribués](gdtf-modules-departs-attribues.md) passent par le module
d’échange du pupitre, la sauvegarde, la relecture à froid et deux exports.
Le banc vérifie les
512 octets de chaque univers en mémoire avec `PREVIEW`, sans départ de cue.
Il compare aussi le XML générique après réimport et vérifie le refus d’un
CRC incorrect ou d’un offset répété. Un autre montage parcourt 32 départs
et 512 blocs jusqu’au FID 65535.

Le second contrôle compare aussi trois appareils à un départ après
sauvegarde et réouverture du journal. Un appareil simple, une matrice avec
commande commune et une matrice sans commande commune occupent sept ID.
Le contrôle vérifie les champs XML, les poses, les 512 octets de l’univers 2
et le refus des identités concurrentes sur une cellule.

Les scènes sont synthétiques. La stabilité du XML sur ces exemples ne
garantit ni une archive ZIP identique ni une lecture équivalente par tous
les logiciels. Voir le [contrôle avec des lecteurs tiers](mvr-lecture-tierce.md).
