<p align="center">
  <a href="https://github.com/wirdman03/GrandFA-Lighting/releases/tag/v0.1.1"><img src="ui/grandfa.png" width="300" alt="GrandFA · Voir la version 0.1.1"></a><br>
  <strong>Préparez vos lumières, créez vos effets et visualisez la scène en 3D.</strong>
</p>

<h1 align="center">Télécharger GrandFA · Bêta 0.1.1</h1>

<p align="center">
  <a href="https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.1/GrandFA-0.1.1-macOS-universal.zip"><strong>↓ Mac · Apple Silicon et Intel</strong></a> &nbsp; · &nbsp;
  <a href="https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.1/GrandFA-0.1.1-Windows-x64.zip"><strong>↓ Windows · ZIP x64</strong></a><br>
  <a href="https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.1/GrandFA-0.1.1-Linux-amd64.tar.gz"><strong>↓ Linux · x86-64</strong></a> &nbsp; · &nbsp;
  <a href="https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.1/GrandFA-0.1.1-Linux-arm64.tar.gz"><strong>↓ Linux · ARM64</strong></a><br>
  Debian et Ubuntu &nbsp; <a href="https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.1/GrandFA-0.1.1-Linux-amd64.deb"><strong>↓ .deb x86-64</strong></a> &nbsp; · &nbsp;
  <a href="https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.1/GrandFA-0.1.1-Linux-arm64.deb"><strong>↓ .deb ARM64</strong></a>
</p>

<p align="center">
  <a href="https://github.com/wirdman03/GrandFA-Lighting/releases">Toutes les versions</a> ·
  <a href="#installation">Installation</a> ·
  <a href="#votre-premier-effet">Premier essai</a> ·
  <a href="https://github.com/wirdman03/GrandFA-Lighting/issues/new">Donner votre avis</a>
</p>

> [!WARNING]
> **Bêta destinée aux essais. Ne l’utilisez pas en spectacle.** Travaillez sur une copie de votre show et gardez les sorties désarmées pour découvrir le pupitre.

[![Écran d’accueil de GrandFA avec les vues Scène et Preset du logiciel sur les deux écrans du pupitre](ui/grandfa-start-1184.png)](ui/grandfa-start.png)

## À découvrir dans la 0.1.1

- [**Mes spectacles**](docs/accueil.md) retrouve vos sauvegardes récentes. Tapez un nom de spectacle ou de dossier. Appuyez sur **↓** pour passer à la liste, puis sur **Entrée** pour ouvrir le spectacle sélectionné.
- [**Couleurs**](docs/couleur-surface.md) permet de chercher par nom, marque ou référence. Essayez `L106` ou `Rosco 80`. Une même action règle les appareils RGB et CMY compatibles en conservant l’intensité.
- [**Familles**](docs/presets-surface.md) réunit les couleurs, les positions et les gobos dans la vue Preset. Le panneau [**Optiques**](docs/plages-programmeur.md) propose les positions indiquées dans le profil GDTF associé.

| **Scène 3D** | **Presets et couleurs** |
| :---: | :---: |
| [![GrandFA affiche quatre faisceaux bleus et quatre verts à côté des niveaux des projecteurs](docs/apercus/scene.png)](docs/apercus/scene.png) | [![Banque de presets, grille de sélection et réglage de couleur de huit PAR dans GrandFA](docs/apercus/presets.png)](docs/apercus/presets.png) |

<p align="center"><sub>Captures de GrandFA 0.1.0 sur Mac, sans matériel. Cliquez sur une image pour l’agrandir.</sub></p>

## Créez votre premier tableau

Choisissez vos [projecteurs](docs/bibliotheque-projecteurs.md), réglez les couleurs et les positions, puis enregistrez vos presets. Dans le [Phaser](docs/phaser-surface.md), faites passer une vague de lumière d’un projecteur au suivant. Regardez le résultat sur la [scène 3D](docs/scene3d.md) et enchaînez vos tableaux avec **GO**.

## Installation

- **Mac Intel ou Apple Silicon** — décompressez le ZIP et ouvrez **GrandFA.app**.
- **Windows x64** — extrayez tout le dossier et ouvrez **GrandFA.exe**.
- **Linux** — choisissez l’archive ou le paquet Debian pour votre processeur. [Guide Linux](docs/paquet-linux.md)

La bêta Mac porte une signature locale, sans notarisation Apple. Windows peut afficher un avertissement sur l’éditeur. Gardez les protections de votre système. Les essais sur des postes Windows et Linux réels restent à compléter.

[Guide Mac et Windows](docs/paquets-bureau.md) · [Notes de version](https://github.com/wirdman03/GrandFA-Lighting/releases/tag/v0.1.1) · [Empreintes SHA-256](https://github.com/wirdman03/GrandFA-Lighting/releases/download/v0.1.1/SHA256SUMS)

## Votre premier effet

Pas besoin de boîtier DMX pour voir huit projecteurs s’allumer les uns après les autres.

1. Ouvrez **Spectacles → Essais…** et choisissez **8 PAR + 4 lyres**.
2. Choisissez un dossier de travail. Cliquez sur **Créer l’essai**, puis sur **Charger l’essai**.
3. Dans **Effets**, touchez la case **2** et ouvrez **3D** pour voir le chenillard en fondu. Essayez la case **1** pour comparer avec une transition franche.
4. Revenez dans **2 Preset** et choisissez **Dimmer 1 → case 1 Noir** pour éteindre les huit PAR.

[Découvrir le pupitre](docs/accueil.md) · [Explorer les effets](docs/effets-reference.md) · [Vérifier son interface DMX](docs/interfaces-dmx.md)

## Sorties DMX

GrandFA peut envoyer les niveaux par [Art-Net ou sACN](docs/net-dmx-ui.md) et propose les profils [USB Pro](docs/usb-pupitre.md) et [Open DMX](docs/usb-direct.md). D’autres interfaces peuvent passer par [OLA](docs/passerelle-ola.md). Consultez les [boîtiers et pilotes](docs/interfaces-dmx.md) pour choisir votre connexion.

Lors d’un essai précédent sur Mac, nous avons piloté un PAR et une lyre SHEHDS avec un **ENTTEC DMX USB Pro**. Le profil Open DMX reste à confirmer sur matériel. La bibliothèque propose **4 105 modes pour 1 159 références**, profils génériques compris. Vous pouvez aussi importer des profils QXF, GDTF ou JSON.

## Vos essais font progresser GrandFA

Un boîtier fonctionne bien chez vous ? Une couleur manque ou un bouton est difficile à trouver ? [Racontez-nous votre essai](https://github.com/wirdman03/GrandFA-Lighting/issues/new). Précisez votre système, votre version de GrandFA et ce que vous avez observé. Pour un test DMX, ajoutez le modèle du boîtier, le projecteur et son mode. Pensez à masquer les données privées de vos captures.

Merci pour vos idées et vos retours, y compris quand tout fonctionne. Ils nous aident à étendre la compatibilité et à améliorer le pupitre.

---

[Développement](DEVELOPPEMENT.md) · [Licence MIT du code original](LICENSE) · [Crédits et licences des profils](CREDITS.md)
