<p align="center"><img src="ui/grandfa.png" width="485" alt="GrandFA"></p>

# GrandFA · Bêta 0.1.0

GrandFA est un pupitre lumière libre pour macOS, Windows et Linux. Prépare un patch, enregistre des positions, programme une séquence ou construis des effets sur une grille de projecteurs. Tu peux commencer sans boîtier, avec un spectacle de démonstration et les sorties désarmées.

## Télécharger le pupitre

| Système | Fichier | Démarrage |
| --- | --- | --- |
| **Mac** Intel et Apple Silicon | [ZIP universel](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-macOS-universal.zip) | Extrais le ZIP, puis ouvre **GrandFA.app**. |
| **Windows** x64 | [ZIP portable](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-Windows-x64.zip) | Extrais tout le dossier. Ouvre **GrandFA.exe** sans déplacer le dossier `runtime`. |
| **Linux** x86-64 | [Archive portable](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-Linux-amd64.tar.gz) ou [Debian amd64](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-Linux-amd64.deb) | Lance `./bin/lanterne-pupitre` depuis l’archive extraite, ou `lanterne-pupitre` après installation. |
| **Linux** ARM64 | [Archive portable](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-Linux-arm64.tar.gz) ou [Debian arm64](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-Linux-arm64.deb) | Même commande, avec la version ARM64. |

[Page de la préversion](https://github.com/wirdman03/GrandFA-Lighting/releases/tag/v0.1.0) · [Empreintes SHA-256](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/SHA256SUMS) · [Installation Mac et Windows](docs/paquets-bureau.md) · [Linux et prérequis](docs/paquet-linux.md)

L’app Mac porte une signature locale et n’est pas notarisée par Apple. Windows peut également prévenir que l’éditeur est inconnu. Garde les protections du système en place. Les versions Windows et Linux nécessitent encore une validation sur les postes des utilisateurs.

## Premier essai, sans matériel

1. Dans [l’accueil](docs/accueil.md), crée un **nouveau spectacle** dans un dossier vide ou ouvre une démonstration. Conserve une copie des spectacles auxquels tu tiens.
2. Ouvre **Menu → Patch → Insert New Fixtures → Library**. Essaie `ZENIT W300 15ch` ou `SHEHDS 60W 11ch`. Lis les canaux dans **Détails** avant de choisir le mode et l’adresse.
3. Déplace les fenêtres par le titre. Utilise le coin inférieur droit pour les redimensionner et la **×** pour les fermer. Consulte [les gestes du pupitre](docs/fenetres-pupitre.md) et le [guide de l’interface](docs/interface.md).
4. Enregistre le spectacle. Les dispositions du poste et le contenu du spectacle se sauvegardent séparément.

## Ce que cette bêta apporte

- La [bibliothèque de projecteurs](docs/bibliotheque-projecteurs.md) propose **4 105 modes** répartis sur **1 159 couples marque et modèle**, profils génériques inclus. Parmi eux, **607 modes** réservent plusieurs cellules ou blocs dans le patch. Le catalogue précise l’ordre des canaux, les octets fins et les limites d’import.
- Des fichiers personnels QXF, GDTF ou JSON peuvent compléter le catalogue. L’aperçu signale les modes que GrandFA ne sait pas représenter.
- Le patch, la feuille de séquence et le diagnostic DMX partagent les commandes de fenêtre du pupitre. Les dialogues du système conservent leurs commandes habituelles.
- Le [guide des interfaces DMX](docs/interfaces-dmx.md) distingue les transports proposés et la compatibilité confirmée sur matériel. Vérifie le mode de l’appareil, le câblage et l’adresse avant toute émission.

**Limites.** Une fiche sélectionnable décrit une affectation de canaux. Elle ne garantit ni l’identification automatique de l’appareil, ni une validation de chaque fonction sur scène. Les essais matériels antérieurs sur DMX USB Pro et deux projecteurs SHEHDS ne qualifient pas tous les boîtiers ni tous les appareils. Prévois une solution de repli pour un spectacle.

## Contribuer

[Signaler un problème](https://github.com/wirdman03/GrandFA-Lighting/issues) en indiquant le système, la version, les étapes, le résultat attendu et le résultat observé. Pour une fiche, ajoute la référence exacte, le mode DMX et la page du manuel constructeur. Retire les adresses réseau, les numéros de série et les données privées.

Le moteur Rust conserve le nom technique `lanterne`. L’interface utilise Python et Tk. Pour les sources, les essais hors ligne et le conditionnement, voir [Développement](DEVELOPPEMENT.md).

Le code original est sous [licence MIT](LICENSE). Les plans de canaux d’Open Fixture Library et de QLC+ conservent leurs [licences, crédits et références](CREDITS.md). GrandFA est indépendant des fabricants cités.
