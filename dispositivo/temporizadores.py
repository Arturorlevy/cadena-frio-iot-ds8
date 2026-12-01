"""
temporizadores.py - Temporizadores asíncronos basados en machine.Timer.

En lugar de preguntar en un bucle "¿ya pasaron 2 segundos?", el
hardware del microcontrolador avisa solo cuando se cumple el tiempo y
el callback emite un evento en el bus. Hay dos tipos:

  * Periodico : se repite cada N ms (leer sensores, publicar telemetría).
  * Retardo   : se dispara UNA vez después de N ms y se puede cancelar.
                Se usa para "si la puerta sigue abierta 20 s -> alarma" y
                "si la temperatura sigue fuera de rango 10 s -> excursión".
"""

from machine import Timer


class Periodico:
    """Emite `evento` en el bus cada `periodo_ms` milisegundos."""

    def __init__(self, bus, evento, periodo_ms):
        self._bus = bus
        self._evento = evento
        self._periodo = periodo_ms
        self._timer = Timer()   # temporizador virtual del RP2040

    def iniciar(self):
        self._timer.init(mode=Timer.PERIODIC, period=self._periodo,
                         callback=self._al_vencer)

    def detener(self):
        self._timer.deinit()

    def _al_vencer(self, _t):
        self._bus.emitir(self._evento)


class Retardo:
    """Temporizador de un solo disparo, cancelable.

    iniciar() arranca la cuenta; si antes de que venza se llama a
    cancelar(), el evento nunca se emite. Es la base de las alarmas
    "diferidas" (dar un margen antes de declarar un problema).
    """

    def __init__(self, bus, evento):
        self._bus = bus
        self._evento = evento
        self._timer = Timer()
        self.activo = False

    def iniciar(self, segundos):
        self.cancelar()
        self.activo = True
        self._timer.init(mode=Timer.ONE_SHOT, period=int(segundos * 1000),
                         callback=self._al_vencer)

    def cancelar(self):
        if self.activo:
            self._timer.deinit()
        self.activo = False

    def _al_vencer(self, _t):
        if self.activo:
            self.activo = False
            self._bus.emitir(self._evento)
