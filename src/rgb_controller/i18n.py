"""Interface strings (English and Portuguese, picked from the locale)."""

from __future__ import annotations

import locale
import os

PT = (locale.getlocale()[0] or os.environ.get("LANG", "")).lower().startswith("pt")

_STRINGS = {
    "title": ("RGB Controller", "Controle RGB"),
    "open": ("Open RGB Controller", "Abrir Controle RGB"),
    "connecting": ("Connecting to OpenRGB…", "Conectando ao OpenRGB…"),
    "no_server": ("OpenRGB server not running", "Servidor OpenRGB não está rodando"),
    "devices": ("{n} RGB device(s)", "{n} dispositivo(s) RGB"),
    "devices_title": ("Devices", "Dispositivos"),
    "apply_to": ("Apply to", "Aplicar em"),
    "effect": ("Effect", "Efeito"),
    "color": ("Color", "Cor"),
    "speed": ("Speed", "Velocidade"),
    "brightness": ("Brightness", "Brilho"),
    "lights": ("Lights on/off", "Ligar/desligar luzes"),
    "lights_off": ("Turn lights off", "Apagar luzes"),
    "lights_on": ("Turn lights on", "Acender luzes"),
    "argb": ("ARGB header LEDs…", "LEDs das conexões ARGB…"),
    "argb_help": (
        "LEDs on each ARGB header. Fans on a hub usually receive the same signal, "
        "so enter the LEDs of ONE fan (e.g. 12) to get a full effect on every fan.",
        "Quantidade de LEDs em cada conexão ARGB. Fans ligados num hub normalmente "
        "recebem o mesmo sinal: informe os LEDs de UM fan (ex.: 12) para o efeito "
        "aparecer completo em todos.",
    ),
    "rescan": ("Search for devices again", "Procurar dispositivos de novo"),
    "about": ("About", "Sobre"),
    "quit": ("Quit (stops animated effects)", "Sair (para os efeitos animados)"),
    "error": ("Some devices could not be updated", "Alguns dispositivos não foram atualizados"),
    "about_text": (
        "Control the RGB lighting of every device through OpenRGB.",
        "Controle a iluminação RGB de todos os dispositivos pelo OpenRGB.",
    ),
    "apply": ("Apply", "Aplicar"),
    "cancel": ("Cancel", "Cancelar"),
}

_KINDS = {
    "all": ("Everything", "Tudo"),
    "memory": ("Memory", "Memórias"),
    "motherboard": ("Motherboard & ARGB", "Placa-mãe e ARGB"),
    "cooler": ("Coolers", "Coolers"),
    "gpu": ("Graphics card", "Placa de vídeo"),
    "keyboard": ("Keyboard", "Teclado"),
    "mouse": ("Mouse", "Mouse"),
    "ledstrip": ("LED strips", "Fitas de LED"),
    "other": ("Other", "Outros"),
}


def pick(pair) -> str:
    """Choose the Portuguese or English item of a pair."""
    return pair[1 if PT else 0]


def tr(key: str) -> str:
    return pick(_STRINGS[key])


def kind_label(kind: str) -> str:
    return pick(_KINDS.get(kind, (kind, kind)))
