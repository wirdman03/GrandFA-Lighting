# Lire et régler deux roues en cascade sur une tête commune

Dans **Plages GDTF**, la tête commune d’une matrice M2 ou M5 peut afficher une chaîne de conditions `ModeMaster` et recevoir ses valeurs ensemble après association. Si COLOR pilote la fonction de GOBO et que GOBO pilote celle de GOBO2, un changement de COLOR seul peut modifier le sens de GOBO tout en laissant GOBO2 sur la même position. Chaque condition lit le code physique de son maître immédiat.

## Contrôle dans le pupitre

1. Importe le GDTF 1.2 ou son MVR avec les plages et vérifie l’ID commun, les pixels et les adresses. Confirme l’association au catalogue local.
2. Dans **Plages GDTF**, choisis le commun et GOBO2. **Capture** lit toute la chaîne dans une seule trame récente de l’univers de la tête. Les niveaux affichés décrivent la sortie calculée.
3. Pour **Localiser**, saisis le code de GOBO2 et celui de GOBO. La fonction de GOBO elle-même reste inconnue sans COLOR. Dans **Comparer des niveaux**, les entrées sont des niveaux absolus sur 16 bits. Avec un maître 8 bits, les niveaux 32 767 et 32 768 produisent respectivement les codes 127 et 128.
4. Pour régler les trois canaux en direct ou en aveugle, sélectionne uniquement les ID communs du même mode puis ouvre [Canaux liés…](gdtf-ensemble.md#têtes-communes-m2-et-m5). La valeur isolée et la paire restent verrouillées. Les autres attributs gardent leurs règles habituelles. Une modification du patch ou de la sélection demande une relecture.

## Exemple synthétique M2

L’ID 42 est le commun à la base 1.502. Les pixels 43 et 44 occupent les adresses 502 à 507. Sur la tête, COLOR utilise les octets 510 puis 508, GOBO le 509 et GOBO2 le 512 puis le 511. Les deux canaux 16 bits se lisent dans l’ordre fort puis faible déclaré par le fichier. GOBO2 reste à 32 993 pendant les trois cues.

| COLOR | GOBO | Fonction de GOBO | GOBO2, fonction et position | Octets 508 à 512 |
|---:|---:|---|---|---|
| 32 767 | 127 | Fixe | Fixe · 2 · Point | `FF 7F 7F E1 80` |
| 32 768 | 127 | Mobile | Fixe · 2 · Point | `00 7F 80 E1 80` |
| 32 768 | 128 | Mobile | Mobile · 3 · Fente | `00 80 80 E1 80` |

## Jusqu’où va la lecture

Le [contrat des conditions de canal](gdtf-conditions.md#règles-de-lecture) s’étend ici au seul bloc commun unique du départ 1. Lanterne accepte la [tête M2](gdtf-commun-conditionnel.md) avec références directes ou [un niveau de modules passifs](gdtf-modules-conditionnels.md) et la [tête M5](gdtf-commun-departs.md) avec modèle de pixel unique et références directes sur 2 à 32 départs. Toutes les conditions d’une même chaîne doivent rester sur la même géométrie commune. Chaque [pixel](gdtf-ensemble.md#pixels-m2-à-m5) peut avoir sa propre cascade indépendante.

- Le maître racine doit avoir une seule fonction. Une référence à un maître lui-même conditionnel doit désigner son canal entier. Chaque branche couvre l’intégralité du canal dépendant. Les intervalles du maître doivent le couvrir exactement, sans trou ni chevauchement.
- Un maître intermédiaire à plusieurs fonctions exige un défaut explicite pour chacune. Le lecteur vérifie l’activation de toutes les fonctions initiales, y compris si deux canaux partagent un maître. Il refuse notamment les cycles, références croisées, conflits de géométrie et collisions d’adresses. Les [têtes répétées](gdtf-ensemble.md#têtes-répétées-m2-m4-et-m5) peuvent aussi porter chacune une cascade locale. Le bloc commun placé au-dessus de ces têtes reste limité à un niveau.
- Le catalogue conserve son format. À la réouverture, il contrôle les liens, les résolutions, les adresses et la compatibilité des fonctions initiales. Les défauts XML ne sont pas enregistrés. Les anciennes versions peuvent refuser ces nouvelles fiches. L’export générique conserve le patch et le placement sans transférer les conditions. Garde le fichier d’origine et le catalogue avec le spectacle.

## Vérifier hors ligne

Avec le moteur privé dans `target/release`, lance `python3 -B tests/gdtf_common_cascades.py -v`. Le test couvre les six ordres XML des trois canaux, les 256 et 65 536 codes des deux résolutions intermédiaires, un quatrième canal sous des modules passifs et les refus. Une fenêtre Tk retirée suit les trois cues M2. Le test M5 compare les 512 octets de deux univers sur quatre cues après sauvegarde et relecture. Les données sont inventées. Le banc ne vérifie ni le signal sur câble ni une roue mécanique.
