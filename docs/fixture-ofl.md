# Empreintes DMX d’Open Fixture Library

Pour utiliser les modes constructeur, les groupes de cellules, QLC+ et les imports GDTF, consulte la [bibliothèque de projecteurs](bibliotheque-projecteurs.md). Les décomptes ci-dessous décrivent uniquement le jeu OFL d’origine livré avant ces compléments.

Choisir dans le patch le fabricant, le modèle et le **mode affiché sur le projecteur**. Vérifier le nombre de canaux et leur ordre dans la notice du matériel. Une même longueur peut désigner plusieurs modes incompatibles. Un canal de service peut déclencher un réglage ou une réinitialisation. Laisser les services inutilisés au repos et contrôler la personnalité en simulation avant toute sortie.

## Ajouter un projecteur

1. Ouvre **Menu → Patch → Insert New Fixtures**. Sur un spectacle neuf, le choix du modèle s’ouvre directement. La feuille **Fixtures** propose aussi un bouton d’ajout.
2. Choisis **Library**, puis saisis le fabricant ou le nom dans **Filter**. Par exemple, cherche `shehds 18x12`. Déplie le modèle, sélectionne son mode et confirme avec **Select**. **In current show** reprend les types déjà présents. Une empreinte indisponible indique la limitation rencontrée.
3. Règle **Name**, **Quantity**, **FID** et **Patch 1**. Pour un projecteur de départ 10 sur l’univers 1, indique `1.010` ou `A010`. Contrôle le dernier canal, le modèle et le nombre de lignes proposées avant **Apply**. Une seule annulation retire tout le lot. Un changement du spectacle entre la lecture et la validation impose de relire la proposition.
4. En vue détaillée du patch, la colonne du type et du mode est relue depuis le spectacle. Un profil sans identité déclarée conserve son empreinte générique. Vérifie l’adresse du dernier appareil puis sauvegarde le spectacle.

Pour reproduire l’exercice de douze appareils, choisis **Martin → MAC Viper Profile → 16 bit**, saisis **Viper 1**, **12**, **701**, **1.001**. Les FID vont de 701 à 712. Les douze empreintes de 26 canaux occupent 1.001 à 1.312. Le mode **16 bit Extended** a une empreinte différente.

Le DMX seul ne renseigne pas le pupitre sur l’identité des appareils. Si le contrôleur et la ligne permettent le retour RDM, utilise la [découverte RDM](rdm-protocole.md) sur une ligne d’essai, hors conduite. Elle n’est jamais lancée au branchement.

## Jeu de référence OFL à un seul FID

