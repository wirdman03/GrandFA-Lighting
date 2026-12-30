# E7 · Vérifier la conduite avant une relève

Une réplique peut avoir les bons numéros, les bonnes horloges et la bonne trame sur l’univers présenté, tout en gardant une autre valeur dans une cue en attente. La passerelle de [répétition](cluster.md) relit désormais le journal effectivement engagé et les 512 octets de **chaque univers**, à la même date sur toutes les copies. Cette relecture conditionne le retour d’une voix et chaque élection, y compris la première. Seul le laboratoire interne est concerné.

## Côté opérateur

1. Lire `CLUSTER STATUS`. `current=true` indique que la dernière publication correspond à la révision locale. Après une édition, publier avec `CLUSTER SYNC` une fois la majorité disponible. Une copie absente peut d’abord rallier la version précédente.
2. Rallier une copie avec `CLUSTER JOIN 3`. Un écart, un refus ou un dépassement du délai écarte cette copie. Vérifier `ready`, `owner`, `generation` et `serial`. Le ralliement ne prolonge pas un bail.
3. Sans titulaire, choisir explicitement un nœud à jour avec `CLUSTER ELECT 2`. Le candidat **et** au moins une autre copie doivent concorder avec la référence de la passerelle. Une troisième voix divergente est retirée même si les deux autres peuvent élire leur candidat. Une demande invalide ou faite sous bail actif ne lance pas la comparaison.
4. Si l’élection échoue, relire le statut. Aucun jeton ni numéro de lot n’est consommé par cet échec. Contrôler les versions, l’état des liaisons, le délai et le contenu avant une nouvelle tentative manuelle. Après réussite, utiliser la génération retournée et un numéro de lot supérieur au dernier accepté. La vérification de la trame demandée reste obligatoire.

Le délai global de rattrapage reste de deux secondes après connexion. Pour une élection, un contrôle qui atteint 500 ms ne donne aucune nouvelle autorisation. Le bail de 500 ms ne commence qu’après le contrôle réussi. Le pupitre conserve son estimation prudente depuis la demande. De grands spectacles et des liaisons lentes peuvent nécessiter de réduire la charge avant une nouvelle tentative. Il n’y a aucune relance automatique.

## Un fader masque une erreur

Un fader placé à 12 001 sur une copie peut rester invisible sous un HTP à 50 000. Le journal enregistré, les horloges et les trames courantes sont alors identiques à ceux d’une lecture correcte à 12 000. Arrêter la séquence à 50 000 révèle le mauvais niveau. Vérifier seulement le contenu courant et la dernière page de huit ordres ne suffit donc pas. Le neuvième ordre remplace cette page.

Le moteur compare chaque page pleine `ORDERPAGE 1` lors de son **huitième ordre**, avant qu’elle puisse être effacée. Le contrôle accompagne EXEC ou TICK et garde le délai commun de 40 ms. Pour un TICK, il précède la lecture de la trame. Une copie erronée peut être retirée sans interrompre le titulaire si deux voix conformes, dont la sienne, restent disponibles. Une page incomplète est vérifiée à l’élection. Le ralliement vérifie toujours l’intégralité de l’historique rejoué.

Si la confirmation d’un EXEC échoue faute de majorité ou de titulaire, la lecture est consignée une seule fois et le bail retiré. **Ne pas renvoyer l’ordre** en réponse au message « lecture consignée ». Contrôler la situation puis rallier les voix manquantes. Une requête FRAME ayant enregistré un TICK peut elle aussi échouer. Un lot non présenté ne consomme pas son numéro.

## Lecture interne

Après le rejeu des publications et ordres, la passerelle vérifie les horloges actives, le marqueur de départs, la dernière page d’ordres, le contenu puis le statut final. Les mêmes vérifications de fin sont répétées à l’élection, sur les connexions existantes. Le curseur est celui du dernier ordre ou TICK consigné, zéro en l’absence d’ordre. La vérification ne fait pas avancer FOLLOW, ne consomme aucun départ et n’incrémente ni l’historique ni le numéro de trame.

Exemple pour un journal vide à la révision 4, tentative 7 et curseur 10 ms.

```text
SHOWCHECK 1 4 7 10 17 0
OK SHOWCHECK 1 4 7 10 17 0
LANTERNE 1
END 0
```

