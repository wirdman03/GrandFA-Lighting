# Patch et MadMapper dans les vues de conduite

## Repérer un appareil

Ouvre **Menu → Patch** ou touche le titre **Patch** de la feuille des appareils. Pour garder la feuille à côté des groupes, choisis **Add Window → Tools → Patch** dans un espace libre. **Patch Editor** ouvre l’éditeur indépendant. Pour revenir au spectacle sans le modifier, utilise la croix ou Échap.

Le panneau suit l’univers du pupitre. Touche le numéro d’univers ou les flèches pour en regarder un autre sans déplacer le reste de la surface. La touche de liaison permet de rétablir le suivi. Un changement de fenêtre ou de numéro ne lance aucune commande d’éclairage.

- **Condensed** montre le FID, le mode du moteur, la plage DMX et le nombre de canaux. **Full** ajoute les détails qui tiennent dans le panneau. Les titres permettent le tri.
- **Find FID** accepte un identifiant de 1 à 65 535. Si l’appareil est sur un autre univers, le panneau vérifie une seconde fois le mode et la première adresse avant d’indiquer le résultat.
- **DMX Map** montre les adresses du patch. Les octets fins, les réservations internes et les canaux libres ont des teintes distinctes. Touche un canal pour retrouver le FID et lire son attribut. Pour les niveaux de sortie, ouvre **DMX Sheet**.
- **Edit Patch** ouvre [l’éditeur](patchbay.md) sur l’univers affiché. Si un FID est choisi, l’éditeur vérifie son identité avant de le pointer. Un éditeur déjà ouvert garde ses saisies et sa sélection. En cas de désaccord, la fenêtre existante revient au premier plan.

La feuille associe les réponses `PATCHVIEW … REV` et `SCENEGET` à l’instance du moteur, au ticket et à la révision. Une réponse ancienne ne permet pas d’ouvrir un autre FID. La déconnexion et le verrouillage invalident les lectures en cours.

## Examiner les liens vidéo d’une cue

Utilise **Menu → In & Out → MadMapper Sheet**, ou ajoute **MadMapper** dans une vue. Pour la configuration globale, garde **MadMapper OSC** et **MadMapper MIDI**. La feuille part de la séquence choisie sur cet écran. Elle suit la cue active quand il y en a une et permet de consulter une autre cue sans la jouer. **Suivi** revient à la lecture. Les numéros hors de la page disponible sont vérifiés à la demande.

La première ligne indique le lien vers une cue vidéo, si ce lien existe. Les autres donnent les paramètres OSC et les commandes MIDI enregistrés. Une pression sur une ligne affiche son détail. Le filtre alterne les familles. Les nombres OSC affichés sont raccourcis uniquement si on retrouve les mêmes quatre octets par composante. Le signal du spectacle reste inchangé. **Éditer** amène l’éditeur de paramètres à la cue. En présence d’une autre édition, celle-ci garde la priorité.

Si plusieurs rangs de la même cue visent une même cible, touche **Cibles répétées** dans la barre de pagination. Le nombre porte sur toute la cue, même quand le filtre ne montre aucune ligne. Les flèches du bas parcourent le détail. **Retour** retrouve le filtre et la ligne. Les rangs MAP correspondent aux lignes OSC du tableau. Un LINK et une commande MAP vers le même départ vidéo peuvent former une seule répétition.

Le relevé reprend les [règles de Répétition à blanc](repetition-video.md) et affiche d’abord les écarts de type, de valeur ou de vélocité. Une destination à vérifier signale un rapprochement possible. Si le lien est hors page, consulte sa page de cues pour l’inclure. **Vérifier** peut ensuite distinguer deux destinations. Quand le contrôle expire ou que l’admission change, le détail se referme. Les répétitions de la programmation restent consultables avec les seules informations encore connues. Ce relevé local ne donne aucun ordre de traitement. Pour comparer plusieurs cues, utilise [Cibles communes](recouvrements-video.md).

**Vérifier** interroge les états locaux du moteur, pendant quinze secondes au maximum par demande. Un paramètre sans contrat ou un port MIDI absent est distingué d’un état encore inconnu. Le contrôle ne modifie aucune affectation et n’arme aucune sortie. Même une admission locale valide laisse ouvertes les questions de l’émission, de la réception par MadMapper et de l’image projetée. La lecture du panneau ne demande pas de catalogue à un serveur externe. Consulter [la passerelle](madmapper.md) pour le raccordement et [le banc audiovisuel](banc-av.md) pour les écarts de réception.

Pour les cues MIDI, la feuille compare le [numéro de chaque armement](confirmation-cues-midi.md) avant et après la lecture de la cue. Si les mêmes adresses sont réarmées sur le même port, le contrôle précédent disparaît. Laisse la lecture se terminer puis touche **Vérifier**. Le seul changement des compteurs de trafic conserve le contrôle. Ouvrir la vue des ports ou les cues MIDI permet de vérifier leur concordance, sans remplacer les numéros lus par la feuille. Une réponse privée sans les numéros demandés ne valide aucune admission.

Le chargement réussi d’une copie de secours par `STANDBY` retire immédiatement les anciennes admissions vidéo et les autorisations d’édition. Reprendre la lecture de la feuille puis contrôler les liens pour le spectacle chargé. Une ancienne ligne déjà affichée ne permet plus d’agir pendant cet intervalle. Un refus de chargement conserve l’état courant.

## Vérification et limites

Les contrôles Patch, MadMapper, cibles répétées et pupitre s’exécutent après une compilation de production. Ils couvrent notamment deux univers totalisant 277 appareils, les tickets périmés, les révisions concurrentes, les fenêtres réduites, l’ouverture des éditeurs, les changements de mode et les lectures sur données locales. Les états de sorties armées sont simulés. Aucune admission réelle par un logiciel vidéo ou un appareil n’est déduite de ces tests.

La présentation du patch s’appuie sur le [guide Patch de grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/patch.html). Lanterne présente les modes connus du moteur. Les champs fabricant et type de bibliothèque ne sont pas déduits d’un mode DMX. La feuille MadMapper est propre à Lanterne.
