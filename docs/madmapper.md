# MadMapper 5.6.6 · contrôle et simulation

Avant une répétition, ouvrir [Répétition à blanc](repetition-video.md) pour confronter les liaisons OSC et MIDI de 64 cues sans envoyer d’ordre vidéo.

Pour recevoir une matrice de la vidéo, commencer par [Entrées de pixels](entrees-pixels.md). L’aperçu indique les adresses des composantes et les conflits avant de modifier le spectacle. Le contrôle d’une cue suit le parcours inverse.

Le menu **MadMapper → Liaison OSC et catalogue** ouvre la [passerelle OSC](mapper-link-ui.md). Il faut définir une destination, l’armer, puis autoriser séparément les liens de GO. Les commandes du simulateur ci-dessous restent sur la boucle locale.

Le [guide de coupure et de réarmement](mapper-rearm.md) distingue la destination, la liaison des numéros et les paramètres admis, y compris après un détachement du pupitre.

Pour contrôler les paramètres d’une cue, utiliser [Relire via OSCQuery](retour-mapper.md). Cette action compare les valeurs publiées et enregistrées. Le relevé garde son heure locale et n’autorise aucun envoi supplémentaire.

## Sortie contrôlée

`BRIDGE STATUS requête` renvoie la génération, l’état OFF, READY, ARMED ou FAULT, la cible éventuelle et les compteurs. Chaque réglage réussi change la génération. La lecture et l’envoi d’un paramètre ne la modifient pas. Un numéro périmé est refusé.

| Commande | Effet |
|---|---|
| `BRIDGE TARGET génération IPv4 port` | Prépare la destination numérique. La sortie doit être coupée. Aucun envoi. |
| `BRIDGE ARM génération` | Ouvre le socket UDP non bloquant. Aucun envoi. |
| `BRIDGE SEND génération chemin_hex type valeur` | Émet un seul paramètre. I entier signé 32 bits, F réel fini 32 bits, T vrai, B faux, S chaîne hexadécimale, IMP impulsion. Indiquer `-` pour un type sans argument ou une chaîne vide. |
| `BRIDGE LINK génération ON` ou `OFF` | Autorise ou suspend l’exécution des liens de cue `LINK s:c MM n`. Démarrages manuels, exécuteurs, FOLLOW et timecode. Le déclenchement immédiat de `MM GO` reste simulé. |
| `BRIDGE OFF` | Oublie la destination, invalide les envois en attente et ferme le socket. Ne rappelle pas un datagramme déjà remis au système. |

L’encodeur limite chaque chaîne et chemin littéral à 1 024 octets ASCII imprimables. La casse est conservée par encodage hexadécimal. Les deux raccourcis du guide 5.6.6 vérifient aussi le type et la plage dans le moteur. L’interface propose la [comparaison avec le catalogue](catalogue.md). Un ordre direct du terminal exige une vérification préalable des droits et de la destination par l’opérateur.

Le fil de rendu dépose les événements dans une file de 64 entrées, sans attendre le réseau. Un événement de plus de 100 ms, supplanté ou d’une ancienne génération est abandonné. Le débranchement du pupitre, la lecture à froid, une erreur de transmission et la coupure invalident la sortie. La fermeture de la seule fenêtre de configuration n’interrompt pas la conduite. Aucune ouverture à la lecture du journal, par macro ou rappel de vue. Les compteurs indiquent les transmissions acceptées sur le poste. Le protocole UDP ne confirme ni la réception ni la projection.

`python3 -B tests/bridge.py` et `python3 -B tests/mapper_link_ui.py` contrôlent le binaire optimisé et un récepteur isolé. Aucun test d’émission vers le matériel ou le logiciel installé n’a eu lieu. Les données de synchronisation du témoin interne restent séparées du compteur de cette sortie.

## Pair de simulation

Lanterne contient un pair **simulé** avec [sept profils](profils.md) et deux commandes cibles. Les commandes ci-dessous s'exécutent dans la ligne du pupitre ou sur l'entrée du binaire. Le pair vit en mémoire dans le processus moteur et n'écrit aucun spectacle. Il ne cherche ni ne pilote l'application installée. Chaque échange TCP ou UDP relie deux extrémités du même processus sur 127.0.0.1 et des ports attribués par le système. Ce pair n’accepte aucune destination externe.

## Essai reproductible

```text
MM QUERY
MM CUE 7
MM OPACITY 0.25
MM QUERY OFF
MM QUERY
MM CUE 8
MM QUERY ON
MM BIND NOTE 16 60 41
MM NOTE 16 60 127
MM NOTE 16 60 100
MM NOTE 16 60 0
MM BIND CC 1 11 OPACITY
MM CC 1 11 127
MM STATUS
```

