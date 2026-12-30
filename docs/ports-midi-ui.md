# Gérer les ports MIDI du poste

Ouvre **Sorties locales → Ports MIDI** sur le pupitre. Le panneau de droite consulte les liaisons déjà connues du moteur. **Rechercher** interroge les périphériques du poste uniquement quand tu le demandes. Ouvrir la fenêtre, rappeler un espace de travail ou retrouver la liaison au moteur ne lance aucune recherche de ports et n’active aucun périphérique.

## Raccorder un contrôleur

1. Choisis **Rechercher**. Attends la fin de la lecture des pages. La liste accepte jusqu’à 256 ports. Après un branchement ou un retrait, relance la recherche.
2. Sélectionne la ligne portant le nom et le sens attendus. Les noms peuvent se répéter. Le numéro de ligne permet de vérifier le choix dans la confirmation. Un port bidirectionnel demande de choisir explicitement **Entrée** ou **Sortie**.
3. Donne une **source** de 1 à 65 535. Pour les commandes, reprends le numéro utilisé dans les [télécommandes](telecommandes-ui.md). Un numéro et un port ne peuvent être utilisés qu’une fois par sens. Une entrée et une sortie peuvent partager un numéro.
4. Choisis le mode d’entrée, puis **Activer la liaison…**. Vérifie le port et la source avant de confirmer. Une entrée ouverte peut agir immédiatement sur le spectacle. La fenêtre relit l’état du moteur juste avant d’envoyer l’ordre, puis vérifie la liaison obtenue.
5. Sélectionne la liaison à droite pour consulter ses compteurs. **Déconnecter…** vise la source, son sens et sa génération. Si le port a été réaffecté entre-temps, la demande ne doit pas couper la nouvelle liaison.

Le moteur accepte **huit entrées et huit sorties**. Les liaisons en défaut occupent encore leur place. Une sortie ouverte ne provoque aucun envoi depuis cette fenêtre. Il n’existe aucun renvoi automatique des entrées vers une sortie. Un câblage externe ou un contrôleur qui réémet ses messages peut néanmoins former une boucle.

**Fermer la fenêtre laisse les liaisons du moteur en place.** Pour libérer un port, le déconnecter et vérifier sa disparition dans la table. **Effacer la liste** oublie les noms dans cette fenêtre et conserve les liaisons. Les noms et les identifiants ne sont pas enregistrés dans le spectacle par l’éditeur.

## Choisir la fonction d’une entrée

| Mode | Utilisation |
| --- | --- |
| Télécommandes | Notes et contrôleurs continus correspondant aux affectations de la source. |
| Timecode MTC | Quarts d’image ou localisation complète du [lecteur de timecode](time_inputs.md). |
| Horloge MIDI | Impulsions de tempo et transport musical. |
| Télécommandes + MTC | Commandes et localisation absolue provenant de la même entrée. |
| Télécommandes + horloge | Commandes et transport musical provenant de la même entrée. |

Un seul maître temporel MIDI peut être actif à la fois, MTC et horloge confondus. Arrête d’abord le timecode. Si un maître MIDI est actif, `TC STOP` retire cette entrée, y compris ses télécommandes en mode combiné. Pour changer de fonction, déconnecte l’entrée puis sélectionne le nouveau mode. Un remplacement du spectacle par chargement et la perte de la liaison au pupitre supervisé retirent les ports du moteur.

Pour un changement de destination, consulter [la fermeture et le relâchement des notes manuelles](revocation-midi.md). L’acquittement de retrait confirme la fermeture logique du port. Il reste nécessaire de vérifier l’arrêt des notes sur le récepteur.

## Lire les diagnostics

L’état est relu deux fois par seconde quand des liaisons existent. **Relire l’état** consulte les liaisons du moteur sans refaire l’inventaire du poste. Le panneau détaille les paquets et octets comptés, les pertes et les erreurs. Ces compteurs ne prouvent pas la réception physique d’une commande par le destinataire.

- **Entrée**. Le panneau indique l’âge du dernier paquet, la surveillance Active Sensing, les messages invalides ou ignorés, les dépassements et les réinitialisations.
- **Horloge**. La position est exprimée sur la grille musicale nominale. À 24 impulsions par noire, une noire correspond à 500 ms sur cette grille. Le tempo mesuré apparaît quand l’horloge est calée. En cas de perte, la position reste gelée jusqu’à un nouveau départ ou une reprise. Voir le [suivi de l’horloge MIDI](midi-stream.md).
- **Défaut terminal**. La liaison est hors service. Lis le motif, déconnecte-la, vérifie le périphérique puis relance la recherche. Aucun autre port ne prend sa place automatiquement.
- **Réponse incomplète, liaison perdue ou opération sans confirmation**. La fenêtre bloque les actions et abandonne la liste locale. Relis les liaisons avant toute nouvelle décision. Une demande déjà transmise a pu aboutir. Aucun ordre d’ouverture ou de fermeture n’est répété.

## Vérification interne

Le banc Tk masqué vérifie l’inventaire paginé, les noms en double, les commandes protégées par génération, les huit entrées et huit sorties, la perte d’horloge, les défauts terminaux, les délais et les réouvertures successives. Les inventaires et les manipulations de ports sont simulés en mémoire. Sur le moteur optimisé, un filtre n’autorise que deux lectures `MIDI STATUS` avant l’arrêt du processus d’essai.

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/midi_ports_ui.py
```

Les [pilotes natifs](midi-native.md) ont leur propre banc. Le contrôle de l’interface ne mesure ni le temps de réponse d’un périphérique ni son comportement au débranchement physique.
