# Repli et reprise progressive d’une entrée vidéo

Une route nommée peut reprendre progressivement la main après une perte. La montée est facultative et ne concerne qu’un réarmement explicite. Les anciens spectacles, le premier armement d’une route, le réarmement simple et les lots de pixels gardent leur prise immédiate. Les priorités habituelles restent actives.

## Demander une reprise

1. Lire la page `ROUTES début requête` sur la connexion courante. Choisir une ligne `LOST`, après la fin du retour. Relever sa révision, son ID, son attribut, son protocole, son identité, ainsi que la date du dernier paquet, son compteur et la dernière valeur 16 bits.
2. Envoyer une seule fois la demande ci-dessous. Les chevrons désignent des champs à remplacer.

```text
ROUTEREARM <révision> REARM <id> <attribut> <protocole> <source> RISE <ms> IF <date_paquet_ms> <compteur> <valeur>
```

Exemple pour la source Art-Net 4 dont le paquet 9 à 820 ms portait un panoramique de 50 000.

```text
ROUTEREARM 12 REARM 1 PAN ARTNET 4 RISE 600 IF 820 9 50000
```

Le moteur accepte les routes nommées ARTNET, SACN et USB. La montée dure de 1 à 10 000 ms. La réponse positive reprend `OK REARM` et les arguments. Une réponse `ERR ROUTEREARM` signale un refus. Toute révision périmée, valeur, date ou compteur différents, route absente, encore active, en retour ou déjà réarmée interdit la demande. Une terminaison sACN peut actualiser la date et le compteur sans changer la valeur. Utiliser les trois champs ensemble. Cette vérification porte sur l’état observé, elle n’authentifie pas un émetteur.

La commande sans la garde de révision est refusée pour cette option. En cas de coupure ou d’absence de réponse, consulter à nouveau les routes. Aucun nouvel ordre ne doit partir automatiquement. Le réarmement n’ouvre aucune entrée et ne contourne aucun contrôle du transport. Une entrée déjà ouverte peut changer la sortie dès ses prochains paquets valides. Le réarmement simple reste disponible pour annuler la montée et effacer l’échantillon, ce qui peut provoquer une variation immédiate.

## Ce que produit le moteur

Le premier niveau complet et valide après le réarmement fixe le début de la montée. Un paquet trop court ne déclenche rien. La route conserve l’état ARMED jusque-là. La réception suivante peut modifier la valeur et la priorité réseau, sans remettre à zéro la montée. Le temps est celui du moteur, en millisecondes. Chaque attribut possède sa propre enveloppe.

Soit `a` le temps écoulé depuis le début de la montée, `d` sa durée et `g = min(a,d) / d`. Pour un niveau entrant `V` et une contribution inférieure courante `B`, la valeur de cette couche est `B × (1 − g) + V × g`. Le résultat est arrondi au plus proche, les demi-unités vers le haut. Si la route disparaît en cours de montée, le poids atteint au début de la perte décroît linéairement jusqu’à zéro sur la durée FADE de la route. Le produit des deux fractions est arrondi une seule fois par couche. Un FADE nul libère immédiatement l’attribut.

Le premier événement entre la terminaison sACN et la fin du maintien HOLD déclenche le retour. Les valeurs reçues pendant le retour ou après la perte restent exclues. Les terminaisons répétées ne relancent aucune transition. L’arrivée au poids zéro laisse la source perdue jusqu’au prochain réarmement. À la première milliseconde de la montée, la source sélectionnée peut donc être indiquée propriétaire alors que la couche inférieure produit encore toute la valeur. Les états de ROUTES décrivent la fraîcheur de l’entrée. TRACE précise la progression de la montée du propriétaire visible.

Les [règles de rang](routes.md) décident immédiatement de l’ordre des couches. Un changement de priorité ne déclenche pas de fondu supplémentaire. Même masquée, chaque enveloppe continue de progresser. Une source valide de rang inférieur est recalculée à chaque trame. Sans elle, le moteur utilise la conduite courante, y compris un fondu, un délai ou un changement de vote HTP/LTP. Une variation du signal entrant, de son rang ou de la conduite peut donc toujours modifier le résultat immédiatement. Le programmeur visible et une valeur absolue SUPER gardent leur priorité. CLEAR libère le programmeur, sans toucher à l’entrée ni à son horloge.

Les échantillons et les montées sont temporaires. Une annulation qui conserve exactement le même routage conserve l’état d’entrée. Une autre adresse, un autre rang, un autre maintien ou fondu, une nouvelle déclaration ou un rechargement à froid repartent sans montée. Le dernier paquet, sa priorité et le réarmement restent absents du journal.

## Révision, lecture et identité

La révision est celle de la page ROUTES du spectacle sur le processus courant. Toute édition du journal la périme, même hors de la route. La réinitialisation de l’entrée et les paquets ne sont pas des éditions. En complément de la révision, la sous-commande doit donc nommer la même route et reprendre ses champs `at`, `seq` et `value` à l’identique. Pour éviter un ancien reçu réutilisable après réarmement, la date du paquet observé doit être strictement postérieure à toute date de paquet déjà effacée par réarmement de cette route. En cas d’ambiguïté à la même milliseconde, la reprise progressive est refusée. Aucune confirmation ne doit être reprise sur un nouveau processus.

La sélection courante des projecteurs ne modifie pas la cible. Seul le couple ID et attribut désigné est réarmé. Jusqu’au premier paquet reçu, le rendu reste assuré par les autres sources ou la conduite. À l’instant exact de réception, le poids est nul. Si le rendu suivant intervient 25 ms plus tard et que la montée dure 100 ms, le poids atteint déjà 25 %. Une autre route peut conserver le premier rang durant toute la montée. Le champ `rise_ms=écoulé/durée` dans TRACE signale une montée incomplète sur la couche visible, avec l’avancement figé à la perte le cas échéant.

## Contrôles reproductibles

```sh
cargo test --locked --offline -j2 --test video_rise --test routes --test priority --test pixel_routes --test continuity
cargo test --locked --offline -j2 --bin lanterne control::route_rearm
```

Le premier banc compare les 512 octets de l’univers à chaque milliseconde de deux scénarios. Il inverse l’ordre gros et fin sur PAN et place les données d’entrée aux adresses 511 et 512. La conduite de référence évolue séparément, avec un délai, des modes HTP et LTP puis des changements de rang. Le scénario à deux sources interrompt une montée à 60 % puis laisse aussi expirer la seconde source.

Le banc UDP envoie trois datagrammes ArtDmx entre deux ports éphémères de 127.0.0.1. Il vérifie leurs octets puis les injecte par FEED sous horloge déterministe. Le contrôle de révision utilise la même boucle de commande que le pupitre. Ces essais ne qualifient ni la latence d’une régie, ni un émetteur physique, ni la configuration de MadMapper.
