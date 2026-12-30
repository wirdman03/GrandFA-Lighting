# Conduite de huit PAR et quatre lyres

Le banc show_performance.py reprend le spectacle synthétique de show_transfer.py. Depuis la racine, avec un moteur déjà construit, exécuter la commande suivante en adaptant le chemin du binaire.

```sh
python3 -IB tests/show_performance.py --engine target/release/lanterne -v
```

Le premier essai pilote le moteur par tubes. Le second utilise le superviseur local de répétition, avec un socket privé sur macOS et Linux ou un tube nommé sous Windows. Chaque spectacle, son dossier de réglages et sa bibliothèque sont isolés. La lecture utilise le catalogue fourni. Le banc n’ouvre aucun port de terrain. Il contrôle que les sorties restent désarmées.

## Repères de conduite

Sur l’univers 1, les PAR Shehds à six canaux occupent les adresses 10 à 57. Leurs gradateurs sont virtuels. Les lyres Wash de onze canaux commencent à 101, 112, 123 et 134. Les deux premières cases de la page 1 appellent respectivement la face et les lyres. La page 2 inverse ces deux affectations pour rendre toute confusion de cible visible.

La face est en HTP, priorité 100. La cue 1:1 restitue la palette ambre et UV. La cue 1:2 « Demi-face » ne change que le gradateur. Les lyres sont en LTP, priorité 120. La cue 2:1 place PAN à 0x1234, TILT à 0xABCD, le rouge au maximum et le zoom à 100 sur 255. Le fader des lyres vaut 49 152 sur 65 535, le maître de restitution 4 vaut 32 768 et le grand master 49 152.

| Geste | Six octets de chaque PAR | DIM de chaque lyre |
| --- | --- | --- |
| GO face et lyres | 18 0 0 0 47 96 | 72 |
| NEXT face | 9 0 0 0 24 48 | 72 |
| BACK face puis Flash lyres | 18 0 0 0 47 96 | 191 |
| Solo lyres | 0 0 0 0 0 0 | 191 |
| Relâchement, puis fader lyres à 32 768 | 18 0 0 0 47 96 | 48 |
| Fader lyres à zéro | 18 0 0 0 47 96 | 0 |
| STOP ALL pendant Flash | 0 0 0 0 0 0 | 0 |

Avec le seul fader des lyres à zéro, les octets de position, rouge et zoom restent actifs. **STOP ALL** fait ici revenir les 512 octets à zéro, y compris lors d’un relâchement tardif. Ce constat vaut pour cette conduite sans programmeur actif, sans autre source et sans valeurs de repos personnalisées.

## Critères contrôlés

- Le banc compare les noms, cibles, cues actives, priorités, états, niveaux et contacts de la banque `PLAYBACKS` aux résultats attendus. Il interroge aussi le propriétaire et la valeur sur 16 bits de trois attributs avec `TRACE`. Un NEXT préparé avant pause puis reprise doit être refusé malgré le même numéro de cue et la même révision.
- Le calcul des intensités utilise des fractions et un arrondi à chaque gain. Les deux premières images postérieures à chaque relevé de cadence doivent coïncider avec les 512 octets attendus. Les images reçues doivent progresser dans le temps. Le banc ne recherche pas une image favorable.
- Le rail repart à 0 puis passe à 32 768. Le niveau des lyres reste à 72. À 49 152, le moteur confirme la prise sans variation de sortie. Seul le mouvement suivant à 32 768 amène le DIM à 48. Toutes les images reçues pendant la reprise sont comparées, y compris celles entre les commandes et leurs accusés. Un ancien geste reste refusé après retour à la valeur initiale.
- Deux ruptures ont lieu sans envoyer UP ni RELEASE. Le rattachement exige la même identité de dossier, le même PID et la même identité de naissance du moteur. Après la première rupture, les deux GO, la page 2 et le niveau de fader 32 768 subsistent. Solo et le dernier échantillon de contact disparaissent. Le premier geste éloigné reste sans effet. Un ancien STOP échoue et l’ancien UP ne coupe pas un nouveau Flash.
- Après la seconde rupture, Temp à retrait immédiat s’arrête, la face continue. Un nouveau GO sur les lyres résiste au UP de l’ancien Temp. Après arrêt explicite du moteur et chargement de la sauvegarde manuelle, la page 1 revient au repos et le fader retrouve 49 152. Les empreintes du journal et des réglages du spectacle sont inchangées.

