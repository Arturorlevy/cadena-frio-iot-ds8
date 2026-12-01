"""
actuadores.py - Actuadores de la nevera de biológicos.

  * Relé del compresor (GPIO 16) : enfría la nevera.
  * LED RGB (GPIO 18/19/20)      : semáforo de estado (verde/amarillo/rojo).
  * Buzzer (GPIO 21, PWM)        : alarma sonora intermitente.
  * Servomotor (GPIO 22, PWM)    : cerradura electrónica de la puerta.
  * LCD 16x2 I2C (GPIO 4/5)      : lecturas y estado en el sitio.

Cada clase oculta el GPIO y expone una interfaz sencilla
(`estado` y `establecer(valor)`), lo que permite que el controlador
funcione igual con objetos simulados en una PC.
"""

from machine import I2C, PWM, Pin, Timer

from lcd_i2c import LcdI2C


class Rele:
    """Módulo relé (activo en alto). Conmuta el compresor de la nevera."""

    def __init__(self, pin, nombre):
        self.nombre = nombre
        self._pin = Pin(pin, Pin.OUT, value=0)
        self.estado = False

    def establecer(self, encendido):
        self.estado = bool(encendido)
        self._pin.value(1 if self.estado else 0)


class LedRGB:
    """LED RGB de cátodo común usado como semáforo de estado."""

    COLORES = {
        "apagado": (0, 0, 0),
        "verde": (0, 1, 0),      # NORMAL
        "amarillo": (1, 1, 0),   # ADVERTENCIA
        "rojo": (1, 0, 0),       # ALARMA
        "azul": (0, 0, 1),       # arranque / sin conexión
    }

    def __init__(self, pin_r, pin_g, pin_b):
        self._pines = [Pin(p, Pin.OUT, value=0) for p in (pin_r, pin_g, pin_b)]
        self.color = "apagado"

    def establecer(self, color):
        for pin, nivel in zip(self._pines, self.COLORES[color]):
            pin.value(nivel)
        self.color = color


class Buzzer:
    """Buzzer pasivo por PWM con sonido intermitente.

    La intermitencia la genera un temporizador por hardware, así que el
    programa principal nunca se detiene esperando a que el buzzer suene.
    """

    def __init__(self, pin, frecuencia=2000, periodo_ms=300):
        self._pwm = PWM(Pin(pin), freq=frecuencia)
        self._pwm.duty_u16(0)
        self._periodo = periodo_ms
        self._timer = Timer()
        self._sonando = False
        self.estado = False

    def establecer(self, activo):
        activo = bool(activo)
        if activo == self.estado:
            return
        self.estado = activo
        if activo:
            self._timer.init(mode=Timer.PERIODIC, period=self._periodo,
                             callback=self._alternar)
        else:
            self._timer.deinit()
            self._pwm.duty_u16(0)
            self._sonando = False

    def _alternar(self, _t):
        self._sonando = not self._sonando
        self._pwm.duty_u16(32768 if self._sonando else 0)   # 50 % de ciclo útil


class Cerradura:
    """Cerradura electrónica movida por un servomotor (PWM a 50 Hz).

    estado True  = BLOQUEADA     (servo a 0°)
    estado False = DESBLOQUEADA  (servo a 90°)
    """

    ANGULO_BLOQUEADA = 0
    ANGULO_ABIERTA = 90

    def __init__(self, pin, bloqueada=True):
        self._pwm = PWM(Pin(pin), freq=50)
        self.estado = None
        self.establecer(bloqueada)

    def establecer(self, bloqueada):
        self.estado = bool(bloqueada)
        angulo = self.ANGULO_BLOQUEADA if self.estado else self.ANGULO_ABIERTA
        # Pulso de 544 a 2400 µs para 0°-180°, dentro de un periodo de 20 ms
        pulso_us = 544 + (2400 - 544) * angulo // 180
        self._pwm.duty_u16(pulso_us * 65535 // 20000)


class PantallaLCD:
    """LCD 16x2 por I2C para mostrar lecturas y estado en el sitio."""

    def __init__(self, sda, scl, direccion):
        i2c = I2C(0, sda=Pin(sda), scl=Pin(scl), freq=400000)
        self._lcd = LcdI2C(i2c, direccion, 16, 2)

    def mostrar(self, linea1, linea2=""):
        for fila, texto in enumerate((linea1, linea2)):
            self._lcd.mover(0, fila)
            self._lcd.escribir("{:<16}".format(texto)[:16])
