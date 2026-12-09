"""Informe PDF de la Mesa Financiera, en paleta de colores fríos (azules, cian y verde azulado).

Recibe el resultado completo de Batuta (ficha de Iris, análisis de Euler y nota de Vera)
y genera un PDF de una o dos páginas con reportlab. Los números los trae la ficha tal cual:
aquí solo se presentan.
"""
import os
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Circle, Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, PageTemplate, Paragraph, Spacer,
                                Table, TableStyle)

# ----------------------------------------------------------------------
# Paleta fría
# ----------------------------------------------------------------------
MARINO = colors.HexColor("#0B1F3A")        # encabezado y títulos
AZUL = colors.HexColor("#1F4E79")          # cifras destacadas
ACERO = colors.HexColor("#3D5A73")         # texto secundario
TURQUESA = colors.HexColor("#1B998B")      # acento principal
CIAN = colors.HexColor("#A9D6E5")          # detalles claros
HIELO = colors.HexColor("#E8F1F8")         # fondos suaves
NIEBLA = colors.HexColor("#F5F9FC")        # zebra
INDIGO = colors.HexColor("#5E548E")        # alertas (en lugar de rojo)
TEXTO = colors.HexColor("#14263B")

ANCHO_UTIL = A4[0] - 4 * cm

ESTILOS = {
    "titulo": ParagraphStyle("titulo", fontName="Helvetica-Bold", fontSize=19, leading=23, textColor=MARINO),
    "sub": ParagraphStyle("sub", fontName="Helvetica", fontSize=10, leading=14, textColor=ACERO),
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=AZUL,
                         spaceBefore=12, spaceAfter=5),
    "cuerpo": ParagraphStyle("cuerpo", fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=TEXTO),
    "etiqueta": ParagraphStyle("etiqueta", fontName="Helvetica-Bold", fontSize=7.5, leading=10, textColor=ACERO),
    "cifra": ParagraphStyle("cifra", fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=AZUL),
    "tabla_h": ParagraphStyle("tabla_h", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=colors.white),
    "label": ParagraphStyle("label", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white),
    "pie": ParagraphStyle("pie", fontName="Helvetica-Oblique", fontSize=8, leading=11, textColor=ACERO),
}


# ----------------------------------------------------------------------
# Utilidades de texto
# ----------------------------------------------------------------------
def _limpio(texto):
    """Quita emojis y símbolos que la fuente estándar del PDF no puede dibujar; escapa para Paragraph."""
    seguro = str(texto if texto is not None else "").encode("cp1252", "ignore").decode("cp1252").strip()
    return escape(seguro).replace("\n", "<br/>")


def _num(valor, decimales=2, sufijo=""):
    try:
        return f"{float(valor):,.{decimales}f}{sufijo}"
    except (TypeError, ValueError):
        return "n/d"


def _capitalizacion(valor):
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return "n/d"
    if v >= 1e12:
        return f"{v / 1e12:,.2f} billones de USD"
    if v >= 1e9:
        return f"{v / 1e9:,.1f} mil millones de USD"
    return f"{v / 1e6:,.1f} millones de USD"


def _color_semaforo(texto):
    """Verde azulado = tranquilo, azul = intermedio, índigo = atención, gris azulado = sin dato."""
    if "🟢" in texto:
        return TURQUESA
    if "🟡" in texto:
        return AZUL
    if "🔴" in texto:
        return INDIGO
    return ACERO


def _p(texto, estilo="cuerpo"):
    return Paragraph(_limpio(texto), ESTILOS[estilo])


# ----------------------------------------------------------------------
# Piezas visuales
# ----------------------------------------------------------------------
def _tarjetas(ficha, indicadores):
    cambio = indicadores.get("cambio_pct")
    color_cambio = TURQUESA if (cambio or 0) >= 0 else INDIGO
    signo = "+" if (cambio or 0) > 0 else ""
    datos = [
        ("PRECIO (USD)", _num(ficha.get("precio")), AZUL),
        ("CAMBIO EN EL DÍA", "n/d" if cambio is None else f"{signo}{_num(cambio)} %", color_cambio),
        ("BETA", _num(indicadores.get("beta")), _color_semaforo(indicadores.get("semaforo_beta", ""))),
        ("P/E", _num(indicadores.get("pe_ratio"), 1), AZUL),
    ]
    celdas = []
    for etiqueta, cifra, color in datos:
        estilo = ParagraphStyle("c", parent=ESTILOS["cifra"], textColor=color)
        celda = [Paragraph(etiqueta, ESTILOS["etiqueta"]), Spacer(1, 3), Paragraph(cifra, estilo)]
        pie = _limpio(indicadores.get("semaforo_beta", "")) if etiqueta == "BETA" else ""
        celda.append(Paragraph(pie or "&nbsp;", ParagraphStyle("pc", parent=ESTILOS["etiqueta"], textColor=color,
                                                               fontSize=7, leading=9)))
        celdas.append(celda)
    ancho = ANCHO_UTIL / 4
    tabla = Table([celdas], colWidths=[ancho] * 4)
    estilo = [("BACKGROUND", (0, 0), (-1, -1), HIELO),
              ("LINEAFTER", (0, 0), (-2, -1), 6, colors.white),
              ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
              ("LEFTPADDING", (0, 0), (-1, -1), 10)]
    for i, (_, _, color) in enumerate(datos):
        estilo.append(("LINEABOVE", (i, 0), (i, 0), 3, color))
    tabla.setStyle(TableStyle(estilo))
    return tabla


