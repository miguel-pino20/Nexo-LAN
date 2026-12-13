#!/usr/bin/env bash
set -euo pipefail

origen="${NEXO_NFS_PREFIJO:-$HOME/Games/need-for-speed-most-wanted}"
datos="${XDG_STATE_HOME:-$HOME/.local/state}/nexo-lan/prueba-most-wanted"
ruta_juego='drive_c/Program Files (x86)/EA GAMES/Need for Speed Most Wanted'
wine_bin="${NEXO_NFS_WINE:-wine}"
wine_bin="$(command -v "$wine_bin")"
wine_server="$(dirname "$wine_bin")/wineserver"

if [[ "${1:-}" != --red-aislada ]]; then
    if [[ ! -f "$origen/$ruta_juego/speed.exe" ]]; then
        printf 'No se encontró speed.exe en %s\n' "$origen" >&2
        exit 1
    fi
    mkdir -p "$datos"
    # El bloqueo permanece abierto durante toda la sesión.
    exec 9>"$datos/sesion.lock"
    flock -n 9 || { printf 'Ya hay una prueba de Most Wanted abierta.\n' >&2; exit 1; }
    for puesto in anfitrion invitado; do
        if [[ ! -f "$datos/$puesto/$ruta_juego/speed.exe" ]]; then
            temporal="$(mktemp -d "$datos/prefijo.XXXXXX")"
            cp -a --reflink=auto "$origen/." "$temporal/"
            mv -T "$temporal" "$datos/$puesto"
        fi
    done
    exec unshare --user --map-root-user --net "$0" --red-aislada
fi

redes=()
ventanas=()
captura=""
limpiar() {
    trap - EXIT
    for i in "${!redes[@]}"; do
        puesto=anfitrion
        [[ "$i" == 0 ]] || puesto=invitado
        nsenter -t "${redes[i]}" -n env WINEPREFIX="$datos/$puesto" "$wine_server" -k 2>/dev/null || true
    done
    if [[ -n "$captura" ]]; then
        kill -INT "$captura" 2>/dev/null || true
        wait "$captura" 2>/dev/null || true
    fi
    for red in "${redes[@]}"; do
        kill "$red" 2>/dev/null || true
    done
}
trap limpiar EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

red_original="$(readlink /proc/self/ns/net)"
for i in 0 1; do
    unshare --net sleep infinity &
    redes+=("$!")
    for intento in {1..100}; do
        red="$(readlink "/proc/${redes[i]}/ns/net")"
        [[ "$red" == "$red_original" ]] || break
        sleep .02
    done
    [[ "$red" != "$red_original" ]]
done

ip link add nfsmw-a type veth peer name nfsmw-b
for i in 0 1; do
    interfaz=nfsmw-a
    [[ "$i" == 0 ]] || interfaz=nfsmw-b
    ip link set "$interfaz" netns "${redes[i]}"
    nsenter -t "${redes[i]}" -n ip link set lo up
    nsenter -t "${redes[i]}" -n ip addr add "10.79.4.$((i + 1))/24" brd + dev "$interfaz"
    nsenter -t "${redes[i]}" -n ip link set "$interfaz" up
    nsenter -t "${redes[i]}" -n ip route replace broadcast 255.255.255.255 dev "$interfaz" scope link
done
nsenter -t "${redes[0]}" -n ping -c 1 -W 2 10.79.4.2 >/dev/null

sesion="$(mktemp -d "$datos/captura.XXXXXX")"
if command -v tcpdump >/dev/null; then
    nsenter -t "${redes[0]}" -n tcpdump -Z "$(id -un)" -ni nfsmw-a -U -w "$sesion/most-wanted.pcap" 'ip and (udp or tcp)' >"$sesion/captura.log" 2>&1 &
    captura=$!
fi

for i in 0 1; do
    puesto=anfitrion
    [[ "$i" == 0 ]] || puesto=invitado
    prefijo="$datos/$puesto"
    (
        cd "$prefijo/$ruta_juego"
        exec nsenter -t "${redes[i]}" -n env WINEPREFIX="$prefijo" WINEDEBUG=-all \
            "$wine_bin" explorer "/desktop=NFSMW-$puesto,960x540" speed.exe
    ) >"$sesion/$puesto.log" 2>&1 &
    ventanas+=("$!")
done

printf 'Most Wanted LAN: anfitrión 10.79.4.1, invitado 10.79.4.2.\nRegistros: %s\n' "$sesion"
wait -n "${ventanas[@]}"