La [source OFL figée au commit f1219888](https://github.com/OpenLightingProject/open-fixture-library/tree/f121988824781e02558f40157708415aef7c4cce) compte 654 fiches et 2 911 modes. Les 13 redirections ne doublonnent aucun modèle. Le filtre retire 80 fiches entières dès le départ, dont les lasers, jets, flammes, effets pyrotechniques, machines à fumée, relais et boîtiers de puissance. Les produits sans catégorie d’éclairage démontrée sont également écartés. Ce filtre est limité à cette révision et à ses données déclarées.

Sur les 574 fiches restantes, **481 modèles ont au moins une empreinte utilisable**, dont 469 hors Generic et WLED. Les 1 613 modes proposés incluent 25 modes Generic et 5 WLED. Les 1 170 autres entrées précisent leur empreinte et le motif du refus. Ces chiffres ne comptent ni les personnalités internes de Lanterne ni le MAC Viper Profile distinct des MAC Viper Performance et Wash.

| Fabricant OFL | Modèles avec un mode utilisable | Modes utilisables | Modes refusés |
| --- | ---: | ---: | ---: |
| ARRI | 8 | 106 | 0 |
| Martin | 18 | 33 | 37 |
| Chauvet DJ | 19 | 32 | 32 |
| Chauvet Professional | 9 | 23 | 24 |
| cameo | 31 | 142 | 27 |
| Stairville | 25 | 67 | 35 |
| Shehds | 7 | 11 | 2 |

Les six PAR Shehds ont des empreintes distinctes. Le 18x12W RGBW Par est disponible en 4 et 8 canaux, le LED Flat Par 12x3W RGBW en 8 et le LED Flat Par 54x3W en 7. Les deux 18x18W, Flat Par et Par, prennent en charge 6 et 10 canaux. Le LED Flat Par 7x18W RGBWA+UV Light est disponible en 6 canaux. En 9 et 10, son dernier octet alterne entre la vitesse et les couleurs prédéfinies. Ces deux modes restent indisponibles.

## Garanties et limites

Les positions sont relatives au premier canal, numéroté 1. Le convertisseur associe chaque octet fin au canal déclaré par OFL, même séparé de son octet fort. Par exemple le Stairville MH-X20 en mode 11 canaux utilise les paires PAN 1+3 et TILT 2+4. Un mode sans gradateur physique et avec des composantes additives bénéficie du gradateur virtuel de Lanterne. Un second gradateur, des composantes répétées ou un émetteur hors de portée de ce gradateur virtuel entraînent un refus.

Les 117 positions réservées restent sans commande. Elles sont indiquées dans les notes de 97 modes. Un trou interne garde son adresse. Pour les 72 modes avec des réservations finales, le suffixe RESERVED prolonge l’empreinte jusqu’au dernier octet. Ainsi, sur le MAC Viper Performance étendu, les adresses 36 à 40 suivent la commande 35 sans devenir cinq curseurs auxiliaires. Le projecteur suivant commence au plus tôt à 41 si le premier débute à 1.

Les valeurs restent brutes. Les angles mécaniques, kelvins, courbes, couleurs de roue, macros, valeurs de surbrillance et programmes internes ne sont pas reproduits. Les notes signalent entre autres les repos OFL non nuls et les priorités non importées. Elles identifient chaque canal AUX par son libellé dans les 889 modes concernés. Une direction de roue ou une plage à confirmer dans la notice reste à vérifier sur la version exacte de l’appareil. Le mode retenu n’atteste aucune mesure sur le matériel.

Seules les fonctions commutées dont le format reste stable dans chaque branche sont admises. La rotation garde sa roue et ses octets. Un réglage partagé entre vitesse de programme et sensibilité du micro reste un AUX. L’opérateur doit sélectionner la plage adéquate dans le canal maître. Un changement de fonction d’intensité, de résolution, de roue ou une branche inactive entraîne un refus.

Les groupes de matrice explicitement globaux sont acceptés. Le FP5 NYX Bulb distingue le niveau Master des quatre couleurs d’effet. Les cellules indépendantes, les références non résolues, les constantes non verrouillables, canaux au-delà de 16 bits et modes nécessitant plus de 16 AUX restent indisponibles. Les refus conservent la taille réelle, y compris les répétitions de matrices.

## Reproduction hors ligne

Le module `ui/fixture_ofl.py` ne contient que des constantes, dont la [licence MIT complète](https://github.com/OpenLightingProject/open-fixture-library/blob/f121988824781e02558f40157708415aef7c4cce/LICENSE) de Florian et Felix Edelmann et les auteurs OFL par fiche dans `CREDITS`. Conserver ces mentions avec la bibliothèque distribuée. Le pupitre utilise le module seul. Le générateur exige l’archive source GitHub exacte du commit, dont le SHA-256 est `e07b37be6753d89efcc8f0bae6bd8a09c5c961baeca7a17aed9b282309b0eb4d`. Il compare l’empreinte avant toute lecture du contenu, lit seulement LICENSE et les fiches JSON en mémoire et n’exécute aucun programme de l’archive.

Depuis la racine, le premier contrôle fonctionne sans archive. Les deux suivants lisent une copie locale indiquée en argument. Le dernier reconstruit le module.

```sh
python3 -B tests/fixture_ofl.py
python3 -B tools/build_fixture_ofl.py source-ofl.tar.gz --check
python3 -B tests/fixture_ofl.py --archive source-ofl.tar.gz
python3 -B tools/build_fixture_ofl.py source-ofl.tar.gz
```

Le contrôle avec archive recalcule les positions, les répétitions et les couples d’octets dans les branches de sélection. Les tests de catalogue vérifient la fin d’univers à l’adresse 512, le refus de l’adresse suivante et la lecture de trames synthétiques. Les 1 613 empreintes cumulent 12 614 octets DMX, réservations incluses, et 1 549 couples 16 bits, dont 48 non adjacents. Aucun essai n’ouvre de sortie.
