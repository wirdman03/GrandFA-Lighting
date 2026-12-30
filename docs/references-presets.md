# Où un preset est-il utilisé ?

La commande `REFS` recense les liens vers un preset absolu ou relatif. Elle tient compte des deux programmeurs, des palettes, des cues, des recettes, des résultats figés et des pistes en cours. Elle permet de voir pourquoi une suppression est refusée, même lorsque le preset n’a plus d’effet visible.

## Avant de supprimer ou de remplacer un preset

1. Lire le preset et toutes les pages utiles avec `REFS`. Examiner en priorité les pistes en cours, les résultats de recettes figés et le programmeur en aveugle.
2. Pour retirer une définition libre, utiliser `UNPRESET numéro`. Le moteur refuse cette action dès qu’un lien subsiste.
3. Pour déplacer tous les liens, utiliser `UNPRESET numéro RELINK autre_numéro`. Le nouveau numéro doit déjà exister et désigner le même attribut dans la même couche, absolue ou relative. Le moteur refuse de relier un preset à lui-même.
4. Contrôler le nouveau preset avec `REFS`. Une erreur bloque toute l’opération. L’annulation et le rétablissement du spectacle prennent en compte l’opération entière.

La suppression et le remplacement exigent le mode **direct**. Changer la cible d’une piste en cours peut modifier la sortie immédiatement, y compris pendant un fondu. Chaque lien conserve son décalage signé. La valeur obtenue utilise celle du nouveau preset et les limites normales de la couche. Pour modifier simplement une valeur en conservant le numéro et les liens, employer `PRESET` dans le [programmeur](programmeur-ui.md).

## Interpréter la liste

| Origine | Adresse | Cible | Sens |
| --- | --- | --- | --- |
| `DIRECT` | `-` | ID de projecteur | Programmeur direct, y compris pendant un travail en aveugle. |
| `BLIND` | `-` | ID de projecteur | Programmeur en aveugle, y compris lorsque le direct est affiché. |
| `PALETTE` | `-` | Numéro de palette | Membre P de la [palette](palettes.md), avec sa correction. Les parents directs et indirects se consultent dans `PALETTEVIEW`. |
| `MANUAL` | séquence:cue | ID de projecteur | Valeur explicite de la cue. Une copie ou une valeur inscrite par ONLY ou BLOCK peut également apparaître ici. |
| `ROW` | séquence:cue | ligne:groupe | Une déclaration de recette, même masquée par une ligne prioritaire ou une cuisson figée. |
| `COOKED` | séquence:cue | ID de projecteur | Un lien figé par la cuisson. Il peut subsister après modification ou retrait de sa ligne d’origine. |
| `LIVE` | séquence:cue | ID de projecteur | Cible de la lecture lancée. La cue indiquée est celle qui joue, même si la valeur a été héritée d’une cue précédente. |

Le total compte **les liens distincts**. Un même projecteur peut donc apparaître plusieurs fois dans une même cue, par exemple en saisie manuelle, dans un calcul figé et sur la piste en cours. Un membre P de palette compte une fois, même si plusieurs autres palettes citent celle qui le contient. Un rappel lié déjà inscrit au programmeur ou dans une cue compte en plus, à son emplacement. Une ligne dynamique de recette compte une fois, quelle que soit la taille du groupe. Son expansion effective apparaît sur les pistes lancées. Les valeurs mémorisées avec `USE numéro COPY` sont fixes et ne constituent plus des liens.

Une piste lancée avant une mise à jour de cue peut encore viser un ancien preset. Dans ce cas, la suppression simple est refusée jusqu’à la fin de la lecture concernée ou au remplacement des liens. Un STOP avec fondu retire la piste de cette liste dès son arrêt. Le fondu de sortie utilise la valeur déjà capturée.

Les [macros](extensions.md) sont des suites de commandes futures. Leurs numéros littéraux, par exemple dans `USE 8`, ne sont ni comptés ni réécrits. Contrôler les macros concernées avant de réutiliser un numéro. Les anciennes exécutions du journal conservent leur sens.

