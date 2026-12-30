# Temp sur les exécuteurs F5

## Préparer une touche

1. Ouvrir **F5 → Playbacks** et choisir la banque WingID, la page et une voie déjà affectée.
2. Dans **Assign → Handle**, choisir une touche puis **Temp**. La fonction peut être déplacée entre les quatre rangées. Le réglage du poste conserve les quatre touches d’origine tant qu’on ne le modifie pas.
3. Ouvrir **Retrait** et saisir un entier de 0 à 60 000 ms au clavier ou au pavé. Zéro, proposé au départ, donne un retrait immédiat. **Valider le retrait** ou Entrée ne change encore que le brouillon. Échap ferme le pavé.
4. Vérifier la durée et les fonctions, choisir **Enregistrer**, puis confirmer. Le verrou protège les réglages, y compris la durée. Il laisse les touches utilisables. Une voie verrouillée demande un déverrouillage enregistré séparément.

## En conduite

Maintenir **Temp** sur l’écran ou avec la souris. La séquence doit être à l’arrêt et la case libre de tout autre contact. Le moteur contrôle la cible, la révision et le compteur de transport. Même un départ suivi d’un arrêt entre l’affichage et l’appui invalide l’ancienne lecture. Après un refus, vérifier les niveaux et la nouvelle lecture avant tout nouvel appui.

Le bouton jaune signale un maintien local ou rapporté. La mention **Temp 4.5s** donne la durée restante du maintien au dernier relevé, arrondie au dixième supérieur. L’infobulle de la voie donne les millisecondes relevées. La même case refuse un Flash ou un Solo tant que Temp est maintenu. Les autres cases restent utilisables. La limite de maintien est de cinq secondes. Le réglage **Retrait** s’applique à la libération.

Un Follow peut avancer pendant le maintien. Relâcher retire alors la même conduite. Un nouveau départ indépendant garde la main, même sur la même cue. La perte de focus, la fermeture, le changement de page ou la disparition de la cible interrompent le geste. Le pupitre conserve pour la libération la page, la case et le jeton d’origine. Il ne transmet jamais un ancien relâchement à un moteur remplacé.

La vue compacte conserve ses commandes et peut afficher le témoin Temp reçu. Seul le pupitre F5 avec une lecture WingID autorise ce nouveau geste. Les raccourcis des exécuteurs restent inchangés. Alt et les touches F1 à F8 commandent toujours Flash lorsque les raccourcis sont actifs.

## Sur plusieurs écrans

Un changement de taille de la vue interrompt son geste. Le pupitre retire le maintien de cette vue, même après deux changements de taille très rapprochés. L’autre écran conserve ses contacts. L’ancien dessin ne peut pas déclencher une action pendant le recalcul des touches.

Après **Enregistrer**, les autres vues ouvertes du même pupitre reprennent les touches du fichier local. Par exemple, remplacer Go+ par Temp empêche le deuxième écran de démarrer un Go+ avec l’ancienne touche. Un maintien déjà parti conserve son relâchement. Si la seconde vue édite un profil, le bandeau **Touches modifiées ailleurs · Relire** signale que le brouillon est antérieur. Relire remplace le brouillon par les réglages publiés. Cette diffusion se limite aux vues du même processus.

Sur la dernière banque de quinze voies, les numéros 65 521 à 65 535 restent distincts. Au-delà de 99, la voie et la rangée apparaissent séparément dans Assign. Quand les huit voies sont très serrées, la case peut afficher uniquement le numéro de séquence en dessous du décompte. Survoler pour lire la cible complète. Un temps abrégé monte à la seconde supérieure pour ne jamais indiquer zéro pendant le maintien.

Les [règles du moteur](temp.md) détaillent les priorités, les reprises après annulation et les départs vidéo.

Sur un écran étroit, le pupitre réserve la hauteur des deux numéros de cue, du numéro de voie, du verrou et du temps restant selon la police disponible. Les numéros conservent les trois décimales, même sur deux lignes. Les molettes, les faders et les touches conservent les mêmes emplacements pendant le décompte. Le test à 826 × 488 et à 80 % distingue la cible 9 999,999 de la cue active 8 888,888, y compris avec les polices de remplacement sous Linux.

## Deux réponses dans le désordre

Si un ordre antérieur est refusé pendant un maintien **Flash**, **Solo** ou **Temp**, la vue relit les affectations sans soulever la touche encore tenue. Le refus du maintien lui-même annule le contact, même si la page a reçu un nouveau bloc de numéros entre-temps. Le pupitre demande alors un seul retrait de sécurité à la session qui a reçu l’appui. Un retrait confirmé ne vaut pas confirmation du départ.

## Données locales et contrôles

Les touches résident dans `surface-handles.json` sur le poste. Le format v1 est conservé sans Temp. La présence de Temp nécessite la v2, avec le champ entier `off_ms` uniquement sur les voies qui l’utilisent. Aucun fichier n’est réécrit à la lecture. Une nouvelle cible retrouve les rôles par défaut. Déplacer Temp sur la même voie conserve sa durée. Retirer le rôle du brouillon remet la durée à zéro. Un profil v2 requiert un lecteur compatible.

Les essais se lancent depuis la racine, dans un espace de travail avec dossier `.tmp` et Tk disponible. Les contrôles en conduite utilisent le moteur local de cette version dans `target/release`, uniquement par tubes. Les commandes sont appliquées à des spectacles synthétiques et les valeurs de contrôle sont lues en mémoire.

```sh
python3 -B tests/surface_temp.py
python3 -B tests/surface_temp_live.py
python3 -B tests/surface_playback_scale.py
python3 -B tests/surface_playback_resize.py
python3 -B tests/surface_playback_peers.py
python3 -B tests/surface_playback_receipts.py
```

Ces essais couvrent notamment la concurrence des réglages, les lectures périmées, deux écrans, les interruptions, le retour progressif et les trames de 512 octets. Ils simulent les événements dans des fenêtres Tk masquées et ne qualifient ni une dalle tactile physique ni un appareil de scène.
