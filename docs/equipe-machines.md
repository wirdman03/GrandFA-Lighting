# Comparer deux propositions reçues de postes distincts

Le parcours de répétition utilise un moteur Rust,
trois connexions TLS mutuellement authentifiées et trois droits. Le poste
Lecture sert de témoin indépendant des décisions du maître. Le banc commande
le moteur et les [liaisons d’équipe](liaison-equipe.md) sans ouvrir Tk.

## Déroulement à contrôler

Le maître prépare deux gradateurs 16 bits à 40 000 et 24 000 dans la cue 1:1.
En aveugle, il sélectionne les ID 2 puis 1 et fixe les niveaux privés à
50 001 et 50 002. Il sauvegarde cette révision 9.

| Poste | Proposition ou consultation | Contrôle |
| --- | --- | --- |
| 1 · Modèle | `SET DIM 6000 THRU 16000` puis `ADJUST DIM -100 THRU 100` | L’ordre autorisé est 2 puis 1. Les deux valeurs antérieures restent masquées chez l’invité. Un GO ajouté au lot fait refuser le tout. |
| 2 · Édition | Fondu de la cue 1:1 en 1 000 ms et FOLLOW à 2 500 ms | L’invité lit la feuille, sans pouvoir lire le périmètre du modèle ni son lot. |
| 3 · Lecture | Consultation de la même cue | Le moteur refuse sa tentative de proposition. |

Les invités 1 et 2 résolvent chacun un modèle JSON paramétré en mémoire.
Seules les lignes résolues sont transmises. Le maître identifie chaque lot
par son reçu, quel que soit l’ordre d’arrivée. Il exige les deux propositions
sur la même révision et une première lecture de la feuille avant de décider.

1. Tenter une acceptation sans examen et vérifier son refus. Comparer les
   deux lots après `PREVIEW` avec [la comparaison DMX](proposition-modele.md).
   À 500 ms depuis le départ isolé de la cue, les quatre premiers octets sont
   `9C 40 5D C0`. Le lot en aveugle ne change rien à cette trame. Le lot de
   feuille donne `4E 20 2E E0`, soit 20 000 et 12 000. Les 508 octets restants
   valent zéro dans chaque projection. Le journal reste identique.
2. Appliquer le lot en aveugle. La révision passe à 10. L’autre décision est
   refusée et le reçu du poste 2 devient `STALE`. Le poste 1 peut retrouver son
   reçu mais ne peut plus réutiliser son ancien périmètre.
3. Le poste 2 relit la feuille et soumet un nouveau lot avec un autre numéro
   de demande. Le maître le compare de nouveau puis l’accepte à la révision
   11. Le journal contient une seule entrée par lot appliqué.
4. Le poste 3 vérifie les nouveaux temps. Le maître annule le dernier lot et
   présente à nouveau le reçu d’acceptation déjà consommé. La révision 12
   conserve les temps initiaux et son journal correspond octet par octet à
   celui de la révision 10. Après confirmation du poste 3, le maître rétablit
   le lot. Le poste 3 relit les deux nouveaux temps à la révision 13 et le
   maître retrouve le journal de la révision 11.

Les étapes dépendent des reçus observés. Aucune comparaison des horloges des
postes ne décide de la validité d’une proposition. Les demandes de consultation
peuvent être répétées. La présentation volontaire d’un reçu déjà confirmé
vérifie l’absence de double application. Aucune commande restée sans réponse
n’est réémise.

## Reproduire en boucle locale

Avec Python 3.11 ou plus récent, OpenSSL et le moteur sous
`target/release/lanterne`, lancer depuis la racine du projet.

~~~sh
mkdir -p .tmp
export TMPDIR="$PWD/.tmp"
python3 -I -B -S -W error tests/team_hosts.py
~~~

Chaque invité est un processus Python distinct. Les trois écoutes se limitent
à `127.0.0.1` sur des ports éphémères. Une autorité temporaire différente est
créée pour chaque liaison. Les identités et le spectacle sont jetables.
Le test local a réussi, ainsi que les contrôles `team_models_tls.py`,
`proposal_tls.py` et les six tests de `team_transport.py`.

## Préparer les quatre machines virtuelles

Utiliser le [banc isolé à quatre invités](noeuds.md#relève-sur-quatre-machines-virtuelles).
Conserver les marqueurs `peers41-N`, les adresses MAC et les trois liens
virtio directs sans réseau de l’hôte, disque partagé, pont ou sortie externe.
Le rôle 0 reçoit trois cartes. Chaque autre rôle reçoit sa seule carte.

Sur le poste de préparation hors ligne, dans un répertoire temporaire privé
sur support protégé, utiliser [l’outil d’identités](../tools/team_certificates.py).
Pour chaque rôle `i` parmi 1, 2, 3, le constructeur des images peut appeler
la fonction suivante depuis les sources, avec `work` de type `Path`.

~~~python
from tools.team_certificates import create

for i in (1, 2, 3):
    create(work / f"g{i}", f"10.72.{i}.1", [i], 1)
~~~

Chacune des trois autorités couvre un seul invité. La durée est d’un jour.
Vérifier la date des machines. Insérer les identités dans la partie privée
de chaque image, jamais dans le tronc commun.

- Pour le rôle 0, placer le contenu de chaque `gN/maitre` dans `/peers/N`.
  Le dossier contient `ca.pem`, `identite.crt`, `identite.key` et le seul
  certificat public `poste-N.crt` associé.
- Pour le rôle N, placer uniquement le contenu de `gN/poste-N` dans
  `/peers/N`. Ce dossier contient les trois premiers noms ci-dessus avec
  l’identité de cet invité. Restreindre les dossiers à 0700 et les fichiers
  à 0600. Ne conserver aucune clé ni image privée dans les journaux du banc.
- Sous `/app`, prévoir `tests/machine_team.py`, `tests/team_hosts.py`,
  `tests/machine_nodes.py`, `tests/node_gateway.py`, `tests/recovery_mapper.py`,
  `ui/extensions.py`, `ui/team_transport.py` et les modules Python de `tools`.
  Le rôle 0 utilise aussi `target/release/lanterne`. Prévoir BusyBox avec
  `ip`, Python avec TLS 1.3 et ALPN et le pilote virtio_net.

**Uniquement dans les VM jetables**, exécuter la même commande dans chaque
invité. Démarrer d’abord le rôle 0 et attendre `TEAM READY` avant de lancer
les trois postes.

~~~sh
cd /app
LANTERNE_MACHINES=peers-disposable python3 -I -B -S -u tests/machine_team.py
~~~

Le lanceur invité vérifie l’identité du rôle, les
dossiers et les cartes avant leur activation. Le rôle 0 écoute séparément sur
chaque adresse `10.72.N.1` au port 17435. Le poste N utilise `10.72.N.2`.
Exiger quatre sorties de code zéro et les confirmations `TEAM OK MASTER`,
`TEAM OK MODEL`, `TEAM OK EDIT` et `TEAM OK READ`.

La validation en boucle locale ne qualifie pas le parcours VM. Le banc
sérialise les trois liaisons vers un même registre. Il ne démontre ni
l’ouverture simultanée de trois interfaces réseau depuis la fenêtre du
pupitre, ni une reprise après panne du maître, ni l’émission DMX physique.