## Protocole du moteur

`REFS numéro début tag` accepte un numéro de preset de 1 à 65 535. Le début est un index à partir de zéro. Le début et le tag sont des entiers décimaux non signés de 64 bits. Une lecture renvoie jusqu’à 64 liens. Au-delà de la fin, la page est vide avec le début demandé. La lecture ne modifie ni le journal ni la révision.

L’ordre est déterministe. Le direct précède l’aveugle, puis viennent les palettes par numéro croissant. Les séquences et les cues viennent ensuite par numéro croissant, avec saisies manuelles, lignes puis calculs figés. Les pistes en cours ferment la liste par séquence. Dans une cue, chaque collection est ordonnée par ID de projecteur ou numéro de ligne. Les éléments ont la forme `origine@adresse@cible@décalage`. Les champs `total` et `live` portent sur toutes les pages. `live` compte les liens de lecture et est inclus dans `total`.

Voici une réponse du moteur pour une cue et sa piste déjà lancée.

~~~text
OK REFS #31 id=1 kind=ABS attr=DIM value=12000 blind=0 start=0 total=2 live=1 MANUAL@3:8@1@-500 LIVE@3:8@1@-500 playback=1:1 revision=7
~~~

La session Rust renvoie le contenu à partir de `REFS` jusqu’au dernier lien. Le processus ajoute `OK`, `playback=S:C` et `revision=R`. S est le numéro d’ordre du dernier lancement. C est le nombre de séquences en cours, même si certaines n’utilisent pas ce preset. Un nouveau GO modifie S, y compris lorsqu’il relance la même cue. Un arrêt de piste diminue C. Deux pages ne sont comparables que pour une même connexion, une même révision et un même état de lecture.

Pour une écriture depuis un pupitre, transmettre `REFEDIT R S:C UNPRESET numéro [RELINK autre_numéro]` avec les valeurs lues. Pour la réponse ci-dessus, `REFEDIT 7 1:1 UNPRESET 1 RELINK 2` déplace les liens si le preset 2 est un absolu DIM et que le contexte est toujours identique. Une lecture périmée impose de reprendre la consultation. Seule l’opération interne réussie est enregistrée. Une commande `UNPRESET` saisie directement reste soumise aux vérifications de mode, de cible et de liens. Elle ne porte aucun témoin de contexte du pupitre.

## Sauvegarde, annulation et lecture

Les données du spectacle conservent chaque retrait dans l’ordre du journal. À la relecture, le moteur distingue les différentes utilisations successives d’un même numéro. Les pistes lancées, leurs positions et leurs liens temporaires ne figurent pas dans le fichier. Une ouverture à froid ne déclenche aucun GO.

Lors d’une reliaison, une piste active garde son horaire de départ, son décalage et son fondu. Si deux liens différents arrivent sur le même preset, l’annulation retrouve leurs cibles d’origine séparément. Un GO ultérieur remplace cette capture. Si l’annulation traverse la création du preset utilisé par une nouvelle lecture et qu’aucune cible valable ne subsiste, le moteur arrête cette lecture. Cela évite d’associer la piste à une ancienne définition portant le même numéro. Une reliaison ne réécrit pas les anciens journaux.

La consultation et la modification parcourent les collections concernées sur demande. Seuls les 64 liens de la page demandée sont formatés. Le calcul normal des trames lit directement les cibles courantes. Il ne parcourt pas l’historique des retraits. À la reprise d’une lecture entre révisions, les chemins de remplacement se résolvent par numéro et par génération, sans récursion. Une chaîne déjà résolue dans cette révision est raccourcie pour les autres pistes.

## Vérification

`cargo test --release --offline --locked --test preset_refs --test recipes --test relative --test parts -- --nocapture` exerce les usages cachés, les deux couches, les refus sans changement, les limites numériques, le repère de lecture, la sauvegarde puis la relecture et les trames internes de 16 bits. Un cas de 4 096 reliaisons sur 128 pistes mesure aussi la reprise aller et retour. Ces durées locales ne qualifient pas une cadence de sortie sur du matériel externe.
