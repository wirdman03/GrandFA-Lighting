# Masters du pupitre

**F4** ouvre les masters de la séquence sélectionnée et du spectacle. **F7** donne accès à quatre commandes que l’on peut affecter à sa convenance. Fermer avec **×** ou **Échap**. L’ouverture, la consultation et l’affectation des molettes laissent les niveaux en place.

**Un réglage validé agit en direct, même lorsque le programmeur est en Blind.** Un appareil exempté du grand master peut rester allumé à 0 %. Les commandes de coupure du pupitre gardent leurs protections habituelles.

## Régler un niveau

1. Vérifier le numéro de séquence ou de groupe dans le titre. Le vert signale une valeur différente de celle par défaut. Le compteur vert d’un onglet rapporte le nombre de valeurs modifiées au nombre de valeurs connues dans cette catégorie.
2. Faire glisser dans la piste. La position verticale fixe le niveau du curseur. Sur une molette, partir de la valeur affichée et glisser vers le haut pour augmenter ou vers le bas pour diminuer. Le bas de la fenêtre indique la valeur préparée. Sur un petit écran, une molette peut prendre la forme d’une piste.
3. Relâcher dans la zone du réglage pour envoyer la valeur une seule fois. **Sortir de cette zone avant de relâcher annule le geste.** Un simple contact sur une piste ne change rien. Pour un niveau de 0 % ou de 100 %, vérifier la cible puis choisir **Appliquer** ou **Annuler**.

Les touches **−** et **+** avancent par pas de 655 sur 65 535 pour les niveaux et d’un point pour la vitesse. La vitesse à 100 % rétablit le temps programmé sans confirmation supplémentaire. **↻** demande une nouvelle lecture. Sur les écrans assez larges, **Mix** ouvre les [priorités et masters](mix-ui.md) pour régler notamment les affectations de lecture et les valeurs exactes.

## F4 · Masters

| Onglet | À lire avant de régler |
|---|---|
| **Master Controls** | Le haut suit la séquence sélectionnée, sa vitesse et son éventuel master de lecture. Le bas rassemble le grand master et les premiers masters de lecture. Sur écran réduit, les commandes principales partagent une ligne. Le compteur de cet onglet concerne le grand master et le fader de séquence. |
| **Playback Masters** | Les 16 masters de lecture sont répartis sur une ou plusieurs pages. Chacun agit sur toutes les séquences qui lui sont affectées. |
| **Group Masters** | Le FID désigne le projecteur consulté. Utiliser **‹** et **›** pour parcourir les projecteurs de la page visible sans changer la sélection. Toute inhibition s’applique au **groupe entier**, y compris hors de cette page. La [limite la plus basse](calibration-ui.md) des groupes de ce FID intervient dans le calcul de son intensité. |
| **Speed** | Régler la [vitesse de cette lecture](vitesse-sequence.md) de 1 à 400 %. Le milieu de la piste vaut 100 %. Les touches de valeur, **÷ 2** et **× 2** respectent les mêmes bornes. **Pause** et **Resume** suspendent et reprennent [la lecture en cours](pause-sequence.md). |

Le gain avant GM inclut le master de lecture et l’automation du fader. La valeur finale d’un projecteur dépend aussi des autres lectures, des masters et des corrections. Les temps affichés sur **Speed** sont des temps de séquence. L’horloge indique le temps joué, le temps restant jusqu’à la fin de la transition et, le cas échéant, jusqu’au prochain Follow. Une pause conserve la vitesse prévue pour la reprise.

## F7 · Custom Master Section

À gauche, toucher le **titre** d’une des quatre commandes. Choisir un master de lecture ou l’un des groupes du FID affiché. Si une autre commande utilise déjà ce master, les deux affectations s’échangent. **Défaut** remet en place les masters de lecture 1 à 4 sans modifier leurs niveaux.

Au centre, régler la séquence sélectionnée et sa vitesse. À droite, la molette jaune commande le grand master. Sur panneau étroit, passer de **Custom** à **Masters** pour retrouver la séquence et le grand master.

Les affectations sont locales au pupitre ouvert et mémorisées par numéro pendant la session. Elles restent en dehors du fichier de spectacle. Vérifier les numéros après un changement de spectacle. Si un groupe affecté ne fait plus partie du FID consulté, sa commande devient indisponible. Choisir un autre FID avec les flèches ou changer l’affectation.

## Lectures et précautions

- Un tiret ou une commande grisée indique une valeur indisponible. En l’absence de lecture active, le fader de la séquence reste accessible si elle existe. La vitesse et la pause attendent un nouveau départ.
- La page du pupitre fournit jusqu’à 16 projecteurs. La sonde choisit en priorité le premier projecteur sélectionné s’il est visible et lisible, sinon le premier projecteur lisible de cette page. Les groupes indiqués sont ceux du FID consulté. Le lien avec un master de lecture et le gain avant GM viennent des 32 premières séquences du relevé de mixage. Les autres séquences conservent leur fader et, en cours de lecture, leur horloge.
- Le moteur vérifie la révision du spectacle pour les niveaux et l’inhibition. Pour la vitesse et la pause, il vérifie le départ et la génération de lecture, même si la même cue vient d’être relancée.
- **Valeur relue** indique que le moteur a accusé réception et que la valeur attendue a été relue. Cette mention ne mesure pas le signal reçu par les appareils. En cas de refus, de perte de liaison ou de réponse tardive, vérifier les valeurs avant tout nouveau geste. Le pupitre ne renvoie aucune écriture automatiquement. Fermer la fenêtre abandonne le geste en cours et laisse une commande déjà envoyée suivre son cours.

## Périmètre et vérifications

L’organisation et les gestes prennent pour repères la [fenêtre Masters de grandMA3 2.5](https://help.malighting.com/grandMA3/2.5/HTML/ws_masters_window.html) et les [commandes personnalisées de la même édition](https://help.malighting.com/grandMA3/2.5/HTML/executor_special.html). Lanterne utilise ses propres dessins et ses commandes de moteur. Ces panneaux ne proposent ni masters de mondes, ni vitesse partagée, ni masters de temps, ni Flash ou Black temporaires. Les départs, retours et arrêts restent sur les commandes de conduite du pupitre.

Les essais des masters utilisent un moteur privé, un spectacle synthétique et un canevas Tk masqué. Ils couvrent les gestes, l’annulation, les erreurs de lecture, les conflits, les confirmations et le passage d’une page à l’autre. Le contrôle de la sortie physique reste à faire avec le matériel.
