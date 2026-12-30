# Conduite vidéo par cue

Pour vérifier les interactions entre deux séquences, utilise [Cibles communes](recouvrements-video.md). Le pupitre confronte les numéros de départ vidéo, les commandes OSC, les notes et les contrôleurs MIDI du même relevé.

Dans [Plusieurs cues…](mapper-plan.md), saisir par exemple `2:7-9 1:5`, lancer **Comparer** puis ouvrir **Conduite…**. Choisir **Examiner** pour relire la liste complète dans son ordre initial, même si la revue OSC masque certaines lignes. La liste est verrouillée. Pour la modifier, revenir à la revue OSC.

Cette fenêtre croise le catalogue OSCQuery déjà confirmé et les lectures de [Répétition à blanc](repetition-video.md). La répétition indépendante reste disponible sans catalogue.

| Colonne | Lecture |
|---|---|
| LINK MM | Numéro vidéo lié au départ de la cue. ✓ indique une transmission liée admise et × une transmission bloquée. Un tiret indique l’absence de lien. |
| MAP et MIDI | Rangs admis sur rangs mémorisés. 0/0 indique une absence de réglage. ?/2 indique deux rangs dont l’admission reste inconnue. |
| Contrôle | Alerte prioritaire. « Contrat divergent admis » signale au moins un paramètre que la passerelle accepte encore malgré un écart au catalogue. |
| Envoi possible | Types localement admis au moment du relevé. « MIDI ? » reste indéterminé. |

Quand plusieurs rangs de la même cue visent une même cible, **Contrôle** ajoute le [nombre de cibles répétées](repetition-video.md). L’alerte de contrat reste en tête. Le détail indique les rangs LINK, MAP et MIDI concernés et distingue les écarts programmés de ceux des rangs admis.

Sélectionner la cue pour lire les indices MAP en écart, le motif et le chemin, puis les valeurs OSC et les octets MIDI. Le détail distingue une sortie absente, désarmée ou en défaut, un plan périmé et un état indisponible. Une cue absente se distingue d’une cue sans liaison.

Par exemple, **LINK + MAP + MIDI** invite à vérifier les affectations dans le projet vidéo. Les trois messages peuvent avoir des fonctions différentes. Le relevé ignore la réception et le rendu. Il ne permet aucune conclusion sur le comportement effectif de MadMapper.

## Rejoindre les écarts du catalogue

La rangée **Alertes** suit l’ordre de la liste d’origine, y compris les cues masquées dans la revue OSC. Choisir **Écart admis**, puis **‹** ou **›**, pour rejoindre une cue dont la passerelle admet encore un paramètre malgré un écart au catalogue. Le numéro MAP indique le premier rang concerné. Le détail donne les autres rangs et leurs motifs. Une admission locale ne confirme aucune réception dans MadMapper.

**Contrats OSC** regroupe tous les écarts, y compris ceux des rangs bloqués. Si une cue comporte plusieurs écarts, la rangée donne la priorité à un rang encore admis. **Toutes** réunit ces alertes et les [autres vérifications de la répétition](repetition-video.md#parcourir-les-cues-à-vérifier). Les motifs absents ne sont pas proposés.

Le compteur indique la position dans le motif choisi. **Maj+↑** et **Maj+↓** parcourent les alertes depuis le tableau des cues. Un retour par **Cibles communes** peut afficher une cue hors motif. Elle reste consultable à sa place. Un relevé périmé retire aussi le parcours. Refaire **Comparer**, puis **Examiner**.

## Cohérence et limites

Les lectures privées existantes partagent un compteur de tickets uniques entre les deux fenêtres. Chacune ne traite que ses propres réponses. La conduite limite la lecture à quatre requêtes simultanées, trois secondes par réponse et 45 secondes au total. Les états des sorties et des plans sont comparés avant et après le parcours, hors compteurs de trafic. Un refus constant de lecture des états MIDI donne une admission inconnue. Une incohérence ou un refus de lecture des cues ou de la passerelle empêche de publier le bilan.

La session, la révision, la cible, la génération, les paramètres OSC et les indices admis doivent correspondre à la revue initiale. Fermer la revue ferme le diagnostic. Une modification observée du spectacle ou des admissions, une déconnexion ou un moteur remplacé invalident le relevé. Les changements entre deux observations peuvent échapper au contrôle. Refaire **Comparer** puis **Examiner** après un changement extérieur.

Aucune consultation HTTP, ouverture de port, commande de départ, mémorisation ou modification de droits. La conduite déjà active continue.

## Vérification locale

Exécuter `python3 -B tests/mapper_run.py` puis `python3 -B tests/mapper_alerts.py` avec le moteur optimisé disponible dans `target/release`. Le test Tk masqué simule les admissions actives et les refus. Le moteur privé reste désarmé et vérifie l’ordre, les cues absentes, la conservation du fichier et le compteur OSC nul.
