# Reprendre une sortie sACN sans perdre les premières images

## En conduite

Joue et contrôle le noir avant de couper un flux si le dernier état
doit être noir. Un paquet de fin retire une source. Le récepteur peut
conserver son dernier état, en choisir un autre ou lancer un fondu.
**Couper la ligne** ne commande aucun niveau. Aucun retour au réseau
ne réarme une sortie. Il faut relire la ligne et confirmer son armement.

La première image après réarmement contient les valeurs du nouveau rendu.
Une coupure ciblée garde les réglages de la ligne. **Tout couper**
retire aussi les réglages réseau et le CID. Si tu saisis à nouveau le
même CID dans le même processus, le moteur peut encore poursuivre la
numérotation. Il ne recharge ni l’ancienne image ni la destination.

## Pourquoi garder le numéro

Un récepteur peut perdre les trois paquets de fin de flux. S’il a
accepté le numéro 8, reprendre à 1 ressemble à un paquet en retard.
Avec le filtrage de la section 6.7.2 du profil E1.31-2018, l’écart
signé sur huit bits est de −7 et le récepteur rejette cette image.
Les paquets 9, 10 et 11 ont été émis pour la fin de flux. La première
image du nouveau rendu porte donc le numéro 12.

La [spécification E1.31-2018, sections 6.2.5, 6.3.4 et 6.7.2](https://tsp.esta.org/tsp/documents/docs/E1-31-2018.pdf#page=28)
distingue les séquences des données et des repères de synchronisation.
Le profil de Lanterne se fonde sur cette édition, depuis remplacée.
Le comportement d’un récepteur après une longue interruption peut varier.

## Contrat du moteur

- Les lignes ordinaires `SACN`, `SACNMC` et les données accompagnées
  d’un repère `SACNSEND` utilisent le même compteur de données par CID
  et par univers. Le passage de 255 à 0 est normal. Une autre source
  ou un autre univers a sa propre suite. Les repères ont des compteurs
  séparés. Art-Net conserve ses règles.
- Avec plusieurs destinations unicast d’un même univers, chaque
  tentative ordinaire réserve un numéro distinct. Une écriture en échec
  laisse un trou, comme peut le faire un envoi à une autre destination.
  Un écart observé sur un seul récepteur ne suffit donc pas à prouver
  une perte réseau. Les repères synchronisés exigent l’exclusivité
  de leurs univers et suivent [leur contrat](sacn-emission.md).
- L’historique est en mémoire et limité à deux CID. Un armement sans
  ouverture réussie ne remplace aucun historique. Un troisième CID peut
  exiger jusqu’à 2 500 ms d’attente avant de réutiliser la plus ancienne
  place. Le rejet ne vaut jamais une demande d’armement différé.
  Les deux banques représentent au plus 193 534 octets de compteurs.
  Une allocation temporaire supplémentaire est possible à l’ouverture.
- Un arrêt complet du processus ou la réutilisation d’un emplacement
  pour un troisième CID peut perdre l’historique. Vérifie la fin de la
  source dans le récepteur avant de réutiliser un ancien CID. Attendre
  2,5 secondes ne règle pas tous les cas observés sous OLA.
  Le journal du spectacle ne contient aucune banque ni autorisation.
  Les numéros ne garantissent pas la livraison UDP.

## Reproduction indépendante

Depuis le dépôt, sans service OLA ni boîtier, lancer les commandes
suivantes dans un répertoire de développement.

```sh
cargo test --locked --offline --bin lanterne -- net_dmx:: --test-threads=1
cargo build --locked --offline --release --bin lanterne
python3 -B tests/usb_ola.py
```

Le témoin UDP n’utilise que des ports éphémères
sur la boucle locale. Pour U1, U4661 et U32768, il examine les trois
fins puis simule un destinataire qui les a toutes perdues. Il exige
un écart de quatre depuis la dernière image active et les 512 octets
du nouvel état dès la première image. Le moteur antérieur a repris
à 1 après la fin 6 sur U1. Le témoin a refusé cette reprise.

Les [essais moteur](../src/net_dmx/sacn_send_tests.rs) contrôlent en
outre deux sockets ou une seule, l’alternance des CID et du mode
synchronisé, les limites des compteurs, le refus d’une troisième source,
l’échec d’ouverture et la coupure générale. Les [groupes multicast](../src/net_dmx/multicast_tests.rs)
sont testés en mémoire sur les univers 511 et 512.
