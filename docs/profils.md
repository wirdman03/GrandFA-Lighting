# Profils OSCQuery du banc local

Le pair vidéo du moteur peut présenter sept arbres de paramètres différents. `MM PROFILE` et `MM STATUS` indiquent le profil, sa génération et les compatibilités `cue_ready` et `opacity_ready`. Le changement prend effet dès la commande. `MM QUERY` relit ensuite le document JSON sur une connexion HTTP interne éphémère. L'explorateur du pupitre affiche le résultat de cette lecture.

| Commande | Variation simulée | Envois OSC autorisés |
|---|---|---|
| `MM PROFILE DEFAULT` | Deux chemins conformes au [profil de référence](madmapper.md) | Cue et opacité |
| `MM PROFILE MISSING` | Branche des cues absente | Opacité |
| `MM PROFILE RENAMED` | opacity devient alpha | Cue |
| `MM PROFILE TYPE` | La cue attend un flottant | Opacité |
| `MM PROFILE READONLY` | La cue passe en lecture seule | Opacité |
| `MM PROFILE RANGE` | Opacité limitée à 0…0,5 | Cue |
| `MM PROFILE EMPTY` | Aucune cible | Aucun |

Le moteur valide le chemin, le type, le droit d'écriture et la couverture de **toute la plage** de commande avant d'émettre. Même une opacité de 0,1 est refusée sous RANGE afin de ne pas tronquer une course ultérieure. Une affectation de cue demeure dans le spectacle. Si l'envoi lié échoue, le GO lumière peut déjà être appliqué. Le blocage vidéo ne coupe aucune sortie lumière. Les messages MIDI simulés suivent leurs propres affectations.

Chaque changement effectif du profil invalide l'horodatage de réception et les déclenchements antérieurs encore en attente, y compris après retour au premier profil. Les valeurs déjà reçues demeurent visibles comme dernier état connu. Un retour au profil compatible autorise seulement de nouvelles commandes. Répéter le profil courant ne change pas sa génération. Le choix du profil concerne le simulateur en mémoire et ne figure pas dans le journal.

`MM QUERY OFF` simule une panne HTTP isolée. Les contrôles OSC restent fondés sur le profil de simulation courant, y compris si ce profil change pendant la panne. `MM QUERY ON` rétablit la disponibilité HTTP. Aucun de ces changements ne lance une cue.

## Vérifications

```sh
export TMPDIR="$PWD/.tmp" CARGO_INCREMENTAL=0
cargo test --offline --locked --bin lanterne mapper::tests
```

Les tests comparent les réponses HTTP, vérifient les compteurs d'échanges OSC et simulent un événement ancien lors du retour au profil par défaut. Les sept réponses ont également été lues par `ui.oscquery.inspect_tree` et comparées aux deux indicateurs du moteur.

Ces variantes sont fictives. Le répondant partage son modèle de données avec la validation des envois. Le moteur Rust ne découvre aucun serveur tiers et ne traite pas de document arbitraire reçu du réseau. Le contrôle de documents JSON externes par le pupitre reste informatif. Aucun comportement de MadMapper réel n'est certifié par cet essai.
