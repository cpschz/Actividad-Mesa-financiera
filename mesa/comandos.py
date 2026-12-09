"""Interpreta los mensajes y botones que el alumno usa en Telegram (lo comparten el bot continuo y GitHub Actions)."""
from .pipeline import normalizar_ticker, pipeline
from .telegram_io import (chat_autorizado, enviar, enviar_documento, responder_callback, teclado_menu)

MENU = ("🤖 Mesa Financiera de 3 agentes\n"
        "Elige una acción con los botones o escribe:\n"
        "/analiza TICKER → ejemplo: /analiza AAPL\n"
        "Recibirás la nota en el chat y un informe en PDF.")

AYUDA = ("🤖 Mesa Financiera de 3 agentes\n"
         "/start o /menu → menú con botones\n"
         "/analiza TICKER → ejemplo: /analiza AAPL\n"
         "/ayuda → este mensaje\n\n"
         "Batuta dirige: Iris (datos de Yahoo Finance) → Euler (análisis) → Vera (nota y PDF).\n"
         "Los datos de Yahoo Finance no necesitan llave; las notas usan la API de Claude.")


def es_analisis(texto):
    return _comando(texto) == "/analiza"


def _comando(texto):
    """'/Analiza@MiBot AAPL' → '/analiza'. Si no empieza con /, devuelve ''."""
    primera = (texto or "").strip().split(maxsplit=1)
    if not primera or not primera[0].startswith("/"):
        return ""
    return primera[0].split("@")[0].lower()


def atender(mensaje):
    """Procesa un mensaje de Telegram. Devuelve el resultado del pipeline o None."""
    chat_id = mensaje["chat"]["id"]
    texto = (mensaje.get("text") or "").strip()

    if not chat_autorizado(chat_id):
        enviar(chat_id, "Este bot es privado.")
        return None

    comando = _comando(texto)
    if comando in ("/ayuda", "/help"):
        enviar(chat_id, AYUDA)
        return None
    if comando != "/analiza":                       # /start, /menu o cualquier otro texto
        enviar(chat_id, MENU, teclado=teclado_menu())
        return None

    partes = texto.split()
    try:
        ticker = normalizar_ticker(partes[1] if len(partes) > 1 else "")
    except ValueError:
        enviar(chat_id, "Escribe un ticker válido. Ejemplo: /analiza MSFT\nO elige uno del menú:",
               teclado=teclado_menu())
        return None

    try:
        resultado = pipeline(ticker, avisar=lambda t: enviar(chat_id, t))
        enviar(chat_id, resultado["entrega_3_nota"])
        enviar_informe(chat_id, resultado)
        return resultado
    except Exception as error:
        enviar(chat_id, f"⚠️ No pude completar el análisis ({type(error).__name__}). "
                        "Revisa llaves y saldo, o intenta en unos minutos.")
        raise


def enviar_informe(chat_id, resultado):
    """Adjunta el PDF al chat. Si falla, la nota de texto ya fue entregada."""
    if not resultado.get("pdf"):
        return
    try:
        enviar_documento(chat_id, resultado["pdf"], pie=f"📄 Informe de {resultado['ticker']} · nota educativa")
    except Exception as error:
        enviar(chat_id, f"⚠️ No pude adjuntar el PDF ({type(error).__name__}).")


def atender_actualizacion(actualizacion):
    """Mensaje escrito o botón del menú. Devuelve el resultado del pipeline o None."""
    if "callback_query" in actualizacion:
        boton = actualizacion["callback_query"]
        responder_callback(boton["id"])
        mensaje = boton.get("message") or {}
        chat = mensaje.get("chat") or {"id": boton["from"]["id"]}
        accion = boton.get("data", "")
        if accion.startswith("analiza:"):
            texto = "/" + accion.replace(":", " ", 1)
        elif accion == "ayuda":
            texto = "/ayuda"
        elif accion == "otro":
            if chat_autorizado(chat["id"]):
                enviar(chat["id"], "Escribe el comando con la clave de la acción. Ejemplo: /analiza KO")
            return None
        else:
            texto = "/menu"
        return atender({"chat": chat, "text": texto})
    if "message" in actualizacion:
        return atender(actualizacion["message"])
    return None
