#!/usr/bin/env bash
# Put the commit that is checked out in service, for this user, behind Tailscale.
# Its user reads French. Nothing is open to the Internet: the application listens on this
# machine only, and `tailscale serve` gives it to the devices of the private network.
#   without option  build it beside the one in service, take its place, come back to the
#                   old one if it does not answer
#   --share         only give the address to the private network
# Each version has its own folder in APP: a build that fails changes nothing.
# Beside the application, a timer runs `geneacine travailler`, that searches nothing as
# long as the user has not turned the searches on. It has the documents read by itself, a
# page every quarter of an hour at most, until the user stops that in the application. One
# that is running is not cut: it ends with its own version.
# The browser of the searches is a service apart, that needs Google Chrome and bwrap.
# Without them, or if it does not start, the rest is in service all the same.
# NAME and PORT are for a trial beside the real one.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NAME="${NAME:-geneacine}" PORT="${PORT:-8210}"
# Not 443: Tailscale would take it from the web server of this machine, and the other
# sites could not be reached from the private network any more.
HTTPS=8443
APP="$HOME/.local/share/$NAME-app"
SETTINGS="$HOME/.config/$NAME/env"
UNIT="$HOME/.config/systemd/user/$NAME.service"
SEARCHES="$HOME/.config/systemd/user/$NAME-recherches"
BROWSER="$HOME/.config/systemd/user/$NAME-navigateur.service"
COMMAND="$HOME/.local/bin/$NAME"
KEPT=3

say() { printf '%s\n' "$*"; }
stop() { say "$*" >&2; exit 1; }

host() {
  tailscale status --json 2>/dev/null |
    python3 -Ic 'import json, sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true
}

# This machine does not know its own name: only a device of the network tries it for real.
share() {
  local name funnel given
  name="$(host)"
  [[ -n "$name" ]] || stop "Tailscale ne répond pas."
  if ! timeout 60 tailscale serve --bg --https=$HTTPS "http://127.0.0.1:$PORT" >/dev/null 2>&1; then
    say "L'adresse n'est pas encore ouverte sur votre réseau privé. Deux gestes, une seule fois :"
    say "  1. https://login.tailscale.com/admin/dns : activer « HTTPS Certificates »"
    say "  2. sudo tailscale set --operator=$USER"
    say "Puis : scripts/deploy.sh --share"
    return 1
  fi
  # Serve is for the private network, Funnel for the whole Internet. In doubt, it closes.
  funnel="$(tailscale funnel status --json 2>/dev/null)" || funnel=unknown
  if [[ "$funnel" == unknown || "$funnel" == *'"AllowFunnel"'* ]]; then
    tailscale serve --https=$HTTPS off >/dev/null 2>&1 ||
      stop "ATTENTION : l'arbre est peut-être ouvert à Internet, et l'adresse ne se referme pas. Lancez : sudo tailscale serve reset"
    stop "Rien ne dit que Tailscale Funnel est fermé, il ouvrirait l'arbre à Internet : l'adresse est refermée."
  fi
  given="$(tailscale serve status --json 2>/dev/null)" || given=""
  [[ "$given" == *"$name:$HTTPS"* && "$given" == *"http://127.0.0.1:$PORT"* ]] ||
    stop "Tailscale ne montre pas l'adresse comme ouverte : voir « tailscale serve status »."
  say "Ouvert sur votre réseau privé, à essayer depuis votre téléphone : https://$name:$HTTPS"
}

# A trial never takes the real address nor the real tree.
if [[ "$NAME" != geneacine ]]; then
  [[ "${1:-}" != --share ]] || stop "Un essai ne prend pas l'adresse."
  [[ -f "$SETTINGS" || -n "${GENEACINE_DATA:-}" ]] || stop "Un essai doit nommer son GENEACINE_DATA."
fi
[[ "${1:-}" == --share ]] && { share; exit; }

answers() {
  local pid
  for _ in {1..60}; do
    # Another program on this port would answer in its place.
    pid="$(systemctl --user show "$NAME.service" -p MainPID --value)"
    [[ "$(ss -Hltnp "sport = :$PORT")" == *"pid=$pid,"* ]] &&
      curl -sf -m 2 "http://127.0.0.1:$PORT/api/health" >/dev/null && return
    sleep 0.5
  done
  return 1
}

switch() {
  # Called in a condition, where `set -e` is off.
  ln -sfn "$1" "$APP/next" && mv -T "$APP/next" "$APP/current" || return 1
  systemctl --user daemon-reload || return 1
  # After too many failed starts, systemd refuses even a version that works.
  systemctl --user reset-failed "$NAME.service" 2>/dev/null || true
  systemctl --user restart "$NAME.service" && answers
}