## Limites et points à surveiller au pupitre

Un changement de page envoyé directement au moteur peut laisser un Solo actif sur l’ancienne page. La banque courante ne le signale alors plus. Le test provoque ce cas et utilise le UP de la case et du jeton d’origine. Le pupitre demande déjà le retrait avant son propre changement de page. Si le retrait reste sans confirmation, une indication avec la page et la case d’origine aiderait l’opérateur à comprendre le niveau encore visible.

Conserver le bloc `WING` d’un glissé jusqu’au relâchement. Une nouvelle prise doit rejoindre la cible exacte avant de suivre le doigt. Au rattachement, distinguer clairement le maintien du rendu interne, l’abandon des contacts passagers et l’état des sorties. Une reprise du moteur en mémoire ne prouve aucune réémission physique.

Ce banc utilise les fonctions de commande du pupitre sans ouvrir ses fenêtres. Il ne mesure ni le tactile, ni la cadence de chaque image non transmise pendant la coupure, ni le comportement d’un appareil. La reprise après arrêt forcé du système et l’expiration autonome des contacts au bout de cinq secondes relèvent d’autres essais.

## Remplacer la quatrième lyre

show_replacement.py réutilise ce spectacle. Il fait passer l’aperçu et les accusés du moteur par le contrôleur de modification du patch. La file des messages et la minuterie de la fenêtre sont simulées.

```sh
python3 -IB tests/show_replacement.py --engine target/release/lanterne -v
```

Le mode fourni **AFX LMH460Z · Default** occupe quinze canaux. À 1.101, remplacer la lyre 21 empiéterait sur la lyre 22 à 1.112. L’aperçu puis le moteur contrôlé séparément refusent cette collision. À **1.134**, la lyre 24 peut occuper les canaux 134 à 148. Une demande pendant la lecture est refusée. Après STOP ALL, l’édition conserve le FID, le libellé « Lyre 04 », la pose, le groupe ordonné et les deux cues.

La cue 2:2 modifie uniquement cette lyre. Le banc impose PAN 0x2109 et TILT 0x437B ainsi que quatre intensités différentes. Voici les octets attendus à partir de 1.134 avec le fader enregistré.

| Profil | Octets DMX en décimal |
| --- | --- |
| Wash d’origine | 72 33 9 67 123 73 138 17 200 31 0 |
| AFX après remplacement | 33 67 9 123 0 0 72 73 138 17 200 0 0 0 31 |

Le mode AFX intercale les deux octets fins de PAN et TILT après les deux octets de poids fort. Le DIM passe du canal 134 au 140. Les valeurs logiques des axes, des quatre émetteurs, du zoom et du DIM sont relues sur 16 bits. À chaque reprise du fader, le premier point éloigné et la prise exacte doivent laisser inchangée chaque trame reçue. Le réglage à 32 768 amène le DIM à 48 sur les quatre lyres.

Le banc refuse l’annulation pendant la lecture, puis l’exécute à l’arrêt en une fois. Un aperçu de l’ancienne révision reste refusé même lorsque le profil d’origine est revenu. Après rétablissement, sauvegarde et fermeture, un nouveau moteur doit retrouver une seule édition `LIBMODE`, le mode AFX et le niveau de fader enregistré. La sauvegarde précédente contient le journal Wash et les fichiers de réglages gardent leurs empreintes.

Deux pertes de couleur sont interdites. Le passage du RGBW au CMY du **Martin MAC Viper Profile · 16 bit** change les émetteurs. Le retour de l’AFX à la Wash d’origine supprimerait la roue `COLOR` dès que la cue 2:3 la programme. Dans le second cas, le refus doit indiquer l’attribut et la cue. La valeur 60 reste à 1.145 lors du rappel. Le premier refus pourrait être annoncé dès l’aperçu en comparant les émetteurs des deux profils.

Les vérifications portent sur les commandes et les canaux du logiciel. L’égalité des valeurs numériques ne garantit ni le même angle de visée, ni la même couleur physique, ni la même ouverture optique entre deux modèles.
