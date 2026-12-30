# Changer de récepteur vidéo sur une liaison MIDI virtuelle

**Couper le plan avant de changer de destinataire.** Si le port reste ouvert, Lanterne ne voit pas le remplacement du logiciel qui le lit. Un départ automatique encore autorisé peut atteindre le nouveau lecteur. Et si une touche manuelle reste haute, [fermer la sortie](revocation-midi.md) peut envoyer son extinction au lecteur déjà installé sur cette liaison.

1. Retirer le [plan MIDI des cues](mapper-midi-ui.md) avec `MCLIVE OFF` et contrôler son absence dans `MCLIVE STATUS`. Vérifier les départs automatiques encore programmés sur le spectacle.
2. Relâcher les commandes manuelles pendant que l’ancien destinataire est en place. Pour les [appuis protégés](notes-midi-protegees.md), conserver la génération et le numéro d’appui. Fermer l’ancienne sortie par `MIDI OFF OUT numéro génération`. Un ordre déjà confié au système peut encore arriver.
3. Installer le nouveau destinataire, refaire l’inventaire, vérifier le routage et les affectations réelles, rouvrir puis relire la génération. Revoir et autoriser explicitement les messages des cues voulues. Le nom affiché et la clé locale peuvent tous deux rester identiques lors du remplacement.

## Ce que vérifie le banc

La sortie 7 commande une vidéo fictive. La cue `1:1.125` demande une impulsion `9F7E29 / 8F7E00`. Après 1 600 ms, le FOLLOW lance `1:2.75`, associée au contrôleur `B6775D`. Une commande manuelle distincte `92317E` a été laissée active exprès. Son extinction est `823100`. Aucun son, instrument ou équipement réel n’intervient.

Le premier lecteur ferme immédiatement après avoir lu l’appui de cue. Les compteurs du pilote doivent indiquer neuf octets, le lecteur en a consommé six et trois sont encore disponibles dans sa file. Il n’a donc pas lu le contenu du dernier triplet. La preuve ne suppose aucune coupure entre les deux appels d’écriture. Le second lecteur arrive avant le FOLLOW.

| Profil | Intervention | Ce que le second lecteur doit recevoir avant la nouvelle autorisation |
|---|---|---|
| `active` | Le plan reste autorisé jusqu’après le FOLLOW. La sortie ferme ensuite. | `B6775D`, puis l’extinction manuelle `823100` |
| `client` | Le plan est retiré avant le retour du lecteur. La sortie reste ouverte pendant le FOLLOW. | Uniquement `823100` lors de la fermeture de la sortie |
| `closed` | Plan et sortie sont retirés avant de remplacer le lecteur. | Aucun message. Le compteur d’émission ALSA passe de 9 à 12 octets tandis que celui de réception reste à 9. |
| `port` | La liaison virtuelle disparaît. L’ancien plan est invalide, la sortie passe en défaut. Les deux sont retirés et la liaison est recréée. | Aucun message. Le numéro de série virtuel et les inodes changent, le nom, la clé et le numéro de sortie restent identiques. |

Les quatre cas exigent le refus des commandes périmées et le silence après réouverture en génération 2, y compris pendant un GO sans plan. Le premier plan réautorisé doit ensuite produire la paire complète, puis le contrôleur au FOLLOW. La relecture rapproche l’admission de chaque groupe dans `MCLIVE STATUS`, les messages remis au pilote dans `MIDI STATUS`, les compteurs du noyau dans `/proc/asound`, la restitution de la lumière dans `TRACE` et les octets lus par le processus indépendant. Une admission seule ne prouve aucune réception.
