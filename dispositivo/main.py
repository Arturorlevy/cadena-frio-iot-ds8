"""
main.py - Punto de entrada de la Nevera de Biológicos (Pico W + MicroPython).

Arma el sistema y lo deja funcionando 100 % orientado a eventos:

  ORIGEN DEL EVENTO                     EVENTO                MANEJADOR
  Timer periódico 2 s  ---------------> tick_lectura -------> leer sensores -> "lectura"
  Timer periódico 10 s ---------------> tick_publicacion ---> telemetría por MQTT
  Interrupción sensor de puerta ------> irq_puerta ---------> controlador.on_puerta
  Timer de un disparo (puerta 20 s) --> puerta_excedida ----> alarma de puerta
  Timer de un disparo (tolerancia) ---> excursion_confirmada> alarma de excursión
  Interrupción botón ACK -------------> boton --------------> silenciar alarma
  Mensaje MQTT en /comandos ----------> comando ------------> controlador.on_comando

El bucle principal solo atiende la red y despacha la cola de eventos;
nunca espera a que pase el tiempo.
"""

import time
from machine import Pin

import config
import reloj
from event_bus import EventBus
from temporizadores import Periodico, Retardo
from sensores import GestorSensores, SensorPuerta
from actuadores import Rele, LedRGB, Buzzer, Cerradura, PantallaLCD
from controlador import ControladorCadenaFrio
from almacen_local import AlmacenLocal
from red import conectar_wifi, ClienteMQTT

# Eventos del controlador -> tipo de evento publicado en MQTT
EVENTOS_PUBLICADOS = {
    "actuador_cambiado": "actuador",
    "modo_cambiado": "modo",
    "alerta": "alerta",
    "excursion": "excursion",
    "puerta_cambiada": "puerta",
    "energia": "energia",
    "alarma_reconocida": "alarma_reconocida",
    "comando_procesado": "comando",
}