if ! systemctl --user is-active -q "$NAME.service" && curl -s -m 2 "http://127.0.0.1:$PORT" >/dev/null; then
  stop "Un autre programme répond déjà sur le port $PORT."
fi
cd "$ROOT"
[[ -z "$(git status --porcelain)" ]] || stop "Des changements ne sont pas enregistrés dans git."
version="$(git log -1 --format=%cd-%h --date=format:%Y%m%d)"
folder="$APP/$version"
if [[ ! -f "$folder/.ready" ]]; then
  say "Construction de $version…"
  mkdir -p "$folder"
  git archive HEAD backend frontend scripts demo/media | tar -x -C "$folder"
  names=src/map/world/names.json
  if [[ -f "frontend/$names" ]]; then
    cp "frontend/$names" "$folder/frontend/$names"
  else
    "$folder/scripts/map_data.sh" --names || say "La carte n'aura pas les noms des villes et des régions."
  fi
  names=backend/geneacine/region_names.json
  if [[ -f "$names" ]]; then
    cp "$names" "$folder/$names"
  else
    "$folder/scripts/region_names.sh" || say "Les origines n'auront ni le nom des régions ni leur histoire."
  fi
  npm --prefix "$folder/frontend" ci --silent
  npm --prefix "$folder/frontend" run --silent build -- --logLevel error
  rm -r "$folder/frontend/node_modules"
  uv sync -q --frozen --no-dev --project "$folder/backend"
  touch "$folder/.ready"
fi

mkdir -p "$(dirname "$SETTINGS")" "$(dirname "$UNIT")" "$(dirname "$COMMAND")"
if [[ ! -f "$SETTINGS" ]]; then
  [[ -d "${GENEACINE_MEDIA:-}" ]] || stop "GENEACINE_MEDIA doit nommer le dossier des documents, la première fois."
  name="$(host)"
  [[ -n "$name" ]] || stop "Tailscale ne répond pas : le nom de cette machine manque."
  (
    umask 077
    printf '%s\n' "GENEACINE_DATA=\"$(realpath -m "${GENEACINE_DATA:-$HOME/.local/share/geneacine}")\"" \
      "GENEACINE_MEDIA=\"$(realpath "$GENEACINE_MEDIA")\"" "GENEACINE_HOSTS=\"$name\"" >"$SETTINGS"
  )
fi
# The same command for the user, the searches and the service: the same tree.
cat >"$COMMAND" <<END
#!/usr/bin/env bash
set -a
. "$SETTINGS"
exec "$APP/current/backend/.venv/bin/geneacine" "\$@"
END
chmod 700 "$COMMAND"
cat >"$UNIT" <<END
[Unit]
Description=geneacine, l'arbre familial
StartLimitIntervalSec=300
StartLimitBurst=10

[Service]
EnvironmentFile=$SETTINGS
WorkingDirectory=$APP/current/backend
ExecStart=$APP/current/backend/.venv/bin/uvicorn --factory geneacine.app:create_app --host 127.0.0.1 --port $PORT --log-level warning --no-access-log
Restart=always
RestartSec=3
UMask=0077
NoNewPrivileges=yes
# No local socket: the one of Docker would give the whole machine.
RestrictAddressFamilies=AF_INET
RestrictNamespaces=yes
RestrictSUIDSGID=yes
RestrictRealtime=yes
LockPersonality=yes
# With the usual 1024, a device of the network freezes it by keeping a thousand
# connections open.
LimitNOFILE=65536
# The machine is shared. A document that takes too much stops alone.
MemoryMax=1500M
MemorySwapMax=0
OOMPolicy=continue

[Install]
WantedBy=default.target
END
# systemd does not have the PATH of the user.
found="" missing=""
for one in claude codex node; do
  if program="$(type -P "$one")"; then found+="$(dirname "$program"):"; else missing+=" $one"; fi
done
cat >"$SEARCHES.service" <<END
[Unit]
Description=geneacine, une recherche de la file
# A version from before the searches does not have the command.
ConditionPathExists=$APP/current/backend/geneacine/working.py

[Service]
Type=oneshot
EnvironmentFile=$SETTINGS
Environment="PATH=$found$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
WorkingDirectory=$APP/current/backend
ExecStart=$APP/current/backend/.venv/bin/geneacine travailler
# A question can take hours: each call of a model has its own limit.
TimeoutStartSec=infinity
# What it answers to SIGTERM, once all that it started is over.
SuccessExitStatus=143
UMask=0077
NoNewPrivileges=yes
# As above, no local socket.
RestrictAddressFamilies=AF_INET AF_INET6 AF_NETLINK
RestrictSUIDSGID=yes
RestrictRealtime=yes
LockPersonality=yes
# The machine is shared. A model that takes too much stops alone, and when the whole
# machine lacks memory, a search goes first: it starts again where it was.
MemoryMax=2G
MemorySwapMax=0
OOMPolicy=continue
OOMScoreAdjust=800
Nice=10
END
cat >"$SEARCHES.timer" <<END
[Unit]
Description=geneacine, les recherches de la file

