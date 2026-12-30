# Essayer un SHEHDS Flat 18×18 W ou un PAR 18×12 W à 1.010

Répète sans boîtier. Laisse l’USB et les sorties réseau désarmées. Deux appareils peuvent avoir la même adresse 010 et utiliser des modes différents. Pour reprendre un appareil réel, compare la référence, le nombre de canaux et leur ordre avec sa propre notice. Le libellé A010 d’un exemple indique seulement l’adresse de départ dans Lanterne.

1. Au lancement, touche **Backup → Shows → Essais…**. Pour l’exemple du **Flat 18×18 W**, choisis **10 CH**. Le bouton voisin **6 CH** correspond au second mode de la bibliothèque. Les deux boutons **PAR 18×12 W** concernent l’autre modèle.
2. Avec **Choisir…**, sélectionne un dossier parent. Si le nom proposé est pris, saisis un autre nom. Touche **Créer l’essai**, puis **Charger l’essai**. Lanterne ouvre le nouveau spectacle au noir.
3. À droite, choisis **2 Preset**, puis **Flat 1.010** pour le Flat ou **PAR A010** pour le 18×12 W. Touche **Rouge** dans **4 Color**, puis **Test** dans **1 Dimmer**. L’intensité passe à 10 %.
4. Touche **Menu → USB DMX → Diagnostic**. Dans la fenêtre USB DMX seulement, **F3** ouvre le diagnostic. Sur le pupitre, cette touche ouvre le clavier de commande. Pour le FID 1, regarde **Calcul**. Sous le tableau, vérifie la référence enregistrée dans le patch. Reviens à **Preset** et touche **Noir**. La valeur calculée ne confirme pas un allumage physique.

Pour reprendre un essai existant, choisis **Backup → Shows → Dossier…**, sélectionne le dossier du PAR, puis **show.journal → Load**. **Rejoindre** reprend un moteur déjà démarré ou démarre une session vide sans charger le journal.

| Dossier | Mode OFL | Canaux de l’univers 1 |
| --- | --- | --- |
| `SHEHDS Flat PAR 18x18W 10CH DMX 010` | 10-channel | 10 intensité, 11 rouge, 12 vert, 13 bleu, 14 blanc, 15 ambre, 16 UV, 17 stroboscope, 18 programme et 19 vitesse. |
| `SHEHDS Flat PAR 18x18W 6CH DMX 010` | 6-channel | 10 rouge, 11 vert, 12 bleu, 13 blanc, 14 ambre, 15 UV. L’intensité virtuelle module ces six valeurs. |
| `SHEHDS PAR 4CH A010` | 4-channel | 10 rouge, 11 vert, 12 bleu, 13 blanc. L’intensité virtuelle module ces quatre valeurs. |
| `SHEHDS PAR 8CH A010` | 8-channel | 10 intensité, 11 rouge, 12 vert, 13 bleu, 14 blanc. Les canaux 15 à 17 (stroboscope, effets, vitesse) restent à zéro. |

Dans les nouveaux exemples, la banque **Groups** affiche **Flat 1.010** ou **PAR A010**. Les niveaux 1, 3, 8 et 10 portent les noms **Noir**, **Test**, **Demi** et **Plein**. Les couleurs reprennent les noms du tableau plus bas. Les exemples antérieurs conservent leurs numéros sans les libellés.

Les quatre spectacles chargent le projecteur **FID 1**, nommé **PAR**, seul membre du **groupe 1**. Il est déjà sélectionné. Le programmeur rappelle le preset P1 à 0 % et les 512 canaux sont nuls.

## Faire un premier rouge à 10 %

Envoie chaque ligne séparément dans la barre de commande. La première rétablit la sélection et le zéro de départ. Elle efface aussi les autres valeurs du programmeur, à réserver à ces spectacles d’essai.

```text
BATCH CLEAR ; GROUP 1 ; USE 1
APPLYPALETTE 1
USE 3
```

La palette G1 prépare le rouge à intensité nulle. P3 fait monter l’intensité à 10 %. En 4 ou 6 canaux, tu dois lire **26** à l’adresse 10. En 8 ou 10 canaux, tu dois lire **26** à l’adresse 10 et **255** à l’adresse 11. Dans les deux cas, toutes les autres adresses restent à zéro.

Pour couper l’intensité, envoie `USE 1`. En 8 ou 10 canaux le rouge reste prêt à 255 derrière le gradateur à zéro. Pour remettre **tous les octets à zéro** et préparer l’essai suivant, répète `BATCH CLEAR ; GROUP 1 ; USE 1`.

**Après un CLEAR seul**, le gradateur virtuel des modes 4 et 6 canaux revient à 100 %. Rétablis le groupe 1 et P1 avant de rappeler une couleur. Les palettes ne règlent jamais l’intensité.

