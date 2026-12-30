# Manier deux faders

Les rails de **Vues → Exécuteurs** pilotent les niveaux de séquence de la page active. Leur effet sur la sortie est immédiat une fois le niveau repris. Ils ne lancent aucune cue. Leur position reste transitoire dans le moteur. Utiliser le réglage de fader du spectacle pour enregistrer un niveau durable.

## Conduite

1. Relâcher les touches des exécuteurs. Ouvrir **Faders tactiles**. Les huit rails apparaissent en pause. Vérifier le numéro de page, les adresses séquence et cue, les pourcentages et les niveaux sur 65 535. **LECTURE** désigne la cue actuellement jouée.
2. Choisir **Activer les rails**. Le pupitre relit la page. Attendre **EN DIRECT**. Une piste libre reste indisponible.
3. Toucher la piste à hauteur de la barre du niveau, ou la rejoindre par un glissement vertical. Une flèche indique le sens de reprise. Déplacer le doigt d’au moins cinq pixels. Le cadre jaune indique la recherche ou l’attente de prise. **PRIS** en vert confirme la prise par le moteur.
4. Sous Windows, poser un second doigt sur un autre rail affecté à une autre séquence. Les deux niveaux évoluent indépendamment. Deux cues d’une même séquence partagent le même fader. Le second contact sur cette séquence est donc ignoré.
5. Surveiller la barre pleine et le pourcentage du moteur. Le cadre suit le doigt. Pour obtenir exactement zéro ou le plein niveau, maintenir le doigt au bout de la course jusqu’à la confirmation du niveau.
6. Lever un doigt termine son geste. L’autre rail reste disponible. **Suspendre** ou **Échap** arrête les deux gestes. **Retour aux touches** réaffiche la conduite classique. Si les rails sont encore actifs, le premier appui les suspend.

Les touches GO, STOP, FLASH, SOLO et Affecter et les raccourcis des huit pistes sont neutralisés tant que les rails sont affichés. La sélection d’un autre espace de travail demande de revenir aux touches. Le réglage **Cibles tactiles agrandies** de l’espace de travail reste indépendant. Aucun choix d’activation tactile n’est enregistré.

## Plateformes

