"""
simulador_dispositivo.py - Simula la Pico W en la PC (sin Wokwi).

Sirve para probar el gateway, la base de datos y Adafruit IO cuando Wokwi
no está disponible. Reutiliza el MISMO controlador del dispositivo
(dispositivo/controlador.py) con actuadores falsos, así que la lógica de
la cadena de frío es idéntica.

Modelo térmico sencillo: con el compresor encendido la nevera se enfría;
apagado se calienta poco a poco, y con la puerta abierta se calienta más
rápido. Cada cierto tiempo la puerta se abre sola para ver las alertas.

Uso:
    python herramientas/simulador_dispositivo.py
"""

import json
import random
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "dispositivo"))
sys.path.insert(0, str(RAIZ))

from event_bus import EventBus                      # noqa: E402
from controlador import ControladorCadenaFrio       # noqa: E402
from gateway import config as cfg_gw                # noqa: E402

UMBRALES = {"temp_min": 2.0, "temp_max": 8.0, "compresor_on": 6.0,
            "compresor_off": 4.0, "humedad_max": 80.0, "energia_min": 20.0,
            "puerta_max_s": 20, "tolerancia_s": 10}


class ActuadorFalso:
    def __init__(self, inicial=False):
        self.estado = inicial

    def establecer(self, valor):
        self.estado = valor


class RetardoFalso:
    """Equivalente en PC de temporizadores.Retardo (usa threading.Timer)."""

    def __init__(self, bus, evento):
        self._bus, self._evento, self._timer, self.activo = bus, evento, None, False

    def iniciar(self, segundos):
        self.cancelar()
        self.activo = True
        self._timer = threading.Timer(segundos, self._vencer)
        self._timer.daemon = True
        self._timer.start()

    def cancelar(self):
        if self._timer:
            self._timer.cancel()
        self.activo = False

    def _vencer(self):
        if self.activo:
            self.activo = False
            self._bus.emitir(self._evento)


def ahora_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    base = cfg_gw.TOPICO_BASE
    bus = EventBus()
    act = {"compresor": ActuadorFalso(), "cerradura": ActuadorFalso(True),
           "led": ActuadorFalso("azul"), "buzzer": ActuadorFalso()}
    retardos = {"puerta": RetardoFalso(bus, "puerta_excedida"),
                "excursion": RetardoFalso(bus, "excursion_confirmada")}
    ctrl = ControladorCadenaFrio(bus, act, UMBRALES, retardos)

    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                      client_id=f"sim-cf-{uuid.uuid4().hex[:8]}")
    cli.will_set(f"{base}/conexion", "offline", qos=1, retain=True)

    def al_conectar(c, *_):
        c.publish(f"{base}/conexion", "online", qos=1, retain=True)
        c.subscribe(f"{base}/comandos", qos=1)
        c.publish(f"{base}/estado", json.dumps(ctrl.estado()), retain=True)
        print("[sim] conectado a", cfg_gw.MQTT_BROKER, "base", base)

    def al_recibir(_c, _u, msg):
        try:
            bus.emitir("comando", json.loads(msg.payload))
        except json.JSONDecodeError:
            pass

    cli.on_connect = al_conectar
    cli.on_message = al_recibir
    cli.connect(cfg_gw.MQTT_BROKER, cfg_gw.MQTT_PORT, 60)
    cli.loop_start()

    def evento(tipo):
        return lambda d: cli.publish(f"{base}/eventos", json.dumps(
            {"ts": ahora_utc(), "tipo": tipo, "detalle": d}))

    bus.suscribir("lectura", ctrl.on_lectura)
    bus.suscribir("comando", ctrl.on_comando)
    bus.suscribir("puerta_excedida", ctrl.on_puerta_excedida)
    bus.suscribir("excursion_confirmada", ctrl.on_excursion_confirmada)
    for interno, tipo in (("actuador_cambiado", "actuador"), ("modo_cambiado", "modo"),
                          ("alerta", "alerta"), ("excursion", "excursion"),
                          ("puerta_cambiada", "puerta"), ("energia", "energia"),
                          ("alarma_reconocida", "alarma_reconocida"),
                          ("comando_procesado", "comando")):
        bus.suscribir(interno, evento(tipo))
    bus.suscribir("estado_cambiado",
                  lambda e: cli.publish(f"{base}/estado", json.dumps(e), retain=True))

    temperatura, inicio = 5.0, time.time()
    ultima_lectura = ultima_publicacion = 0.0
    try:
        while True:
            ahora = time.time()
            t = ahora - inicio
            if ahora - ultima_lectura >= 2:
                ultima_lectura = ahora
                # La puerta se abre 30 s de cada 3 minutos
                abierta = 60 <= (t % 180) < 90
                if abierta != ctrl.puerta_abierta:
                    ctrl.on_puerta(abierta)
                if act["compresor"].estado:
                    temperatura -= 0.25
                else:
                    temperatura += 0.12
                if abierta:
                    temperatura += 0.35
                temperatura += random.uniform(-0.05, 0.05)
                datos = {"temperatura": round(temperatura, 1),
                         "humedad": round(55 + random.uniform(-2, 2), 1),
                         "energia": 100.0, "puerta_abierta": abierta}
                bus.emitir("lectura", datos)
            if ahora - ultima_publicacion >= 10 and ctrl.ultima_lectura:
                ultima_publicacion = ahora
                datos = dict(ctrl.ultima_lectura, ts=ahora_utc(), uptime_ms=int(t * 1000))
                cli.publish(f"{base}/telemetria", json.dumps(datos))
                print("[sim]", datos, ctrl.nivel, "compresor", act["compresor"].estado)
            bus.despachar()
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        cli.publish(f"{base}/conexion", "offline", qos=1, retain=True)
        cli.loop_stop()
        cli.disconnect()


if __name__ == "__main__":
    main()
