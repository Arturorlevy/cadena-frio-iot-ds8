# ❄️ Cadena de Frío Farmacéutica IoT

**Desarrollo de Software VIII: Proyecto Final. Sistema IoT Ciberfísico Integrador**
**Escenario 4: Cadena de Frío Farmacéutica y Registro de Biológicos**

Una **Raspberry Pi Pico W** simulada en **Wokwi** con MicroPython vigila una nevera de vacunas y biológicos, que deben mantenerse **entre +2 °C y +8 °C**:

- mide la temperatura, la humedad, la red eléctrica y la puerta;
- controla el compresor de forma autónoma;
- detecta **excursiones de temperatura** y bloquea la puerta (cuarentena del lote);
- avisa con un semáforo RGB, un buzzer y un LCD.

Cada lectura lleva una **marca de tiempo atómica** (hora NTP generada en el propio dispositivo). Si se cae internet, los datos se guardan en la **memoria flash** y se reenvían al volver la conexión, sin perder nada.

Los datos viajan por **MQTT (HiveMQ)** hasta un **gateway en Python**, que los guarda en **SQLite**: lecturas, eventos, comandos, excursiones y el registro de lotes. El gateway también los publica en **Adafruit IO**, donde se ven en un dashboard en tiempo real y desde donde se envían comandos de vuelta a la nevera.

| Enlace | |
|---|---|
| Simulación en Wokwi | [`wokwi/README.md`](wokwi/README.md) |
| Dashboard en Adafruit IO | <https://io.adafruit.com/Danvart/dashboards/cf-cadena-frio> |

## Integrantes y aportes

| Integrante | Aporte | Archivos a su cargo |
|---|---|---|
| **Estefanny Zambrano** | Base de datos y registro de biológicos: esquema SQL, lecturas con marca de tiempo, eventos, comandos, excursiones, lotes y consultas de históricos | `sql/schema.sql`, `sql/consultas.sql`, `gateway/database.py`, `gateway/consultas.py` |
| **Alberto Chen** | Arquitectura, diagramas y circuito: diagramas de arquitectura y flujo de datos, circuito en Wokwi y programación orientada a eventos (interrupciones de hardware, temporizadores asíncronos y bus de eventos) | `docs/arquitectura.md`, `dispositivo/diagram.json`, `dispositivo/event_bus.py`, `dispositivo/temporizadores.py`, `dispositivo/main.py` |
| **Edwin Moreno** | Sensores, actuadores y lógica de la cadena de frío: lectura de sensores por GPIO/ADC, relé, LED RGB, buzzer PWM, servo, LCD, histéresis del compresor, excursiones y alarmas | `dispositivo/sensores.py`, `dispositivo/actuadores.py`, `dispositivo/lcd_i2c.py`, `dispositivo/controlador.py`, `dispositivo/config.py` |
| **Arturo Rodríguez** | Comunicación y nube: cliente MQTT de la Pico W, hora atómica (NTP), almacenamiento local resiliente, gateway e integración con Adafruit IO (dashboard y comandos remotos) | `dispositivo/red.py`, `dispositivo/reloj.py`, `dispositivo/almacen_local.py`, `gateway/enlace_dispositivo.py`, `gateway/enlace_adafruit.py`, `gateway/servicio.py`, `docs/configuracion_adafruit_io.md`, `herramientas/` |

---

## Capturas

Todas las capturas, con su descripción, están en [`docs/capturas/`](docs/capturas/README.md).

![Circuito en Wokwi](docs/capturas/01_circuito_wokwi.png)

---

## Requisitos del enunciado y cómo se cumplen

| Requisito | Implementación |
|---|---|
| Wokwi + Raspberry Pi Pico W + MicroPython | `dispositivo/` (placa `board-pi-pico-w`, MicroPython 1.28) |
| Mínimo 3 sensores | DHT22 (temperatura y humedad), potenciómetro por ADC (red eléctrica), sensor magnético de puerta. Además, un botón y un interruptor de prueba |
| Mínimo 3 actuadores | Relé del compresor, LED RGB, buzzer por PWM, servomotor (cerradura) y LCD 16x2 I2C |
| Python modular, orientado a eventos y documentado | 11 módulos en el dispositivo y 8 en el gateway. Bus de eventos publicador/suscriptor. Docstrings en todos los módulos |
| Interrupciones de hardware | Puerta (`Pin.irq`, ambos flancos) y botón de reconocer alarma (flanco de bajada) |
| Temporizadores asíncronos | `machine.Timer` periódicos (lectura cada 2 s, telemetría cada 10 s, intermitencia del buzzer) y de un disparo (puerta 20 s, tolerancia de excursión 10 s) |
| Marcas de tiempo atómicas | `reloj.py`: hora NTP (con respaldo HTTP) en UTC, generada en el dispositivo al instante de cada lectura y evento |
| Almacenamiento local resiliente | `almacen_local.py`: *store-and-forward* en la flash con escrituras atómicas (archivo temporal + renombrar) |
| Cliente MQTT en el dispositivo | `red.py` con HiveMQ: QoS 1 en comandos, mensajes retenidos, Last Will y reconexión |
| Base de datos con timestamp, eventos, comandos e históricos | SQLite, 6 tablas: `dispositivos`, `lecturas`, `eventos`, `comandos`, `excursiones` y `lotes`. Además, 11 consultas y una CLI |
| Nube con dashboard y comandos | Adafruit IO: gráficas, medidores, estado, alertas, y controles para modo, compresor, cerradura y umbral |