- **Windows 10 et 11 avec Tk win32.** Le mode dédié attend un écran tactile qui livre des contacts distincts et les signale comme intentionnels. Le stylet, la souris et les contacts de confiance insuffisante ne pilotent pas ces rails. Si le pilote est indisponible, retourner aux touches pour utiliser la souris. L’écoute native est limitée au canevas de Lanterne. L’application emploie son identifiant de fenêtre Tk sur le même fil d’exécution. [Identifiant Tk](https://www.tcl-lang.org/man/tcl9.0/TkCmd/winfo.html) et [SetWindowSubclass](https://learn.microsoft.com/en-us/windows/win32/api/commctrl/nf-commctrl-setwindowsubclass).
- **macOS et Linux avec Tk Aqua ou X11.** Le libellé **Tk · un pointeur** annonce la conduite avec une souris ou une pression que le système traduit en clic. Les liaisons Tk usuelles exposent les boutons et les déplacements. Elles ne fournissent pas de couple d’identifiants de doigts à ces rails. [Événements de Tk 8.6](https://www.tcl-lang.org/man/tcl8.6.11/TkCmd/bind.htm) et [événements de Tk 9](https://www.tcl-lang.org/man/tcl9.0/TkCmd/bind.html).
- Les événements indirects d’un pavé tactile ne sont pas interprétés comme deux doigts posés directement sur les rails. Les interfaces natives AppKit et XInput 2.2 ne sont pas raccordées ici. [Types de contacts Apple](https://developer.apple.com/documentation/appkit/nstouch/touchtype/indirect) et [protocole X Input](https://www.x.org/releases/X11R7.7/doc/inputproto/XI2proto.txt).

L’activation Windows installe un gestionnaire sur le seul canevas visible. Les événements de pointeur de cette zone y sont traités sans seconde liaison souris. Le reste du bureau et les autres fenêtres du pupitre conservent leur gestion habituelle. Aucun crochet global, accès réseau, service, enregistrement de coordonnées ni changement des réglages du système. [Traitement de WM_POINTERDOWN](https://learn.microsoft.com/en-us/windows/win32/inputmsg/wm-pointerdown).

## Prévenir un mouvement indésirable

- Le point de contact doit rester dans la même bande. Chaque cible fait au moins 66 pixels de large, avec une séparation de 10 pixels. Les extrémités tolèrent un dépassement vertical de 20 pixels. La vue refuse de s’activer sous 608 × 260 pixels utiles. Un doigt qui passe sur une autre piste ne la reprend jamais.
- Une pression immobile ne transmet aucun niveau. Le départ à trois pixels ou moins du repère compte comme une rencontre du niveau. Plus loin, il faut le franchir. La première commande présente au moteur la valeur exacte du niveau relu. Le mouvement attend sa confirmation. La lecture sur 16 bits évite d’arrondir la prise à la hauteur du pixel.
- Perte de capture, levée du doigt, donnée invalide, sortie du rail ou deux secondes sans nouvelle donnée de contact annulent ce doigt. Un événement de mouvement isolé ne recrée aucun appui. Sous Windows le système peut interrompre un geste sans fournir de remontée ordinaire. [WM_POINTERCAPTURECHANGED](https://learn.microsoft.com/en-us/windows/win32/inputmsg/wm-pointercapturechanged) et [indicateurs de contact](https://learn.microsoft.com/en-us/windows/win32/inputmsg/pointer-flags-contants).
- Déplacement ou redimensionnement de la fenêtre, perte de focus, changement de page ou d’affectation, interruption du moteur et changement extérieur d’un niveau touché suspendent les rails. Relâcher les doigts, vérifier les niveaux et réactiver volontairement. La suspension laisse le dernier niveau accepté dans le moteur. Une commande déjà partie peut avoir été appliquée. Aucun rattrapage, retour automatique ou renvoi après un refus.
- Sous Windows, le pilote lit immédiatement le point brut du message, sans prédiction. Il convertit les coordonnées physiques en coordonnées de la fenêtre, y compris sur un écran secondaire. [GetPointerInfo](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getpointerinfo), [POINTER_INFO](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-pointer_info) et [conversion pour l’écran](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-physicaltologicalpointforpermonitordpi).

## Contrôle des échanges

La page est lue par `WING numéro` toutes les 500 ms. L’activation demande une nouvelle consultation, y compris lorsqu’une lecture plus ancienne était déjà en attente. Chaque geste reste associé à son identifiant, son rail, sa page et sa cible. La file locale accepte 64 événements. Une saturation suspend les rails. Le traitement est demandé toutes les 12 ms. L’interface abandonne les positions âgées de 150 ms, se suspend après un retard de boucle de 250 ms, après 500 ms sans accusé de mouvement et après deux secondes sans état de page.

Chaque rail envoie au plus 30 mouvements par seconde avec un seul accusé attendu à la fois. Un déplacement de la piste 2 de la page 7, affectée à la cue 8:2 et encore à 16 448, sur la révision 71 du spectacle, pourrait donner cet échange.

```text
EXEC 7:2 MOVE 16448 8:2 16448 71 9223372036854775809
OK EXEC 7:2 MOVE 16448 8:2 16448 71 9223372036854775809 captured=true
EXEC 7:2 MOVE 8224 8:2 16448 71 9223372036854775810
OK EXEC 7:2 MOVE 8224 8:2 16448 71 9223372036854775810 captured=true
```

Le moteur vérifie la révision, la page, l’affectation et le niveau attendu avant de toucher à la mémoire de prise. Le dernier nombre est un identifiant pris dans le [bloc de gestes fourni par le moteur](wing.md). La forme historique à sept mots reste disponible sans contrôle de révision. Un accusé ancien ne valide jamais le contact actuel. Un refus `ERR EXEC #9223372036854775810 …`, une réponse incohérente ou `captured=false` sur une commande attendue impose une nouvelle vérification.

## Vérifications reproductibles

Depuis le projet disposant du moteur optimisé et de son répertoire temporaire, exécuter les essais suivants.

```sh
TMPDIR="$PWD/.tmp" python3 -B tests/touch_contacts.py
TMPDIR="$PWD/.tmp" python3 -B tests/touch_ui.py
TMPDIR="$PWD/.tmp" python3 -B tests/wing.py
```

Le premier essai simule les messages Windows, les horodatages, les coordonnées négatives et 10 000 positions en cinq secondes. Le second utilise des fenêtres Tk masquées et le moteur isolé. Deux gradateurs parcourent les couples de codes DMX 128/64, 190/30, 190/0 puis 190/255. Les 510 autres adresses restent à zéro et la sauvegarde manuelle reste intacte. Le troisième conserve les vérifications des touches classiques.

Le pilote Windows est doublé pour ces essais. Le comportement sur un écran tactile physique, la reconnaissance de la paume et la précision lors d’un changement réel de densité d’écran restent à vérifier hors conduite.

## Cycle de vie de la fenêtre sur Windows

Lancer `python -I -B -X utf8 tests/windows_touch.py -v` sur Windows avec Tk. Le test installe le gestionnaire sur son propre canevas masqué. Seul ce canevas reçoit le message d’annulation. Les règles d’installation et de libération sont documentées dans [SetWindowSubclass](https://learn.microsoft.com/en-us/windows/win32/api/commctrl/nf-commctrl-setwindowsubclass), [WM_CANCELMODE](https://learn.microsoft.com/en-us/windows/win32/winmsg/wm-cancelmode) et [WM_NCDESTROY](https://learn.microsoft.com/en-us/windows/win32/winmsg/wm-ncdestroy).
