"""
red.py - Conectividad de la Pico W: WiFi y cliente MQTT con reconexión.

El cliente MQTT:
  * Publica en  <TOPICO_BASE>/telemetria | estado | eventos | conexion
  * Se suscribe a <TOPICO_BASE>/comandos (QoS 1)
  * Deja un "Last Will" (LWT): si la Pico W desaparece sin despedirse,
    el broker publica "offline" en <TOPICO_BASE>/conexion por ella.
  * Es no bloqueante: `revisar()` se llama en cada vuelta del bucle,
    atiende mensajes entrantes, envía PINGs y reconecta si hace falta.
"""

import time

import machine
import network
import ubinascii
import ujson
try:
    from umqtt.simple import MQTTClient      # si el firmware ya lo trae
except ImportError:
    from umqtt_simple import MQTTClient      # copia incluida en el proyecto

_wlan = None
_credenciales = None
_ultimo_reintento_wifi = 0
INTERVALO_REINTENTO_WIFI_MS = 20000


def conectar_wifi(ssid, password, timeout_s=30):
    """Conecta la interfaz WiFi (modo estación). Devuelve True si lo logra.

    Si no lo logra a tiempo, el sistema sigue funcionando en modo local y
    `ClienteMQTT.revisar()` reintenta el WiFi periódicamente.
    """
    global _wlan, _credenciales
    _credenciales = (ssid, password)
    _wlan = network.WLAN(network.STA_IF)
    _wlan.active(True)
    if _wlan.isconnected():
        return True
    print("[wifi] conectando a", ssid)
    _wlan.connect(ssid, password)
    inicio = time.ticks_ms()
    while not _wlan.isconnected():
        if time.ticks_diff(time.ticks_ms(), inicio) > timeout_s * 1000:
            print("[wifi] tiempo agotado; se reintentara en segundo plano")
            return False
        time.sleep_ms(200)
    print("[wifi] conectado, IP:", _wlan.ifconfig()[0])
    return True


def wifi_conectado():
    return _wlan is not None and _wlan.isconnected()


def reintentar_wifi():
    """Relanza la conexión WiFi sin bloquear (no espera el resultado)."""
    global _ultimo_reintento_wifi
    if _wlan is None or _credenciales is None or _wlan.isconnected():
        return
    ahora = time.ticks_ms()
    if time.ticks_diff(ahora, _ultimo_reintento_wifi) < INTERVALO_REINTENTO_WIFI_MS:
        return
    _ultimo_reintento_wifi = ahora
    print("[wifi] reintentando conexion...")
    try:
        _wlan.connect(*_credenciales)
    except OSError as e:
        print("[wifi] error al reintentar:", e)


class ClienteMQTT:
    def __init__(self, broker, puerto, topico_base, keepalive_s,
                 intervalo_reconexion_ms, on_comando):
        """on_comando: función llamada con el dict JSON recibido en /comandos."""
        sufijo = ubinascii.hexlify(machine.unique_id()).decode()
        self.client_id = "picow-cf-" + sufijo
        self.base = topico_base
        self.keepalive = keepalive_s
        self.intervalo_reconexion = intervalo_reconexion_ms
        self._on_comando = on_comando
        self._cliente = MQTTClient(self.client_id, broker, port=puerto,
                                   keepalive=keepalive_s)
        self._cliente.set_callback(self._al_recibir)
        self.conectado = False
        self.habilitado = True        # False = caída de internet simulada
        self._ultimo_intento = 0
        self._ultimo_ping = 0
        self.al_conectar = None       # callback opcional tras (re)conectar

    def topico(self, sufijo):
        return self.base + "/" + sufijo

    # -- conexión -----------------------------------------------------------
    def conectar(self):
        self._ultimo_intento = time.ticks_ms()
        if not self.habilitado:
            return False
        try:
            self._cliente.set_last_will(self.topico("conexion"), b"offline",
                                        retain=True, qos=1)
            # timeout: si el broker no responde, no bloquear el programa para siempre
            self._cliente.connect(timeout=10)
            self._cliente.publish(self.topico("conexion"), b"online",
                                  retain=True, qos=1)
            self._cliente.subscribe(self.topico("comandos"), qos=1)
            self._cliente.sock.settimeout(None)
            self.conectado = True
            self._ultimo_ping = time.ticks_ms()
            print("[mqtt] conectado como", self.client_id)
            if self.al_conectar:
                self.al_conectar()
        except Exception as e:      # OSError (red/timeout) o rechazo del broker
            self.conectado = False
            print("[mqtt] error de conexion:", e)
            try:
                self._cliente.sock.close()
            except Exception:
                pass
        return self.conectado

    def simular_caida(self, caida):
        """Interruptor de prueba: corta o restablece la conexión a internet.

        El corte es abrupto (se cierra el socket sin despedirse), igual que
        una caída real: el broker lo detecta por el keepalive y publica el
        Last Will "offline".
        """
        self.habilitado = not caida
        if caida and self.conectado:
            try:
                self._cliente.sock.close()
            except Exception:
                pass
            self.conectado = False
        print("[mqtt] caida de internet simulada" if caida else "[mqtt] internet restablecido")

    def revisar(self):
        """Atiende la red sin bloquear. Llamar en cada vuelta del bucle."""
        ahora = time.ticks_ms()
        if not self.conectado:
            if self.habilitado and time.ticks_diff(
                    ahora, self._ultimo_intento) >= self.intervalo_reconexion:
                if wifi_conectado():
                    self.conectar()
                else:
                    self._ultimo_intento = ahora
                    reintentar_wifi()
            return
        try:
            self._cliente.check_msg()
            # umqtt.simple no envía PINGs solo: se hace a mitad del keepalive
            if time.ticks_diff(ahora, self._ultimo_ping) >= self.keepalive * 500:
                self._cliente.ping()
                self._ultimo_ping = ahora
        except OSError as e:
            print("[mqtt] conexion perdida:", e)
            self.conectado = False

    # -- envío / recepción -------------------------------------------------
    def publicar(self, sufijo, datos, retain=False):
        """Publica `datos` (dict) como JSON. Devuelve True si se envió."""
        if not self.conectado:
            return False
        try:
            self._cliente.publish(self.topico(sufijo), ujson.dumps(datos),
                                  retain=retain)
            return True
        except OSError as e:
            print("[mqtt] error al publicar:", e)
            self.conectado = False
            return False

    def _al_recibir(self, _topico, mensaje):
        try:
            cmd = ujson.loads(mensaje)
        except ValueError:
            print("[mqtt] comando no es JSON valido:", mensaje)
            return
        if isinstance(cmd, dict):
            self._on_comando(cmd)