---

## Componentes y pines (Pico W)

| Tipo | Componente (Wokwi) | GPIO | Función |
|---|---|---|---|
| Sensor | DHT22 | GP15 | Temperatura (°C) y humedad (%) dentro de la nevera |
| Sensor | Potenciómetro (ADC0) | GP26 | Voltaje de la red eléctrica (%). Bajo 20 % = corte de luz |
| Sensor | Interruptor deslizante (inferior) | GP14 | Sensor magnético de la puerta (interrupción) |
| Entrada | Pulsador rojo | GP13 | Reconocer (silenciar) la alarma (interrupción) |
| Entrada | Interruptor deslizante (superior) | GP12 | **Prueba:** simula una caída de internet |
| Actuador | Módulo relé | GP16 | Compresor de la nevera |
| Actuador | LED RGB | GP18 / GP19 / GP20 | Semáforo: verde NORMAL, amarillo ADVERTENCIA, rojo ALARMA (azul al arrancar) |
| Actuador | Buzzer (PWM) | GP21 | Alarma sonora intermitente |
| Actuador | Servomotor (PWM 50 Hz) | GP22 | Cerradura de la puerta (0° bloqueada, 90° abierta) |
| Actuador | LCD 16x2 I2C | GP4 (SDA) / GP5 (SCL) | Lecturas, estado y hora en el sitio |

**Pantalla LCD:**
- Línea 1: `  5.0C  55% AUTO` (temperatura, humedad y modo).
- Línea 2: `NORMAL -B- 20:10`
  - nivel de estado;
  - banderas: **C** = compresor encendido, **B** = cerradura bloqueada, **P** = puerta abierta;
  - a la derecha, la hora local. Sin conexión muestra `M012`: 12 mensajes guardados en la memoria local.

## Lógica de la cadena de frío

| Regla | Condición | Acción |
|---|---|---|
| Compresor (AUTO) | T ≥ 6 °C enciende, T ≤ 4 °C apaga (histéresis) | Relé del compresor |
| Advertencia | T fuera de 2-8 °C, puerta abierta o humedad > 80 % | LED amarillo |
| **Excursión** | T fuera de 2-8 °C por más de **10 s** (temporizador de tolerancia) | LED rojo y buzzer. La **cerradura se bloquea** (cuarentena) y los lotes pasan a **en revisión** en la BD |
| Puerta abierta demasiado tiempo | Abierta más de **20 s** (temporizador de un disparo) | LED rojo y buzzer |
| Corte de energía | Red eléctrica < 20 % | LED rojo y buzzer. El compresor se apaga |
| Reconocer alarma | Botón rojo o comando `silenciar` | Apaga el buzzer; el LED sigue rojo hasta que se resuelva |

En **modo MANUAL** el compresor solo se mueve por comandos remotos. Las alarmas funcionan en ambos modos. Durante una excursión, la cerradura **no se puede abrir** remotamente.

---

## Estructura del proyecto

```
cadena-frio-iot/
├── dispositivo/                # Firmware MicroPython (se carga en Wokwi)
│   ├── main.py                 # Arranque: cablea interrupciones, timers y eventos
│   ├── config.py               # Pines, red, MQTT, NTP, umbrales
│   ├── event_bus.py            # Bus de eventos publicador/suscriptor
│   ├── temporizadores.py       # Timers asíncronos (periódicos y de un disparo)
│   ├── sensores.py             # DHT22, energía (ADC), puerta (interrupción)
│   ├── actuadores.py           # Relé, LED RGB, buzzer, servo, LCD
│   ├── lcd_i2c.py              # Driver HD44780 + PCF8574
│   ├── controlador.py          # Reglas de la cadena de frío, alarmas, comandos
│   ├── reloj.py                # Hora atómica (NTP + respaldo HTTP)
│   ├── almacen_local.py        # Almacenamiento resiliente (store-and-forward)
│   ├── red.py                  # WiFi + cliente MQTT con reconexión y LWT
│   ├── umqtt_simple.py         # Cliente MQTT de micropython-lib (MIT)
│   └── diagram.json            # Circuito de Wokwi
├── gateway/                    # Servicio Python en la PC
│   ├── __main__.py             # python -m gateway
│   ├── config.py               # Lee .env
│   ├── database.py             # Repositorio SQLite (transacciones y consultas)
│   ├── enlace_dispositivo.py   # Cliente MQTT hacia HiveMQ
│   ├── enlace_adafruit.py      # Cliente MQTT/TLS hacia Adafruit IO
│   ├── servicio.py             # Orquestador: dispositivo <-> BD <-> nube
│   └── consultas.py            # CLI: históricos, lotes y comandos
├── sql/
│   ├── schema.sql              # 6 tablas con índices y restricciones
│   └── consultas.sql           # 11 consultas de históricos
├── herramientas/
│   ├── simulador_dispositivo.py  # Simula la Pico W en la PC (sin Wokwi)
│   └── configurar_adafruit.py    # Crea feeds y dashboard en Adafruit IO
├── docs/                       # Arquitectura, nube, guía y capturas
├── wokwi/                      # Enlace y .zip del proyecto de Wokwi
├── requirements.txt
└── .env.example
```

