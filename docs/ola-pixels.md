# Reprise des pixels 16 bits depuis OLA

Ce contrôle facultatif place [OLA en émission](https://github.com/OpenLightingProject/ola/blob/0.10.9/plugins/artnet/ArtNetNode.cpp#L495-L535). Deux [clients OLA](https://github.com/OpenLightingProject/ola/blob/0.10.9/examples/ola-streaming-client.cpp#L62-L82) reçoivent des niveaux synthétiques. Le greffon ArtNet produit les datagrammes, les numérote indépendamment de 0 à 12 et renseigne le port physique. Dans l’invité, un relais lit chaque paquet et transmet les octets retenus à Lanterne par un port distinct. Un second témoin capture l’univers de sortie U1.

| Entrée | Pixel | Canaux d’entrée G, R, B | Sortie U1 |
|---|---|---|---|
| OLA 10, Art-Net 0:0:10, Physical 0 | 1 | U11, 506–511 | 1–6 |
| OLA 11, Art-Net 0:0:11, Physical 1 | 2 | U12, 1–6 | 507–512 |

L’ordre de sortie est, pour chaque pixel, bleu fin, rouge fort, vert fort, vert fin, rouge fin, bleu fort. Le témoin vérifie ces douze octets et les 500 canaux inutilisés.

- `partial` retire neuf paquets consécutifs d’U11 au relais. Les trois composantes du premier pixel doivent revenir à la séquence.
- `short` fait produire à OLA neuf paquets de 510 canaux sur U11. Le canal 510 contient un nouveau poids fort du bleu. Le 511 manque. La valeur complète précédente garde son âge. Seul le bleu revient à la séquence, le rouge et le vert poursuivent leurs changements.

Dans les deux essais, les treize valeurs du deuxième pixel doivent passer dans l’ordre. La cue 2 démarre sous le maintien vidéo de 320 ms. Le retour de 280 ms doit aboutir aux valeurs de cette cue. Le lecteur recalcule chaque niveau de fondu en entier et rapproche les propriétaires de [ROUTES](routes.md), [ROUTEMIX](melange-entrees.md) et TRACE des paquets capturés. Il exige au moins huit valeurs intermédiaires distinctes.

Le premier paquet complet après expiration ne réactive pas la perte. Après refus d’une confirmation périmée, [PIXELRESET](entrees-pixels.md) réarme seulement les trois routes perdues ou la seule composante bleue. Le doublon exact du paquet 11 est ensuite refusé. Le paquet 12 doit reprendre la main avec un bleu de `0A 0D`. Les renvois vers les univers reçus sont refusés avant armement et pendant la perte. Le témoin exige aussi l’absence de datagramme inattendu sur les deux prises du relais depuis leur ouverture jusqu’au contrôle final de 90 ms.

## Reproduire dans un invité jetable

Utiliser les [prérequis du banc USB Pro](ola-usb.md#rejouer-hors-ligne), dont le moteur Linux ARM64 GNU, son SHA-256 et les 37 archives Debian locales vérifiées. Choisir successivement `partial` et `short`.

```sh
CAS=partial
python3 -B tests/ola_pixels/image.py "$CAS" "$MOTEUR" "$SHA" "$ESSAIS/$CAS.cpio.gz" --debs "$PAQUETS"
```

Démarrer chaque image seule, avec le noyau de référence, deux processeurs virtuels, 1 536 Mio de RAM et une console virtio enregistrée dans `$ESSAIS/$CAS.log`. Ne connecter aucun disque, dossier, port matériel ni carte réseau. Seule la boucle locale de l’invité est admise. L’option OLA `always_broadcast` sert exclusivement à ce montage isolé. Ne pas reprendre cette configuration sur un réseau de spectacle. Attendre l’arrêt normal de l’invité.

```sh
python3 -B tests/ola_pixels/audit.py "$CAS" "$SHA" "$ESSAIS/$CAS.log" --extract "$ESSAIS/$CAS-traces"
python3 -B tests/ola_pixels/refusals.py "$SHA" "$ESSAIS/partial.log" "$ESSAIS/short.log"
```

La dernière commande requiert les deux captures. L’extraction facultative écrit dans un dossier neuf les datagrammes reçus et émis, la chronologie des commandes, les traces OLA et les empreintes des bibliothèques. Ce banc exerce ArtDmx sans repère. Il ne qualifie ni MadMapper, ni sACN, ni les retours éventuels d’un câblage extérieur non déclaré.
