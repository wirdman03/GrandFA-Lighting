# Reprendre une sortie Art-Net

Si le premier état après une coupure doit être le noir, prépare-le et vérifie
le rendu avant de réarmer. **Couper la ligne** cesse l’émission. Le récepteur
décide du sort de la dernière image. Un réarmement demande une confirmation.
Il ne renvoie aucune valeur conservée lors de la coupure.

## Conserver l’ordre des images

La [spécification Art-Net 4, champ Sequence d’ArtDmx](https://art-net.org.uk/downloads/art-net.pdf#page=74)
réserve zéro pour désactiver le contrôle de l’ordre. Avec le contrôle actif,
les numéros vont de 1 à 255 puis reviennent à 1. Une reprise à 1 juste
après le numéro 8 peut donc être traitée comme un ancien paquet.

Lanterne conserve un compteur par adresse IPv4 locale, destinataire
IPv4 avec port et univers. Le champ Physical vaut toujours zéro en
émission. Changer de numéro de ligne, de port UDP source ou regrouper
les univers de deux lignes ne remet pas leur compteur à zéro.
Deux destinataires d’un même univers avancent indépendamment.

- Chaque tentative consomme un numéro. Un trou observé à l’arrivée
  peut donc provenir d’un envoi incomplet ou d’un paquet perdu.
- Seuls les compteurs et leurs identifiants restent dans le processus.
  **Tout couper** retire les réglages et les droits d’émission.
  Il faut reconfigurer et armer explicitement les nouvelles lignes.
  Le spectacle et son historique ne contiennent aucune de ces données.
- L’historique est limité à 512 couples de flux et d’univers, en comptant
  les lignes actives. L’éditeur conserve la place d’une sortie coupée
  pendant au moins quatre secondes. Si toutes les places sont protégées,
  un nouvel armement est refusé. Attendre quatre secondes puis réessayer
  après vérification. Le moteur ne programme aucune relance automatique.
- Une sortie nouvellement ouverte réutilise le dernier numéro disponible.
  L’activation d’autres lignes peut libérer les entrées expirées. Une
  fermeture complète du moteur perd l’historique. Dans ce cas, tenir compte
  du délai propre au récepteur avant de renvoyer des commandes.

L’entrée de Lanterne accepte une avance de 1 à 127 sur l’anneau. Après
quatre secondes sans image admise, le prochain numéro redevient libre.
Cette règle de réception appartient à Lanterne. Les autres récepteurs
peuvent se comporter différemment.
