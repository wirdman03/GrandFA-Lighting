# Configurer les flux Art-Net et sACN

Pour une première vérification de toutes les entrées et sorties, consulte [État des liaisons](etat-liaisons.md).

Ouvre **Sorties locales → Art-Net et sACN** pour consulter les liaisons réseau du moteur. La fenêtre n’effectue aucune découverte du réseau. Le rappel d’un espace de travail se limite à la consultation. Tu choisis explicitement les interfaces, les destinataires unicast et les CID. En multicast, Lanterne détermine le groupe de chaque univers et fixe son port de réception à 5568.

**Armer une sortie peut émettre les niveaux réels du spectacle.** En multicast, la diffusion peut atteindre les récepteurs du réseau local. Une sortie sACN multicast peut aussi annoncer ses univers avec ton accord à chaque armement. Armer une entrée permet aux paquets reçus d’alimenter les attributs délégués. Vérifie le destinataire, le sens, le protocole et les univers avant de confirmer. Le témoin local du pupitre et les liaisons réseau sont deux fonctions indépendantes.

Dans **Configuration**, **Vers OLA…** calcule une
[ligne Art-Net pour OLA](passerelle-ola.md#préparer-la-ligne-au-pupitre)
sur le même ordinateur. La préparation remplit le formulaire sans
l’enregistrer. L’armement reste une action distincte.

## Couper un flux

- **Couper la ligne** désarme la ligne sélectionnée et garde sa configuration. Elle retire ses univers des prochaines annonces. Couper la dernière sortie autorisée arrête toutes les annonces de cette source. Utilise cette commande sur une ligne en défaut avant de la modifier ou de la supprimer.
- **Tout couper** demande immédiatement au moteur d’arrêter tous les flux DMX réseau et d’oublier toutes les lignes ainsi que le CID local. Cette commande reste accessible pendant une confirmation, une attente ou une erreur de relevé. Vérifie le retour du moteur. En cas de perte de la liaison au moteur, le pupitre ne peut pas confirmer la coupure.
- **Fermer la fenêtre laisse les flux dans leur état actuel.** Un chargement remplaçant le spectacle et la déconnexion du pupitre supervisé retirent les liaisons du moteur. Les consultations ultérieures ne les réarment pas.

Une coupure réseau ne garantit pas l’extinction des projecteurs. L’arrêt d’une sortie sACN active demande des paquets de fin de flux. La réaction des appareils à une interruption dépend des récepteurs.

### Si la ligne change pendant l’appui

**Couper la ligne** s’applique à l’émission choisie au début de l’appui. Un relevé en cours ne retarde pas la coupure. Si l’émission est passée en défaut, il reste possible de la couper. Passer à une autre ligne, remplacer le spectacle, masquer la fenêtre ou perdre la liaison annule le geste. Le retour au même numéro ne réactive pas l’ancien appui. Relis la ligne puis appuie à nouveau.

Le bouton de confirmation reste lié à la revue affichée. Changer l’adresse de synchronisation, le protocole ou l’interface impose un nouvel appui après relecture. Le bouton général **Tout couper** reste indépendant de la sélection. Si le pupitre signale une déconnexion, un reçu de l’ancienne liaison ne confirme aucune coupure. Le contrôle des gestes utilise une interface retirée et un moteur simulé.

## Préparer une liaison sans émission

1. Pour sACN, ouvre **Identité sACN** et saisis le CID local de l’émetteur sous forme de 32 chiffres hexadécimaux. Choisis **Définir ce CID…** puis confirme sur le second bouton. Le CID doit être non nul, distinct du CID du banc et des sources sACN distantes. Coupe les lignes sACN actives ou en défaut avant de le remplacer.
2. Dans **Configuration**, choisis **Nouvelle ligne**. Chaque numéro de 1 à 16 désigne un flux. Choisis le sens puis le protocole.
3. Saisis le premier et le dernier univers inclus. Pour un seul univers, répète le même numéro. Chaque ligne accepte 16 univers au maximum. Le total des lignes est limité à 128 univers, destinations multiples comprises. Les univers vont de 1 à 32 768, avec une limite portée à 63 999 pour les entrées sACN.
4. Saisis l’adresse IPv4 de l’interface locale, son préfixe de 1 à 30 et son port UDP. Pour une liaison unicast ou une entrée multicast, renseigne aussi l’adresse IPv4 distante et son port. Les ports vont de 1 à 65 535. Les adresses saisies doivent appartenir au même sous-réseau et désigner des hôtes unicast. Les noms DNS et les adresses de réseau ou de diffusion sont refusés.
5. Renseigne les champs propres au sens choisi dans le tableau ci-dessous. La vérification locale s’actualise à chaque saisie, sans appel réseau.
6. Choisis **Enregistrer la ligne**. Une nouvelle ligne reste **Prête** et désarmée. Le remplacement d’une ligne existante demande une confirmation distincte. Les modifications restent dans la session du moteur.

| Liaison | Réglages supplémentaires |
| --- | --- |
| Entrée Art-Net | Numéro de source de 1 à 65 535. Pour préciser le champ Physical du paquet, saisir par exemple `7:2` pour la source 7 et le port physique 2. Ce port va de 0 à 255 et vaut 0 si omis. |
| Entrée sACN | CID de l’émetteur distant sur 32 chiffres hexadécimaux. |
| Entrée sACN multicast | Le port local 5568 est imposé. Indiquer l’adresse, le port source et le CID de l’émetteur attendu. La ligne écoute uniquement les univers indiqués sur l’interface choisie. |
| Sortie Art-Net | Aucun autre champ. |
| Sortie sACN | Priorité entière de 0 à 200. Le CID est commun aux sorties du poste. |
| Sortie sACN multicast | Choisir le port source local et la priorité de 0 à 200. Les champs distants indiquent **Par univers** et **5568**. Chaque univers a sa propre destination. |

Pour agir sur des attributs, une entrée nécessite aussi des déclarations compatibles dans le [routage des entrées](routes-ui.md). Utilise la même source et les mêmes numéros d’univers. La saisie d’une adresse locale ne modifie pas la configuration du système et ne vérifie pas la présence physique d’une interface ou d’un pair.

Pour l’univers U, le groupe est `239.255.H.L:5568`. H et L sont le quotient entier et le reste de la division de U par 256. Ainsi U255 correspond à `239.255.0.255:5568` et U256 à `239.255.1.0:5568`. L’aperçu calcule localement les deux extrémités de la plage. L’armement d’une entrée demande au système de rejoindre les groupes. Une sortie multicast utilise un TTL de 1. Les récepteurs du réseau local peuvent être concernés même si aucune adresse de destinataire n’est saisie.

## Vérifier puis armer

Sélectionne la ligne enregistrée, puis choisis **Préparer l’armement…**. La fenêtre demande un nouveau relevé et affiche le trajet prévu des données. Vérifie le numéro de ligne et confirme avec **Armer nº …** dans les dix secondes. Répète l’opération pour chaque liaison utile. Une autre sélection, une saisie, Échap, un changement de révision ou de génération du flux, ou l’expiration du délai annulent la confirmation.

Le moteur refuse notamment les conflits suivants.

- Une entrée et une sortie couvrent des univers communs, ou deux sorties envoient les mêmes univers au même point distant.
- Deux entrées d’une même source reçoivent les mêmes univers, ou deux entrées Art-Net accepteraient le même paquet avec le même champ Physical.
- Une adresse locale porte plusieurs préfixes. Une combinaison adresse et port est utilisée avec deux protocoles différents.
- Le pair correspond à une autre interface locale déclarée. En bouclage local, les deux adresses doivent appartenir au bouclage et leurs combinaisons adresse et port doivent rester distinctes.
- La réception multicast réserve le port local 5568 sur une seule interface. D’autres entrées multicast peuvent partager cette interface avec le même préfixe. Une autre liaison DMX ou OSC sur ce port doit être déplacée. Le moteur vérifie les conflits avec les ports OSC et ArtTimeCode.
- Un port sur une même adresse locale mélange multicast et unicast. Deux sorties sACN couvrent un univers commun alors que l’une est multicast. Deux entrées sACN couvrent un univers commun avec le même CID, y compris si l’une est unicast.

Après une réponse incomplète, un délai dépassé ou une révision périmée, choisis **Actualiser** puis vérifie les lignes. Une opération déjà envoyée a pu aboutir. La fenêtre ne répète aucune commande d’écriture.

## Annoncer les univers d’une sortie sACN multicast

L’option **Annoncer les univers** publie les univers effectivement émis. Elle révèle aussi le nom de la source, son CID et son point d’émission aux abonnés du groupe `239.255.250.214:5568`. Vérifie le réseau utilisé. Le TTL de 1 limite la portée de l’annonce et ne garantit aucune confidentialité.

1. Sélectionne une sortie **sACN multicast** prête et choisis **Préparer l’armement…**. La case apparaît décochée à chaque nouvelle demande. Laisse-la décochée et confirme avec **Armer nº …** pour envoyer les niveaux seuls, comme auparavant.
2. Si tu souhaites publier les univers, coche **Annoncer les univers** pendant la revue. Le pupitre relit l’état des lignes puis celui des annonces. Ces consultations ne provoquent aucun envoi UDP. La case seule ne donne aucun ordre d’armement.
3. Vérifie la plage, l’IPv4 locale et son port, la priorité, les groupes de niveaux, le groupe d’annonce, le CID et les numéros des lignes qui partageront l’annonce. Contrôle d’abord les autres lignes dans **Annonces sACN** si nécessaire. Changer d’onglet annule la revue.
4. Confirme avec **Armer et annoncer nº …** avant la fin des dix secondes. Le pupitre demande `NET ARM R ligne DISCOVERY`, puis vérifie la nouvelle révision, la génération, le CID et la présence de la ligne dans le relevé des annonces. En cas de doute ou de délai dépassé, les niveaux peuvent déjà circuler. Choisis **Actualiser**, puis **Lire les annonces**. Les boutons de coupure restent disponibles pendant la vérification des annonces.

Pour annoncer plusieurs plages, les sorties sACN concernées utilisent **le même CID, la même IPv4 locale et le même port source**. Répète la revue et le choix explicite pour chaque ligne. Le moteur refuse de mélanger des sorties annoncées avec une sortie sACN unicast ou multicast sans annonce. Si le pupitre dispose déjà du relevé correspondant, il désactive le bouton de confirmation incompatible et explique pourquoi. Les entrées et les sorties Art-Net compatibles peuvent rester actives. Pour changer de choix, coupe les sorties sACN concernées et réarme-les une par une. Le pupitre n’effectue aucune bascule automatique.

### Comprendre le relevé

Dans **Annonces sACN**, choisis **Lire les annonces** pour demander `NET DISCOVERY` au moteur. L’ouverture de l’onglet n’envoie aucune commande. Ce relevé ponctuel conserve l’âge en millisecondes mesuré au moment de la lecture. Utilise la barre de défilement pour consulter toutes les lignes. Le pupitre écarte le relevé si la révision, le CID, le point local, les numéros de lignes ou les compteurs ne correspondent plus à l’état connu. Une nouvelle session exige une nouvelle lecture.

| Indication | Vérification utile |
| --- | --- |
| Désactivées | Aucune sortie n’a l’autorisation d’annoncer. Des niveaux peuvent circuler. |
| En attente | Vérifie le patch et les groupes actifs. Après un réarmement rapproché, la première annonce peut attendre 10 secondes. |
| Actives | Le moteur a remis une annonce à la pile UDP. La réception par un appareil distant reste à vérifier. |
| En retard | Vérifie les tentatives écartées et les périodes manquées. Relis le relevé à la période suivante. |
| En défaut | Un défaut d’annonce avec compteur **Erreurs** positif bloque les annonces. Les niveaux peuvent continuer. Si toutes les lignes de niveaux sont en défaut, vérifie aussi **Flux et univers**. Coupe ensuite les sorties concernées avant de les réarmer. |

**Lignes autorisées** indique les numéros actuellement associés à la source, y compris les lignes en défaut jusqu’à leur coupure. Chaque ligne affiche sa plage, sa génération et son propre état de niveaux. **Dernière liste envoyée** conserve la dernière annonce remise avec succès. Elle peut encore mentionner un univers retiré depuis, signalé à part s’il ne figure plus dans les plages armées. Un univers configuré sans données peut être absent. Compare la liste avec **Groupes multicast** pour vérifier l’activité de chaque univers. La dernière coupure efface cet historique du moteur.

La période nominale est de 10 secondes. Une modification peut occasionner une annonce supplémentaire. Les compteurs d’annonces sont séparés des compteurs des niveaux. Les tentatives écartées et les périodes manquées ne mesurent pas les pertes de bout en bout. Consulte le [guide de découverte des univers](sacn-decouverte.md) pour les limites du profil IPv4 et le détail du calendrier.

## Contrôler les données

Dans **Flux et univers**, saisis un univers pour retrouver les lignes qui le couvrent. Les lettres E et S distinguent les entrées et les sorties. La recherche examine les lignes enregistrées et leur état, indépendamment de la saisie en cours. Elle n’injecte aucune trame.

Sélectionne une ligne pour lire les compteurs et le débit estimé entre deux relevés de la même activation. Le pupitre demande deux relevés par seconde quand des flux sont armés ou en défaut. Les compteurs d’une ligne coupée restent visibles jusqu’à sa reconfiguration ou sa prochaine activation.

| Indication | Interprétation |
| --- | --- |
| Reçus, appliqués, refusés | Une entrée peut recevoir une trame correcte sans mettre à jour de route. Vérifier alors source, univers et déclarations. |
| Émis | Datagrammes acceptés à l’émission par le système. La réception effective par le pair reste à vérifier séparément. |
| Invalides, étrangers, périmés | Problème de format, de correspondance ou de fraîcheur des données. |
| Perdus, écartés, erreurs | Rupture de séquence, rejet interne ou incident d’entrée et de sortie. La colonne Alertes additionne les compteurs d’anomalies, y compris les refus. |
| Fins de flux | Marqueurs de fin de flux sACN. |
| Défaut | Erreur d’entrée ou de sortie, ou interruption de l’alimentation du flux. Couper la ligne puis examiner son état avant toute nouvelle activation. |

## Examiner les groupes multicast

Ouvre **Groupes multicast** et choisis **Lire les groupes** pour un relevé ponctuel. Coche **Suivre** pour renouveler le relevé environ deux fois par seconde. Ces actions consultent les compteurs du moteur. Elles ne rejoignent aucun groupe et n’arment aucune ligne. Le suivi s’interrompt quand tu quittes cet onglet, prépares une opération ou changes de configuration ou de session.

Chaque ligne du tableau correspond à une paire ligne réseau et univers. E désigne une réception et S une émission. L’âge en millisecondes, la priorité et le numéro de séquence s’appliquent au dernier paquet admis. Un tiret indique que le premier paquet n’est pas encore arrivé. Sélectionne une ligne pour voir la génération et les compteurs en entier. Les pertes sont estimées en réception. Les paquets de fin de flux sont inclus dans le compteur de paquets.

| État | Signification |
| --- | --- |
| Prêt | Aucune activation en cours. Après une coupure ciblée, les compteurs de l’activation précédente restent visibles. |
| Attente | Ligne armée, premier paquet encore attendu. |
| Actif | Dernier paquet reçu ou émis depuis moins de 2 500 ms. |
| Perdu | Au moins 2 500 ms depuis le dernier paquet. Vérifier la source et le réseau. |
| Terminé | Dernier paquet marqué comme fin de flux. |
| Défaut | Incident sur la ligne. Couper la ligne et contrôler son état. |

Une nouvelle activation change la génération et remet les compteurs à zéro. Si le moteur renvoie un groupe, un univers ou une génération ne correspondant plus au relevé principal, la vue retire le détail. Choisis **Actualiser**, puis **Lire les groupes** pour repartir d’un relevé cohérent.

## Banc de vérification

Le test de l’interface utilise des fenêtres masquées et un moteur simulé pour les configurations, confirmations, défauts, pertes, substitutions de révision et coupures générales. Les opérations simulées sont isolées des sockets réseau. Elles couvrent notamment 16 lignes et 128 groupes, le passage de U255 à U256, les conflits entre protocoles, le consentement à chaque armement, le retrait partiel des annonces et la perte d’un accusé. Sur le moteur optimisé, un filtre n’autorise que les consultations `NET STATUS` et `NET DISCOVERY`, une de chaque à chacune des deux ouvertures. Les adresses et CID synthétiques restent absents du journal du pupitre, même après fermeture de la vue. Ce test ne qualifie ni un réseau de spectacle ni un appareil réel.

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/net_dmx_ui.py
```

## Regrouper les univers Art-Net d’une animation

Se servir d’une **entrée** Art-Net prévue pour ce mode, après avoir vérifié que le pair sait remettre ses repères à l’adresse unicast déclarée. La diffusion dirigée du [contrôleur Art-Net 4](https://art-net.org.uk/downloads/art-net.pdf#page=78) est hors du profil testé. Le [contrat ArtSync](artsync.md) décrit la portée, les limites et les délais.

1. Préparer les routes et une entrée couvrant les univers de l’animation. Vérifier la source, le port physique, les adresses et les numéros. Une image doit contenir toutes les trames numérotées attendues, dans la fenêtre de 100 ms.
2. Sélectionner la ligne prête puis **Préparer l’armement…** et cocher **Grouper avec ArtSync**. Cette action provoque une relecture et conserve la date limite de confirmation. La réception peut agir immédiatement sur les niveaux. Confirmer uniquement si la plage et les deux adresses correspondent.
3. L’onglet **ArtSync** indique **Direct** avant le premier repère, **Groupé** pendant la collecte ou **Défaut** en cas de panne. Chaque armement reçoit une génération. Le pupitre la compare avec la révision du réseau et contrôle l’activation après l’accusé. Si l’activation reste incertaine, **Couper la ligne** puis relire.
4. **Lire ArtSync** relève les compteurs des entrées optionnelles. **Suivre 60 s** actualise la vue environ deux fois par seconde. Sélectionner une ligne pour voir le pair et les compteurs complets. **Attente** donne le nombre d’univers déjà reçus pour l’intervalle ouvert. **Âge ms** se rapporte au dernier repère. **Lots** compte les images remises au moteur, qui arbitre ensuite les droits de chaque route.
5. Un lot incomplet ou périmé est écarté. Après quatre secondes sans repère, la réception reprend en direct sur les trames suivantes. Une perte de synchronisation incrémente **Pertes**. Le maintien et le réarmement des routes restent indépendants.

Changer d’onglet arrête le suivi des compteurs. Fermer la fenêtre conserve les liaisons. Une coupure est prioritaire et une ancienne réponse ne relance jamais la ligne. L’option est à confirmer à chaque armement. Aucun choix de réseau ne figure dans le fichier de spectacle.

Les essais `tests/artsync_ui.py` utilisent un double sans réseau. `tests/artsync_live.py` déroule le parcours avec un moteur privé et deux univers simulés sur la boucle locale, y compris la perte du repère et le contrôle des 512 octets.

## Grouper des entrées sACN

Pour une entrée sACN unicast, voir [le réglage du repère](pupitre-sacn-sync.md) et [la chronologie des lots](sacn-sync.md). Une même source peut servir plusieurs plages d’univers par le même repère. Le pupitre contrôle l’adresse à la préparation puis relit la ligne après l’armement. L’option reste décochée au départ.

Pour diffuser les changements d’un même rendu vers un récepteur unicast, consulter [Émettre des repères sACN](pupitre-sacn-emission.md). Le réglage reste facultatif. Une coupure efface l’accord d’émission et laisse disponibles les compteurs utiles à un réarmement propre.