def _barra_rango(ficha, posicion):
    """Barra del rango de 52 semanas con el precio marcado; None si faltan datos."""
    if posicion is None:
        return None
    alto = 44
    dibujo = Drawing(ANCHO_UTIL, alto)
    y, grosor = 18, 9
    dibujo.add(Rect(0, y, ANCHO_UTIL, grosor, rx=4, ry=4, fillColor=HIELO, strokeColor=CIAN, strokeWidth=0.6))
    x = max(0, min(100, posicion)) / 100 * ANCHO_UTIL
    if x > 0:
        dibujo.add(Rect(0, y, x, grosor, rx=4, ry=4, fillColor=TURQUESA, strokeColor=None))
    dibujo.add(Circle(x, y + grosor / 2, 7, fillColor=colors.white, strokeColor=MARINO, strokeWidth=1.8))
    dibujo.add(String(0, 3, f"Mín. 52 sem.: {_num(ficha.get('min_52s'))}",
                      fontName="Helvetica", fontSize=8, fillColor=ACERO))
    dibujo.add(String(ANCHO_UTIL, 3, f"Máx. 52 sem.: {_num(ficha.get('max_52s'))}",
                      fontName="Helvetica", fontSize=8, fillColor=ACERO, textAnchor="end"))
    etiqueta_x = min(max(x, 40), ANCHO_UTIL - 40)
    dibujo.add(String(etiqueta_x, y + 15, f"Precio actual · {_num(posicion, 1)} % del rango",
                      fontName="Helvetica-Bold", fontSize=8.5, fillColor=MARINO, textAnchor="middle"))
    return dibujo


def _tabla_ficha(ficha):
    filas = [
        ("Fecha del dato", ficha.get("fecha_dato") or "n/d"),
        ("P/E (precio / utilidad)", _num(ficha.get("pe_ratio"), 1)),
        ("Beta", _num(ficha.get("beta"))),
        ("Máximo 52 semanas (USD)", _num(ficha.get("max_52s"))),
        ("Mínimo 52 semanas (USD)", _num(ficha.get("min_52s"))),
        ("Capitalización de mercado", _capitalizacion(ficha.get("cap_mercado_usd"))),
        ("Fuente", ficha.get("fuente")),
    ]
    datos = [[Paragraph("Dato", ESTILOS["tabla_h"]), Paragraph("Valor", ESTILOS["tabla_h"])]]
    datos += [[_p(k, "cuerpo"), _p(v, "cuerpo")] for k, v in filas]
    tabla = Table(datos, colWidths=[ANCHO_UTIL * 0.38, ANCHO_UTIL * 0.62], repeatRows=1)
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), MARINO),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, NIEBLA]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, CIAN),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return tabla


def _tabla_lectura(lectura):
    etiquetas = [("lectura_precio", "Precio"), ("lectura_riesgo", "Riesgo"),
                 ("lectura_valuacion", "Valuación"), ("pregunta_para_investigar", "Para investigar")]
    filas = [(e, lectura[k]) for k, e in etiquetas if lectura.get(k)]
    if not filas:
        return None
    datos = [[Paragraph(e, ESTILOS["label"]), _p(t)] for e, t in filas]
    tabla = Table(datos, colWidths=[3.2 * cm, ANCHO_UTIL - 3.2 * cm])
    estilo = [("BACKGROUND", (0, 0), (0, -1), AZUL),
              ("ROWBACKGROUNDS", (1, 0), (1, -1), [HIELO, NIEBLA]),
              ("LINEBELOW", (0, 0), (-1, -2), 1.5, colors.white),
              ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
              ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
              ("LEFTPADDING", (0, 0), (-1, -1), 9)]
    tabla.setStyle(TableStyle(estilo))
    return tabla


