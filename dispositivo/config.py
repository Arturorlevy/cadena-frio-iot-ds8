"""
config.py - Configuración central del dispositivo (Raspberry Pi Pico W / MicroPython).

Todos los parámetros ajustables de la nevera de biológicos viven aquí:
red, MQTT, reloj (NTP), pines GPIO, tiempos y umbrales de la cadena de
frío. El resto de módulos no tiene "números mágicos".
"""

# ---------------------------------------------------------------------------
# Red WiFi (Wokwi expone una red abierta llamada "Wokwi-GUEST")
# ---------------------------------------------------------------------------
WIFI_SSID = "Wokwi-GUEST"
WIFI_PASSWORD = ""

# ---------------------------------------------------------------------------
# MQTT (broker público de HiveMQ)
# DISPOSITIVO_ID debe ser único (el broker es público) y coincidir con el
# DISPOSITIVO_ID del archivo .env del gateway.
# ---------------------------------------------------------------------------
MQTT_BROKER = "broker.hivemq.com"
MQTT_PORT = 1883
MQTT_KEEPALIVE_S = 60
DISPOSITIVO_ID = "cf-ds8-zcmr"
TOPICO_RAIZ = "ds8/cadenafrio"
TOPICO_BASE = TOPICO_RAIZ + "/" + DISPOSITIVO_ID

# Sub-tópicos (TOPICO_BASE + "/" + sufijo)
T_TELEMETRIA = "telemetria"   # dispositivo -> nube : lecturas con marca de tiempo
T_ESTADO = "estado"           # dispositivo -> nube : estado completo (retenido)
T_EVENTOS = "eventos"         # dispositivo -> nube : alertas, excursiones, acks...
T_CONEXION = "conexion"       # dispositivo -> nube : online/offline (Last Will)
T_COMANDOS = "comandos"       # nube -> dispositivo : órdenes remotas

# ---------------------------------------------------------------------------
# Reloj: hora atómica por NTP (los servidores NTP se sincronizan con relojes
# atómicos). Las marcas de tiempo se generan EN EL DISPOSITIVO, en UTC.
# ---------------------------------------------------------------------------
NTP_HOST = "pool.ntp.org"
ZONA_HORARIA_H = -5           # Panamá (UTC-5), solo para mostrar la hora en el LCD

# ---------------------------------------------------------------------------
# Almacenamiento local resiliente (memoria flash de la Pico W)
# ---------------------------------------------------------------------------
ARCHIVO_PENDIENTES = "pendientes.jsonl"   # mensajes que no se pudieron enviar
MAX_PENDIENTES = 300                       # se descartan los más antiguos
LOTE_REENVIO = 10                          # mensajes reenviados por ciclo

# ---------------------------------------------------------------------------
# Pines GPIO (ver diagram.json)
# ---------------------------------------------------------------------------
PIN_DHT22 = 15          # Temperatura y humedad dentro de la nevera
PIN_ENERGIA = 26        # ADC0: potenciómetro que simula la red eléctrica (%)
PIN_PUERTA = 14         # Sensor magnético de puerta (interruptor deslizante)
PIN_BOTON_ACK = 13      # Botón "Reconocer alarma" (silencia el buzzer)
PIN_PRUEBA_RED = 12     # Interruptor de prueba: simula una caída de internet
PIN_RELE_COMPRESOR = 16
PIN_LED_R = 18          # LED RGB de estado: verde / amarillo / rojo
PIN_LED_G = 19
PIN_LED_B = 20
PIN_BUZZER = 21
PIN_SERVO = 22          # Cerradura electrónica de la puerta
PIN_I2C_SDA = 4         # I2C0
PIN_I2C_SCL = 5
LCD_DIRECCION_I2C = 0x27

# ---------------------------------------------------------------------------
# Tiempos (milisegundos) de los temporizadores asíncronos (machine.Timer)
# ---------------------------------------------------------------------------
INTERVALO_LECTURA_MS = 2000        # lectura de sensores
INTERVALO_PUBLICACION_MS = 10000   # envío de telemetría
INTERVALO_RECONEXION_MS = 5000     # espera entre intentos de reconexión MQTT
ANTIRREBOTE_MS = 250

# ---------------------------------------------------------------------------
# Umbrales de la cadena de frío (se pueden cambiar remotamente)
# Rango normativo para vacunas y biológicos: +2 °C a +8 °C.
# ---------------------------------------------------------------------------
UMBRALES = {
    "temp_min": 2.0,          # °C  por debajo: riesgo de congelamiento
    "temp_max": 8.0,          # °C  por encima: pérdida de potencia
    "compresor_on": 6.0,      # °C  el compresor enciende al llegar aquí...
    "compresor_off": 4.0,     # °C  ...y apaga al bajar hasta aquí (histéresis)
    "humedad_max": 80.0,      # %   advertencia por condensación
    "energia_min": 20.0,      # %   por debajo se considera corte eléctrico
    "puerta_max_s": 20,       # s   puerta abierta más de esto -> alarma
    "tolerancia_s": 10,       # s   fuera de rango más de esto -> excursión
}
