# Mesurer les réveils de la chaîne lumière et vidéo

Le [banc des paquets](banc-av.md) contrôle la console distribuée. Ce second
banc isole le rendu et le pilote sur macOS. Les deux fils partagent une
horloge monotone et des témoins réservés à la boucle locale. Le programme
de test ne prend ni adresse, ni chemin de spectacle, ni commande de sortie
de l’opérateur. Aucun greffon MadMapper, écran ou projecteur n’est sollicité.

## Chemin contrôlé

Les cues de la séquence changent le DIM16 d’un appareil de l’univers 1
et adressent un repère OSC au témoin vidéo. L’essai associe le rendu,
la publication de l’image, la décision de sortie, le changement observé
en Art-Net ou sACN et le repère reçu. Le lecteur vérifie aussi l’ordre,
les compteurs du transport, la complétude des traces et les dates de
chaque réveil. Une réception complète ne suffit pas à faire passer la cadence.

- `plain` garde les priorités ordinaires. `paired` teste sur les deux
  fils une politique temporaire avec contrôle du coût CPU et de la restitution
  de la politique d’origine. Le plafond est de 2 ms par tranche de 100 ms.
- `native` utilise la minuterie de référence du banc.
  `render-native` permet de tester l’autre chemin d’attente du rendu.
- `native-relay` publie au pilote l’échéance prévue par le rendu.
  Quand cette échéance est dépassée de 600 µs et reste en attente,
  le pilote peut envoyer un réveil supplémentaire. Le compte rendu distingue
  les tentatives, les réveils appariés et les expirations. Une même échéance
  ne peut être revendiquée qu’une fois. Le pilote n’ajoute pas de boucle
  d’attente active pour ce contrôle.

Les trois réglages restent dans le binaire de tests. La distribution
conserve ses politiques et sa cadence habituelles.
