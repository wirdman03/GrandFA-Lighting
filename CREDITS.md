# Licences et crédits

Le code et les exemples originaux de GrandFA sont distribués sous [licence MIT](LICENSE). Le nom « Lanterne » subsiste dans les identifiants de paquet et les chemins techniques. La licence du projet ne remplace pas les conditions des composants tiers.

## Données de projecteurs

- [Open Fixture Library](https://github.com/OpenLightingProject/open-fixture-library/tree/f121988824781e02558f40157708415aef7c4cce) fournit les plans de canaux et les crédits des fiches OFL. La [licence MIT](LICENSES/OFL.txt) et les auteurs figurent aussi dans [le catalogue](ui/fixture_ofl.py). Les adaptations pour cellules figurent dans [le complément OFL](ui/fixture_pixels.py).
- [QLC+](https://github.com/mcallegari/qlcplus/tree/b31d589dc2315e2f403fb70417a170fe4d214310/resources/fixtures) fournit des plans de canaux sous [licence Apache 2.0](LICENSES/QLCPlus.txt). Les noms, l’adressage des attributs et les groupes de cellules ont été adaptés à GrandFA. Le [module généré](ui/fixture_qxf_data.py) conserve le texte, les auteurs et les références. Les médias, commandes et valeurs initiales des fichiers QXF restent hors du catalogue.
- Les profils complémentaires utilisent des affectations DMX documentées. [Détails des sources, des modes et des limites](docs/bibliotheque-projecteurs.md). Aucun manuel constructeur ni catalogue privé de console n’est joint.

## Nuancier

Les références LEE et Rosco viennent des [tables de Luis Manuel Peramato García](https://github.com/PeramatoG/Label-Colors-GMA3/tree/f2c680a85b749dad89f8025e0cc86eace6ebdad5), sous [licence MIT](LICENSES/LabelColors.txt). Le [module du nuancier](ui/gel_library.py) conserve les identifiants des fichiers sources, les corrections de libellés et la licence. Les échantillons numériques donnent une approximation des couleurs.

## Composants des distributions

Les paquets contiennent les mentions des composants fournis dans `NOTICES.txt`. Pour Mac, elles se trouvent dans `GrandFA.app/Contents/Resources`, pour Windows à côté de `GrandFA.exe`, et pour Linux sous `share/doc/lanterne`. Voir aussi [la construction des notices](tools/build_notices.py). Art-Net™ Designed by and Copyright Artistic Licence Engineering Ltd. Les interfaces et marques citées restent celles de leurs titulaires.
