"""
event_bus.py - Bus de eventos (patrón publicador/suscriptor).

Es el corazón de la programación orientada a eventos del dispositivo:
los módulos no se llaman entre sí directamente, sino que EMITEN eventos
("tick_lectura", "puerta", "comando", ...) y otros módulos se SUSCRIBEN.

¿Quién emite eventos?
  * Interrupciones de hardware (puerta, botón)          -> Pin.irq
  * Temporizadores asíncronos (lectura, publicación...)  -> machine.Timer
  * La red (comandos que llegan por MQTT)
  * El propio controlador (alertas, cambios de actuadores)

Las interrupciones y temporizadores se registran en modo "soft": MicroPython
los ejecuta entre instrucciones del programa principal, así que pueden
llamar a emitir() sin riesgo. Aun así, el trabajo pesado NUNCA se hace en
la interrupción: solo se encola el evento y el bucle principal lo despacha.
"""


class EventBus:
    def __init__(self, max_cola=48):
        self._suscriptores = {}   # nombre_evento -> [handlers]
        self._cola = []
        self._max_cola = max_cola

    def suscribir(self, evento, handler):
        """Registra `handler(datos)` para ser llamado cuando ocurra `evento`."""
        self._suscriptores.setdefault(evento, []).append(handler)

    def emitir(self, evento, datos=None):
        """Encola un evento (rápido: apto para interrupciones).

        Si la cola está llena se descarta el más antiguo, para que una
        ráfaga de eventos nunca agote la memoria del microcontrolador.
        """
        if len(self._cola) >= self._max_cola:
            self._cola.pop(0)
        self._cola.append((evento, datos))

    def despachar(self):
        """Entrega todos los eventos pendientes a sus suscriptores.

        Un error en un handler no detiene a los demás: se informa y se
        continúa, para que un fallo puntual no congele el sistema.
        """
        while self._cola:
            evento, datos = self._cola.pop(0)
            for handler in self._suscriptores.get(evento, ()):
                try:
                    handler(datos)
                except Exception as e:
                    print("[bus] error en handler de '{}': {}".format(evento, e))
