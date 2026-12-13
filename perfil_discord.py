"""Perfil de Discord y configuración de la API de Nexo-LAN."""

from dataclasses import dataclass
import os
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener



BASE_STEAMID = 76561197960265728
MAX_CUENTA_STEAM = 2**32 - 1
SECCION = b"[user::general]"
ARCHIVO_API = Path(__file__).resolve().with_name("jellymangel-api.txt")


class SinRedirecciones(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


abrir_https = build_opener(SinRedirecciones()).open


def validar_url_api(valor):
    url = valor.strip().rstrip("/")
    partes = urlsplit(url)
    if (partes.scheme != "https" or not partes.hostname or "@" in partes.netloc
            or "?" in url or "#" in url or any(c.isspace() for c in url)):
        raise ValueError("La API de Jellymangel requiere una URL HTTPS sin credenciales.")
    return url


def url_api_configurada():
    valor = os.environ.get("NEXO_API_URL")
    if valor is None and ARCHIVO_API.is_file():
        valor = ARCHIVO_API.read_text(encoding="utf-8").strip()
    return validar_url_api(valor) if valor else ""


def nombre_para_juego(valor):
    if not isinstance(valor, str):
        raise ValueError("Discord no devolvió un nombre válido.")
    nombre = "".join(c if unicodedata.category(c) not in {"Cc", "Cs", "Zl", "Zp"}
                     else " " for c in valor).strip()
    if not nombre:
        raise ValueError("Discord no devolvió un nombre válido.")
    if nombre.startswith("<<<") or nombre[:1] in {"#", ";", '"', "'"}:
        nombre = "Discord " + nombre
    return nombre


@dataclass(frozen=True)
class PerfilDiscord:
    discord_id: str
    nombre: str
    steam_id: str
    avatar: str = ""

    @classmethod
    def desde_json(cls, datos):
        discord_id = datos["discord_id"]
        steam_id = datos["steam_id"]
        if not isinstance(discord_id, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", discord_id):
            raise ValueError("Jellymangel devolvió un identificador de Discord inválido.")
        if (not isinstance(steam_id, str) or not re.fullmatch(r"[0-9]{17}", steam_id)
                or not 0 < int(steam_id) - BASE_STEAMID <= MAX_CUENTA_STEAM):
            raise ValueError("Jellymangel devolvió un ID de juego inválido.")
        avatar = datos.get("avatar", "")
        if not isinstance(avatar, str) or not re.fullmatch(
                r"https://cdn\.discordapp\.com/(?:avatars/[0-9]{1,20}/(?:a_)?[a-f0-9]{32}\.png\?size=64|embed/avatars/[0-5]\.png)", avatar):
            avatar = ""
        return cls(discord_id, nombre_para_juego(datos["nombre"]), steam_id, avatar)
