"""Los tres agentes de la Mesa Financiera.

  Iris  · La Recolectora  (Agente 1) → consulta Yahoo Finance (yfinance, sin llave) y entrega una FICHA (JSON)
  Euler · El Analista     (Agente 2) → recibe la ficha, Python calcula y Claude interpreta → ANÁLISIS (JSON)
  Vera  · La Comunicadora (Agente 3) → recibe el análisis y redacta la NOTA final para Telegram
  (Batuta, el orquestador que los dirige, vive en mesa/pipeline.py)

Regla de oro: los números los calcula el código; la IA solo interpreta.
"""
import json

from . import config

DESCARGO = "Nota educativa, no es recomendación de inversión."
FIRMA_VERA = "✍️ Vera · Comunicadora"

# ----------------------------------------------------------------------
# Conexión con Claude (solo se usa fuera del modo simulación)
# ----------------------------------------------------------------------
_cliente = None


def _cliente_claude():
    global _cliente
    if _cliente is None:
        import anthropic
        _cliente = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return _cliente


def llamar_claude(system, mensaje, max_tokens=900):
    """Envía un mensaje a Claude y devuelve el texto de la respuesta."""
    respuesta = _cliente_claude().messages.create(
        model=config.MODELO, max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": mensaje}])
    return "".join(b.text for b in respuesta.content if b.type == "text").strip()


def extraer_json(texto):
    """Recupera el objeto JSON de un texto (a veces el modelo agrega palabras alrededor)."""
    inicio, fin = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fin <= inicio:
        raise ValueError("El agente no devolvió JSON")
    return json.loads(texto[inicio:fin + 1])


def a_numero(valor):
    """Convierte '123.4', '-0.8%' o '1,234' en número; si no se puede, None."""
    try:
        return float(str(valor).replace("%", "").replace(",", ""))
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------------
# IRIS · La Recolectora (Agente 1)
# ----------------------------------------------------------------------
DATOS_DEMO = {
    "nombre": "Empresa ficticia (simulación)", "sector": "Tecnología",
    "precio": 150.0, "cambio_pct": 1.2, "fecha_dato": "dato ficticio",
    "pe_ratio": 28.0, "beta": 1.25, "max_52s": 180.0, "min_52s": 120.0,
    "cap_mercado_usd": None,
}


def ficha_demo(ticker, motivo):
    ficha = {"ticker": ticker, **DATOS_DEMO}
    ficha["fuente"] = f"DATOS DEMO, no son reales ({motivo})"
    return ficha


def _leer(objeto, *claves):
    """Primer valor numérico disponible entre varias claves (dict o atributo); None si no hay."""
    for clave in claves:
        try:
            valor = objeto[clave] if hasattr(objeto, "__getitem__") else getattr(objeto, clave)
        except Exception:
            continue
        numero = a_numero(valor)
        if numero is not None and numero == numero:          # descarta NaN
            return numero
    return None


def _texto_yahoo(info, *claves):
    for clave in claves:
        valor = (info or {}).get(clave)
        if valor:
            return str(valor)
    return None


def consultar_yahoo(ticker):
    """Consulta Yahoo Finance con yfinance. Devuelve (ficha, fuentes_usadas). Lanza ValueError si no hay precio.

    Los datos se toman tal cual los entrega Yahoo; lo que no exista queda en None (nunca se inventa).
    """
    import yfinance as yf

    activo = yf.Ticker(ticker)
    fuentes = []

    rapida = {}
    try:
        rapida = activo.fast_info
        fuentes.append("yfinance.fast_info")
    except Exception:
        pass
    info = {}
    try:
        info = activo.info or {}
        fuentes.append("yfinance.info")
    except Exception:
        pass

    precio = _leer(rapida, "last_price", "lastPrice") or _leer(info, "currentPrice", "regularMarketPrice")
    previo = _leer(rapida, "previous_close", "previousClose") or _leer(info, "regularMarketPreviousClose", "previousClose")

    fecha = None
    try:
        historial = activo.history(period="5d")
        if len(historial):
            fuentes.append("yfinance.history")
            fecha = historial.index[-1].strftime("%Y-%m-%d")
            if precio is None:
                precio = float(historial["Close"].iloc[-1])
            if previo is None and len(historial) > 1:
                previo = float(historial["Close"].iloc[-2])
    except Exception:
        pass

    if precio is None:
        raise ValueError(f"Yahoo Finance no devolvió precio para {ticker}")

    cambio = round((precio - previo) / previo * 100, 4) if previo else None   # calculado por código
    ficha = {
        "ticker": ticker,
        "nombre": _texto_yahoo(info, "longName", "shortName") or ticker,
        "sector": _texto_yahoo(info, "sector"),
        "precio": round(precio, 4),
        "cambio_pct": cambio,
        "fecha_dato": fecha,
        "pe_ratio": _leer(info, "trailingPE"),
        "beta": _leer(info, "beta"),
        "max_52s": _leer(rapida, "year_high", "yearHigh") or _leer(info, "fiftyTwoWeekHigh"),
        "min_52s": _leer(rapida, "year_low", "yearLow") or _leer(info, "fiftyTwoWeekLow"),
        "cap_mercado_usd": _leer(rapida, "market_cap", "marketCap") or _leer(info, "marketCap"),
        "fuente": "Yahoo Finance (yfinance)",
    }
    return ficha, fuentes


def agente_recolector(ticker):
    """Devuelve (ficha, fuentes_de_datos_usadas)."""
    if config.MODO_SIMULACION:
        return ficha_demo(ticker, "modo simulación"), []
    try:
        return consultar_yahoo(ticker)
    except Exception as error:                     # sin red, ticker inexistente o Yahoo limitó la consulta
        return ficha_demo(ticker, f"Yahoo Finance no disponible: {type(error).__name__}"), []


# ----------------------------------------------------------------------
# EULER · El Analista (Agente 2)
# ----------------------------------------------------------------------
def calcular_indicadores(ficha):
    """Cálculos deterministas (la IA no hace aritmética)."""
    precio, maximo, minimo = (a_numero(ficha.get(k)) for k in ("precio", "max_52s", "min_52s"))
    beta, pe = a_numero(ficha.get("beta")), a_numero(ficha.get("pe_ratio"))

    # Posición en el rango de 52 semanas: (P - min) / (max - min) × 100
    posicion = None
    if None not in (precio, maximo, minimo) and maximo > minimo:
        posicion = round((precio - minimo) / (maximo - minimo) * 100, 1)

    # Semáforo de beta (umbrales didácticos, no normativos)
    if beta is None:
        semaforo = "⚪ sin dato de beta"
    elif beta < 0.8:
        semaforo = "🟢 volatilidad baja"
    elif beta <= 1.2:
        semaforo = "🟡 volatilidad similar al mercado"
    else:
        semaforo = "🔴 volatilidad alta"

    return {"posicion_rango_52s_pct": posicion, "semaforo_beta": semaforo,
            "beta": beta, "pe_ratio": pe, "cambio_pct": a_numero(ficha.get("cambio_pct"))}


PROMPT_ANALISTA = """Eres Euler, el Analista (Agente 2). Recibes la ficha de Iris y unos indicadores ya calculados.
Tu personalidad: riguroso con los números y paciente para explicarlos.
NO recalcules ni cambies cifras. Interprétalas para un principiante.
Responde SOLO con JSON con las claves:
  lectura_precio (1 frase), lectura_riesgo (1 frase sobre beta),
  lectura_valuacion (1 frase sobre P/E, aclarando que depende del sector),
  pregunta_para_investigar (1 pregunta que el alumno debería investigar)"""


def lectura_simulada(ind):
    pos = ind["posicion_rango_52s_pct"]
    lectura_precio = ("No hay datos suficientes para ubicar el precio en su rango anual." if pos is None else
                      f"El precio está al {pos} % de su rango de 52 semanas (0 % = mínimo, 100 % = máximo).")
    return {
        "lectura_precio": lectura_precio,
        "lectura_riesgo": f"Semáforo de beta: {ind['semaforo_beta']}.",
        "lectura_valuacion": "El P/E solo se interpreta comparándolo con empresas del mismo sector.",
        "pregunta_para_investigar": "¿Cuál es el P/E promedio del sector de esta empresa?",
    }


def agente_analista(ficha):
    indicadores = calcular_indicadores(ficha)
    if config.MODO_SIMULACION:
        lectura = lectura_simulada(indicadores)
    else:
        entrada = json.dumps({"ficha": ficha, "indicadores": indicadores}, ensure_ascii=False)
        texto = llamar_claude(PROMPT_ANALISTA, entrada)
        try:
            lectura = extraer_json(texto)
        except ValueError:
            lectura = {"lectura_precio": texto[:300]}
    return {"ficha": ficha, "indicadores": indicadores, "lectura": lectura}


# ----------------------------------------------------------------------
# VERA · La Comunicadora (Agente 3)
# ----------------------------------------------------------------------
PROMPT_COMUNICADOR = f"""Eres Vera, la Comunicadora (Agente 3). Con el análisis de Euler, redacta una nota para Telegram.
Tu personalidad: clara, breve y honesta sobre los límites del análisis.
- Máximo 900 caracteres, español claro, 3 a 5 emojis como máximo.
- Estructura: título con ticker · cifras clave · semáforo de riesgo · interpretación · pregunta para investigar.
- Usa solo las cifras recibidas; si la fuente dice DEMO, adviértelo en la primera línea.
- Cierra SIEMPRE con: "{DESCARGO}"
Texto plano, sin Markdown."""


def nota_simulada(analisis):
    f, ind, lec = analisis["ficha"], analisis["indicadores"], analisis["lectura"]
    return (f"{FIRMA_VERA}\n⚠️ {f['fuente']}\n"
            f"📊 {f['ticker']} · {f['nombre']}\n"
            f"Precio: {f['precio']} USD ({ind['cambio_pct']} % en el día)\n"
            f"Riesgo: {ind['semaforo_beta']} (beta {ind['beta']})\n"
            f"{lec['lectura_precio']}\n"
            f"{lec['lectura_valuacion']}\n"
            f"🔎 {lec['pregunta_para_investigar']}\n\n{DESCARGO}")


def agente_comunicador(analisis):
    if config.MODO_SIMULACION:
        return nota_simulada(analisis)
    texto = llamar_claude(PROMPT_COMUNICADOR, json.dumps(analisis, ensure_ascii=False), max_tokens=600)
    if DESCARGO not in texto:                      # garantía aunque el modelo lo olvide
        texto += f"\n\n{DESCARGO}"
    return f"{FIRMA_VERA}\n{texto}"