class NeveraBiologicos:
    def __init__(self):
        self.bus = EventBus()
        b = self.bus

        # --- Actuadores -----------------------------------------------------
        self.pantalla = PantallaLCD(config.PIN_I2C_SDA, config.PIN_I2C_SCL,
                                    config.LCD_DIRECCION_I2C)
        self.pantalla.mostrar("Cadena de Frio", "Iniciando...")
        self.led = LedRGB(config.PIN_LED_R, config.PIN_LED_G, config.PIN_LED_B)
        self.led.establecer("azul")
        actuadores = {
            "compresor": Rele(config.PIN_RELE_COMPRESOR, "compresor"),
            "cerradura": Cerradura(config.PIN_SERVO, bloqueada=True),
            "led": self.led,
            "buzzer": Buzzer(config.PIN_BUZZER),
        }

        # --- Sensores (la puerta avisa por interrupción) ---------------------
        self.puerta = SensorPuerta(config.PIN_PUERTA,
                                   al_interrumpir=lambda: b.emitir("irq_puerta"))
        self.sensores = GestorSensores(config.PIN_DHT22, config.PIN_ENERGIA,
                                       self.puerta)

        # --- Temporizadores asíncronos ---------------------------------------
        self.t_lectura = Periodico(b, "tick_lectura", config.INTERVALO_LECTURA_MS)
        self.t_publicacion = Periodico(b, "tick_publicacion",
                                       config.INTERVALO_PUBLICACION_MS)
        retardos = {"puerta": Retardo(b, "puerta_excedida"),
                    "excursion": Retardo(b, "excursion_confirmada")}

        self.controlador = ControladorCadenaFrio(b, actuadores, config.UMBRALES,
                                                 retardos)

        # --- Botón "Reconocer alarma" (interrupción, flanco de bajada) --------
        self._ultimo_boton = 0
        self.boton = Pin(config.PIN_BOTON_ACK, Pin.IN, Pin.PULL_UP)
        self.boton.irq(trigger=Pin.IRQ_FALLING, handler=self._isr_boton, hard=False)

        # --- Interruptor de prueba de red (simula caída de internet) ----------
        self.prueba_red = Pin(config.PIN_PRUEBA_RED, Pin.IN, Pin.PULL_UP)
        self.prueba_red.irq(trigger=Pin.IRQ_RISING | Pin.IRQ_FALLING,
                            handler=lambda _p: b.emitir("irq_red"), hard=False)

        # --- Red y almacenamiento local --------------------------------------
        self.almacen = AlmacenLocal(config.ARCHIVO_PENDIENTES, config.MAX_PENDIENTES)
        self.mqtt = ClienteMQTT(
            config.MQTT_BROKER, config.MQTT_PORT, config.TOPICO_BASE,
            config.MQTT_KEEPALIVE_S, config.INTERVALO_RECONEXION_MS,
            on_comando=lambda cmd: b.emitir("comando", cmd))
        self.mqtt.al_conectar = self._al_conectar

        self.ultima_lectura = None
        self._ultimo_estado = None
        self._suscribir_eventos()

    # ------------------------------------------------------------------
    # Cableado de eventos -> manejadores
    # ------------------------------------------------------------------
    def _suscribir_eventos(self):
        b, c = self.bus, self.controlador
        # Entradas (timers, interrupciones, red)
        b.suscribir("tick_lectura", self._leer_sensores)
        b.suscribir("tick_lectura", self._reenviar_pendientes)
        b.suscribir("tick_publicacion", self._publicar_telemetria)
        b.suscribir("irq_puerta", self._revisar_puerta)
        b.suscribir("irq_red", self._revisar_prueba_red)
        b.suscribir("puerta_excedida", c.on_puerta_excedida)
        b.suscribir("excursion_confirmada", c.on_excursion_confirmada)
        b.suscribir("boton", c.on_boton)
        b.suscribir("comando", c.on_comando)
        b.suscribir("lectura", c.on_lectura)
        b.suscribir("lectura", lambda _d: self._actualizar_pantalla())
        # Salidas (lo que decide el controlador se publica por MQTT)
        for evento, tipo in EVENTOS_PUBLICADOS.items():
            b.suscribir(evento, self._publicador_de_evento(tipo))
        b.suscribir("comando_procesado", lambda _d: self._publicar_estado(forzar=True))
        b.suscribir("estado_cambiado", lambda _d: self._publicar_estado())
        b.suscribir("estado_cambiado", lambda _d: self._actualizar_pantalla())

    def _publicador_de_evento(self, tipo):
        return lambda detalle: self._evento(tipo, detalle)

    # ------------------------------------------------------------------
    # Interrupciones (solo encolan: el trabajo se hace al despachar)
    # ------------------------------------------------------------------
    def _isr_boton(self, _pin):
        ahora = time.ticks_ms()
        if time.ticks_diff(ahora, self._ultimo_boton) > config.ANTIRREBOTE_MS:
            self._ultimo_boton = ahora
            self.bus.emitir("boton")

    def _revisar_puerta(self, _d=None):
        cambio = self.puerta.revisar()      # filtra rebotes del contacto
        if cambio is not None:
            self.controlador.on_puerta(cambio)

    def _revisar_prueba_red(self, _d=None):
        caida = self.prueba_red.value() == 1
        if caida == (not self.mqtt.habilitado):
            return
        self.mqtt.simular_caida(caida)
        self._evento("red", {"caida_simulada": caida})
        self._actualizar_pantalla()

    # ------------------------------------------------------------------
    # Acciones
    # ------------------------------------------------------------------
    def _leer_sensores(self, _d=None):
        try:
            datos = self.sensores.leer_todo()
        except OSError as e:
            print("[sensores] error de lectura:", e)
            self._evento("error", {"origen": "sensores", "detalle": str(e)})
            return
        self.ultima_lectura = datos
        self.bus.emitir("lectura", datos)

    def _enviar(self, sufijo, datos):
        """Publica por MQTT; si no hay conexión, lo guarda en la memoria local."""
        if self.mqtt.publicar(sufijo, datos):
            return True
        self.almacen.guardar(sufijo, datos)
        return False

    def _publicar_telemetria(self, _d=None):
        if self.ultima_lectura is None:
            return
        datos = dict(self.ultima_lectura)
        datos["ts"] = reloj.marca_tiempo()
        datos["uptime_ms"] = time.ticks_ms()
        if self._enviar(config.T_TELEMETRIA, datos):
            print("[telemetria]", datos)
        else:
            print("[almacen] sin conexion: lectura guardada ({} pendientes)".format(
                self.almacen.pendientes))
        self._actualizar_pantalla()

    def _reenviar_pendientes(self, _d=None):
        if self.mqtt.conectado and self.almacen.pendientes:
            n = self.almacen.reenviar(self.mqtt.publicar, config.LOTE_REENVIO)
            if n:
                print("[almacen] {} mensajes reenviados, quedan {}".format(
                    n, self.almacen.pendientes))

    def _publicar_estado(self, forzar=False):
        """Publica el estado (retenido) solo si cambió desde la última vez."""
        estado = self.controlador.estado()
        if not forzar and estado == self._ultimo_estado:
            return
        if self.mqtt.publicar(config.T_ESTADO, estado, retain=True):
            self._ultimo_estado = estado

    def _evento(self, tipo, detalle):
        print("[evento]", tipo, detalle)
        self._enviar(config.T_EVENTOS, {"ts": reloj.marca_tiempo(),
                                        "tipo": tipo, "detalle": detalle})

    def _al_conectar(self):
        if not reloj.sincronizado:
            reloj.sincronizar(config.NTP_HOST)
        self._publicar_estado(forzar=True)

    def _actualizar_pantalla(self):
        d, c = self.ultima_lectura, self.controlador
        if d is None:
            return
        modo = "AUTO" if c.modo == "auto" else "MAN "
        nivel = {"NORMAL": "NORMAL", "ADVERTENCIA": "ADVERT",
                 "ALARMA": "ALARMA"}.get(c.nivel, "------")
        banderas = ("C" if c.act["compresor"].estado else "-") + \
                   ("B" if c.act["cerradura"].estado else "-") + \
                   ("P" if c.puerta_abierta else "-")
        # Derecha: hora si hay conexión; si no, mensajes guardados en memoria
        if self.mqtt.conectado:
            derecha = reloj.hora_local(config.ZONA_HORARIA_H)
        else:
            derecha = "M{:03d}".format(min(self.almacen.pendientes, 999))
        self.pantalla.mostrar(
            "{:5.1f}C {:3.0f}% {}".format(d["temperatura"], d["humedad"], modo),
            "{} {} {:>5}".format(nivel, banderas, derecha))

    # ------------------------------------------------------------------
    # Ciclo de vida
    # ------------------------------------------------------------------
    def iniciar(self):
        if self.prueba_red.value() == 1:
            self.mqtt.simular_caida(True)
        if conectar_wifi(config.WIFI_SSID, config.WIFI_PASSWORD):
            self.pantalla.mostrar("WiFi OK", "Hora NTP + MQTT")
            reloj.sincronizar(config.NTP_HOST)
            self.mqtt.conectar()     # al conectar publica el estado (con hora)
        else:
            # El control local sigue funcionando; red.py reintenta en segundo plano
            self.pantalla.mostrar("Sin WiFi", "Modo local")
        self.t_lectura.iniciar()
        self.t_publicacion.iniciar()
        self.bus.emitir("tick_lectura")     # primera lectura inmediata

    def ejecutar(self):
        self.iniciar()
        while True:
            self.mqtt.revisar()      # puede emitir eventos "comando"
            self.bus.despachar()     # entrega todos los eventos pendientes
            time.sleep_ms(10)


NeveraBiologicos().ejecutar()