## Vérifier le trajet des valeurs

En 8 ou 10 canaux, un gradateur à 24/255 et un rouge à 24/255 correspondraient à environ 0,89 % du rouge maximal si les deux réglages suivaient une courbe linéaire. Pour l’exemple à 10 %, contrôle séparément 26 au gradateur et 255 au rouge. En 4 ou 6 canaux les deux premières adresses ont un autre rôle. Le mode et l’adresse affichés par l’appareil restent déterminants.

Depuis **USB DMX → [Diagnostic](usb-pupitre.md#diagnostiquer-un-projecteur)**,
lis **FID 1**. Le titre indique **U1.010**. En mode 4 ou 6 canaux, la première ligne
doit être **Red** et le dimmer est virtuel. En mode 8 ou 10 canaux, la première ligne
est **Dimmer** et **Red** occupe l’adresse 011. Le dimmer physique à 26 sur 255
s’affiche à 10,2 % après arrondi. Si la première ligne diffère, vérifie le
mode choisi avant de modifier les niveaux.

Le **DMX Sheet** affiche le calcul du moteur. Le [moniteur USB](rdm-protocole.md) permet de lire la dernière trame remise au pilote. Le compteur cumule les envois et inclut les images noires. Un essai logiciel maintient chaque combinaison quatre secondes simulées sur un pseudo-terminal, puis vérifie une trame noire et le désarmement. Ce test ne permet pas de savoir si le boîtier transmet sur sa prise XLR ni si le projecteur s’allume.

Avec le [serveur MCP en mode Lecture](mcp-protocole.md#diagnostiquer-la-sortie-usb-en-lecture-seule), une IA locale peut comparer les valeurs calculées avec la dernière trame disponible du simulateur ou du pilote USB Pro. Le champ `frame_age_ms` indique depuis combien de millisecondes la trame était disponible au moment de la lecture. Vérifie aussi que `frame_sent` augmente. L’IA ne peut pas armer la liaison.

## Retrouver une couleur ou un niveau

| Preset | P1 | P2 | P3 | P4 | P5 | P6 | P7 | P8 | P9 | P10 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Intensité | 0 % | 5 % | 10 % | 15 % | 20 % | 25 % | 35 % | 50 % | 75 % | 100 % |

Utilise `USE 8` pour 50 %, par exemple. Les dix [presets](presets-surface.md) sont universels.

| Numéro | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Palette G | Rouge | Vert | Bleu | Jaune | Cyan | Magenta | Blanc RGB | Orange | Blanc W seul |

- Les [palettes](palettes.md) G1 à G9 règlent les quatre composantes RGBW. `APPLYPALETTE 9` isole la diode blanche. `APPLYPALETTE 1` la remet à zéro et prépare le rouge pur. Les presets P101 à P105 et P111 à P114 fournissent ces composantes.
- Les huit couleurs universelles RGB reprennent l’ordre de G1 à G8. Elles conservent la valeur du canal blanc. Après G9, choisis une palette G1 à G8 pour éteindre ce canal.

Sur les deux modes du Flat, l’ambre et les UV restent à zéro pendant cet exercice. Les palettes RGBW ne modifient pas ces deux attributs si tu les as réglés séparément. Le 10 CH laisse aussi à zéro les canaux de stroboscope, programme et vitesse.

## Générer les dossiers

Depuis la racine des sources, avec Python et le moteur local déjà construit, indique le dossier parent de ton choix.

```sh
python3 -B tools/shehds_examples.py "./Essais SHEHDS" --flat
python3 -B tests/shehds_examples.py
```

Sans `--flat`, le générateur garde les deux exemples 18×12 W d’origine. Il accepte aussi `--engine CHEMIN` pour un autre exécutable Lanterne local. Il vérifie les enregistrements, les rouvre séparément puis crée les dossiers et affiche les empreintes SHA-256 des fichiers `show.journal`. Si l’un des dossiers existe déjà, choisis une autre destination. Aucun spectacle existant n’est remplacé.

Les profils viennent du [catalogue OFL intégré](fixture-ofl.md), fiches [Shehds LED Flat Par 18x18W](https://github.com/OpenLightingProject/open-fixture-library/blob/f121988824781e02558f40157708415aef7c4cce/fixtures/shehds/led-flat-par-18x18w.json) et [Shehds 18x12W RGBW Par de Mamoz](https://github.com/OpenLightingProject/open-fixture-library/blob/f121988824781e02558f40157708415aef7c4cce/fixtures/shehds/18x12w-rgbw-par.json). Le test compare les trames logiques du moteur après rechargement. Le modèle exact de ton appareil, l’ordre des canaux sur ta révision, le câblage et le rendu lumineux restent à vérifier sur place.
