# Position vidéo · MTC

Le panneau **Position vidéo · MTC** transmet la position de la [frise](timeline-ui.md) vers une sortie MIDI dédiée. Le moteur envoie les messages et surveille les échéances. Le pupitre affiche ses relevés. **Fermer ce panneau laisse un envoi actif en marche.** Le bandeau du pupitre conserve la commande d’arrêt MTC.

Le [protocole du terminal](mtc-protocole.md) détaille les états et les contrôles de révision.

## Préparer la liaison

1. Dans [Ports MIDI](ports-midi-ui.md), ouvre la sortie prévue pour la vidéo. Réserve-la au MTC, séparément du [tempo musical MIDI Clock](tempo-ui.md) et des [messages MIDI de cues](mapper-midi-ui.md).
2. Sur le poste vidéo, vérifie le routage et l’affectation du curseur de position du film au Time Code. Le [guide de synchronisation vidéo](mtc-sortie.md) précise les réglages décrits pour MadMapper 5.6.6 et les limites à contrôler sur le lecteur utilisé.
3. Ouvre **Position vidéo · MTC**. Choisis le numéro de sortie et vérifie sa génération et sa clé locale. La clé reste consultable en entier dans le champ en lecture seule. Le panneau interroge seulement les ports déjà ouverts. **Relire** actualise les sorties et la frise.
4. Choisis **24**, **25**, **29,97 DF** ou **30** images par seconde. Le réglage initial est 25. Vérifie la cadence attendue côté vidéo. La position affichée change de numérotation sans déplacer la frise.

## Choisir l’envoi

| État de référence | Action |
|---|---|
| **Frise immobile** | Place la frise interne à l’endroit voulu, à l’arrêt ou en pause. **Repérer…** envoie une position complète *Full Frame* à tous les récepteurs de la sortie. Le pilote doit accepter ce message. L’envoi continu reste arrêté. |
| **Lecture interne ×1** | **Démarrer…** transmet des quarts d’image à partir de la position actuelle. Le panneau laisse la frise et la conduite des cues sous leur propre contrôle. |
| **Source incompatible** | Vérifie le maître temporel et la vitesse de la frise. Le panneau bloque le départ. Il ne bascule jamais de maître. |
| **Envoi perdu** | Lis le motif de rupture. La sortie reste réservée. Si elle est saine et que la frise est en lecture interne ×1, **Reprendre…** ouvre un nouveau segment à la position courante avec la même cadence. Sinon, arrête MTC puis contrôle les liaisons. |

Vérifie le port, la génération, la cadence et le type d’envoi, puis choisis **Confirmer l’envoi**. Ce geste autorise une émission réelle. Une position vidéo peut changer immédiatement sur toutes les destinations reliées au port.

**Annuler**, Échap, la désactivation de la fenêtre ou une attente de vingt secondes retirent la confirmation. Une nouvelle lecture des deux états suit le geste de confirmation. Une sortie remplacée, une autre clé, un changement de maître ou un déplacement de la frise pendant un repérage rendent l’ordre caduc. En lecture, la position peut continuer à avancer. Le moteur vérifie aussi les générations et le numéro du transport au moment d’appliquer l’ordre.

## Arrêter et vérifier

**Arrêter MTC** vise la génération affichée. **Arrêt de secours** demande un arrêt sans condition de génération, y compris pendant la vérification ou après une réponse perdue. Il peut arrêter un envoi plus récent. Les deux commandes laissent la frise et le port MIDI ouverts dans leur état courant. Pour changer de port ou de cadence, arrête d’abord l’envoi et vérifie le retour à **Envoi arrêté**.

Une commande déjà transmise peut avoir abouti. Après quatre secondes sans réponse, un refus ou une déconnexion, contrôle l’état avec **Relire** ou l’arrêt de secours dès que le moteur est joignable. Aucun départ, repérage ou ordre de reprise n’est répété automatiquement. Une position déjà confiée au système peut atteindre le lecteur après l’arrêt.

L’arrêt ciblé garde le port et le segment visibles au début de l’appui. Si le segment change avant le relâchement, le pupitre affiche **Arrêt non transmis**. Pour couper le nouveau segment, vérifie d’abord sa destination puis appuie de nouveau. L’arrêt de secours garde sa portée sur toute la liaison courante. Aucun geste ne bascule vers un autre moteur.

