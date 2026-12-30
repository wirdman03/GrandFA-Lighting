# Reprendre les recettes après un changement de moteur

**Relis les cibles avant de reprendre une fusion, même si la révision affichée
est la même.** Deux moteurs peuvent attribuer le même numéro de revue à des
groupes différents. Un retour au premier moteur ne rétablit aucune confirmation.

## Au pupitre

1. Relâche le bouton. Si une fusion est déjà partie, vérifie les cues sur le
   moteur qui a reçu l’ordre. Échap n’annule pas une écriture déjà traitée.
   Le pupitre ne la renvoie pas à la reconnexion.
2. Pour un lot, choisis **Lire la séquence**. Contrôle les membres du groupe et
   le détail des liens. Si tu as reçu une proposition, rouvre-la sur ce moteur.
   **Retenir ce lot** sélectionne les cues à revoir. Il reste à prévisualiser,
   vérifier et confirmer.
3. Pour une seule cue, choisis **Actualiser** puis **Prévisualiser**. En mode
   remplacement, vérifie les saisies que le calcul effacera avant de confirmer.
4. Une fusion validée modifie le spectacle. Les pistes déjà parties gardent
   leurs valeurs. Le prochain GO de la séquence reprend les nouveaux liens.

Dès que la fenêtre constate une perte de liaison ou un autre processus, elle
retire son aperçu et les accords en cours. Les réponses tardives ne valident
pas la nouvelle lecture. Une [simulation de fondu](recettes-fondu.md)
ne porte que sur l’univers demandé et la séquence étudiée.

## Rejouer la bascule

Lancer le banc à la racine des sources avec
Python 3.10 ou plus récent, Tk et le moteur correspondant dans `target/release`.
Les deux moteurs travaillent dans des dossiers temporaires distincts. Leurs
témoins internes restent en boucle locale. Les fenêtres Tk sont masquées.

```sh
python3 -X utf8 -B tests/recipe_engine_swap.py
```

Le [conflit de groupe](recettes-conflit-groupe.md) se joue ici sur deux
processus. Les deux répondent à l’identique à la lecture de la séquence 7 et
au premier aperçu des cues 2.5 et 4.125, révision 55, ticket 1. Le groupe 7
vise 2 et 5 sur A, 2 et 3 sur B. Les six trames simulées de l’univers 1
coïncident. L’import de la proposition v7 de A sur B doit pourtant refuser
les liens différents.

Le banc vérifie les deux trames complètes de 512 octets du mélange, les
origines et les journaux. Voici les octets qui distinguent les trois états.

| Ordre reçu sur le moteur | U2, 1 à 4 | U2, 505 à 508 |
|---|---|---|
| Ancienne confirmation écartée puis GO, liens 1 et 2 | `48d400d6` | `00000000` |
| GO avant la nouvelle fusion de A, jusqu’au GO suivant | `48d400d6` | `00000000` |
| Fusion de A puis GO, liens 2 et 5 | `48d400d6` | `a732f457` |
| Fusion de B puis GO, liens 2 et 3 | `503300b1` | `00000000` |

L’ancienne confirmation ne crée aucune sauvegarde automatique. Après nouvelle
lecture et confirmation, les deux cues occupent une seule entrée du journal.
Annuler puis rétablir reproduit les fichiers attendus à l’octet près.

Le banc maintient volontairement la fenêtre ouverte et remplace son processus
de référence entre deux gestes. Une action, une réponse ou un contrôle de
liaison doit rendre le changement observable. Une substitution entièrement
invisible entre deux contrôles échappe à cette vérification. Ce scénario ne
mesure ni la reconnexion physique ni les sorties d’un équipement de scène.
