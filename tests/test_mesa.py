"""Pruebas en modo simulación: verifican la cadena sin llaves ni internet.  Ejecutar: pytest -q"""
import json
import os

import pytest

os.environ["MODO_SIMULACION"] = "1"

from mesa import agentes, config, pipeline as pl          # noqa: E402
from mesa import comandos                                  # noqa: E402


@pytest.fixture(autouse=True)
def simulacion(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "MODO_SIMULACION", True)
    monkeypatch.setattr(config, "CARPETA_SALIDAS", str(tmp_path))


def test_formula_posicion_rango_52_semanas():
    ind = agentes.calcular_indicadores({"precio": "250.5", "max_52s": "300", "min_52s": "200", "beta": "0.7"})
    assert ind["posicion_rango_52s_pct"] == 50.5          # (250.5-200)/(300-200)*100
    assert ind["semaforo_beta"].startswith("🟢")


@pytest.mark.parametrize("beta, color", [(0.5, "🟢"), (0.8, "🟡"), (1.2, "🟡"), (1.3, "🔴"), (None, "⚪")])
def test_semaforo_beta(beta, color):
    assert agentes.calcular_indicadores({"beta": beta})["semaforo_beta"].startswith(color)


def test_datos_faltantes_no_rompen_el_calculo():
    ind = agentes.calcular_indicadores({"precio": None, "max_52s": "100", "min_52s": "100"})
    assert ind["posicion_rango_52s_pct"] is None


def test_extraer_json_con_texto_alrededor():
    assert agentes.extraer_json('Aquí tienes: {"a": 1} listo')["a"] == 1
    with pytest.raises(ValueError):
        agentes.extraer_json("sin json")


@pytest.mark.parametrize("entrada, esperado", [(" aapl ", "AAPL"), ("brk.b", "BRK.B")])
def test_ticker_valido(entrada, esperado):
    assert pl.normalizar_ticker(entrada) == esperado


@pytest.mark.parametrize("entrada", ["", "AAPL; rm -rf", "ACCIONMUYLARGAXYZ"])
def test_ticker_invalido(entrada):
    with pytest.raises(ValueError):
        pl.normalizar_ticker(entrada)


def test_cadena_completa_output_es_input():
    avisos = []
    r = pl.pipeline("msft", avisar=avisos.append)
    assert r["entrega_2_analisis"]["ficha"] == r["entrega_1_ficha"]       # 1 → 2
    assert r["entrega_1_ficha"]["ticker"] in r["entrega_3_nota"]          # 2 → 3
    assert agentes.DESCARGO in r["entrega_3_nota"]
    assert any("Entrega 1→2" in a for a in avisos) and any("Entrega 2→3" in a for a in avisos)
    with open(r["archivo"], encoding="utf-8") as f:
        assert json.load(f)["ticker"] == "MSFT"


def test_yahoo_caido_usa_respaldo_demo(monkeypatch):
    monkeypatch.setattr(config, "MODO_SIMULACION", False)

    def falla(ticker):
        raise ConnectionError("sin red")
    monkeypatch.setattr(agentes, "consultar_yahoo", falla)
    ficha, fuentes = agentes.agente_recolector("AAPL")
    assert "DEMO" in ficha["fuente"] and fuentes == []


def test_agentes_reales_encadenan_con_yahoo_y_claude_simulados(monkeypatch):
    """Imita Yahoo Finance y Claude para revisar el camino 'real' sin red ni llaves."""
    monkeypatch.setattr(config, "MODO_SIMULACION", False)

    def yahoo_falso(ticker):
        return ({"ticker": ticker, "nombre": "IBM", "sector": "Tech", "precio": 250.5, "cambio_pct": -0.8,
                 "fecha_dato": "2026-12-08", "pe_ratio": 40.1, "beta": 0.7, "max_52s": 300.0, "min_52s": 200.0,
                 "cap_mercado_usd": 2.3e11, "fuente": "Yahoo Finance (yfinance)"}, ["yfinance.fast_info"])

    def claude_falso(system, mensaje, max_tokens=900):
        if "Analista" in system:
            datos = json.loads(mensaje)
            assert datos["indicadores"]["posicion_rango_52s_pct"] == 50.5   # recibió la entrega 1
            return '{"lectura_precio":"a","lectura_riesgo":"b","lectura_valuacion":"c","pregunta_para_investigar":"d"}'
        assert '"lectura_precio": "a"' in mensaje                           # recibió la entrega 2
        return "IBM: nota sin descargo"

    monkeypatch.setattr(agentes, "consultar_yahoo", yahoo_falso)
    monkeypatch.setattr(agentes, "llamar_claude", claude_falso)
    r = pl.pipeline("IBM", avisar=lambda t: None)
    assert r["herramientas_datos"] == ["yfinance.fast_info"]
    assert r["entrega_1_ficha"]["fuente"] == "Yahoo Finance (yfinance)"
    assert r["entrega_3_nota"].endswith(agentes.DESCARGO)                   # el descargo se garantiza
    assert r["pdf"].endswith(".pdf") and os.path.getsize(r["pdf"]) > 2000