def _nota_vera(nota):
    tabla = Table([[_p(nota)]], colWidths=[ANCHO_UTIL])
    tabla.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), HIELO),
                               ("LINEBEFORE", (0, 0), (0, -1), 3.5, TURQUESA),
                               ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
                               ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 10)]))
    return tabla


def _marco_de_pagina(ticker):
    def dibujar(lienzo, documento):
        ancho, alto = A4
        lienzo.saveState()
        lienzo.setFillColor(MARINO)
        lienzo.rect(0, alto - 3.3 * cm, ancho, 3.3 * cm, stroke=0, fill=1)
        lienzo.setFillColor(TURQUESA)
        lienzo.rect(0, alto - 3.3 * cm - 0.16 * cm, ancho, 0.16 * cm, stroke=0, fill=1)
        lienzo.setFillColor(colors.white)
        lienzo.setFont("Helvetica-Bold", 20)
        lienzo.drawString(2 * cm, alto - 1.7 * cm, "Mesa Financiera")
        lienzo.setFillColor(CIAN)
        lienzo.setFont("Helvetica", 9.5)
        lienzo.drawString(2 * cm, alto - 2.4 * cm, "Informe de análisis · Batuta, Iris, Euler y Vera")
        lienzo.setFillColor(colors.white)
        lienzo.setFont("Helvetica-Bold", 26)
        lienzo.drawRightString(ancho - 2 * cm, alto - 2.05 * cm, ticker)
        lienzo.setStrokeColor(CIAN)
        lienzo.setLineWidth(0.6)
        lienzo.line(2 * cm, 1.5 * cm, ancho - 2 * cm, 1.5 * cm)
        lienzo.setFillColor(ACERO)
        lienzo.setFont("Helvetica", 8)
        lienzo.drawString(2 * cm, 1.0 * cm, "Material educativo · no es recomendación de inversión")
        lienzo.drawRightString(ancho - 2 * cm, 1.0 * cm, f"Página {documento.page}")
        lienzo.restoreState()
    return dibujar


# ----------------------------------------------------------------------
# API pública
# ----------------------------------------------------------------------
def generar_pdf(resultado, ruta):
    """Crea el PDF en `ruta` a partir del resultado de pipeline() y devuelve la ruta."""
    ficha = resultado["entrega_1_ficha"]
    analisis = resultado["entrega_2_analisis"]
    indicadores, lectura = analisis["indicadores"], analisis["lectura"]
    ticker = ficha.get("ticker", "")

    try:
        fecha = datetime.fromisoformat(resultado["fecha_utc"]).strftime("%d/%m/%Y %H:%M UTC")
    except (KeyError, ValueError):
        fecha = ""

    historia = [
        _p(ficha.get("nombre") or ticker, "titulo"),
        _p(f"{ticker} · {ficha.get('sector') or 'sector n/d'} · modo {resultado.get('modo', '')} · generado {fecha}", "sub"),
        Spacer(1, 12),
        _tarjetas(ficha, indicadores),
    ]

    barra = _barra_rango(ficha, indicadores.get("posicion_rango_52s_pct"))
    if barra is not None:
        historia += [Paragraph("Posición en el rango de 52 semanas", ESTILOS["h2"]), barra]

    tabla_lectura = _tabla_lectura(lectura)
    if tabla_lectura is not None:
        historia += [Paragraph("Interpretación de Euler", ESTILOS["h2"]), tabla_lectura]

    historia += [Paragraph("Ficha de datos de Iris", ESTILOS["h2"]), _tabla_ficha(ficha),
                 KeepTogether([Paragraph("Nota final de Vera", ESTILOS["h2"]), _nota_vera(resultado["entrega_3_nota"])]),
                 Spacer(1, 10),
                 _p("Los números provienen de la fuente indicada y los cálculos los hace el código; la IA solo "
                    "interpreta. Nota educativa, no es recomendación de inversión.", "pie")]

    carpeta = os.path.dirname(ruta)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    documento = BaseDocTemplate(ruta, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                                topMargin=4.3 * cm, bottomMargin=2.1 * cm,
                                title=f"Mesa Financiera · {ticker}", author="Mesa Financiera")
    marco = Frame(documento.leftMargin, documento.bottomMargin, documento.width, documento.height, id="contenido")
    documento.addPageTemplates([PageTemplate(id="informe", frames=[marco], onPage=_marco_de_pagina(ticker))])
    documento.build(historia)
    return ruta
