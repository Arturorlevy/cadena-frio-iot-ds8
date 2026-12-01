"""
servicio.py - Orquestador del gateway (lógica de integración).

Conecta las tres piezas, reaccionando a eventos:

  Pico W --telemetria--> [Servicio] --> SQLite (lecturas)
                                    --> Adafruit IO (gráficas, con límite de tasa)
  Pico W --eventos-----> [Servicio] --> SQLite (eventos) + ack de comandos
                                    --> excursiones y lotes en revisión
  Pico W --estado------> [Servicio] --> sincroniza el dashboard con la realidad
  Adafruit IO --orden--> [Servicio] --> SQLite (comandos) --> Pico W
"""

import logging
import time

log = logging.getLogger("servicio")

SENSORES = ("temperatura", "humedad", "energia")
CONTROLES = ("compresor", "cerradura")


class ServicioGateway:
    def __init__(self, db, dispositivo, adafruit=None, prefijo="cf",
                 intervalo_nube_s=20, dispositivo_id="cf-ds8-zcmr"):
        self.db = db
        self.dispositivo = dispositivo
        self.adafruit = adafruit
        self.dispositivo_id = dispositivo_id
        self.intervalo_nube = intervalo_nube_s
        self._ultimo_envio_nube = 0.0

        # Feeds de Adafruit IO (10 en total, el máximo del plan gratuito)
        p = prefijo
        self.feeds_sensores = {s: f"{p}-{s}" for s in SENSORES}
        self.feeds_controles = {c: f"{p}-{c}" for c in CONTROLES}
        self.feed_modo = f"{p}-modo"
        self.feed_temp_max = f"{p}-temp-max"
        self.feed_puerta = f"{p}-puerta"
        self.feed_nivel = f"{p}-nivel"
        self.feed_alertas = f"{p}-alertas"

        dispositivo.on_telemetria = self.procesar_telemetria
        dispositivo.on_estado = self.procesar_estado
        dispositivo.on_evento = self.procesar_evento
        dispositivo.on_conexion = self.procesar_conexion
        if adafruit:
            adafruit.on_control = self.procesar_orden_nube

    def feeds_control(self):
        """Feeds del dashboard que generan comandos hacia el dispositivo."""
        return list(self.feeds_controles.values()) + [self.feed_modo, self.feed_temp_max]

    def todos_los_feeds(self):
        return (list(self.feeds_sensores.values()) + self.feeds_control()
                + [self.feed_puerta, self.feed_nivel, self.feed_alertas])

    # ------------------------------------------------------------------
    # Dispositivo -> gateway
    # ------------------------------------------------------------------
    def procesar_telemetria(self, dispositivo_id, datos):
        self.db.guardar_lectura(dispositivo_id, datos)
        log.info("Lectura%s: T=%s°C H=%s%% E=%s%% puerta=%s",
                 " DIFERIDA" if datos.get("diferido") else "",
                 datos.get("temperatura"), datos.get("humedad"), datos.get("energia"),
                 "abierta" if datos.get("puerta_abierta") else "cerrada")

        # Las lecturas diferidas ya son pasado: van a la BD, no a las gráficas en vivo
        ahora = time.monotonic()
        if (self.adafruit and not datos.get("diferido")
                and ahora - self._ultimo_envio_nube >= self.intervalo_nube):
            self._ultimo_envio_nube = ahora
            for sensor, feed in self.feeds_sensores.items():
                if datos.get(sensor) is not None:
                    self.adafruit.publicar(feed, datos[sensor])

    def procesar_evento(self, dispositivo_id, evento):
        tipo = evento.get("tipo", "desconocido")
        detalle = evento.get("detalle", {}) or {}
        ts = evento.get("ts")
        diferido = bool(evento.get("diferido"))
        self.db.guardar_evento(dispositivo_id, tipo, detalle, ts, diferido)
        log.info("Evento%s [%s]: %s", " DIFERIDO" if diferido else "", tipo, detalle)
        marca = "[recuperado] " if diferido else ""

        if tipo == "comando" and detalle.get("id") is not None:
            self.db.resolver_comando(detalle["id"], detalle.get("resultado", "ejecutado"),
                                     detalle.get("motivo"))
            if detalle.get("resultado") == "rechazado":
                self._avisar(f"Comando rechazado: {detalle.get('motivo')}")

        elif tipo == "excursion":
            if detalle.get("fase") == "inicio":
                exc_id, lotes = self.db.abrir_excursion(
                    dispositivo_id, detalle.get("limite"), detalle.get("temperatura"), ts)
                self._avisar(f"{marca}EXCURSION #{exc_id}: {detalle.get('temperatura')} °C. "
                             f"{lotes} lote(s) en revision")
            else:
                cierre = self.db.cerrar_excursion(dispositivo_id, detalle.get("extremo"), ts)
                if cierre:
                    self._avisar(f"{marca}Fin de excursion #{cierre[0]} "
                                 f"(duro {cierre[1]} s)")

        elif tipo == "alerta":
            nivel = detalle.get("nivel")
            motivos = ", ".join(detalle.get("motivos") or []) or "condiciones normales"
            self._avisar(f"{marca}{nivel}: {motivos}")

        elif tipo == "alarma_reconocida":
            self._avisar(f"{marca}Alarma reconocida ({detalle.get('origen')})")

        elif tipo == "red":
            if detalle.get("caida_simulada"):
                self._avisar(f"{marca}Prueba: corte de internet simulado")

    def procesar_estado(self, dispositivo_id, estado):
        """Mantiene el dashboard igual al estado REAL del dispositivo."""
        self.db.actualizar_dispositivo(dispositivo_id, estado=estado)
        # Si la Pico W se reinició durante una excursión, nunca llegará el
        # evento de fin: el estado real (sin excursión) cierra la que quedó abierta.
        if estado.get("excursion") is False:
            cierre = self.db.cerrar_excursion(dispositivo_id, None)
            if cierre:
                log.info("Excursión #%s cerrada por el estado del dispositivo", cierre[0])
                self._avisar(f"Fin de excursion #{cierre[0]} (duro {cierre[1]} s)")
        if not self.adafruit:
            return
        deseados = {feed: "ON" if estado.get(c) else "OFF"
                    for c, feed in self.feeds_controles.items()}
        deseados[self.feed_modo] = "AUTO" if estado.get("modo") == "auto" else "MANUAL"
        deseados[self.feed_puerta] = "1" if estado.get("puerta_abierta") else "0"
        if estado.get("nivel"):
            deseados[self.feed_nivel] = estado["nivel"]
        for feed, valor in deseados.items():
            if self.adafruit.valores.get(feed) != valor:
                self.adafruit.publicar(feed, valor, sincronizacion=True)

        temp_max = (estado.get("umbrales") or {}).get("temp_max")
        if temp_max is not None and not self._mismo_numero(
                self.adafruit.valores.get(self.feed_temp_max), temp_max):
            self.adafruit.publicar(self.feed_temp_max, temp_max, sincronizacion=True)

    def procesar_conexion(self, dispositivo_id, estado_conexion):
        self.db.actualizar_dispositivo(dispositivo_id, conexion=estado_conexion)
        self.db.guardar_evento(dispositivo_id, "conexion", {"estado": estado_conexion})
        log.info("Dispositivo %s: %s", dispositivo_id, estado_conexion)
        self._avisar(f"Nevera {estado_conexion}")

    # ------------------------------------------------------------------
    # Nube / CLI -> dispositivo
    # ------------------------------------------------------------------
    def procesar_orden_nube(self, feed, valor):
        """Traduce un cambio en el dashboard a un comando del dispositivo."""
        for control, f in self.feeds_controles.items():
            if feed == f:
                self.enviar_comando("adafruit", "set", control,
                                    1 if valor.upper() in ("ON", "1", "TRUE") else 0)
                return
        if feed == self.feed_modo:
            self.enviar_comando("adafruit", "modo", None,
                                "auto" if valor.upper() == "AUTO" else "manual")
        elif feed == self.feed_temp_max:
            try:
                self.enviar_comando("adafruit", "umbral", "temp_max", float(valor))
            except ValueError:
                log.warning("Valor de temp_max inválido: %s", valor)

    def enviar_comando(self, origen, accion, parametro=None, valor=None):
        """Registra el comando en la BD (pendiente) y lo envía con su id."""
        comando_id = self.db.registrar_comando(self.dispositivo_id, origen, accion,
                                               parametro, valor)
        comando = {"id": comando_id, "accion": accion}
        if accion == "set":
            comando["actuador"] = parametro
        elif accion == "umbral":
            comando["parametro"] = parametro
        if valor is not None:
            comando["valor"] = valor
        self.dispositivo.enviar_comando(comando)
        return comando_id

    # ------------------------------------------------------------------
    def _avisar(self, texto):
        if self.adafruit:
            self.adafruit.publicar(self.feed_alertas, texto)

    @staticmethod
    def _mismo_numero(a, b):
        try:
            return abs(float(a) - float(b)) < 1e-6
        except (TypeError, ValueError):
            return False