def test_consultar_yahoo_calcula_cambio_y_no_inventa(monkeypatch):
    """Con un Yahoo simulado: el cambio lo calcula el código y lo ausente queda en None."""
    import sys
    import types

    class Activo:
        fast_info = {"last_price": 110.0, "previous_close": 100.0, "year_high": 120.0, "year_low": 80.0}
        info = {"longName": "Acme Corp"}

        def history(self, period):
            raise RuntimeError("sin historial")

    falso = types.SimpleNamespace(Ticker=lambda t: Activo())
    monkeypatch.setitem(sys.modules, "yfinance", falso)
    ficha, fuentes = agentes.consultar_yahoo("ACME")
    assert ficha["cambio_pct"] == 10.0 and ficha["nombre"] == "Acme Corp"
    assert ficha["beta"] is None and ficha["pe_ratio"] is None and ficha["sector"] is None
    assert "yfinance.history" not in fuentes


def test_informe_pdf_con_datos_incompletos(tmp_path):
    """El PDF no se rompe si Yahoo no entregó beta, P/E ni rango."""
    r = pl.pipeline("AAPL", avisar=lambda t: None, guardar=False)
    r["entrega_1_ficha"].update({"beta": None, "pe_ratio": None, "max_52s": None, "min_52s": None})
    r["entrega_2_analisis"]["indicadores"] = agentes.calcular_indicadores(r["entrega_1_ficha"])
    from mesa.informe import generar_pdf
    ruta = generar_pdf(r, str(tmp_path / "x.pdf"))
    assert open(ruta, "rb").read(5) == b"%PDF-"


def _falsos_telegram(monkeypatch):
    enviados, documentos = [], []
    monkeypatch.setattr(comandos, "enviar", lambda chat, texto, teclado=None: enviados.append((chat, texto, teclado)))
    monkeypatch.setattr(comandos, "enviar_documento", lambda chat, ruta, pie="": documentos.append(ruta))
    monkeypatch.setattr(comandos, "responder_callback", lambda _id: None)
    return enviados, documentos


def test_bot_ignora_chats_ajenos_y_muestra_menu(monkeypatch):
    enviados, documentos = _falsos_telegram(monkeypatch)
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "111")
    assert comandos.atender({"chat": {"id": 999}, "text": "/analiza AAPL"}) is None
    assert enviados[-1][1] == "Este bot es privado."
    comandos.atender({"chat": {"id": 111}, "text": "hola"})
    assert "Mesa Financiera" in enviados[-1][1] and enviados[-1][2]["inline_keyboard"]   # menú con botones
    comandos.atender({"chat": {"id": 111}, "text": "/ayuda"})
    assert "Yahoo Finance" in enviados[-1][1]
    r = comandos.atender({"chat": {"id": 111}, "text": "/analiza@MiBot aapl"})
    assert r["ticker"] == "AAPL" and agentes.DESCARGO in enviados[-1][1]
    assert documentos == [r["pdf"]]                         # el PDF también llegó al chat


def test_boton_del_menu_dispara_el_analisis(monkeypatch):
    enviados, documentos = _falsos_telegram(monkeypatch)
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "111")
    boton = {"update_id": 1, "callback_query": {"id": "cb1", "from": {"id": 111}, "data": "analiza:MSFT",
                                                "message": {"chat": {"id": 111}}}}
    r = comandos.atender_actualizacion(boton)
    assert r["ticker"] == "MSFT" and len(documentos) == 1


def test_menu_de_comandos_incluye_las_opciones():
    from mesa import telegram_io
    nombres = [c for c, _ in telegram_io.COMANDOS]
    assert {"start", "menu", "analiza", "ayuda"} <= set(nombres)
    datos = [b["callback_data"] for fila in telegram_io.teclado_menu()["inline_keyboard"] for b in fila]
    assert "analiza:AAPL" in datos and "ayuda" in datos


def test_revision_de_github_actions_atiende_y_confirma(monkeypatch):
    """Simula la corrida de GitHub Actions: 4 mensajes pendientes, límite de 3 por revisión."""
    import revisar_telegram as rt
    pendientes = [{"update_id": i, "message": {"chat": {"id": 111}, "text": t}}
                  for i, t in enumerate(["/analiza AAPL", "hola", "/analiza MSFT", "/analiza NVDA"], start=10)]
    confirmados, enviados = [], []
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "111")
    monkeypatch.setattr(config, "MAX_ANALISIS_POR_RUN", 3)
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "token-de-prueba")
    monkeypatch.setattr(rt, "verificar_bot", lambda: "bot_prueba")
    monkeypatch.setattr(rt, "preparar_polling", lambda: None)
    monkeypatch.setattr(rt, "obtener_mensajes", lambda: pendientes)
    monkeypatch.setattr(rt, "confirmar_leidos", confirmados.append)
    monkeypatch.setattr(comandos, "enviar", lambda chat, texto, teclado=None: enviados.append(texto))
    monkeypatch.setattr(comandos, "enviar_documento", lambda chat, ruta, pie="": None)
    rt.main()
    assert confirmados == [10, 11, 12]                      # NVDA queda para la siguiente revisión
    assert sum(agentes.DESCARGO in t for t in enviados) == 2  # AAPL y MSFT recibieron su nota


def test_revision_sin_token_termina_sin_error(monkeypatch, capsys):
    """Una copia de la plantilla sin Secrets no debe marcar error en Actions cada 10 minutos."""
    import revisar_telegram as rt
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
    rt.main()
    assert "nada que revisar" in capsys.readouterr().out


def test_los_agentes_se_presentan_con_su_nombre():
    """Los nombres del mockup (Batuta, Iris, Euler, Vera) aparecen en Telegram."""
    avisos = []
    r = pl.pipeline("AAPL", avisar=avisos.append)
    texto = "\n".join(avisos)
    for nombre in ("Batuta", "Iris", "Euler", "Vera"):
        assert nombre in texto
    assert r["entrega_3_nota"].startswith(agentes.FIRMA_VERA)
