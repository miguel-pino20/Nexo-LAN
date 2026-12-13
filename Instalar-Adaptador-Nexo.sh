#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"

mostrar_error() {
    local resultado=$?
    if (( resultado != 0 )) && [[ -t 0 ]]; then
        printf '\nNo se pudo preparar el adaptador. Revisa el mensaje anterior.\n' >&2
        read -r -p 'Pulsa Enter para cerrar la prueba. ' || true
    fi
}
trap mostrar_error EXIT

python_nexo="${1:-python3}"
red_falta=false
unshare_falta=false
command -v ip >/dev/null || red_falta=true
command -v unshare >/dev/null || unshare_falta=true
modprobe_falta=false
if [[ ! -c /dev/net/tun ]] && ! command -v modprobe >/dev/null; then
    modprobe_falta=true
fi

pedir_privilegios() {
    if (( EUID == 0 )); then
        "$@"
    elif command -v sudo >/dev/null; then
        sudo -- "$@"
    else
        printf 'Se necesita sudo o abrir esta terminal como administrador.\n' >&2
        return 1
    fi
}

if "$red_falta" || "$unshare_falta" || "$modprobe_falta"; then
    paquetes=()
    paquete_ip=iproute2
    if command -v apt-get >/dev/null; then
        instalar=(apt-get install)
    elif command -v dnf >/dev/null; then
        instalar=(dnf install)
        paquete_ip=iproute
    elif command -v pacman >/dev/null; then
        instalar=(pacman -S --needed)
    elif command -v zypper >/dev/null; then
        instalar=(zypper install)
    else
        printf 'Instala las utilidades ip, unshare y modprobe con el gestor de tu distribución.\n' >&2
        exit 1
    fi
    if "$red_falta"; then paquetes+=("$paquete_ip"); fi
    if "$unshare_falta"; then paquetes+=(util-linux); fi
    if "$modprobe_falta"; then paquetes+=(kmod); fi
    pedir_privilegios "${instalar[@]}" "${paquetes[@]}"
fi

if [[ ! -c /dev/net/tun ]]; then
    pedir_privilegios modprobe tun
fi

"$python_nexo" -B adaptador_lan.py --comprobar