La deuxième requête QUERY échoue volontairement. La table statique permet toujours de déclencher la cue 8. Dans un moteur vierge, l'état final doit indiquer `cue=41 opacity=1 triggers=3 held=0 osc_count=3`. Les deux notes non nulles successives ne produisent qu'un déclenchement. STATUS ne renvoie aucun ordre vers le pair.

## Contrat et limites

| Commande | Traitement |
|---|---|
| `MM QUERY` | GET / en HTTP local. Renvoie `MM QUERY` suivi d'un document JSON OSCQuery contenant les chemins, types, droits d'écriture et plages. Contrôle du statut HTTP, du type MIME, de la taille et de l’égalité avec le profil courant. |
| `MM QUERY OFF` et `MM QUERY ON` | Simulent une indisponibilité HTTP 503 puis rétablissent la réponse normale. Ce réglage n'affecte pas les commandes OSC directes. |
| `MM CUE n` | Adresse OSC `/cues/selected/cues/start_by_number`, entier 32 bits entre 1 et 65 536 inclus. La banque sélectionnée serait déterminante sur l'application réelle. |
| `MM OPACITY x` | Adresse OSC `/surfaces/selected/opacity`, flottant fini 32 bits compris entre 0 et 1. |
| `MM BIND NOTE canal note cue` | Affectation locale fictive d'une note à un numéro de cue. Un nouvel ordre BIND pour la même clé remplace le précédent. |
| `MM NOTE canal note vélocité` | Calcule les trois octets MIDI et simule un déclenchement par front montant. Vélocité nulle pour relâcher. Canal 1 à 16, note et vélocité 0 à 127. |
| `MM BIND CC canal numéro OPACITY` et `MM CC canal numéro valeur` | Le contrôleur affecté pilote l'opacité en divisant la valeur par 127. Numéros 0 à 119. Les commandes de mode de canal 120 à 127 sont refusées. |
| `MM STATUS` | État du simulateur, nombre de déclenchements et de notes tenues, compteur OSC, latence maximale et disponibilité de la requête. Un tiret signale une valeur jamais reçue. |

Les commandes OSC créent un datagramme avec l'encodeur de Lanterne. Le récepteur décode séparément l'adresse, les alignements, le type, l'ordre des octets et la valeur avant d'actualiser son état. La mesure `udp_us` va de l'appel d'envoi à la réception du datagramme. Elle exclut la création des sockets, le traitement vidéo et le délai de l'écran. `peak_us` est le maximum observé depuis le démarrage du simulateur. Aucune garantie de simultanéité avec le DMX.

Cette étape vérifie le transport local et sept profils de simulation. La découverte de serveurs, l'interprétation d'arbres arbitraires, les événements WebSocket, les ports MIDI physiques ou virtuels et les liaisons par identité stable restent à réaliser. Les liaisons MIDI et le filtrage sur front montant sont des choix du simulateur. Ils ne décrivent pas un comportement vérifié sur MadMapper. Pour les entrées vidéo du mélangeur, consulter aussi [les contrats de Lanterne](contrats.md).

## Sources et validation