[Timer]
# As long as one runs, no other starts.
OnCalendar=*:0/5

[Install]
WantedBy=timers.target
END
cat >"$BROWSER" <<END
[Unit]
Description=geneacine, le navigateur des recherches
# A version from before the browser does not have it.
ConditionPathExists=$APP/current/backend/geneacine/browser.py
StartLimitIntervalSec=300
StartLimitBurst=10

[Service]
EnvironmentFile=$SETTINGS
WorkingDirectory=$APP/current/backend
ExecStart=$APP/current/backend/.venv/bin/python -I -m geneacine.browser
# However it stops: as long as this file is there, the searches are offered the browser.
ExecStopPost=/usr/bin/rm -f \${GENEACINE_DATA}/navigateur.json
Restart=always
RestartSec=3
UMask=0077
NoNewPrivileges=yes
# The box of each visit (box.py) is what holds Chrome, that needs local sockets. It is
# made of namespaces: they cannot be refused here.
RestrictAddressFamilies=AF_UNIX AF_INET AF_NETLINK
RestrictSUIDSGID=yes
RestrictRealtime=yes
LockPersonality=yes
# The machine is shared. A page that takes too much ends its visit.
MemoryMax=1G
MemorySwapMax=0
OOMPolicy=continue
OOMScoreAdjust=800
Nice=10

[Install]
WantedBy=default.target
END

old="$(readlink "$APP/current" || true)"
if ! switch "$version"; then
  journalctl --user -u "$NAME.service" -n 15 --no-pager >&2 || true
  if [[ -n "$old" && "$old" != "$version" ]]; then
    switch "$old" ||
      stop "Ni $version ni $old ne se mettent en place : voir « systemctl --user status $NAME »."
    stop "$version ne répond pas : retour à $old, qui répond."
  fi
  systemctl --user stop "$NAME.service"
  stop "$version ne répond pas."
fi
systemctl --user enable -q "$NAME.service"
systemctl --user enable -q --now "$NAME-recherches.timer"
# A visit that is open is cut, and its search opens another one.
browse() {
  local key
  key="$(. "$SETTINGS" && printf '%s' "$GENEACINE_DATA/navigateur.json")"
  systemctl --user reset-failed "$NAME-navigateur.service" 2>/dev/null || true
  systemctl --user enable -q "$NAME-navigateur.service" &&
    systemctl --user restart "$NAME-navigateur.service" || return 1
  for _ in {1..40}; do
    [[ -f "$key" ]] && return
    sleep 0.5
  done
  return 1
}
unseen="$("$folder/backend/.venv/bin/python" -I -c 'from geneacine.box import missing; print(missing() or "")')" ||
  unseen="la boîte du navigateur ne se lit pas"
if [[ -n "$unseen" ]]; then
  systemctl --user disable -q --now "$NAME-navigateur.service" 2>/dev/null || true
elif ! browse; then
  unseen="il ne démarre pas, voir « systemctl --user status $NAME-navigateur »"
fi
[[ "$(loginctl show-user "$USER" -p Linger --value)" == yes ]] ||
  say "Pour qu'elle redémarre avec le serveur : sudo loginctl enable-linger $USER"
# Oldest first, without the one in service nor the one before.
find "$APP" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %f\n' | sort -n | cut -d' ' -f2 |
  grep -vxF -e "$version" -e "${old:-$version}" | head -n "-$((KEPT - 2))" |
  while read -r one; do
    # A search that is running still starts programs of its own version.
    pgrep -f "$APP/$one/" >/dev/null || rm -r "${APP:?}/$one"
  done || true
say "En service : $version, sur http://127.0.0.1:$PORT"
[[ -z "$missing" ]] ||
  say "Il manque pour les recherches :$missing. Une fois installé, relancer scripts/deploy.sh."
[[ -z "$unseen" ]] ||
  say "Les recherches n'ont pas de navigateur : $unseen. Une fois réglé, relancer scripts/deploy.sh."

if [[ "$(curl -sf "http://127.0.0.1:$PORT/api/session")" == *'"password":false'* ]]; then
  say "Aucun mot de passe : le choisir avec « $NAME mot-de-passe »."
fi
[[ "$NAME" != geneacine ]] || share || true
