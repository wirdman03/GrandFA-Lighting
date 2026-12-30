# Suivre deux pistes sous timecode externe

Dans les tranches du [bandeau du pupitre](bandeau.md), choisir les deux séquences à surveiller. Ouvrir **Vues → Frise de timecode…**, laisser **Piste** à `0`, puis activer **Suivre**. Les pistes consultées dans le bandeau restent aussi modifiables pendant le suivi. Aucune commande de départ ou de recalage n’est nécessaire pour lire ces indications.

## Distinguer le repère, la cue et le niveau

Le drapeau ambre représente la cue programmée à une heure donnée. Dans la marge gauche de la [frise](timeline-ui.md), le témoin de la séquence indique la lecture du bandeau.

| Témoin | Interprétation |
| --- | --- |
| **Cue 20** en vert | La séquence joue la cue 20. Un FOLLOW a pu quitter la cue du dernier repère. |
| **Gel 20** en ambre | La lecture locale de cette séquence est suspendue dans la cue 20. La courbe de niveau peut encore modifier le gradateur. |
| **Arrêt** | La séquence existe sans cue active. |
| Marge sans témoin | La piste ne figure pas dans le bandeau, le suivi est interrompu ou son état reste à vérifier. Ne pas en déduire que la sortie est noire. |

Les deux tranches peuvent viser la même séquence. Elle n’apparaît qu’une fois dans la frise. Les autres pistes gardent tous leurs repères et courbes. Les témoins ne remplacent pas [l’attribution des niveaux](mix-ui.md) ni les trames du Mur DMX. Une autre lecture ou le programmeur peut prendre la main.

## Vérifier une perte ou un saut

La grande heure et la ligne rose donnent la position utilisée par le moteur. **Brut** rappelle la dernière étiquette décodée. La ligne de source reprend le réglage signé de la [compensation](latence.md) et le sens du mouvement.

- **ART → +20 ms** signifie 20 ms d’avance dans le sens de lecture. Une étiquette ArtTimeCode à 1 280 ms donne 1 300 ms à réception. En l’absence d’autre position, le moteur avance au plus 250 ms supplémentaires et signale **Source perdue** à 1 550 ms.
- **LTC ← +25 ms** pour une étiquette à 1 400 ms donne 1 375 ms à réception, puis 1 125 ms si la perte persiste. L’avance se compte vers les temps décroissants.
- **MTC · fixe** désigne une localisation Full Frame. La tête est sur la position annoncée, sans décalage ni avance. **SYNC** désigne la position simulée.
- **Sans étiquette** signale une synchronisation pour laquelle le relevé ne fournit pas de position brute de ces quatre familles. La frise n’identifie ni le port ni le matériel.
- **Instantané** conserve l’heure du dernier relevé sans information de source actualisée. Le zoom, le déplacement manuel de la frise et la fermeture arrêtent le suivi de la fenêtre. Les lectures du moteur restent indépendantes.

La perte du timecode fige la position et les gains temporels. Les fondus et les FOLLOW déjà engagés continuent selon leur horloge locale, sauf gel de la séquence. Une étiquette répétée n’entretient pas la référence. Une [correction tardive](reprise-externe.md) peut ajuster les niveaux sans rejouer les repères. Après un [FOLLOW](repere-follow.md), rechercher le même repère conserve la cue atteinte. Un nouveau franchissement sur une piste voisine peut déclencher celle-ci seule.

Pour déplacer ensemble deux courbes et deux repères, activer **+ Groupe**, sélectionner les quatre points, choisir **Décaler…**, vérifier l’aperçu puis **Appliquer le lot**. Les courbes changent le gain dès l’application, y compris pendant un gel. Les repères régissent les prochains passages. Une annulation rétablit les quatre positions. La frise relit sa page sans rejouer les cues.

## Fraîcheur et limites

**Suivre** remplace la lecture anonyme de `TC STATUS` par `TC LATENCY numéro`, au plus quatre lectures périodiques par seconde, une en attente à la fois. La fenêtre Compensation et la frise partagent le compteur de demandes. Les réponses de la frise sont réservées à leur appelant. Une lecture manuelle de `TC STATUS` conserve son propre retour. Avant ce changement, une réponse différée de l’ancien suivi pouvait déplacer la tête de 0 à 52 340 ms et consommer la nouvelle demande.

Une réponse âgée de 1,25 s ou plus est rejetée. Sans réponse, le suivi s’interrompt après deux secondes. Une révision plus récente retire les aperçus et impose une relecture de la page. Une déconnexion retire les témoins et désactive **Suivre**. Après rattachement, le réactiver volontairement.

Les indications de cue reprennent le relevé déjà reçu par le bandeau, sans interrogation supplémentaire. Le bandeau et la position ont des cadences distinctes. Les échantillons ne sont pas simultanés. Les deux lectures doivent provenir du même moteur et de la même révision. Le bandeau doit encore viser les mêmes pistes et dater de moins de 1,6 s. Après un changement de source, de sens, de mode ou un franchissement d’un repère de la page, les témoins peuvent s’effacer brièvement le temps du nouveau relevé. Des départs plus courts que la cadence d’affichage peuvent échapper à l’écran.

## Parcours vérifié

Les tests utilisent deux gradateurs 16 bits et des liaisons vidéo simulées sur un moteur privé. Le premier repère de la piste 1 lance la cue 10, suivie automatiquement de la cue 20. Les fondus des deux cues 20 durent 60 et 50 secondes. Le banc les passe à 157 % et 83 %, décale quatre points de 100 ms pendant la lecture puis gèle les deux séquences. Il calcule les valeurs à partir des centièmes de milliseconde réellement joués, contrôle l’origine des niveaux et compare les trames entières aux paliers.

| Position du moteur | Piste 1 | Piste 2 | Départs vidéo cumulés |
| ---: | --- | --- | ---: |
| 800 ms après perte de SYNC | Cue 20 | Cue 10 | 3 |
| 1 550 ms après perte d’ART | Cue 20 | Cue 20 | 4 |
| 1 550 ms après décalage, gel, annulation et rétablissement | Gel 20 | Gel 20 | 4 |
| 1 280 ms par MTC fixe puis 1 125 ms après perte de LTC en arrière | Gel 20 | Gel 20 | 4 |
| 725 ms après franchissement arrière | Gel 20 | Cue 10 | 5 |
| 3 750 ms après saut avant sous ART | Cue 30 | Cue 30 | 7 |
| 0 ms par MTC fixe | Arrêt | Arrêt | 7 |

À 3 750 ms, les deux mots valent 18 463 et 2 661. Le retour à zéro libère les deux pistes. Un autre parcours ferme puis rouvre la frise et réinjecte un ancien retour pendant le nouveau suivi. Il vérifie aussi qu’un changement des tranches ne touche pas à la saisie du numéro de cue.

Pour rejouer sur une copie de travail avec le moteur optimisé dans `target/release` et un environnement Tk disponible, les fenêtres restent masquées.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -B -W error tests/timeline_ui.py
python3 -B -W error tests/pistes_externes.py -v
~~~

Les signaux MTC, LTC et ArtTimeCode sont fabriqués en mémoire et transmis par les tubes du processus. Ces contrôles attestent les décisions du moteur et ses octets internes. La réception par un projecteur ou par MadMapper nécessite une vérification séparée.
