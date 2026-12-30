# Répétition de conduite sans matériel

Dans l’accueil, ouvrir **Diagnostic → Tester la conduite**. Lanterne prépare un spectacle temporaire avec un gradateur 16 bits. Cette répétition n’ouvre aucun de tes spectacles et ne demande ni compte, ni console, ni interface DMX. Elle démarre automatiquement. Le bouton **Rejouer** reprend depuis un dossier neuf. **Retour** attend la fin de la répétition si les moteurs sont encore actifs.

Le rapport présente sept étapes. Un échec interrompt le scénario. Les lignes suivantes restent en attente.

| Étape | Vérification |
|---|---|
| Liaison | Le moteur est celui du logiciel lancé. Les liaisons réseau configurables et les ports MIDI sont vides, l’USB est désarmé et le timecode externe est arrêté. |
| HTP | Deux séquences à priorité 100 demandent 43 981 et 4 660. La première fournit `AB CD`. La seconde passe à priorité 150 et fournit `12 34`. Les deux sorties USB simulées suivent ces changements. |
| Historique | Une annulation rétablit `AB CD`. Le rétablissement redonne `12 34`. |
| LTP | Les séquences 2 et 3 passent en LTP à priorité 150. La dernière lancée donne `01 02` même si 258 est inférieur à 4 660. Les trois lectures restent actives. |
| Sauvegarde | Le premier journal contient les 16 éditions initiales. La deuxième sauvegarde en contient 19, avec les trois changements de priorité et de mode. Les deux versions sont vérifiées à l’octet, en-tête et fin compris. |
| Reconnexion | Le client de test se détache pendant 250 ms. Le processus, le dossier et la date de naissance de la session doivent rester identiques. Le compteur des trames a avancé et la troisième séquence fournit toujours `01 02`. La liaison USB reste fermée. Aucun GO de rattrapage. |
| Réouverture | Après l’arrêt explicite, un nouveau moteur charge le journal. Les trois lectures sont arrêtées et le témoin est noir. Un GO sur la troisième séquence restitue `01 02`. Les deux fichiers sont inchangés. |

Pour chaque contrôle de niveau, deux observations successives de 512 octets doivent correspondre à deux instants croissants. Les 510 autres canaux restent à zéro. La lecture de la commande `TRACE` contrôle la séquence propriétaire, sa priorité et le mode de fusion. Le résultat mesure les valeurs et les transitions de la conduite locale. Il ne certifie ni la régularité sur huit heures ni un câble DMX ni la projection vidéo.

## Les deux mesures USB de la ligne HTP

Le moteur utilise uniquement les témoins en mémoire de [la liaison USB](usb-pupitre.md). Il ne recherche et n’ouvre aucun port physique. La ligne HTP donne les tailles en octets des deux trames contrôlées.

| Profil simulé | Premiers canaux de l’univers 1 | Trame attendue |
|---|---|---|
| USB Pro, `LAB` | `00 00` puis `AB CD` après le lancement des deux séquences | 518 octets, soit `7E 06 01 02 00`, les 512 canaux et `E7` |
| Open DMX, `LABRAW` | `AB CD` puis `12 34` après le changement de priorité | 513 octets, soit `00` et les 512 canaux |

À chaque niveau, la répétition exige deux nouvelles émissions après avoir relevé le compteur, puis vérifie le dernier échantillon entier et son numéro. Elle contrôle le ticket, la génération de la liaison et la révision du spectacle. Une ancienne trame, un octet manquant ou un niveau inattendu interrompt le parcours. La sortie directe peut remplacer une image en attente par une plus récente. Ce contrôle de valeurs ne mesure pas la cadence.

Chaque sortie est désarmée, son compteur doit rester stable pendant que le rendu continue, puis la liaison est fermée. Le journal initial doit rester identique. Aucun profil USB n’est enregistré. Un succès laisse à vérifier le boîtier, son pilote, le câblage et le signal électrique sur l’installation réelle.

## Exécution en ligne de commande

Depuis le dossier extrait, utiliser le lanceur de la plateforme. Ces entrées ne prennent aucun chemin de spectacle. Le rapport JSON `conduite-1` fournit `parcours`, `plateforme`, le booléen `pret` et la liste ordonnée `controles`. Un échec donne le code 1. Les arguments incompatibles donnent le code 2. Ne retenir qu’un rapport complet au code 0 pour cette répétition.

| Poste | Commande |
|---|---|
| macOS | `GrandFA.app/Contents/MacOS/Lanterne --repetition --json` |
| Windows x64 | `.\GrandFA-CLI.exe --repetition --json` |
| Linux portable | `./bin/lanterne-diagnostic --repetition --json` |
| Debian installé | `lanterne-diagnostic --repetition --json` |

Avec les sources et le moteur optimisé de la même révision, lancer `python3 -I -B -S tools/check_rehearsal.py --json` ou `py -3 -I -B -S tools/check_rehearsal.py --json`. Le mode JSON fonctionne sans fenêtre. Le [diagnostic du poste](verification-poste.md) vérifie indépendamment le chargement de Tk et des modules du pupitre.

## Comprendre un arrêt

- **Moteur absent ou incompatible**. Vérifie que la copie du programme est complète pour ce système.
- **Dossier temporaire indisponible**. Vérifie les droits de création et de suppression et l’espace libre.
- **Dossier non identifié**. Sur Windows, vérifie que le dossier temporaire se trouve sur un volume local qui fournit un identifiant stable. Cette erreur intervient avant le lancement.
- **Liaison locale refusée**. Vérifie que le moteur et le pupitre ont le même compte et proviennent de la même installation. Une liaison qui ne devient pas disponible au démarrage est signalée après cinq secondes.
- **Rattachement impossible**. Le moteur attendu n’est plus joignable après la coupure. La répétition s’arrête sans lancer un remplaçant.

Le détail du résultat exclut le chemin du dossier et le contenu des erreurs système. Un échec garde les étapes déjà validées. Le contrôle sur doubles vérifie le traitement distinct de ces problèmes et la fermeture du moteur même en cas de rupture du tube.

## Fin du parcours

Seul le mode interne de répétition garde un tube de contrôle pendant les deux connexions. La fin du tube, une erreur de lecture ou une donnée imprévue demande l’arrêt du moteur temporaire. Si le client de test constate un problème et que son moteur tarde à répondre, il peut arrêter uniquement le processus qu’il a lui-même lancé. Un arrêt brutal de l’application peut laisser le dossier temporaire sur le poste. Le détachement d’un [spectacle en cours](reconnexion.md) garde son fonctionnement habituel.

Les essais de conduite et d’accueil vérifient le chemin normal, la perte du propriétaire, les données incomplètes et la fermeture pendant le travail. Les essais de perte du pupitre et du canal Windows concernent les sessions ordinaires.
