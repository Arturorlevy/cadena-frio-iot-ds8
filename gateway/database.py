"""
database.py - Capa de acceso a datos (patrón Repositorio) sobre SQLite.

Centraliza TODO el SQL del gateway: el resto del código llama métodos
como `guardar_lectura()` o `abrir_excursion()` sin escribir consultas.

* Los callbacks de MQTT se ejecutan en hilos distintos, por eso se usa un
  Lock para serializar el acceso a la conexión.
* Cada operación es una TRANSACCIÓN (`with self._con`): o se guarda todo
  o no se guarda nada. Por ejemplo, abrir una excursión y poner sus lotes
  en revisión ocurre en una sola transacción.
"""

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

FORMATO = "%Y-%m-%d %H:%M:%S"


def ahora_local():
    return datetime.now().strftime(FORMATO)


def a_hora_local(ts_utc):
    """'2026-12-01T01:00:02Z' (UTC, del dispositivo) -> '2026-11-30 20:00:02' local.

    Devuelve None si el dispositivo no envió marca de tiempo.
    """
    if not ts_utc:
        return None
    try:
        dt = datetime.fromisoformat(str(ts_utc).replace("Z", "+00:00"))
        return dt.astimezone().strftime(FORMATO)
    except ValueError:
        return None


class BaseDatos:
    def __init__(self, ruta_db, ruta_schema):
        Path(ruta_db).parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(ruta_db, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._con.execute("PRAGMA foreign_keys = ON")
        self._lock = threading.Lock()
        with self._lock, self._con:
            self._con.executescript(Path(ruta_schema).read_text(encoding="utf-8"))

    def cerrar(self):
        self._con.close()

    # ------------------------------------------------------------------
    # Utilidades internas
    # ------------------------------------------------------------------
    def _ejecutar(self, sql, params=()):
        with self._lock, self._con:
            return self._con.execute(sql, params)

    def _consultar(self, sql, params=()):
        with self._lock:
            return [dict(f) for f in self._con.execute(sql, params).fetchall()]

    def asegurar_dispositivo(self, dispositivo_id):
        self._ejecutar("INSERT OR IGNORE INTO dispositivos (id) VALUES (?)",
                       (dispositivo_id,))

    @staticmethod
    def _marca(ts_utc):
        """Devuelve (timestamp_local, origen_hora)."""
        local = a_hora_local(ts_utc)
        return (local, "dispositivo") if local else (ahora_local(), "gateway")

    # ------------------------------------------------------------------
    # Escritura: lecturas, eventos, comandos
    # ------------------------------------------------------------------
    def guardar_lectura(self, dispositivo_id, datos):
        self.asegurar_dispositivo(dispositivo_id)
        ts, origen = self._marca(datos.get("ts"))
        cur = self._ejecutar(
            """INSERT INTO lecturas
               (dispositivo_id, temperatura, humedad, energia, puerta_abierta,
                uptime_ms, diferido, origen_hora, timestamp)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (dispositivo_id, datos.get("temperatura"), datos.get("humedad"),
             datos.get("energia"), int(bool(datos.get("puerta_abierta"))),
             datos.get("uptime_ms"), int(bool(datos.get("diferido"))), origen, ts))
        return cur.lastrowid

    def guardar_evento(self, dispositivo_id, tipo, detalle, ts_utc=None, diferido=False):
        self.asegurar_dispositivo(dispositivo_id)
        ts, _ = self._marca(ts_utc)
        cur = self._ejecutar(
            """INSERT INTO eventos (dispositivo_id, tipo, detalle, diferido, timestamp)
               VALUES (?, ?, ?, ?, ?)""",
            (dispositivo_id, tipo, json.dumps(detalle, ensure_ascii=False),
             int(bool(diferido)), ts))
        return cur.lastrowid

    def registrar_comando(self, dispositivo_id, origen, accion, parametro=None, valor=None):
        """Inserta el comando como 'pendiente' y devuelve su id."""
        self.asegurar_dispositivo(dispositivo_id)
        cur = self._ejecutar(
            """INSERT INTO comandos (dispositivo_id, origen, accion, parametro, valor)
               VALUES (?, ?, ?, ?, ?)""",
            (dispositivo_id, origen, accion, parametro,
             None if valor is None else str(valor)))
        return cur.lastrowid

    def resolver_comando(self, comando_id, estado, motivo=None):
        """Marca un comando como 'ejecutado' o 'rechazado' (ack del dispositivo)."""
        self._ejecutar(
            "UPDATE comandos SET estado = ?, motivo = ?, resuelto_en = ? WHERE id = ?",
            (estado, motivo or None, ahora_local(), comando_id))

    def actualizar_dispositivo(self, dispositivo_id, estado=None, conexion=None):
        self.asegurar_dispositivo(dispositivo_id)
        with self._lock, self._con:
            if estado is not None:
                self._con.execute("UPDATE dispositivos SET ultimo_estado = ? WHERE id = ?",
                                  (json.dumps(estado), dispositivo_id))
            if conexion is not None:
                self._con.execute("UPDATE dispositivos SET conexion = ? WHERE id = ?",
                                  (conexion, dispositivo_id))
            self._con.execute("UPDATE dispositivos SET visto_en = ? WHERE id = ?",
                              (ahora_local(), dispositivo_id))

    # ------------------------------------------------------------------
    # Excursiones y lotes (registro de biológicos)
    # ------------------------------------------------------------------
    def abrir_excursion(self, dispositivo_id, limite, temperatura, ts_utc=None):
        """Registra el inicio de una excursión y pone en revisión los lotes aptos.

        Todo en UNA transacción. Devuelve (excursion_id, lotes_afectados).
        """
        self.asegurar_dispositivo(dispositivo_id)
        inicio, _ = self._marca(ts_utc)
        with self._lock, self._con:
            en_curso = self._con.execute(
                "SELECT id FROM excursiones WHERE dispositivo_id = ? AND fin IS NULL",
                (dispositivo_id,)).fetchone()
            if en_curso:            # mensaje repetido: ya estaba abierta
                return en_curso["id"], 0
            exc_id = self._con.execute(
                """INSERT INTO excursiones
                   (dispositivo_id, limite, temp_inicio, temp_extrema, inicio)
                   VALUES (?, ?, ?, ?, ?)""",
                (dispositivo_id, limite, temperatura, temperatura, inicio)).lastrowid
            afectados = self._con.execute(
                """UPDATE lotes SET estado = 'en_revision', excursion_id = ?,
                          nota = 'Expuesto a excursion de temperatura', actualizado_en = ?
                   WHERE dispositivo_id = ? AND estado = 'apto'""",
                (exc_id, ahora_local(), dispositivo_id)).rowcount
            self._con.execute("UPDATE excursiones SET lotes_afectados = ? WHERE id = ?",
                              (afectados, exc_id))
        return exc_id, afectados

    def cerrar_excursion(self, dispositivo_id, extremo, ts_utc=None):
        """Cierra la excursión en curso y calcula su duración en segundos."""
        fin, _ = self._marca(ts_utc)
        with self._lock, self._con:
            fila = self._con.execute(
                "SELECT id, inicio FROM excursiones WHERE dispositivo_id = ? AND fin IS NULL",
                (dispositivo_id,)).fetchone()
            if not fila:
                return None
            duracion = int((datetime.strptime(fin, FORMATO)
                            - datetime.strptime(fila["inicio"], FORMATO)).total_seconds())
            self._con.execute(
                """UPDATE excursiones
                   SET fin = ?, duracion_s = ?, temp_extrema = COALESCE(?, temp_extrema)
                   WHERE id = ?""", (fin, max(duracion, 0), extremo, fila["id"]))
        return fila["id"], max(duracion, 0)

    def agregar_lote(self, codigo, producto, cantidad, vencimiento, dispositivo_id):
        self.asegurar_dispositivo(dispositivo_id)
        datetime.strptime(vencimiento, "%Y-%m-%d")     # valida el formato
        self._ejecutar(
            """INSERT INTO lotes (codigo, producto, cantidad, vencimiento, dispositivo_id)
               VALUES (?, ?, ?, ?, ?)""",
            (codigo, producto, int(cantidad), vencimiento, dispositivo_id))

    def cambiar_estado_lote(self, codigo, estado, nota=None):
        """Libera ('apto') o descarta ('descartado') un lote tras revisarlo."""
        cur = self._ejecutar(
            "UPDATE lotes SET estado = ?, nota = ?, actualizado_en = ? WHERE codigo = ?",
            (estado, nota, ahora_local(), codigo))
        return cur.rowcount

    # ------------------------------------------------------------------
    # Consultas de históricos
    # ------------------------------------------------------------------
    def ultimas_lecturas(self, n=20):
        return self._consultar(
            """SELECT timestamp, temperatura, humedad, energia, puerta_abierta, diferido
               FROM lecturas ORDER BY timestamp DESC, id DESC LIMIT ?""", (n,))

    def lecturas_rango(self, desde, hasta):
        return self._consultar(
            """SELECT timestamp, temperatura, humedad, energia, puerta_abierta, diferido,
                      recibido_en
               FROM lecturas WHERE timestamp BETWEEN ? AND ?
               ORDER BY timestamp""", (desde, hasta))

    def resumen(self, horas=24):
        return self._consultar(
            """SELECT COUNT(*) AS muestras,
                      ROUND(AVG(temperatura), 2) AS temp_promedio,
                      MIN(temperatura) AS temp_min, MAX(temperatura) AS temp_max,
                      SUM(temperatura < 2 OR temperatura > 8) AS fuera_de_rango,
                      ROUND(100.0 * SUM(temperatura BETWEEN 2 AND 8) / COUNT(*), 1)
                          AS pct_en_rango,
                      ROUND(AVG(humedad), 1) AS humedad_promedio,
                      SUM(diferido) AS diferidas
               FROM lecturas WHERE timestamp >= ?""",
            (self._hace_horas(horas),))

    def promedios_por_hora(self, limite=24):
        return self._consultar(
            """SELECT strftime('%Y-%m-%d %H:00', timestamp) AS hora,
                      COUNT(*) AS muestras,
                      ROUND(AVG(temperatura), 2) AS temp,
                      MIN(temperatura) AS t_min, MAX(temperatura) AS t_max,
                      ROUND(AVG(humedad), 1) AS humedad,
                      ROUND(AVG(energia), 1) AS energia
               FROM lecturas GROUP BY hora ORDER BY hora DESC LIMIT ?""", (limite,))

    def eventos(self, tipo=None, n=50):
        if tipo:
            return self._consultar(
                """SELECT timestamp, tipo, detalle, diferido FROM eventos
                   WHERE tipo = ? ORDER BY timestamp DESC, id DESC LIMIT ?""", (tipo, n))
        return self._consultar(
            """SELECT timestamp, tipo, detalle, diferido FROM eventos
               ORDER BY timestamp DESC, id DESC LIMIT ?""", (n,))

    def comandos(self, n=50):
        return self._consultar(
            """SELECT id, creado_en, origen, accion, parametro, valor, estado, motivo
               FROM comandos ORDER BY id DESC LIMIT ?""", (n,))

    def estadisticas_comandos(self):
        return self._consultar(
            """SELECT origen, COUNT(*) AS total,
                      SUM(estado = 'ejecutado') AS ejecutados,
                      SUM(estado = 'rechazado') AS rechazados,
                      SUM(estado = 'pendiente') AS pendientes
               FROM comandos GROUP BY origen""")

    def excursiones(self, n=20):
        return self._consultar(
            """SELECT id, inicio, COALESCE(fin, 'en curso') AS fin, limite,
                      temp_inicio, temp_extrema, duracion_s, lotes_afectados
               FROM excursiones ORDER BY id DESC LIMIT ?""", (n,))

    def lotes(self, estado=None):
        sql = """SELECT codigo, producto, cantidad, vencimiento, estado, excursion_id,
                        nota, ingresado_en
                 FROM lotes"""
        if estado:
            return self._consultar(sql + " WHERE estado = ? ORDER BY vencimiento", (estado,))
        return self._consultar(sql + " ORDER BY estado, vencimiento")

    def retrasos_de_envio(self):
        """Lecturas que estuvieron guardadas en la memoria local de la Pico W."""
        return self._consultar(
            """SELECT timestamp AS ocurrio, recibido_en AS llego,
                      CAST((julianday(recibido_en) - julianday(timestamp)) * 86400
                           AS INTEGER) AS retraso_s,
                      temperatura
               FROM lecturas WHERE diferido = 1 ORDER BY timestamp DESC LIMIT 50""")

    @staticmethod
    def _hace_horas(horas):
        from datetime import timedelta
        return (datetime.now() - timedelta(hours=int(horas))).strftime(FORMATO)
