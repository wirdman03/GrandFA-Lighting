<p align="center">
  <img src="ui/grandfa.png" alt="GrandFA" width="320">
</p>

<h1 align="center">GrandFA</h1>

<p align="center">
  <strong>Un pupitre lumière libre pour macOS, Windows et Linux.</strong><br>
  Préparez votre scène, dessinez les mouvements de vos lyres et programmez vos séquences.
</p>

<p align="center">
  <a href="#télécharger-grandfa"><strong>Télécharger la bêta 0.1.0</strong></a> ·
  <a href="#votre-premier-effet">Essayer sans matériel</a> ·
  <a href="https://github.com/wirdman03/GrandFA-Lighting/issues/new">Donner votre avis</a>
</p>

> [!WARNING]
> **GrandFA est encore en bêta.** Cette version est destinée aux essais. Pour l’instant, évitez de l’utiliser en spectacle. Travaillez sur une copie de votre show et gardez les sorties désarmées pour découvrir le logiciel.

## Que peut-on faire avec GrandFA ?

- **Préparer un plateau.** Choisissez vos projecteurs, leur mode DMX et leur adresse dans le [patch](docs/bibliotheque-projecteurs.md). La bibliothèque propose **4 105 modes DMX** pour **1 159 références**, profils génériques compris. Vous pouvez aussi importer vos propres fichiers QXF, GDTF ou JSON.
- **Créer un effet.** Faites défiler une couleur sur une rangée de PAR ou dessinez une courbe pour vos lyres dans [Phaser Editor](docs/phaser-surface.md). Réglez la vitesse et le décalage entre projecteurs, puis observez le résultat en [3D](docs/scene3d.md).
- **Construire une séquence.** Enregistrez vos tableaux, réglez les fondus et passez au suivant avec **GO**. Essayez de piloter trois séquences à la fois avec [Prisme](docs/prisme-accueil.md).
- **Organiser votre écran.** Déplacez les fenêtres par le titre, tirez le coin inférieur droit pour changer leur taille et fermez-les avec la **×**. [Voir les gestes du pupitre](docs/fenetres-pupitre.md).

## Télécharger GrandFA

| Système | Bêta 0.1.0 | Premier démarrage |
| --- | --- | --- |
| **macOS** · Apple Silicon et Intel | [Télécharger pour Mac](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-macOS-universal.zip) | Décompressez le ZIP et ouvrez **GrandFA.app**. |
| **Windows** · x64 | [Télécharger pour Windows](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-Windows-x64.zip) | Extrayez le dossier entier et ouvrez **GrandFA.exe**. |
| **Linux** · x86-64 | [Archive](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-Linux-amd64.tar.gz) ou [Debian](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-Linux-amd64.deb) | [Prérequis et installation](docs/paquet-linux.md) |
| **Linux** · ARM64 | [Archive](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-Linux-arm64.tar.gz) ou [Debian](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/GrandFA-0.1.0-Linux-arm64.deb) | [Prérequis et installation](docs/paquet-linux.md) |

[Notes de version](https://github.com/wirdman03/GrandFA-Lighting/releases/tag/v0.1.0) · [Empreintes SHA-256](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.0/SHA256SUMS) · [Guide Mac et Windows](docs/paquets-bureau.md)

La version Mac porte une signature locale, sans notarisation Apple. Windows peut également afficher un avertissement sur l’éditeur. Conservez les protections de votre système. Les essais sur des postes Windows et Linux réels restent à compléter.

## Votre premier effet

Pas besoin de boîtier DMX pour voir huit projecteurs s’allumer les uns après les autres.

1. Ouvrez **Backup → Shows → Essais…** et choisissez **8 PAR + 4 lyres**.
2. Choisissez un dossier de travail. Cliquez sur **Créer l’essai**, puis sur **Charger l’essai**.
3. Dans **Effets**, touchez la case **2** et ouvrez **3D** pour voir le chenillard en fondu. Essayez la case **1** pour comparer avec une transition franche.
4. Revenez dans **2 Preset** et choisissez **Dimmer 1 → case 1 Noir** pour éteindre les huit PAR.

[Découvrir le pupitre](docs/accueil.md) · [Explorer les effets](docs/effets-reference.md) · [Vérifier son interface DMX](docs/interfaces-dmx.md)

## Aidez-nous à améliorer GrandFA

Votre lyre répond comme prévu ? Une commande est difficile à trouver ? Il manque un mode sur votre projecteur ? **Les essais réussis nous intéressent autant que les bugs.**

[Racontez-nous votre essai ou proposez une idée](https://github.com/wirdman03/GrandFA-Lighting/issues/new). Indiquez votre système, votre version de GrandFA et ce que vous avez observé. Pour un essai matériel, ajoutez le boîtier, le modèle du projecteur et son mode DMX. Pensez à masquer vos données personnelles sur les captures.

La présence d’un profil dans la bibliothèque ne garantit pas que toutes ses fonctions ont été testées sur le projecteur. Vos retours nous aident à préciser les compatibilités et à choisir les prochaines améliorations. Merci !

---

[Développement](DEVELOPPEMENT.md) · [Licence MIT du code original](LICENSE) · [Crédits et licences des profils](CREDITS.md)

GrandFA est un projet indépendant des fabricants cités. Le moteur Rust conserve le nom technique `lanterne`. L’interface utilise Python et Tk.
