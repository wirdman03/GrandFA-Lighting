# Préparer les valeurs GDTF entre blocs

Un canal maître peut changer la fonction de plusieurs pixels ou d’une roue
locale. Pour préparer le réglage, pars d’un lien **Entre blocs** du
[relevé GDTF](gdtf-liens.md). Le plan rassemble le maître racine, les
canaux qui en dépendent et leurs descendants. Il inclut aussi les autres
branches du même maître. Chaque couple ID et attribut apparaît une seule
fois.

## Quels appareils sélectionner ?

Prends l’ancre du montage et ajoute le numéro du bloc moins un pour
retrouver son ID. Sélectionne exactement les ID visés par le plan, dans
l’ordre de ton choix. Un même ID peut porter plusieurs attributs à régler.
L’ancre sert à identifier le montage. Si ses canaux sont indépendants du
lien, elle reste hors de la sélection.

Par exemple, sur une tête commune et trois pixels, l’ID 41 porte la
couleur et la roue de gobos. La couleur commande la roue, qui commande le
vert de chaque pixel. Les quatre ID 41, 42, 43 et 44 doivent être
sélectionnés pour préparer ces cinq valeurs.

| Ordre | ID | Attribut | Code DMX saisi | Fonction ou plage proposée | Niveau absolu |
|---|---|---|---|---|---|
| 1 | 41 | COLOR | 32768 | Choix | 32768 |
| 2 | 41 | GOBO | 127 | Mobile | 32639 |
| 3 | 42 | G | 127 | Fixe, A | 32639 |
| 4 | 43 | G | 128 | Fixe, B | 32896 |
| 5 | 44 | G | 255 | Fixe, B | 65535 |

Dans cet exemple synthétique, la roue passe sur **Mobile** à partir du
code couleur 32768. Chaque pixel dépend du code brut de la roue. Avec
127 sur la roue il reste sur **Fixe**. Avec 128 il passe sur **Mobile**,
quelle que soit la fonction affichée pour la roue.

## Que vérifie le plan ?

- Le mode et le lien viennent de la même lecture. Le patch doit correspondre
  à la projection de ce mode, y compris son empreinte, ses profils, ses
  blocs et ses départs. Le patch et la sélection doivent partager la même
  révision et une révision suivante doit être disponible.
- Saisis un entier par canal dans l’ordre affiché, d’abord la racine puis
  les niveaux successifs. Entre enfants du même maître, l’ordre vient du
  relevé. Un code de 0 à 255 sur 8 bits donne un niveau multiplié par 257.
  Sur 16 bits, le niveau conserve le code de 0 à 65535, même si les deux
  octets sont inversés ou séparés dans le profil.
- Vérifie **Direct** ou **Aveugle**, les ID et les valeurs avant
  confirmation. Une autre sélection, un autre relevé ou un changement de
  session demande de reprendre le contrôle. Une ambiguïté, un cycle, une
  saisie manquante ou une sélection partielle bloque le plan entier.
- La limite est de 2 à 128 couples ID et attribut, sur au moins deux ID
  distincts. Le plan refuse une commande dépassant 4096 octets avec sa
  garde de révision. Aucun fractionnement automatique.

Le plan ne lit aucune sortie et n’émet aucune commande. Les niveaux
décrivent les valeurs absolues proposées avant corrections et mélange.
Le calcul de plage ne garantit donc pas le niveau physique d’un appareil.

## Contrôle reproductible

Dans `ui.gdtf_targets`, `component(mode, link)` donne la liste ordonnée
des cibles. `resolve(mode, link, codes)` associe à chaque code la plage
du fichier. `choice(book, mode, link, scene, grid, anchor, codes)` vérifie
le contexte et prépare un `Choice` de type `BLOCKS` pour
`PROGEDIT <révision> SETCELLS`. Pour `resolve` et `choice`, les codes
forment un tuple immuable dans l’ordre donné par `component`.
La validation finale doit comparer la proposition recalculée et
l’identité de la session avec celles de l’aperçu.

Depuis la racine du projet, avec le module de projection, les
essais utilisent des archives synthétiques
M2 à M5 en mémoire. Ils ne démarrent ni moteur ni fenêtre.

```sh
python3 -X utf8 -B tests/gdtf_targets.py -v
```