---

## Puesta en marcha

### 1. Dispositivo en Wokwi

1. Abra <https://wokwi.com/projects/new/micropython-pi-pico-w> e inicie sesión.
2. Flecha ▾ junto a las pestañas → **Upload file(s)...** → seleccione **todos** los archivos de `dispositivo/`: los `.py` y `diagram.json`.
3. **Save** y póngale un nombre ("Cadena de Frío DS8").
4. Presione ▶. En la consola deben aparecer `[wifi] conectado`, `[reloj] hora sincronizada` y `[mqtt] conectado`, y el LED se pone verde.
5. Para probar durante la simulación:
   - **DHT22** a 12 °C: a los 10 s hay excursión (rojo, buzzer y cerradura bloqueada);
   - **interruptor inferior** (puerta): amarillo, y a los 20 s alarma;
   - **potenciómetro** al mínimo: corte de energía;
   - **botón rojo**: silencia el buzzer;
   - **interruptor superior**: simula la caída de internet. El LCD muestra `M001`, `M002`… y al volver se reenvía todo.

### 2. Gateway (PC)

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # Linux/Mac: cp .env.example .env
```

Edite `.env` y agregue `AIO_USERNAME` y `AIO_KEY` (ver [configuración de Adafruit IO](docs/configuracion_adafruit_io.md)). Luego cree los feeds y el dashboard (una sola vez) e inicie el gateway:

```bash
python herramientas/configurar_adafruit.py
python -m gateway
```

La base `data/cadena_frio.db` se crea sola a partir de `sql/schema.sql`.

> **Red:** algunas redes (por ejemplo, la WiFi de la universidad) bloquean los puertos MQTT 1883 y 8883. Si el gateway se queda en "Conectando…", conecte la PC al hotspot del celular.
>
> **¿Sin Wokwi a mano?** `python herramientas/simulador_dispositivo.py` simula la Pico W con el mismo controlador.

### 3. Consultas, lotes y comandos

```bash
python -m gateway.consultas ultimas -n 10
python -m gateway.consultas resumen --horas 24      # incluye % del tiempo en rango
python -m gateway.consultas excursiones
python -m gateway.consultas diferidas               # lecturas recuperadas de la flash
python -m gateway.consultas eventos --tipo alerta
python -m gateway.consultas comandos

python -m gateway.consultas lote-agregar VPH-2611 "Vacuna VPH" 120 2027-06-30
python -m gateway.consultas lotes
python -m gateway.consultas lote-liberar VPH-2611 "Revisado: apto"

python -m gateway.consultas enviar modo manual
python -m gateway.consultas enviar set compresor 1
python -m gateway.consultas enviar set cerradura 0
python -m gateway.consultas enviar umbral temp_max 7.5
python -m gateway.consultas enviar silenciar
```

---

## Protocolo MQTT

Tópico base: `ds8/cadenafrio/<DISPOSITIVO_ID>` (aquí `cf-ds8-zcmr`)

| Sub-tópico | Dirección | QoS / retenido | Ejemplo de mensaje |
|---|---|---|---|
| `/telemetria` | Pico W → gateway | 0 | `{"ts": "2026-12-01T01:05:22Z", "temperatura": 5.0, "humedad": 55.0, "energia": 100.0, "puerta_abierta": false, "uptime_ms": 31391}` |
| `/estado` | Pico W → gateway | 0, **retenido** | `{"modo": "auto", "nivel": "NORMAL", "compresor": true, "cerradura": true, "puerta_abierta": false, "excursion": false, "umbrales": {...}}` |
| `/eventos` | Pico W → gateway | 0 | `{"ts": "...", "tipo": "excursion", "detalle": {"fase": "inicio", "temperatura": 12.0, "limite": "max"}}` |
| `/conexion` | Pico W → gateway | 1, **retenido**, Last Will | `online` / `offline` |
| `/comandos` | gateway → Pico W | 1 | `{"id": 7, "accion": "set", "actuador": "cerradura", "valor": 0}` |

Los mensajes que se reenvían desde la memoria local llevan `"diferido": true` y conservan su `ts` original.

**Comandos:**
- `set` (`compresor` solo en MANUAL; `cerradura` siempre, salvo durante una excursión);
- `modo` (`auto`/`manual`);
- `umbral` (cualquier clave de `UMBRALES`);
- `silenciar`;
- `estado`.

Cada comando recibe un *ack* (evento `comando` con `resultado: ejecutado | rechazado`), y con él el gateway actualiza la tabla `comandos`.

Más detalle en [docs/arquitectura.md](docs/arquitectura.md).
