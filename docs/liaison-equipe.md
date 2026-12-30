# E7 · Relier des invités au maître

Ce service temporaire permet de consulter la feuille de conduite et de proposer des modifications. Il est indépendant du [compteur de développement](suivi.md). Le compteur ne contient aucune commande de régie. Le moteur et le pupitre ne lancent aucune écoute d’équipe au démarrage.

Le [rôle Modèle](modeles-equipe.md) donne au poste désigné la liste ordonnée des appareils autorisés en aveugle et permet de proposer des niveaux sur cette seule révision. Les deux autres droits gardent leur portée de feuille. Le transport ne reçoit aucun fichier de modèle. Seules les commandes résolues et contrôlées peuvent être proposées.

## Créer les identités hors ligne

Sur un poste de confiance avec Python 3.11 ou plus récent, une bibliothèque TLS 1.3 avec ALPN et la commande OpenSSL, choisir un **nouveau dossier privé**. Pour un exercice sur un seul ordinateur avec les postes 7 et 8, depuis les sources, exécuter cette commande.

```sh
python3 -B tools/team_certificates.py ./groupe-exercice --adresse 127.0.0.1 --postes 7 8 --jours 1
```

Pour une régie privée, remplacer l’adresse par l’IPv4 numérique exacte du maître, incluse dans son certificat. Le maître devra utiliser cette adresse à l’ouverture. Toute autre adresse nécessite de nouveaux certificats. L’outil accepte 1 à 16 postes et une validité de 1 à 30 jours, par défaut 7. La validité dépend aussi de la date des machines.

- Garder **maitre** sur le poste maître. Il contient son identité, l’autorité de confiance et les seuls certificats publics des invités.
- Remettre séparément chaque dossier **poste-N** à son titulaire par un moyen protégé. Vérifier l’identité du destinataire avant remise. Les clés privées des postes sont sans mot de passe. Employer un emplacement chiffré à accès restreint, y compris pour la création. Ne jamais joindre de clé au spectacle ni l’ajouter au dépôt.
- L’autorité est propre au groupe. L’outil retire son dossier de travail à la fin de la création. Cette suppression ne garantit aucun effacement physique. En cas d’interruption, contrôler les fichiers restants. En cas de perte de clé, couper les accès et recréer le groupe.

Il est également possible de choisir des identités PEM préparées par un administrateur. L’autorité doit être privée, les rôles TLS serveur et client distincts, et le champ SAN du serveur doit contenir l’adresse IP. Pour les invités, le maître associe le **certificat public exact** de chaque titulaire à son droit temporaire. Le nom du fichier seul ne prouve pas l’identité.

## Ouvrir puis arrêter

1. Dans **Sauvegardes → Travail partagé…**, ouvrir une session et accorder les droits décrits dans le [guide du maître](collaboration-ui.md). Prévoir un bail suffisant pour les vérifications. L’invité peut demander son renouvellement avant expiration.
2. Dans **Sauvegardes → Accès des postes invités…**, saisir une IPv4 privée précise ou `127.0.0.1` pour cet ordinateur. Le port proposé est 17 435. Choisir **Dossier du maître…**, sélectionner chaque ligne souhaitée et associer le certificat public `poste-N.crt` correspondant.
3. Cliquer sur **Vérifier et ouvrir…**. Contrôler l’adresse, le port, la liste des certificats et les droits. Confirmer pour ouvrir l’écoute. Un rôle d’édition permet seulement la soumission de lots à approuver. Aucun invité ne peut lancer directement une cue, écrire un spectacle ou administrer la session.
4. Depuis le [poste invité](team-guest.md), vérifier les droits et lire la feuille. Au maître, **Actualiser** dans Travail partagé relit les demandes. L’acceptation exige un aperçu encore valide.
5. Pour retirer un droit, le révoquer dans Travail partagé. Une nouvelle attribution du même numéro exige une nouvelle association. Pour arrêter les connexions, utiliser **Couper les accès** ou fermer la fenêtre des accès. Les lots déjà reçus et la session restent au maître. Pour les clôturer, fermer la session dans Travail partagé.

Si une réponse manque, relire les reçus avant de soumettre une autre fois. Aucun renvoi automatique. Après la perte du moteur, refermer la fenêtre et vérifier le spectacle et les attributions au retour. La connexion réseau ne réarme aucune sortie.

Un ancien reçu de fermeture peut arriver pendant qu’un invité attend la réponse d’une nouvelle session. La fenêtre des accès poursuit l’échange uniquement si le reçu désigne clairement une session antérieure au dernier contrôle numéroté du même moteur encore joignable, à une révision au plus égale à celle de ce contrôle. Une fermeture de la session courante ou un reçu de fermeture ambigu coupe les accès. Si le moteur a redémarré, ses numéros peuvent être réutilisés. Reprendre alors la [vérification côté invité](team-guest.md#interruption-et-reprise).

## Contrat du transport

La [liaison](../ui/team_transport.py) s’appuie sur [ssl de Python](https://docs.python.org/3.13/library/ssl.html). La [préparation des identités](../tools/team_certificates.py) emploie les commandes [req](https://docs.openssl.org/3.0/man1/openssl-req/), [x509](https://docs.openssl.org/3.0/man1/openssl-x509/) et les [extensions X.509](https://docs.openssl.org/3.0/man5/x509v3_config/) d’OpenSSL. Aucune autorité système n’est importée. TLS 1.3 minimum, certificats mutuels, ALPN `lanterne-edit/1`, un seul canal simultané par attribution et 20 connexions en cours au plus. Une écoute privée accepte les sources IPv4 privées et peut être joignable depuis un autre sous-réseau privé routé. L’activer uniquement dans un environnement maîtrisé.

Le maître envoie `READY` lorsque le certificat est associé. Chaque message commence par une taille sur quatre octets en ordre réseau. Le corps contient une opération ASCII imprimable de 2 200 octets au plus, ou une réponse UTF-8 plafonnée à 32 768 octets. Les opérations admises sont `STATUS RENEW LEAVE LIST SHOW SHEET SUBMIT WITHDRAW`. Le serveur ajoute lui-même le triplet session, poste, génération et le numéro de requête. Le [registre Rust](collaboration.md) revérifie le droit et la durée à chaque demande. Le contrôle local `COLLAB CHECK numéro` retourne `COLLAB CHECK #numéro` suivi du même état que `STATUS`. Il sert à confirmer les droits après le dialogue et à fermer les accès expirés, y compris sans activité.

La file réseau est bornée à 16 demandes, avec une seule requête en cours au moteur. L’attente d’une réponse du moteur est limitée à cinq secondes. Au-delà, le maître interrompt la liaison et demande une vérification des reçus. Le rendu reste indépendant. Les tests `team_transport.py`, `team_guest_ui.py` et `team_host_ui.py` couvrent le dialogue local, les identités indépendantes, les droits, la perte de réponse, le changement d’attribution et les coupures. Ils utilisent des identités éphémères, des vues masquées et la boucle locale. Les échanges entre machines physiques restent à qualifier.
