"""Comunicación con Telegram mediante la Bot API (solo peticiones HTTP, sin librerías extra)."""
import json
import os

import requests

from . import config

LIMITE_MENSAJE = 4000          # Telegram acepta hasta 4096 caracteres por mensaje


def _url(metodo):
    if not config.TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Falta TELEGRAM_BOT_TOKEN (créalo con @BotFather).")
    return f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{metodo}"


# Menú de comandos que Telegram muestra al escribir "/" o en el botón de menú del chat
COMANDOS = [
    ("start", "Iniciar y ver el menú"),
    ("menu", "Mostrar el menú con botones"),
    ("analiza", "Analizar una acción: /analiza AAPL"),
    ("ayuda", "Cómo funciona la mesa"),
]

# Acciones de ejemplo para los botones del menú
TICKERS_POPULARES = ["AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "TSLA", "META", "KO"]


def teclado_menu():
    """Teclado en línea: un botón por acción popular, más ayuda y otro ticker."""
    botones = [{"text": f"📊 {t}", "callback_data": f"analiza:{t}"} for t in TICKERS_POPULARES]
    filas = [botones[i:i + 4] for i in range(0, len(botones), 4)]
    filas.append([{"text": "✍️ Otro ticker", "callback_data": "otro"},
                  {"text": "❓ Ayuda", "callback_data": "ayuda"}])
    return {"inline_keyboard": filas}


def configurar_menu():
    """Registra los comandos y el botón de menú del bot. Nunca detiene al bot si falla."""
    try:
        requests.post(_url("setMyCommands"),
                      data={"commands": json.dumps([{"command": c, "description": d} for c, d in COMANDOS])},
                      timeout=20)
        requests.post(_url("setChatMenuButton"),
                      data={"menu_button": json.dumps({"type": "commands"})}, timeout=20)
        return True
    except Exception as error:
        print(f"ℹ️ No pude registrar el menú de comandos: {type(error).__name__}")
        return False


def enviar(chat_id, texto, teclado=None):
    datos = {"chat_id": chat_id, "text": texto[:LIMITE_MENSAJE]}
    if teclado:
        datos["reply_markup"] = json.dumps(teclado)
    respuesta = requests.post(_url("sendMessage"), data=datos, timeout=20)
    datos = respuesta.json()
    if not datos.get("ok"):
        raise RuntimeError(f"Telegram rechazó el mensaje: {datos.get('description')}")
    return datos


def enviar_documento(chat_id, ruta, pie=""):
    """Envía un archivo (por ejemplo el informe PDF) al chat."""
    with open(ruta, "rb") as archivo:
        respuesta = requests.post(_url("sendDocument"),
                                  data={"chat_id": chat_id, "caption": pie[:1000]},
                                  files={"document": (os.path.basename(ruta), archivo)}, timeout=60)
    datos = respuesta.json()
    if not datos.get("ok"):
        raise RuntimeError(f"Telegram rechazó el documento: {datos.get('description')}")
    return datos


def responder_callback(callback_id):
    """Quita el relojito del botón que presionó la persona (no es crítico si falla)."""
    try:
        requests.post(_url("answerCallbackQuery"), data={"callback_query_id": callback_id}, timeout=10)
    except requests.RequestException:
        pass


def verificar_bot():
    """Devuelve el @usuario del bot o lanza un error claro si el token es inválido."""
    datos = requests.get(_url("getMe"), timeout=20).json()
    if not datos.get("ok"):
        raise RuntimeError("Token de Telegram inválido. Revísalo con @BotFather.")
    return datos["result"]["username"]


def preparar_polling():
    """Quita un webhook previo (si existe, getUpdates no funciona) y registra el menú de comandos."""
    requests.get(_url("deleteWebhook"), timeout=20)
    configurar_menu()


def obtener_mensajes(offset=None, espera=0):
    """Mensajes pendientes. Telegram los guarda hasta 24 h si nadie los lee."""
    parametros = {"timeout": espera}
    if offset is not None:
        parametros["offset"] = offset
    datos = requests.get(_url("getUpdates"), params=parametros, timeout=espera + 15).json()
    if not datos.get("ok"):
        raise RuntimeError(f"getUpdates falló: {datos.get('description')}")
    return datos["result"]


def confirmar_leidos(ultimo_update_id):
    """Marca como leídos todos los mensajes hasta ese id, para no procesarlos dos veces."""
    obtener_mensajes(offset=ultimo_update_id + 1)


def chat_autorizado(chat_id):
    """Si TELEGRAM_CHAT_ID está configurado, solo ese chat puede usar el bot."""
    return not config.TELEGRAM_CHAT_ID or str(chat_id) == config.TELEGRAM_CHAT_ID
