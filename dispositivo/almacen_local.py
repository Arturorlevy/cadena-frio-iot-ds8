"""
almacen_local.py - Almacenamiento local resiliente (store-and-forward).

En la cadena de frío NO se puede perder un registro: si la nevera tuvo
una excursión mientras no había internet, el registro debe llegar igual.

Funcionamiento:
  1. Si un mensaje (lectura o evento) no se puede publicar por MQTT, se
     guarda como una línea JSON en un archivo de la memoria flash
     (pendientes.jsonl). El mensaje conserva su marca de tiempo original.
  2. Al volver la conexión, se reenvían en orden, por lotes pequeños, para
     no bloquear el programa. Cada uno se marca como "diferido".
  3. Si el archivo crece más del máximo, se descartan los más antiguos.

Resiliencia ante cortes:
  * El archivo está en flash: sobrevive a un reinicio de la Pico W.
  * Las reescrituras son ATÓMICAS: se escribe un archivo temporal y luego
    se renombra. Si se corta la luz a mitad, queda el archivo viejo o el
    nuevo completo, nunca uno a medias.
  * Una línea dañada (corte durante una escritura) se ignora al leer.
"""

import os

import ujson


class AlmacenLocal:
    def __init__(self, ruta, maximo):
        self.ruta = ruta
        self.maximo = maximo
        self.pendientes = len(self._leer())   # recupera lo que quedó antes de un reinicio
        if self.pendientes:
            print("[almacen] {} mensajes pendientes recuperados".format(self.pendientes))

    def guardar(self, sufijo, datos):
        """Guarda un mensaje que no se pudo enviar."""
        linea = ujson.dumps({"t": sufijo, "d": datos})
        with open(self.ruta, "a") as f:
            f.write(linea + "\n")
        self.pendientes += 1
        if self.pendientes > self.maximo:
            self._reescribir(self._leer()[-self.maximo:])

    def reenviar(self, publicar, lote):
        """Reenvía hasta `lote` mensajes con publicar(sufijo, datos) -> bool.

        Devuelve cuántos se enviaron. Si un envío falla se detiene y lo
        que falta queda guardado para el siguiente intento.
        """
        if not self.pendientes:
            return 0
        mensajes = self._leer()
        enviados = 0
        for msg in mensajes[:lote]:
            datos = msg["d"]
            datos["diferido"] = True
            if not publicar(msg["t"], datos):
                break
            enviados += 1
        if enviados:
            self._reescribir(mensajes[enviados:])
        return enviados

    # ------------------------------------------------------------------
    def _leer(self):
        mensajes = []
        try:
            with open(self.ruta) as f:
                for linea in f:
                    try:
                        mensajes.append(ujson.loads(linea))
                    except ValueError:
                        pass            # línea incompleta: se descarta
        except OSError:
            pass                        # el archivo aún no existe
        return mensajes

    def _reescribir(self, mensajes):
        """Reemplaza el archivo de forma atómica (temporal + renombrar)."""
        if not mensajes:
            try:
                os.remove(self.ruta)
            except OSError:
                pass
            self.pendientes = 0
            return
        temporal = self.ruta + ".tmp"
        with open(temporal, "w") as f:
            for msg in mensajes:
                f.write(ujson.dumps(msg) + "\n")
        os.rename(temporal, self.ruta)
        self.pendientes = len(mensajes)