La demande s’arrête au premier saut de ligne. Elle contient la version 1, la révision, la tentative, le curseur, la longueur du journal en octets et le nombre d’univers. Entiers décimaux non signés canoniques et un espace entre les champs. Aucun corps ne part de la passerelle pour cette lecture. Une préparation en attente ou un seul champ différent interdit une réponse positive.

La réponse reprend l’en-tête précédé de `OK ` et terminé par LF. Les octets qui suivent sont le journal canonique réencodé depuis la session engagée, puis, pour chaque univers dans l’ordre croissant, son numéro sur deux octets de poids fort d’abord et ses 512 octets bruts. Le relais impose de 17 octets à 32 Mio de journal et de 0 à 32 768 univers. Le maximum est de 50 397 184 octets de corps. Il débite ce volume dans le budget de la liaison avant transmission. Une erreur est une ligne sans corps.

La passerelle partage entre les voies la référence du journal déjà en mémoire et un seul calcul des univers. Elle compare les octets par fragments de 8 Kio au plus, en utilisant les dimensions calculées localement. Chaque réplique réencode son propre journal et rend sa propre carte d’univers. Le diagnostic transmis à l’opérateur n’incorpore ni journal, ni valeur, ni nom. Ces contrôles concernent la répétition et ne sollicitent pas le fil de rendu du direct.

Mettre à jour la passerelle, les deux relais de chaque liaison et les nœuds. Une ancienne réplique peut accepter la publication initiale et rester incompatible avec l’élection ou le retour. La nouvelle passerelle refuse la relève sans revenir à un protocole antérieur. Une ancienne passerelle se limite à ses propres contrôles.

## Vérification sur données synthétiques

Le second incident survient après une édition pendant l’absence du premier maître. Un fader est rejoué à 12 001 au lieu de 12 000 sur l’univers 32 768. Le témoin de version initiale laisse expirer le bail, élit la copie fautive et obtient les bons octets sur l’univers 1. Le premier contrôle de l’univers 32 768 bloque la présentation. Avec le contrôle de page, le huitième ordre signale la perte de majorité avant l’élection. Après retour et réélection, le banc exige 12 000 et 51 000 sur les deux univers, aucun déclenchement vidéo et un direct intact.

Le troisième incident place le fader erroné sous la couche HTP. Le huitième ordre est cette fois un TICK, le titulaire conserve deux voix et le retour de la troisième restitue exactement 12 000 après arrêt de la couche supérieure. Une autre épreuve modifie exclusivement l’octet faible de l’univers 32 768 lors de la réélection après expiration. Le candidat est rejeté malgré des numéros, des horloges et des ordres identiques.

Chaque huitième ordre demande un aller-retour supplémentaire par liaison. Sur le Mac de développement, quatre séries de 64 ordres avec trois connexions privées en mode debug ont comparé le contrôle de contenu seul et le contrôle des pages complètes, dans l’ordre A, B, B, A. Les médianes des huitièmes ordres étaient respectivement de 0,263 ms, 0,477 ms, 0,514 ms et 0,239 ms. Ce relevé court n’est pas une garantie de temps de réponse.

Depuis la racine, sur une copie privée avec Python, Rust et OpenSSL disponibles.

```sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --locked --offline -j1 --bin lanterne cluster::
cargo test --locked --offline -j1 --test cluster_showcheck --test journal_node --test quorum --test cluster_rate --test cluster_orders --test cluster_groups
python3 -I -B -S -W error tests/cluster_showcheck.py --debug
```

Avec l’ancien exécutable conservé dans `target/release`, utiliser `--reference` seul pour exiger les défaillances initiales. L’option `--debug --compare` vérifie en plus les deux sens de compatibilité entre cette référence et l’exécutable modifié de `target/debug`. Avec un moteur optimisé à jour, utiliser le script sans option.

Les sondes proviennent de trois liaisons TLS mutuellement authentifiées sur ports éphémères de 127.0.0.1 et de processus privés. Aucune sortie physique. Ce contrôle ne démontre pas l’intégrité de toute la mémoire interne, ne découvre pas les erreurs communes aux quatre moteurs et ne protège pas contre une réplique malveillante qui fabrique des réponses. Il ne mesure pas le temps de transfert entre postes de régie.
