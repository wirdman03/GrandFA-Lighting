# Tempo MIDI pour MadMapper

La fenêtre **Tempo MIDI** envoie une référence musicale commune au moteur lumière et à une sortie dédiée à MadMapper. **Fermer la fenêtre laisse une horloge active en marche.** Utilise **Arrêter l’horloge** pour interrompre l’émission et vérifie le retour à **Arrêtée**.

## Préparer le départ

1. Ouvre volontairement la sortie dans [Ports MIDI](ports-midi-ui.md). Sur le poste vidéo, vérifie le routage et la source du tempo global. Une seule horloge peut émettre à la fois. Réserve-lui une sortie distincte des [messages de cue](mapper-midi-ui.md).
2. Dans **Tempo MIDI**, choisis la sortie par son numéro. Vérifie sa génération et sa clé locale. Une réouverture du même port change sa génération. **Relire** consulte les liaisons déjà ouvertes et l’état du moteur, sans lancer de recherche de matériel.
3. Saisis une valeur de **30 à 300 BPM**, avec une virgule ou un point et jusqu’à trois décimales. Les boutons ajustent la proposition d’un dixième ou d’une unité. Tu peux aussi taper chaque noire sur **TAP**. À partir de la deuxième frappe, la médiane des cinq derniers intervalles au plus donne une proposition. Un intervalle inférieur à 200 ms ou supérieur à 2 secondes recommence la série.
4. Choisis **Démarrer…**. Vérifie la sortie, sa génération et le tempo avant de choisir **Confirmer l’envoi**. La frise suit cette horloge dès le départ. Les repères programmés peuvent déclencher des cues et modifier les niveaux. Un nouveau départ repart de zéro et peut donc déclencher de nouveau les repères.

La sélection et les réglages restent locaux jusqu’à confirmation. **Annuler**, Échap ou la désactivation de la fenêtre abandonnent la confirmation. Elle expire au bout de vingt secondes. La vue relit la sortie et l’horloge après ta confirmation. Un changement de génération, de tempo ou d’état invalide la demande. Un envoi déjà transmis au moteur ne peut plus être annulé de cette façon.

## En cours de conduite

- Pour modifier le tempo, prépare la nouvelle valeur, choisis **Appliquer…** puis confirme. Le moteur conserve la fraction d’impulsion en cours. **Tempo actuel** recopie la valeur de l’horloge dans le champ local.
- **Horloge perdue** signale une rupture. Vérifie le motif et la liaison. **Reprendre…** demande une nouvelle confirmation et conserve le tempo de la rupture, même si la valeur proposée est différente. Le nouveau segment repart du dernier nombre d’impulsions admises, sans rattraper le temps perdu. Si la sortie est en défaut ou a été remplacée, arrête l’horloge et contrôle les ports.
- **Arrêter l’horloge** vise la génération du segment affiché. **Arrêt de secours** demande un arrêt immédiat sans condition de génération, y compris pendant une confirmation ou après une réponse perdue. Il peut donc arrêter une horloge plus récente. Ces commandes concernent l’horloge, la fermeture du port se fait dans [Ports MIDI](ports-midi-ui.md).
- En cas de délai dépassé, de réponse incohérente ou de déconnexion, vérifie le moteur. Une commande a pu aboutir. La vue ne répète jamais un ordre et ne réactive aucune émission à la reconnexion. Après quatre secondes sans réponse, la confirmation est retirée. Utilise **Relire** ou, si nécessaire, **Arrêt de secours** lorsque le moteur est joignable.

Le flux contient uniquement des impulsions MIDI Clock `F8`, **24 par noire**. Il ne commande ni démarrage `FA`, ni reprise `FB`, ni arrêt `FC` du transport vidéo. La position musicale compte 500 ms de spectacle par noire. À 60 BPM, cette noire dure une seconde réelle. Un tempo commun n’indique donc ni la position d’un film ni le premier temps de la mesure. Pour un départ vidéo précis, consulte les [liaisons de cues](madmapper.md).

## Lire la régularité

La vue actualise les indicateurs environ deux fois par seconde en fonctionnement. Le moteur cadence les impulsions indépendamment du dessin de la fenêtre.

| Indicateur | Lecture |
| --- | --- |
| Impulsions et pertes | Admissions et ruptures depuis le dernier départ. Une reprise conserve les compteurs. |
| Médiane et P95 | Retard du réveil local pour les 1 024 admissions les plus récentes au maximum. Au moins 95 % des mesures ne dépassent pas P95. |
| Pic | Retard maximal depuis le départ, y compris les segments précédents. |
| Trait jaune | Seuil de perte pour le tempo actuel, une demi-période arrondie au-dessus en microsecondes. À 120 BPM, il vaut 10 417 µs. |
| Dérive et écart relatif | Différence signée entre le dernier retard et le premier retard du segment, en microsecondes puis en parties par million. Le tiret indique que deux mesures distinctes ne sont pas encore disponibles. |

**La réception dans MadMapper n’est pas mesurée.** Les retards s’arrêtent à la demande locale admise par le moteur. L’attente du pilote, le transit MIDI, la réaction de MadMapper et le délai de projection restent inconnus. Une impulsion déjà confiée au système peut encore arriver après la coupure. Voir le [contrat de synchronisation et ses limites](tempo-partage.md).

## Vérification interne

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/tempo_ui.py
```

Le banc Tk masqué simule l’horloge et jusqu’à huit sorties ouvertes. Il vérifie la saisie, le TAP, les changements de tempo, les ruptures, la reprise, les réponses croisées ou tardives, les changements de session, les deux arrêts et la fermeture répétée des fenêtres. Il n’ouvre aucun port, ne lance aucun logiciel vidéo et ne qualifie aucun périphérique.

Quand le tempo est actif, un bouton d’arrêt reste au bas du pupitre principal, même si la fenêtre de tempo est fermée. Il affiche la vitesse ou indique une perte. La commande **Arrêter le tempo partagé** du menu de sortie agit également sans ouvrir de fenêtre. L’arrêt du tempo gèle la frise. Utiliser **TC STOP** pour revenir à l’arrêt avant un nouveau départ. Le maître se désactive également avec **STOP ALL**, le retrait de sa sortie, la libération du pupitre et le remplacement du spectacle.
