"""
configurar_adafruit.py - Crea en Adafruit IO los feeds y el dashboard de la nevera.

Usa la API REST de Adafruit IO (https://io.adafruit.com/api/docs) con las
credenciales del archivo .env (AIO_USERNAME, AIO_KEY). Es idempotente: si
un feed, el dashboard o sus bloques ya existen, no los duplica.

El plan gratuito permite 10 feeds: el proyecto usa exactamente 10.

Uso:
    python herramientas/configurar_adafruit.py
"""

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gateway import config  # noqa: E402

API = f"https://io.adafruit.com/api/v2/{config.AIO_USERNAME}"
P = config.AIO_PREFIJO
DASHBOARD_KEY = f"{P}-cadena-frio"

FEEDS = {
    f"{P}-temperatura": "Temperatura de la nevera (°C)",
    f"{P}-humedad": "Humedad relativa (%)",
    f"{P}-energia": "Red eléctrica (%)",
    f"{P}-puerta": "Puerta (1 = abierta)",
    f"{P}-nivel": "Estado: NORMAL / ADVERTENCIA / ALARMA",
    f"{P}-compresor": "Compresor (control)",
    f"{P}-cerradura": "Cerradura (control, ON = bloqueada)",
    f"{P}-modo": "Modo AUTO/MANUAL (control)",
    f"{P}-temp-max": "Temperatura máxima permitida (control)",
    f"{P}-alertas": "Alertas y bitácora",
}

# (nombre, tipo visual, feeds, propiedades)
BLOQUES = [
    ("Temperatura de la nevera", "line_chart", [f"{P}-temperatura"],
     {"historyHours": "1", "xAxisLabel": "Hora", "yAxisLabel": "°C",
      "yAxisMin": "-2", "yAxisMax": "16"}),
    ("Humedad y energía", "line_chart", [f"{P}-humedad", f"{P}-energia"],
     {"historyHours": "1", "xAxisLabel": "Hora", "yAxisLabel": "%"}),
    ("Temperatura", "gauge", [f"{P}-temperatura"],
     {"minValue": "-5", "maxValue": "15", "label": "°C", "decimalPlaces": "1",
      "lowWarning": "2", "highWarning": "8"}),
    ("Energía", "gauge", [f"{P}-energia"],
     {"minValue": "0", "maxValue": "100", "label": "%", "decimalPlaces": "0",
      "lowWarning": "20"}),
    ("Estado", "text", [f"{P}-nivel"], {"fontSize": "24"}),
    ("Puerta abierta", "indicator", [f"{P}-puerta"],
     {"onColor": "#e53935", "offColor": "#43a047", "test": "=", "value": "1"}),
    ("Modo", "toggle_button", [f"{P}-modo"],
     {"onText": "AUTO", "offText": "MANUAL", "onValue": "AUTO", "offValue": "MANUAL"}),
    ("Compresor", "toggle_button", [f"{P}-compresor"],
     {"onText": "ON", "offText": "OFF", "onValue": "ON", "offValue": "OFF"}),
    ("Cerradura bloqueada", "toggle_button", [f"{P}-cerradura"],
     {"onText": "SI", "offText": "NO", "onValue": "ON", "offValue": "OFF"}),
    ("Temp. máxima permitida", "slider", [f"{P}-temp-max"],
     {"min": "4", "max": "12", "step": "0.5"}),
    ("Alertas", "stream", [f"{P}-alertas"],
     {"fontSize": "12", "showName": "no", "showTimestamp": "yes"}),
]

# Posición en la cuadrícula de pantallas grandes (16 columnas): (x, y, ancho, alto)
DISTRIBUCION = {
    "Temperatura de la nevera": (0, 0, 8, 4),
    "Humedad y energía": (8, 0, 8, 4),
    "Temperatura": (0, 4, 3, 3),
    "Energía": (3, 4, 3, 3),
    "Estado": (6, 4, 3, 2),
    "Puerta abierta": (9, 4, 3, 2),
    "Modo": (12, 4, 2, 2),
    "Compresor": (14, 4, 2, 2),
    "Cerradura bloqueada": (6, 6, 3, 2),
    "Temp. máxima permitida": (9, 6, 7, 2),
    "Alertas": (0, 8, 16, 3),
}


def api(metodo, ruta, cuerpo=None):
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(f"{API}{ruta}", data=datos, method=metodo,
                                 headers={"X-AIO-Key": config.AIO_KEY,
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        detalle = e.read().decode(errors="replace")
        raise RuntimeError(f"{metodo} {ruta} -> HTTP {e.code}: {detalle}") from None


def main():
    if not config.adafruit_habilitado():
        sys.exit("Configure AIO_USERNAME y AIO_KEY en el archivo .env")

    existentes = {f["key"]: f for f in api("GET", "/feeds")}
    ids = {}
    for clave, nombre in FEEDS.items():
        if clave in existentes:
            print(f"  feed {clave}: ya existe")
            ids[clave] = existentes[clave]["id"]
        else:
            feed = api("POST", "/feeds", {"feed": {"name": clave, "key": clave,
                                                   "description": nombre,
                                                   "visibility": "public"}})
            print(f"  feed {clave}: creado")
            ids[clave] = feed["id"]

    tableros = {d["key"] for d in api("GET", "/dashboards")}
    if DASHBOARD_KEY not in tableros:
        api("POST", "/dashboards", {"dashboard": {
            "name": "Cadena de Frío IoT", "key": DASHBOARD_KEY,
            "description": "Desarrollo de Software VIII - Proyecto final: "
                           "nevera de vacunas y biológicos (+2 a +8 °C)"}})
        print(f"  dashboard {DASHBOARD_KEY}: creado")
    # Público (solo lectura para visitantes) y con fondo claro
    api("PATCH", f"/dashboards/{DASHBOARD_KEY}",
        {"visibility": "public", "color_mode": "light", "show_header": False})

    actuales = {b["name"] for b in api("GET", f"/dashboards/{DASHBOARD_KEY}/blocks")}
    for nombre, tipo, feeds, props in BLOQUES:
        if nombre in actuales:
            print(f"  bloque '{nombre}': ya existe")
            continue
        api("POST", f"/dashboards/{DASHBOARD_KEY}/blocks", {"block": {
            "name": nombre, "visual_type": tipo, "properties": props,
            "block_feeds": [{"feed_id": str(ids[f])} for f in feeds]}})
        print(f"  bloque '{nombre}' ({tipo}): creado")

    acomodar_bloques()
    print(f"\nListo: https://io.adafruit.com/{config.AIO_USERNAME}/dashboards/{DASHBOARD_KEY}")


def acomodar_bloques():
    """La API ignora la posición al crear bloques; la posición se guarda en
    el campo `layouts` del dashboard (una distribución por tamaño de pantalla)."""
    tablero = api("GET", f"/dashboards/{DASHBOARD_KEY}")
    ids = {b["name"]: str(b["id"]) for b in api("GET", f"/dashboards/{DASHBOARD_KEY}/blocks")}
    grande = [{"i": ids[n], "x": x, "y": y, "w": w, "h": h}
              for n, (x, y, w, h) in DISTRIBUCION.items() if n in ids]
    layouts = dict(tablero.get("layouts") or {})
    layouts["xl"] = layouts["lg"] = grande
    api("POST", f"/dashboards/{DASHBOARD_KEY}/update_layouts", {"layouts": layouts})
    print("  distribución del dashboard: actualizada")


if __name__ == "__main__":
    main()
