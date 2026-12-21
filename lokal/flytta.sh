#!/usr/bin/env bash
# Flyttar data från originalets EnergyWizard till EnergyWizard Lokal. Körs i Home Assistants terminal
# (Advanced SSH & Web Terminal med "Protection mode" av). Se lokal/README.md.
#
#   bash flytta.sh --dry   visar vad som skulle hända, ändrar ingenting
#   bash flytta.sh         gör flytten, efter en fråga
#
# Den gamla appens data läses bara. Går något fel startas den gamla appen igen.
set -euo pipefail

OLD="${EW_OLD:-9f1cf28e_smartbox}"
NEW="${EW_NEW:-95b18987_energywizard_lokal}"
HERE="$(cd "$(dirname "$0")" && pwd)"
DRY=0
[ "${1:-}" = "--dry" ] && DRY=1

die() { echo "STOPP: $*" >&2; exit 1; }
command -v docker >/dev/null || die "docker saknas. Slå av Protection mode för terminalappen."
command -v jq >/dev/null || die "jq saknas i terminalen."
[ -n "${SUPERVISOR_TOKEN:-}" ] || die "SUPERVISOR_TOKEN saknas. Kör i Home Assistants terminalapp."
[ -f "$HERE/flytta_filer.py" ] || die "flytta_filer.py ska ligga i samma mapp."

api() {   # api METOD väg [json]
    local out
    out="$(curl -sS -X "$1" -H "Authorization: Bearer $SUPERVISOR_TOKEN" -H "Content-Type: application/json" \
        ${3:+-d "$3"} "http://supervisor$2")" || return 1
    [ "$(jq -r '.result // "error"' <<<"$out")" = "ok" ] || { echo "Supervisor: $(jq -r '.message // "okänt fel"' <<<"$out")" >&2; return 1; }
    printf '%s' "$out"
}
info() { api GET "/addons/$1/info"; }
container() { docker ps $2 --format '{{.Names}}' | grep -E "^(app|addon)_$1\$" | head -1 || true; }

old_info="$(info "$OLD")" || die "hittar inte den gamla appen ($OLD)."
new_info="$(info "$NEW")" || die "hittar inte EnergyWizard Lokal ($NEW). Installera den först, men starta den inte."
[ "$(jq -r .data.state <<<"$new_info")" != "started" ] || die "EnergyWizard Lokal är igång. Stoppa den först."
[ -z "$(container "$NEW" "")" ] || die "EnergyWizard Lokal är igång. Stoppa den först."

C="$(container "$OLD" "")"
[ -n "$C" ] || die "den gamla appen måste vara igång när skriptet startar (det läser var datat ligger och stoppar den sedan själv)."
mount_of() { docker inspect "$C" | jq -r --arg d "$1" '.[0].Mounts[] | select(.Destination==$d) | .Source'; }
OLD_CFG="$(mount_of /config)"; OLD_DATA="$(mount_of /data)"
IMG="$(docker inspect "$C" | jq -r '.[0].Image')"
[ "$(basename "$OLD_CFG")" = "$OLD" ] && [ "$(basename "$OLD_DATA")" = "$OLD" ] || die "oväntade mappar för den gamla appen."
CFG_ROOT="$(dirname "$OLD_CFG")"; DATA_ROOT="$(dirname "$OLD_DATA")"

files() {   # files kontroll|kopiera ro|rw
    docker run --rm -i --network none --entrypoint python3 \
        -v "$OLD_CFG:/old/config:ro" -v "$OLD_DATA:/old/data:ro" \
        -v "$CFG_ROOT/$NEW:/new/config:$2" -v "$DATA_ROOT/$NEW:/new/data:$2" \
        "$IMG" - "$1" /old/config /old/data /new/config /new/data < "$HERE/flytta_filer.py"
}
# Docker skapar annars en saknad mapp tyst: kontrollera att de finns utan att skapa dem.
exists() { docker run --rm --network none --entrypoint test -v "$1:/root_dir:ro" "$IMG" -d "/root_dir/$NEW"; }
exists "$DATA_ROOT" || die "den nya appens datamapp saknas. Installera appen först."
NEED_CFG_DIR=0
exists "$CFG_ROOT" || NEED_CFG_DIR=1

OPTS="$(jq -c --argjson new "$(jq -c '.data.schema // [] | map(.name)' <<<"$new_info")" \
    '.data.options // {} | with_entries(select(.key as $k | $new | index($k))) | with_entries(select(.value != null))' <<<"$old_info")"
echo "Från:  $(jq -r .data.name <<<"$old_info") $(jq -r .data.version <<<"$old_info")"
echo "Till:  $(jq -r .data.name <<<"$new_info") $(jq -r .data.version <<<"$new_info")"
echo "Appval som följer med: $(jq -r 'keys | join(", ") | if . == "" then "inga" else . end' <<<"$OPTS")"
if [ "$NEED_CFG_DIR" = 1 ]; then
    if [ "$DRY" = 1 ]; then
        echo "Mappen för den nya appens /config skapas vid flytten."
        docker run --rm -i --network none --entrypoint python3 -v "$OLD_CFG:/old/config:ro" -v "$OLD_DATA:/old/data:ro" \
            -v "$DATA_ROOT/$NEW:/new/data:ro" "$IMG" - kontroll /old/config /old/data /new/data /new/data < "$HERE/flytta_filer.py"
    fi
else
    files kontroll ro
fi
if [ "$DRY" = 1 ]; then echo "Provkörning: ingenting är ändrat."; exit 0; fi

echo
echo "Nu stoppas den gamla appen och datat kopieras. Den gamla appen startar sedan inte av sig själv."
echo "EnergyWizard styr ingenting förrän du startat den nya appen och slagit på skarp styrning."
read -r -p "Skriv ja för att fortsätta: " svar < /dev/tty
[ "$svar" = "ja" ] || { echo "Avbrutet. Ingenting är ändrat."; exit 0; }

OLD_BOOT="$(jq -r '.data.boot // "auto"' <<<"$old_info")"
OLD_DOG="$(jq -r '.data.watchdog // false' <<<"$old_info")"
DONE=0
rollback() {
    [ "$DONE" = 1 ] && return
    echo "Flytten avbröts. Startar den gamla appen igen ..." >&2
    api POST "/addons/$OLD/options" "{\"boot\":\"$OLD_BOOT\",\"watchdog\":$OLD_DOG}" >/dev/null || true
    api POST "/addons/$OLD/start" >/dev/null && echo "Den gamla appen är igång igen." >&2 \
        || echo "Kunde inte starta den gamla appen. Starta den i Home Assistant." >&2
}
trap rollback EXIT
api POST "/addons/$OLD/options" '{"boot":"manual","watchdog":false}' >/dev/null
api POST "/addons/$OLD/stop" >/dev/null
for _ in $(seq 1 60); do [ -z "$(container "$OLD" "")" ] && break; sleep 1; done
[ -z "$(container "$OLD" "")" ] || die "den gamla appen stannade inte."
if [ "$NEED_CFG_DIR" = 1 ]; then
    docker run --rm --network none --entrypoint mkdir -v "$CFG_ROOT:/root_dir" "$IMG" "/root_dir/$NEW"
fi
files kopiera rw
[ "$OPTS" = "{}" ] || api POST "/addons/$NEW/options" "$(jq -c '{options: .}' <<<"$OPTS")" >/dev/null
DONE=1
echo
echo "Flytten är klar. Starta EnergyWizard Lokal i Home Assistant. Den startar i skuggläge."
echo "Starta inte den gamla appen samtidigt."