En cas de deux arrêts de secours rapprochés, un reçu non numéroté peut se rapporter au premier. Le pupitre demande un nouveau relevé numéroté avant de lever l’avertissement de retrait. Un état antérieur de la frise ou un ancien numéro de segment ne confirme pas le nouvel envoi. Le banc du panneau MTC exerce ces changements au clavier et pendant une pression.

## Interpréter les indications

- **Position de référence** affiche l’image contenant la position de la frise, en heures, minutes, secondes et numéro d’image. Le compteur en millisecondes reste absolu. L’étiquette MTC boucle après un jour de décompte. À 29,97 DF, les numéros 00 et 01 sont omis au début de chaque minute sauf les multiples de dix. À 60 060 ms, on lit `00:01:00;02`.
- **Frise** permet de repérer un changement de transport. **MTC** identifie la génération d’émission. La génération de la sortie MIDI est distincte. Une réouverture du port impose de vérifier de nouveau sa clé.
- **Quarts d’image** compte les admissions locales. Huit messages successifs décrivent deux images. Le moteur commence le groupe sur une frontière d’image de rang pair. L’affichage du panneau est un relevé périodique et peut différer du premier code transmis.
- **Pic** donne le retard local maximal en microsecondes, avec le seuil de perte à droite. La jauge se limite au seuil et la valeur numérique conserve le maximum. La reprise conserve les compteurs et le pic.
- **Dérive** est l’écart signé entre la progression de la frise et celle de l’horloge de l’émetteur depuis le début du segment. Le centre représente zéro, les bords ±1 000 µs. Le tiret indique une mesure absente. Un écart supérieur à 1 ms ou une référence surveillée absente pendant 250 ms peut provoquer une perte.

**La réception dans MadMapper reste à contrôler.** Le pupitre ne mesure ni l’attente du pilote, ni l’acquisition du lecteur, ni le retard du projecteur. L’émission de position ne fournit aucun ordre de transport au lecteur vidéo. Vérifie le comportement de la destination à l’arrêt, à la reprise et au passage d’une minute avant le spectacle.

## Diagnostiquer une perte

Ouvrir **Mesures locales → Diagnostic…** avant de reprendre ou d’arrêter l’envoi. Un nouvel armement, la reprise, l’arrêt ou un repérage complet effacent les mesures de ce segment. Le panneau principal conserve, lui, le pic et les admissions des segments repris.

La fenêtre lit les compteurs du moteur. La case colorée indique la dernière partie contrôlée de 0 à 7. La barre mesure son retard par rapport au premier retard interdit. Le trait orange marque la moitié de cette limite et le trait rouge la limite. Les admissions déjà arrivées à mi-limite permettent de repérer une dégradation. Le maximum de remise inclut le temps entre le contrôle et la réponse de la file locale.

| Message | Ce que l’on sait |
|---|---|
| CHECK | Quart hors délai avant la tentative de remise. |
| SUBMIT ou LEASE | Remise refusée ou perte du droit d’émettre constatée sur le port. |
| LOCATE | Échec de l’envoi d’une position complète à l’arrêt. |
| SOURCE ou CLOCK | Frise absente, discontinuité ou problème de calcul de l’heure locale. |

L’outil relit automatiquement le segment actif, au plus une fois par 750 ms hors changement de segment ou lecture manuelle. **Relire** redemande les compteurs si la lecture a échoué. Un changement de session, frise, génération du port, cadence ou état invalide les mesures antérieures. Le diagnostic ne décide jamais du départ ni de l’arrêt de l’émission. La [commande DIAG](mtc-protocole.md) détaille les contrôles de remise.

## Essai sans matériel

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/mtc_send_ui.py
TMPDIR="$PWD/.tmp" python3 -B tests/mtc_report.py
```

Le parcours Tk masqué utilise une frise et huit sorties simulées. Il vérifie les quatre cadences, les passages de minute sur 24 heures en DF, les changements de génération, les confirmations, les pertes, les deux arrêts et la fermeture répétée. Aucune ouverture de port, aucune émission matérielle et aucune instance de MadMapper ne sont nécessaires.