Les deux adresses et leurs bornes proviennent du guide **OSC Channels**, pages 2, 4 et 5 du paquet macOS 5.6.6 installé. Voir [la matrice, M1 à M5](couverture.md). Le profil HTTP s'appuie sur la [proposition OSCQuery de Vidvox](https://github.com/Vidvox/OSCQueryProposal). L'encodage Note On et Control Change suit le [tableau MIDI 1.0 de la MIDI Association](https://midi.org/summary-of-midi-1-0-messages).

Depuis le dépôt, avec le dossier temporaire de travail sur le disque externe, lancer `TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0 cargo test --locked --offline --bin lanterne mapper::tests`. Les cinq essais couvrent la dégradation HTTP, les réponses tronquées ou de type erroné, les valeurs OSC extrêmes et les trames invalides, le relâchement et les contrôleurs MIDI, puis le rejet des commandes invalides sans modification de l'état.

## Conduite liée

Depuis le menu **MadMapper · simulation**, choisir la piste et lier une cue vidéo à une cue lumière déjà enregistrée. Le lien est conservé dans le spectacle. Exemple avec Prisme chargé, depuis la ligne de commande du pupitre.

```text
LINK 1:1 MM 14
GO 1:1
EXEC 1 GO
MM STATUS
MM GO 1:1 18
UNLINK 1:1 MM
```

Les deux premiers lancements appellent la cue vidéo 14. L'ordre MM GO impose la cue 18 une seule fois pour cet appel. La suppression du lien laisse la lecture active. Charger le spectacle ou rejouer son journal ne déclenche aucun ordre. Les affectations MIDI du simulateur sont temporaires. Le moteur valide la cue et confirme le GO lumière avant la transaction OSC. Une erreur OSC ne revient pas sur la lumière. Les champs light_ack_us, udp_us et total_us mesurent respectivement le délai d'acquittement du GO, le transport OSC local et le traitement complet de MM GO. Aucun de ces temps ne mesure l'arrivée du faisceau ni l'affichage d'une image.

## Entrées vidéo simulées

Exemple pour un projecteur PAN16 d'identifiant 1, patché en univers 1.

```text
ROUTE 1 PAN ARTNET 5 2 1 80
ROUTE 1 PAN SACN 11223344556677889900AABBCCDDEEFF 3 1 110
TRACE 1 PAN
REARM 1 PAN ARTNET 5
UNROUTE 1 PAN ARTNET 5
```

ROUTE prend l'identifiant du projecteur, l'attribut, le protocole, l'identité source, l'univers entrant, la première adresse DMX et le rang de 0 à 255. La source Art-Net est une étiquette locale de 1 à 65535. En sACN, le CID non nul doit correspondre aux seize octets reçus. L'identité ne constitue pas une authentification. Un univers de sortie ne peut devenir entrée, dans les deux ordres de patch. Les routes historiques VIDEO et ROUTE sont exclusives par attribut. Les [renvois déclarés](routes.md) sont contrôlés avec les cellules et les autres entrées. Les boucles non déclarées d’un réseau externe restent inconnues.

MM FRAME prend protocole, source, univers, compteur, priorité et 512 octets en hexadécimal. Le pair construit un paquet, l'envoie en UDP interne, vérifie les octets reçus puis les injecte par FEED. Le profil ArtDmx utilise le compteur 1 à 255, port physique 0, priorité conventionnelle 100. Le profil sACN utilise le compteur 0 à 255 et les priorités 0 à 200, sans synchronisation ni code de départ alternatif. FEED accepte aussi le bit de fin de flux. FEED accepte aussi les paquets complets hexadécimaux fournis directement en mémoire. Les compteurs en double et les reculs sont refusés. Les commandes FEED et MM ne persistent pas.

Les entrées sont départagées par rang local, puis par priorité réseau, puis par ordre d'identité décroissant (sACN, USB, Art-Net). Le rang vidéo s'applique entre sources vidéo. Le programmeur peut les masquer. La [priorité SUPER](priorites.md) passe devant ces deux couches. Les masters restent applicables. Par défaut, dès 250 ms de silence, chaque couche effectue son propre fondu de restitution sur 500 ms vers les couches inférieures encore présentes. Une source perdue doit être réarmée explicitement. TRACE précise la source et l'âge du dernier échantillon. Voir tests/recovery_mapper.py et tests/continuity.rs pour les vecteurs et les captures.

## Explorateur du pupitre

Dans le menu MadMapper, **Explorer OSCQuery** interroge le pair interne. Une erreur ou une expiration vide la liste. **Interroger le simulateur** reconstruit le tableau sans relancer de cue. **Inspecter un JSON** accepte également un fichier local autorisé de 1 Mio maximum. Le lecteur suit CONTENTS depuis la racine, contrôle FULL_PATH et limite la profondeur à 32 pour 4 096 nœuds. Les clés dupliquées sont refusées.

La compatibilité affichée concerne uniquement les deux chemins attendus. Elle exige le type exact, des droits d'écriture et une plage continue couvrant toutes les valeurs proposées. Un chemin renommé donne une entrée hors profil et un chemin attendu absent. Les résultats sont informatifs. Ils ne changent pas les liaisons du moteur. Le menu Profil simulé fait varier le pair HTTP. Aucune détection de serveur sur le réseau n'est active.

## Maintien d'une source non continue

La commande `ROUTE 1 PAN SACN 11223344556677889900AABBCCDDEEFF 3 1 110 HOLD 2500` donne à la route un maintien de 2 500 ms après chaque échantillon accepté. Le paramètre optionnel HOLD accepte de 25 à 10 000 ms pour les deux protocoles. Sans ce champ, le banc garde le délai historique de 250 ms, prévu pour une animation continue. Une source sACN qui supprime les répétitions exige un maintien supérieur à son intervalle de rappel. Les réglages de maintien figurent dans le journal.

Un paquet sACN de terminaison valide lance immédiatement le retour en 500 ms vers les couches inférieures. Ses valeurs sont ignorées. Les deux répétitions de cet ordre ne redémarrent pas le fondu et une fin tardive ne rallonge pas un retour déjà commencé. Le CID, l’univers et l’ordre des paquets sont vérifiés. Réarmer explicitement la source pour la réutiliser. La sortie de laboratoire est décrite dans [protocoles](protocoles.md).
