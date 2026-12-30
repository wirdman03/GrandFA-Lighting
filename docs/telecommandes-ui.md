# Éditeur des télécommandes MIDI et OSC

Ouvre **Sorties locales → Télécommandes MIDI et OSC**. La fenêtre demande la liste enregistrée dans le spectacle et démarre avec le simulateur désarmé. Aucune interface MIDI ni aucun port OSC externe n’est ouvert. **Les gestes armés agissent sur la conduite locale**. Une cue liée à la vidéo peut aussi déclencher le simulateur MadMapper.

## Préparer une liaison

1. Choisis **Nouvelle** ou sélectionne une ligne à modifier. Chaque liaison a un numéro de 1 à 64. **Source** identifie un contrôleur simulé de 1 à 65 535. Deux sources peuvent employer la même note ou le même chemin.
2. Choisis une entrée. Les notes et les contrôleurs continus utilisent les canaux MIDI 1 à 16. Les notes vont de 0 à 127 et les CC de 0 à 119.
3. Pour OSC, saisis le chemin tel qu’il doit être reçu. Par exemple, `/Plateau/Go` et `/Plateau/go` sont deux adresses distinctes. Lanterne accepte 2 à 96 caractères ASCII, sans espace, segment vide ou joker. Choisis **entier**, **flottant** ou **booléen**. L’éditeur convertit l’adresse en hexadécimal. Chaque chemin est réservé à une seule liaison par source, quel que soit son type.
4. Choisis une action et sa cible. **Lancer une cue** demande la séquence et la cue existantes. **Arrêter la séquence**, **Cue suivante** et **Cue précédente** utilisent la séquence seule. Les cinq actions d’exécuteur suivent la case 1 à 8 de la page active.
5. Sélectionne **Enregistrer la liaison**. Une confirmation protège le remplacement d’un numéro existant. Une saisie refusée laisse l’ancienne affectation en place. **Retirer** supprime la liaison sélectionnée après confirmation.

Quand plusieurs opérateurs travaillent en même temps, **Enregistrer** et **Retirer** s’appliquent à la révision de la liste affichée. Si une autre personne modifie le spectacle entre la lecture et l’envoi, la fenêtre relit les liaisons et conserve ta saisie. Vérifie les deux affectations avant de confirmer de nouveau. Après un chargement de spectacle, la fenêtre efface au contraire la saisie de l’ancien spectacle.

Maintiens le même choix jusqu’au relâchement. Si la note, le niveau saisi, la ligne ou la fenêtre change pendant l’appui, reprends le geste. En cas de réponse absente, utilise **Actualiser la liste** pour vérifier le résultat avant tout nouvel essai.

Le fader d’exécuteur accepte un CC, un entier OSC ou un flottant OSC. Une case encore libre peut être affectée à une télécommande. Le simulateur reste indisponible pour cette case jusqu’à son affectation dans les [exécuteurs](wing.md).

Les modifications de la liste font partie du spectacle. Utilise **Sauvegarder** sur le pupitre pour les retrouver après chargement. **Annuler** et **Rétablir** s’appliquent à la création, au remplacement et au retrait d’une liaison.

## Lire l’état et le retour

Sélectionne une ligne pour consulter son état et les octets de retour. **Lire le retour** répète cette lecture à la demande. Le champ de droite affiche en lecture seule les octets hexadécimaux du même relevé que le niveau. Un retour trop tardif, tronqué ou incompatible avec ce niveau désarme la simulation. L’éditeur ne la retransmet jamais comme une entrée.

- **Entrée haute** indique un signal maintenu. Le voyant peut rester actif après relâchement si la cue continue sa lecture. Pour STOP, il indique l’arrêt. Pour la cue suivante ou précédente, il indique la possibilité d’avancer ou de reculer.
- **Niveau réel** indique la position renvoyée par la séquence. Sur un fader, **Capture active** indique que les échantillons de cette liaison ont rejoint le niveau de la séquence.
- Si la cible est indisponible ou si le retour manque, vérifie la page, les cues et l’affectation, puis choisis **Actualiser la liste**.

## Simuler un contrôleur

Le pupitre vérifie [la liaison, la page et la cible affichée](gestes-sessions.md) avant l’appui. Si une autre vue change l’affectation ou si la session est remplacée, actualiser la liste et vérifier la cible avant de réarmer.

Sélectionne une liaison enregistrée et coche **Armer · agit sur la conduite**. Modifier les champs du formulaire ou choisir une autre liaison désarme le simulateur. L’ouverture, la consultation, la saisie et le rappel d’un espace de travail ne génèrent aucun appui.

**Bouton.** Maintiens **Maintenir l’appui** à la souris. Un seul front déclenche l’action. Relâche la souris ou sors de la zone pour terminer le geste. GO poursuit sa lecture après le relâchement. FLASH et SOLO durent le temps du maintien. Si le relâchement manque, la fenêtre désarme le simulateur après 4,8 secondes. Le moteur limite également les impulsions à cinq secondes.

**Fader.** Déplace le curseur dans la piste ou saisis une valeur et choisis **Envoyer**. La plage est de 0 à 127 pour un CC et de 0 à 65 535 pour OSC. Le mode flottant convertit cette plage en valeurs de 0 à 1. Le repère vert suit le niveau réel. Rejoins ou franchis ce repère pour prendre la main. Si une autre surface modifie le niveau, une nouvelle capture est nécessaire. La fin normale d’un glissé conserve la capture. Une sortie de piste pendant le glissé ou 2,5 secondes sans mouvement désarment le simulateur.

**Relâcher mes gestes**, Échap, la perte de focus et la fermeture libèrent les entrées simulées par cette fenêtre. La libération vise la source et l’adresse d’origine, même si le numéro de liaison a changé entre-temps. Elle préserve la position atteinte par le fader et les gestes des autres contrôleurs.

Les [commandes de télécommande](remote.md) détaillent les seuils MIDI, les types OSC et le comportement de la capture.

## Vérification

Après compilation optimisée, depuis la racine du projet, lancer les contrôles sur dossiers fictifs.

```sh
export TMPDIR="$PWD/.tmp"
python3 -B tests/remotes_ui.py
python3 -B tests/remotes_ui.py --pipes
python3 -B tests/remotes_changes.py
python3 -B tests/remote_edit_protocol.py
```

Le premier utilise la session Unix locale sur POSIX. Le second utilise les flux standard. Les essais en fenêtres Tk masquées couvrent notamment un bouton oublié, un changement d’adresse en cours d’appui, la perte du focus, la fermeture, les refus, la capture continue, le contrôle d’un déclenchement vidéo unique, l’annulation et le chargement. Les périphériques physiques et les logiciels externes restent à qualifier.
