# geneacine

Une application web personnelle pour explorer, compléter et raconter un arbre généalogique, avec des agents d'IA qui cherchent dans les archives et disent honnêtement ce qui est prouvé.

En construction. Le dépôt ne contient qu'une famille fictive.

```
scripts/test.sh   # tout vérifier
scripts/dev.sh    # http://127.0.0.1:8200, avec la famille fictive
```

L'application demande un mot de passe. Pour le choisir ou le remplacer, ce qui déconnecte tous les appareils :

```
uv run --project backend geneacine mot-de-passe
```

Il va dans le même `GENEACINE_DATA` que l'arbre. L'application ne répond que sous les noms `127.0.0.1` et `localhost` ; `GENEACINE_HOSTS=nom.exemple` en ajoute d'autres, séparés par des virgules.

Le fond de la carte vient de [Natural Earth](https://www.naturalearthdata.com), dans le domaine public ; l'application le sert elle-même. Les noms des villes et des régions ne sont pas dans le dépôt : `scripts/dev.sh` les télécharge une fois, ou `scripts/map_data.sh --names` avant de construire l'interface. Sans eux, la carte ne nomme que les pays.

Les noms des régions qui servent aux origines viennent du [CLDR](https://cldr.unicode.org) d'Unicode : `scripts/dev.sh` les télécharge aussi une fois, ou `scripts/region_names.sh`. Sans eux, une région est dite comme le lieu l'écrit, sans son histoire.

Lire un arbre exporté par Gramps (`.gramps`), autant de fois que voulu :

```
GENEACINE_MEDIA=dossier/des/documents uv run --project backend geneacine importer arbre.gramps
```

L'arbre est rangé dans `GENEACINE_DATA` (par défaut `~/.local/share/geneacine`). Pour essayer avec la famille fictive : `GENEACINE_DATA=/tmp/essai GENEACINE_MEDIA=demo/media`, et `demo/famille.gramps`.

Pour voir les documents, l'application a aussi besoin de `GENEACINE_MEDIA` quand elle tourne. Elle les lit sans jamais les modifier ; les vignettes vont dans `GENEACINE_DATA/images`, qui peut être supprimé et ne doit pas être dans `GENEACINE_MEDIA`.

Chaque image est dessinée par un processus auquel Linux ferme tout le reste de la machine. Il faut pour cela un noyau avec Landlock (5.13 ou plus récent) ; sans lui, l'application marche quand même et le dit dans son journal au démarrage. Si seccomp manque aussi, elle ne montre aucun document.

À côté de la base, `arbre.ged` contient tout l'arbre en GEDCOM 5.5.1, réécrit après chaque changement. `geneacine verifier` contrôle qu'il redonne exactement le même arbre ; `geneacine importer arbre.ged` le relit dans un dossier vide. Il contient aussi les vivants et ce qui est confidentiel : il se garde, il ne se partage pas.

Un agent qui cherche dans les archives passe par cinq commandes, qui répondent en JSON : `geneacine chercher`, `lire`, `lieux` (ceux qui n'ont pas de coordonnées) et `journal` lisent l'arbre, vivants compris, sans rien dire de ce qui est confidentiel ; `geneacine lot recherche.json` vérifie ce qu'il a trouvé et dit ce qui serait écrit, ou toutes les raisons du refus. Avec `--ecrire`, le lot entre en entier ou pas du tout. `geneacine lot --help` décrit le fichier, avec un exemple complet.

## Laisser les recherches avancer seules

`scripts/deploy.sh` pose, à côté de l'application, une minuterie qui lance `geneacine travailler` toutes les cinq minutes. Claude cherche, Codex relit les mêmes pièces, et seul ce qui est confirmé entre dans l'arbre comme prouvé. Il faut `claude` et `codex` installés et connectés sur la machine ; la mise en service dit s'il en manque un.

- **Allumer** : dans l'application, « Recherches », choisir les heures et le nombre de questions par nuit, puis « Allumer ». Avant cela, la minuterie tourne sans rien chercher.
- **La lecture des documents** n'attend pas les recherches : dès la mise en service, chaque page de chaque document part chez OpenAI (Codex), ou chez Anthropic (Claude) quand Codex n'a plus de quota, une page par quart d'heure au plus, jour et nuit. Les actes qui parlent de personnes vivantes partent aussi ; seuls restent les photos, ce que vous avez marqué confidentiel et ce qui ne s'ouvre pas. « Recherches » dit combien sont lus, combien attendent, et met les lectures en pause.
- **Le tri des événements de l'arbre** (grave, marquant ou courant), pour les « Fun facts », prend de temps en temps la place d'une page. Ce qui part : la sorte et la description des événements des ancêtres, par lots mélangés, sans dire de qui, quand ni où ; rien de ce qui touche une personne confidentielle ou présumée vivante. La même pause l'arrête.
- **Mettre en pause** : au même endroit. La recherche en cours s'arrête et reste en tête de la file. Pour retirer aussi la minuterie : `systemctl --user disable --now geneacine-recherches.timer`, que la prochaine mise en service remettra.
- **Dire comment chercher** : au même endroit, « Mes consignes ». Claude les reçoit à la recherche suivante, en plus de ses règles ; Codex ne les a pas. Celles qui nomment une personne confidentielle sont refusées, ou retenues si elle l'est devenue depuis.
- **Une autre session programmée**, qui cherche déjà les mêmes ancêtres, prend les mêmes quotas : la mettre en pause là où elle a été programmée le jour où celle-ci s'allume. Ce qu'elle a écrit dans l'arbre y reste.
- **Changer de modèle** : dans `~/.config/geneacine/env`, `GENEACINE_CLAUDE="sonnet"` ou `GENEACINE_CODEX="…"`. Le prochain appel en tient compte. Sans ces lignes : `opus` et `gpt-6.3-astra`.
- **Mettre l'application à jour** ne coupe pas une recherche : elle finit avec sa version.

Où regarder :

```
journalctl --user -u geneacine-recherches -g '^(Recherche|Lecture|Arrêt)' -n 20    # ce qui a avancé, ce qui a échoué
systemctl --user list-timers geneacine-recherches.timer                    # le prochain départ
sqlite3 -readonly ~/.local/share/geneacine/application.sqlite 'SELECT * FROM call ORDER BY id DESC LIMIT 20'
```

La table `call` a une ligne par appel d'un modèle : `done`, `quota`, `absent` (pas installé ou pas connecté), `late` (45 minutes dépassées), `stopped` (en pause ou retirée), `cut` (arrêt brutal), `unreadable`, `failed` (souvent une option que le modèle ne connaît plus après une mise à jour), `withdrawn` (la personne est maintenant confidentielle). Une ligne vide : l'appel est en cours. Rien de tout cela ne montre un nom.

## Revenir en arrière

Une copie de l'arbre est gardée avant chaque écriture, sauf pour une session de recherche, qui n'en fait qu'une avant son premier lot, et pour une suite de portraits, une par quart d'heure. Les 50 dernières restent, et la première de chaque jour pour les 30 derniers jours qui en ont. `geneacine revenir` les liste ; `geneacine revenir <copie>` dit ce qui changerait et ce qui serait perdu ; avec `--ecrire`, la copie prend la place de l'arbre, qui est lui-même gardé comme une copie. La commande montre des noms : elle ne répond que dans un terminal. L'application peut rester ouverte.

Si `arbre.sqlite` est abîmé ou perdu, la commande ne peut pas s'en servir. Arrêter l'application, sortir de `GENEACINE_DATA` tous les fichiers `arbre.sqlite*`, puis y copier la dernière copie de `copies/` sous le nom `arbre.sqlite`.

## Reprendre l'ancien dossier de recherche

Un dossier de recherche d'avant l'application, celui dont `GENEACINE_MEDIA` lit les documents, peut être archivé une fois ce qui sert encore copié à côté de l'arbre :

```
geneacine reprendre dossier            # dire ce qui serait repris, sans rien faire
geneacine reprendre dossier --ecrire   # le faire, puis contrôler
```

- **Les documents** (images, PDF, et tout ce que l'arbre cite) vont dans `GENEACINE_DATA/originaux`, avec leurs chemins. `originaux_non_cites.txt` liste ceux que l'arbre ne cite pas.
- **Les notes** (Markdown et `.txt`) vont dans `GENEACINE_DATA/notes`. Aucune recherche ne les reçoit.
- **Les questions encore ouvertes** de son `roadmap.toml` sont mises de côté dans « Recherches » : aucune ne part sans « Reprendre ». Celle qui nomme une personne présumée vivante n'entre pas.
- **Le reste** n'est pas repris : la commande dit combien.

L'ancien dossier n'est jamais modifié et ses liens ne sont pas suivis. Relancée, la commande ne prend que ce qui est nouveau ; un fichier qui a changé est copié à côté du premier, sous un autre nom. Il faut relire les questions avant de les lancer : le seul prénom d'un vivant n'y est pas reconnu. La commande finit par dire si l'arbre dépend encore de l'ancien dossier. Sinon, elle donne la ligne `GENEACINE_MEDIA=…` à mettre dans `~/.config/geneacine/env`, puis `systemctl --user restart geneacine`. Elle montre des noms : elle ne répond que dans un terminal.

## Outils

Il faut [uv](https://docs.astral.sh/uv/) et Node 22 ou plus récent. Licence MIT.
