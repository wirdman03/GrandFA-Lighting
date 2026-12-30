# Répéter avec trois copies locales

Ouvrir **Sauvegardes → Répétition à trois nœuds…**. Une seule demande d’état part à l’ouverture, y compris lors du rappel d’un espace. Le bouton **Démarrer** crée trois processus sur la même machine à partir du journal courant. Les lectures de ces copies démarrent à l’arrêt. Les opérations de répétition restent isolées du pupitre, des ordres vidéo et des sorties physiques.

La fiche de [vitesse et pause de répétition](vitesse-repetition-ui.md) compare la position de la séquence sur plusieurs copies avant chaque changement. Le direct garde sa propre horloge.

Les trois cartes montrent les processus reliés, leur rôle et leur identifiant. **Actualiser** relit leur état. Le compteur de majorité indique le nombre de copies prêtes. Les numéros du pupitre et de la source indiquent si la répétition suit la dernière édition. Le numéro de publication identifie la version dans la répétition.

## Parcours de bascule

1. Préparer un spectacle qui contient une cue et au moins un appareil dans l’univers à observer. Démarrer les copies.
2. Cliquer sur **Désigner titulaire** dans la carte du premier nœud. Il faut au moins deux copies à jour. Tant que cette fenêtre contrôle le titulaire, elle demande le renouvellement de son bail toutes les 200 ms.
3. Saisir la séquence et la cue puis choisir **GO de répétition**. Pour arrêter la lecture, choisir **STOP séquence** ou **STOP toutes**. Ces ordres restent dans les copies.
4. Indiquer un univers patché puis cliquer sur **Suivre à 5 Hz**. L’affichage présente les 512 niveaux de la trame interne lorsque les copies concordent. Cliquer sur le graphique ou utiliser les flèches pour afficher les valeurs de 64 adresses. Le numéro d’adresse figure au-dessus de la valeur de 0 à 255. Le choix de cet univers laisse le moniteur principal inchangé.
5. Cliquer sur **Couper** dans la carte du titulaire. La trame disparaît et le contrôle prend fin. Désigner manuellement un second titulaire parmi les deux copies encore reliées, puis relancer le suivi. Vérifier la continuité des niveaux ou du fondu.
6. Cliquer sur **Rallier** sur la première carte. Le nouveau processus rattrape la répétition. S’il ne reste qu’une seule copie, les désignations sont bloquées. Le retour d’une deuxième copie n’élit personne.

Pendant le retour du troisième poste, **Connexion…** signifie que la copie doit encore confirmer son état initial. **Rattrapage…** indique que la copie rejoue les ordres et vérifie les niveaux. Le groupe reste à deux voix jusqu’au message **Trois copies disponibles**. Le titulaire peut continuer à suivre les trames et à donner des ordres. Les commandes de raccordement restent indisponibles pendant cette vérification. **Rendre la main** ou un arrêt de la répétition abandonne aussi le retour en cours.

Si la troisième copie échoue au contrôle final, les deux copies confirmées continuent tant que le bail est valide. Vérifier le délai et la version du poste avant de cliquer de nouveau sur **Rallier**. Un relevé de connexion ne donne aucun contrôle à une fenêtre observatrice.

**Suspendre** arrête les prélèvements de trame. Le bail continue de se renouveler. Les enchaînements programmés de la répétition avancent lors du prélèvement. **Rendre la main** met fin au contrôle et au suivi. **Arrêter les copies** ferme les processus et efface leur historique en mémoire.

## Perte du contrôle

Le bail dure 500 ms. Seule une désignation demandée dans cette fenêtre permet de le renouveler. Un titulaire observé à l’ouverture reste externe à la fenêtre. Après sa libération, cliquer sur **Actualiser**. Une fermeture pendant une élection en attente laisse expirer l’éventuel bail sans aucun renouvellement.

La fenêtre arrête les prélèvements et abandonne le contrôle en cas d’erreur, de perte de liaison ou de majorité, d’expiration, de retrait du bail ou de changement de révision. Elle rend aussi la main à sa fermeture ou lors du détachement du pupitre. La fermeture de la fenêtre laisse les copies démarrées. Un chargement ou une restauration du spectacle arrête la répétition.

Après une édition du spectacle, utiliser **Synchroniser** pour publier le nouveau journal puis désigner à nouveau un titulaire. Une erreur peut indiquer qu’un ordre de lecture a déjà été consigné avant la perte du bail. Vérifier le nouvel état avant de décider de répéter l’ordre. Aucun ordre refusé ni aucune élection ne sont relancés automatiquement.

### Pendant un appui

L’action reste associée à la copie et au titulaire visibles au début du geste. Si le processus d’une copie disparaît, relâcher **Couper** ne la rallie pas. Un changement de titulaire, d’identité des copies ou de cible annule le geste en cours. La mise à jour du temps restant et les renouvellements de la même autorité ne l’annulent pas.

Une trame dont le nombre de copies ne correspond plus au dernier état complet interrompt les réglages de vitesse. Attendre une nouvelle lecture avant de commander une pause ou une reprise. Une relance ne confirme pas un réglage de vitesse émis plus tôt. Les réponses de commande sans identifiant dépendent encore de l’ordre du tube.

Les essais sur boutons couvrent les gestes au clavier et au pointeur pendant les élections, les renouvellements et les changements de majorité, avec horloge et reçus simulés.

## Portée des essais

Les trois processus partagent la même machine, son horloge et son disque. Une panne du pupitre principal ou de l’hôte reste un risque commun. Les [règles de la passerelle](cluster.md) décrivent le contrôle de concordance et la durée des baux. Les essais de la vue utilisent un pupitre masqué et un spectacle temporaire. Ils couvrent le changement de titulaire, le rattrapage, la perte de majorité, les erreurs de génération, la cadence des prélèvements et l’absence de changement du journal et de la trame primaire.
