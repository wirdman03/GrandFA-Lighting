# Repérage et maintien temporaire

## Règles de conduite

La [fonction de repérage de grandMA3](https://help.malighting.com/grandMA3/2.5/HTML/highlight_lowlight_solo.html) décrit une modification de la sortie sans écriture dans le programmeur. Les commandes [Park](https://help.malighting.com/grandMA3/2.5/HTML/keyword_park.html) et [Unpark](https://help.malighting.com/grandMA3/2.5/HTML/keyword_unpark.html) et les [priorités DMX](https://help.malighting.com/grandMA3/2.5/HTML/dmx_priorities.html) donnent des points de comparaison. Les règles ci-dessous sont propres à Lanterne. Elles ne supposent pas d’essai sur la console de référence.

Un **repérage** modifie pendant 1 à 60 secondes le gradateur de la sélection directe ou d’un seul de ses ID. Dans ce dernier cas, les autres projecteurs de cette sélection peuvent garder leur valeur ou recevoir un niveau bas explicite. En option, le repérage impose en même temps les trois attributs R, G et B à 65 535 sur la cible haute. Cela ne garantit pas une lumière blanche, notamment avec des filtres, un obturateur fermé ou des diodes supplémentaires. Il ne déplace aucun axe, ne commande aucun obturateur et ne change aucun autre attribut. Un changement de sélection ou le passage en aveugle coupe le repérage. Le délai court à partir de l’admission par le moteur, même si la fenêtre se bloque. Il ne dépend pas du timecode.

Un **maintien** garde la valeur logique d’un attribut par ID jusqu’à son retrait. Capturer la valeur courante prend les valeurs du mélange à un même instant, y compris les corrections. Une valeur imposée les remplace directement. Un maintien déjà présent doit être retiré avant son remplacement. Le programmeur, les entrées, les impulsions, les corrections et les lectures, y compris SUPER, continuent d’évoluer en dessous. Le maintien passe avant le repérage. Viennent ensuite, pour les intensités, les parents, le grand master selon les exemptions et les inhibiteurs, puis la calibration. Le gradateur virtuel continue de moduler les composantes additives. Le maintien ne garantit donc pas un octet figé à l’adresse DMX. Ne jamais s’en servir pour sécuriser un appareil pendant une intervention.

Toute sortie peut changer immédiatement à la mise en place, à l’expiration ou au retrait. Le retrait retrouve le mélange de l’instant présent. Ces états ne sont ni programmés, ni enregistrés dans les cues, le journal ou les modèles, ni rétablis à froid. Une lecture de l’état, une sauvegarde, un GO et la fermeture de la seule fenêtre ne les retirent pas. `RELEASE`, `STOP ALL`, le détachement du pupitre, les modifications de patch et tout remplacement complet du moteur ou de son modèle, y compris l’annulation, le rétablissement, le chargement et les lots réassemblés depuis le journal, les retirent. Une commande de patch refusée préserve l’état précédent.

## Commandes locales du pupitre

```text
OVERRIDE tag VIEW
OVERRIDE tag OFF
OVERRIDE tag révision génération HIGHLIGHT cible haut bas DIM|RGB durée_ms
OVERRIDE tag révision génération PARK attribut HOLD|valeur
OVERRIDE tag révision génération UNPARK attribut
OVERRIDE tag révision génération REMOVE id attribut
OVERRIDE tag révision génération CLEAR
```

Le tag est un entier décimal positif sur 64 bits. Une lecture renvoie la révision du spectacle et la génération de ces états temporaires. Utiliser les deux pour chaque nouvelle opération, sans réessayer une écriture dont la réponse se serait perdue. L’expiration du repérage change la génération. Chaque moteur neuf peut repartir de zéro. Toujours invalider un relevé quand le processus change.

- La cible vaut `ALL` ou un ID de la sélection. Les niveaux sont des entiers de 0 à 65 535. Le bas vaut `KEEP` ou un niveau au plus égal au haut. Avec `ALL` le bas est sans effet. Le mode RGB vérifie les trois composantes sur chaque cible haute. Une nouvelle demande acceptée remplace le repérage. Un maintien déjà en place reste prioritaire.
- La capture `HOLD` est refusée pendant un repérage. La saisie d’un niveau explicite reste possible. Les opérations sur la sélection sont atomiques et réservées à 1 à 256 ID en direct. La capacité totale des maintiens est de 512 attributs. `UNPARK` retire les maintiens correspondants sur la sélection. Une sélection sans aucun maintien correspondant produit un refus.
- `OFF` retire immédiatement le repérage sans révision préalable. `REMOVE` retire un maintien par ID et attribut. `CLEAR` retire les deux types de prise de contrôle. Ces trois opérations restent accessibles en aveugle et même sans sélection.
- Une réponse commence par `OK OVERRIDE #tag` et donne l’état complet après l’opération. Le champ `ids` contient la sélection ordonnée, ou un tiret quand elle est vide ou dépasse la capacité. Les maintiens suivent le champ `parked` dans l’ordre ID puis attribut, sous la forme `ID@attribut@valeur`. Un refus commence par `ERR OVERRIDE #tag`. Le tag zéro signale une demande non identifiable.
