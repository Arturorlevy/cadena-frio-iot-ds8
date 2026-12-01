"""
sensores.py - Lectura de los sensores de la nevera de biológicos.

  * DHT22         (GPIO 15, digital) : temperatura (°C) y humedad (%) internas.
  * Potenciómetro (GPIO 26, ADC0)    : simula el voltaje de la red eléctrica
                                       (0-100 %). Bajo el umbral = corte de luz.
  * Puerta        (GPIO 14, digital) : sensor magnético (interruptor). Genera
                                       una INTERRUPCIÓN en cada apertura/cierre.

Cada clase oculta el manejo del GPIO y expone métodos simples.
"""

import time
import dht
from machine import ADC, Pin


class SensorAmbiente:
    """DHT22: temperatura y humedad relativa."""

    def __init__(self, pin, reintentos=2):
        self._dht = dht.DHT22(Pin(pin))
        self._reintentos = reintentos

    def leer(self):
        """Devuelve (temperatura, humedad). Lanza OSError si falla siempre."""
        ultimo_error = None
        for _ in range(self._reintentos + 1):
            try:
                self._dht.measure()
                return self._dht.temperature(), self._dht.humidity()
            except OSError as e:
                ultimo_error = e
                time.sleep_ms(50)
        raise ultimo_error


class SensorEnergia:
    """Entrada analógica (ADC de 16 bits) convertida a porcentaje."""

    def __init__(self, pin):
        self._adc = ADC(Pin(pin))

    def leer(self):
        return round(self._adc.read_u16() * 100 / 65535, 1)


class SensorPuerta:
    """Sensor magnético de puerta con interrupción en ambos flancos.

    Cableado: contacto entre el GPIO y GND, con pull-up interno.
      contacto cerrado (imán junto al sensor) -> 0 -> puerta CERRADA
      contacto abierto (puerta abierta)       -> 1 -> puerta ABIERTA
    """

    def __init__(self, pin, al_interrumpir):
        """al_interrumpir(): se llama desde la interrupción (debe ser rápida)."""
        self._pin = Pin(pin, Pin.IN, Pin.PULL_UP)
        self.abierta = self._pin.value() == 1
        self._pin.irq(trigger=Pin.IRQ_RISING | Pin.IRQ_FALLING,
                      handler=lambda _p: al_interrumpir(), hard=False)

    def revisar(self):
        """Lee el estado estable. Devuelve True/False si cambió, None si no.

        Se llama fuera de la interrupción: así los rebotes del contacto
        (varios flancos seguidos) terminan en un solo cambio real.
        """
        abierta = self._pin.value() == 1
        if abierta == self.abierta:
            return None
        self.abierta = abierta
        return abierta


class GestorSensores:
    """Agrupa los sensores y entrega una lectura completa como diccionario."""

    def __init__(self, pin_dht, pin_energia, puerta):
        self.ambiente = SensorAmbiente(pin_dht)
        self.energia = SensorEnergia(pin_energia)
        self.puerta = puerta

    def leer_todo(self):
        temperatura, humedad = self.ambiente.leer()
        return {
            "temperatura": round(temperatura, 1),
            "humedad": round(humedad, 1),
            "energia": self.energia.leer(),
            "puerta_abierta": self.puerta.abierta,
        }
