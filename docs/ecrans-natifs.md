# Écrans du pupitre sous Windows et Linux/X11

Dans le menu d’une fenêtre, l’écran 1 est le principal. Les autres zones sont classées par abscisse puis ordonnée. Les écrans en miroir de mêmes coordonnées et taille donnent une seule destination. Les coordonnées signées restent celles du bureau, même à gauche ou au-dessus du principal. Le numéro de menu reste local à ce relevé. Les espaces sauvegardent toujours des positions, sans numéro de série ni identité matérielle.

En cas de doute, le menu et le rappel manuel utilisent le bureau logique Tk. La veille automatique oublie la confirmation en attente et conserve le dernier relevé fiable. Un titre auparavant accessible qui disparaît interrompt le geste au premier relevé fiable. Deux relevés identiques consécutifs du nouvel agencement sont nécessaires au rapatriement automatique. Les exceptions existantes pour les vues réduites, agrandies ou en plein écran restent applicables.

La lecture accepte jusqu’à 32 rectangles par relevé, d’au moins 96 × 120. Lanterne garde une marge de 32 unités en haut et 40 en bas. Une barre de tâches latérale ou un gestionnaire de fenêtres peut encore limiter la place. Les coordonnées et tailles Tk sont déjà exprimées en pixels de fenêtre. Multiplier ces valeurs par [tk scaling](https://www.tcl-lang.org/man/tcl8.6/TkCmd/tk.htm), qui convertit les points typographiques en pixels, déplacerait les fenêtres à tort. Lanterne ne modifie ni cette échelle ni le mode DPI du processus.

## Windows et Wine

[EnumDisplayMonitors](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-enumdisplaymonitors) sans contexte ni découpage donne les rectangles du bureau virtuel. Lanterne vérifie chaque rectangle avec [MONITORINFO](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-monitorinfo) et le drapeau principal. Les [métriques système](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getsystemmetrics) doivent rester identiques avant et après l’énumération. Elles doivent confirmer le principal à l’origine et sa taille Tk, les limites du bureau et un nombre de moniteurs visibles compatible avec les éventuels doublons. Une différence, un rappel interrompu ou une énumération incomplète invalide le relevé.

Une édition embarquée sans ctypes ou sans son extension native conserve le repli Tk. User32 est demandé dans le répertoire système. Les métriques agrégées ne suffisent pas à certifier chaque position sur un bureau à DPI mixtes ou à reconnaître le matériel derrière un pilote de duplication.

## Linux avec Tk X11

Lanterne interroge les zones actives du serveur [RandR 1.5](https://github.com/NetBSD/xsrc/blob/trunk/external/mit/xorgproto/dist/randrproto.txt#L1517) via [XRRGetMonitors et XRRFreeMonitors](https://github.com/openbsd/xenocara/blob/master/lib/libXrandr/include/X11/extensions/Xrandr.h#L519). Une zone logique peut couvrir plusieurs sorties. Sur Xwayland, seuls les rectangles exposés par X11 sont connus. En l’absence d’indication de principal, il faut une seule zone contenant l’origine. L’enveloppe doit avoir les dimensions de la racine Tk. Un bureau virtuel plus grand que les zones actives entraîne donc le repli.

La lecture emprunte la connexion de la fenêtre principale pendant l’appel sur le fil principal du pupitre. Elle utilise [interpaddr de CPython](https://github.com/python/cpython/blob/3.13/Modules/_tkinter.c#L2787), [Tk_MainWindow](https://www.tcl-lang.org/man/tcl8.6.14/TkLib/MainWin.htm) et le premier champ public de la macro Tk_Display dans [tk.h 8.6](https://github.com/tcltk/tk/blob/core-8-6-branch/generic/tk.h#L673) ou [tk.h 9.0](https://github.com/tcltk/tk/blob/core-9-0-branch/generic/tk.h#L684). Le numéro lu par [winfo screen](https://github.com/tcltk/tk/blob/core-8-6-branch/generic/tkCmds.c#L1398) doit correspondre à l’écran par défaut. Aucune ouverture ou fermeture de connexion X, aucun outil externe, aucune commande de configuration. Les pointeurs empruntés ne sont pas conservés.

Le contrôle exige un nom local comme `:99.0`, une extension système _tkinter déjà chargée, RTLD_NOLOAD et une libXrandr.so.2 système qui partage le même symbole XRootWindow. Un nom d’hôte, un chargement incompatible, un environnement LD_LIBRARY_PATH même vide ou un autre adaptateur graphique entraînent le repli. La lecture synchrone dépend de la disponibilité du serveur X de Tk.

## Vérification

Inclure `ui/workspace_displays.py` avec `ui/workspaces.py` dans les distributions. Les essais sur doubles n’utilisent aucun écran.

```sh
python3 -B tests/workspace_displays.py -v
python3 -B tests/gestes_ecrans.py Displays -v
```

Dans une VM de test déjà ouverte, la sonde crée une racine Tk masquée puis la détruit. L’exemple exige une unique zone native. Adapter le nombre au bureau de test. Omettre les deux options pour observer un repli sans l’assimiler à une validation native.

```sh
python.exe -B tests/probe_displays.py --require-native --count 1
DISPLAY=:99 python3 -B tests/probe_displays.py --require-native --count 1
```

La sortie JSON compare les rectangles bruts, deux observations et les destinations manuelles. Un échec d’exigence ou des relevés incohérents rendent un code non nul. Ce contrôle sous Wine ou Xvfb ne qualifie ni un débranchement physique ni le comportement réel aux différentes échelles de chaque moniteur.
