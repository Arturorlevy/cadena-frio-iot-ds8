# Banco de preguntas para la sustentación

Preguntas que el profesor puede hacer, con la respuesta sugerida y **quién debe responder**. Estúdienlas con sus palabras: no hace falta repetirlas al pie de la letra.

## Cómo usar este documento

| Tema | Responde | Apoya |
|---|---|---|
| Preguntas generales | Cualquiera (se sugiere en cada pregunta) | El resto del grupo |
| Arquitectura, circuito, eventos | **Alberto Chen** | Edwin |
| Sensores, actuadores, lógica de frío | **Edwin Moreno** | Alberto |
| MQTT, hora, resiliencia, gateway, nube | **Arturo Rodríguez** | Estefanny |
| Base de datos, lotes, históricos | **Estefanny Zambrano** | Arturo |

---

## 1. Preguntas generales (para todos)

**G1. ¿Por qué eligieron este escenario?** *(Alberto)*
Porque es el que mejor se entiende y el que más claro muestra el valor del IoT: una vacuna que se calienta pierde su efecto sin que se note. El sistema vigila, actúa, avisa y deja un registro que se puede auditar.

**G2. ¿Qué es la cadena de frío?** *(Edwin)*
Mantener los productos sensibles a la temperatura (vacunas, insulinas, biológicos) dentro de un rango, normalmente de +2 a +8 °C, desde que se fabrican hasta que se aplican, y **poder demostrarlo** con registros.

**G3. ¿Qué es un sistema ciberfísico?** *(Alberto)*
Un sistema en el que el software y el mundo físico se afectan mutuamente: los sensores leen la nevera, el software decide y los actuadores cambian la nevera (enfrían, bloquean, avisan).

**G4. Resuman el sistema en una frase.** *(cualquiera)*
Una Pico W controla la nevera y manda los datos con la hora exacta por MQTT a un gateway que los guarda en SQLite y los publica en Adafruit IO, desde donde también se envían órdenes de vuelta.

**G5. ¿Qué pasa si se cae internet?** *(Arturo)*
La nevera sigue funcionando sola, porque las reglas están en la Pico W. Los datos se guardan en la flash con su hora original y se reenvían al volver la conexión.

**G6. ¿Qué pasa si se apaga la PC del gateway?** *(Arturo)*
La Pico W sigue publicando en HiveMQ y controlando la nevera. Lo que se publique sin nadie escuchando se pierde para la BD, excepto el estado, que está retenido. En producción el gateway correría en un servidor siempre encendido.

**G7. ¿Qué aportó cada uno?** *(cada uno lo suyo)*
- Estefanny: base de datos, lotes y consultas.
- Alberto: arquitectura, circuito y eventos.
- Edwin: sensores, actuadores y reglas de frío.
- Arturo: MQTT, hora NTP, almacenamiento resiliente, gateway y nube.

**G8. ¿Qué mejorarían?** *(cualquiera)*
- Un broker privado con usuario, contraseña y TLS.
- PostgreSQL para muchas neveras.
- Notificaciones por SMS o correo.
- Un segundo sensor de temperatura dentro del producto.
- Calcular la temperatura cinética media (MKT), el indicador regulatorio.

---

## 2. Alberto Chen: arquitectura, circuito y eventos

**A1. Expliquen las capas de la arquitectura.**
- **Percepción:** la Pico W con sus sensores y actuadores.
- **Red:** WiFi + MQTT con HiveMQ.
- **Procesamiento:** el gateway en Python con SQLite.
- **Aplicación:** el dashboard de Adafruit IO.

**A2. ¿Por qué usan un gateway?**
Porque una base SQL no corre en un microcontrolador, la clave de la nube no debe estar en el dispositivo, y alguien debe respetar el límite de tasa de la nube y llevar la trazabilidad de los comandos. Es el patrón *edge gateway*.

**A3. ¿Qué es la programación orientada a eventos?**
El programa no sigue una secuencia fija ni espera con `sleep`: **reacciona** a eventos (una interrupción, un temporizador, un mensaje). Cada módulo se suscribe a los eventos que le interesan.

**A4. ¿Qué es el bus de eventos?**
Una cola con suscriptores (`event_bus.py`). Quien detecta algo llama a `emitir("evento")` y el bucle principal llama a `despachar()`, que entrega cada evento a sus suscriptores. Así los módulos no se llaman directamente entre sí.

**A5. ¿Qué es una interrupción de hardware? ¿Dónde la usan?**
Una señal del pin que detiene momentáneamente el programa para atender algo urgente. La usamos en la **puerta** (ambos flancos: abrir y cerrar) y en el **botón de reconocer** (flanco de bajada).

**A6. ¿Por qué la interrupción solo encola un evento?**
Porque debe ser rapidísima. Si hiciera trabajo pesado (publicar por MQTT o escribir en la flash) podría perder otras interrupciones o bloquear el sistema.

**A7. ¿Qué son los temporizadores asíncronos?**
`machine.Timer`: el hardware avisa cuando se cumple el tiempo sin que el programa espere. Usamos:
- periódicos: lectura cada 2 s, publicación cada 10 s, intermitencia del buzzer;
- de un disparo: puerta 20 s, tolerancia de excursión 10 s.

**A8. ¿Cómo funciona el temporizador de la puerta?**
La interrupción de apertura **arranca** un temporizador de un disparo de 20 s. Si la puerta se cierra antes, el temporizador se **cancela**. Si vence, emite `puerta_excedida` y el controlador declara la alarma.

**A9. ¿Cómo evitan los rebotes de la puerta y el botón?**
- Botón: ignora pulsaciones a menos de 250 ms de la anterior.
- Puerta: la interrupción solo avisa; luego se lee el estado estable del pin y solo cuenta si cambió.

**A10. ¿Qué pines usaron?**

| Componente | GPIO |
|---|---|
| DHT22 | GP15 |
| Potenciómetro (ADC0) | GP26 |
| Puerta | GP14 |
| Botón ACK | GP13 |
| Interruptor de prueba de red | GP12 |
| Relé compresor | GP16 |
| LED RGB (R/G/B) | GP18 / GP19 / GP20 |
| Buzzer | GP21 |
| Servo | GP22 |
| LCD SDA / SCL | GP4 / GP5 |

**A11. ¿Por qué el potenciómetro está en el GP26?**
Porque en la Pico W solo GP26, GP27 y GP28 son entradas analógicas (ADC).

**A12. ¿Por qué los interruptores no llevan resistencia?**
Usamos la **resistencia pull-up interna**: el pin lee 1 cuando el contacto está abierto y 0 cuando está cerrado a GND.

**A13. ¿Por qué el LCD, el relé y el servo van a VBUS (5 V)?**
Funcionan a 5 V. Los sensores van a 3.3 V, que es el nivel lógico de la Pico W.

---

## 3. Edwin Moreno: sensores, actuadores y lógica

**E1. ¿Qué sensores usan y de qué tipo son?**
- DHT22: digital, temperatura y humedad por un solo cable.
- Potenciómetro: analógico por ADC, simula la red eléctrica.
- Sensor magnético de puerta: digital, con interrupción.

**E2. ¿Cómo se convierte el ADC a porcentaje?**
`read_u16()` devuelve de 0 a 65535; se multiplica por 100 y se divide entre 65535.

**E3. ¿Qué actuadores usan?**
- Relé del compresor.
- LED RGB (semáforo).
- Buzzer por PWM.
- Servomotor (cerradura).
- LCD 16x2 por I2C.

**E4. ¿Qué es la histéresis y por qué la usan?**
Usar un umbral para encender (6 °C) y otro para apagar (4 °C). Si fuera uno solo, el compresor se prendería y apagaría cada vez que la temperatura pasara por ese valor, lo que desgasta el equipo.

**E5. ¿Qué es una excursión de temperatura?**
Que la temperatura salga del rango de 2 a 8 °C. Declaramos la excursión solo si sigue fuera **más de 10 segundos** (tolerancia), para no alarmar por una lectura aislada.

**E6. ¿Qué pasa cuando hay una excursión?**
- LED rojo y buzzer.
- La cerradura se **bloquea** (cuarentena).
- Se publica el evento.
- El gateway registra la excursión y pasa los lotes a "en revisión".

**E7. ¿Por qué bloquear la puerta?**
Para que nadie saque y aplique vacunas que pudieron dañarse. Un responsable debe revisar los lotes antes.

**E8. ¿Qué niveles de estado hay?**

| Nivel | LED | Cuándo |
|---|---|---|
| NORMAL | verde | Todo en orden |
| ADVERTENCIA | amarillo | Puerta abierta, temperatura recién fuera de rango, humedad alta |
| ALARMA | rojo + buzzer | Excursión, puerta abierta más de 20 s, corte de energía |

**E9. ¿Qué hace el botón rojo?**
Reconoce la alarma: apaga el buzzer pero deja el LED en rojo. Si aparece una alarma **nueva**, vuelve a sonar.

**E10. ¿Qué hacen AUTO y MANUAL?**
En AUTO, la Pico W controla el compresor con la histéresis. En MANUAL, solo obedece los comandos remotos. Las alarmas funcionan en los dos modos.

**E11. ¿Qué pasa con un corte de energía?**
Energía < 20 %: alarma, y el compresor se apaga (sin luz no puede funcionar). Si alguien intenta encenderlo en MANUAL, se rechaza: "no hay energia para el compresor".

**E12. ¿Cómo se mueve el servo?**
PWM a 50 Hz (20 ms): un pulso de ~0.54 ms equivale a 0° (bloqueada) y uno de ~1.47 ms a 90° (abierta).

**E13. ¿Cómo suena el buzzer?**
PWM a 2 kHz con 50 % de ciclo útil. Un temporizador lo alterna cada 300 ms para que sea intermitente.

**E14. ¿Por qué `controlador.py` no importa `machine`?**
Para poder probarlo en la PC con objetos falsos (el simulador usa exactamente el mismo controlador). Es inyección de dependencias.

---

## 4. Arturo Rodríguez: comunicación, hora, resiliencia y nube

**R1. ¿Qué es MQTT y por qué no HTTP?**
Es un protocolo de publicar y suscribir, liviano, con la conexión siempre abierta. La Pico W recibe los comandos al instante, sin preguntar a cada rato como pasaría con HTTP.

**R2. ¿Qué es el broker?**
El servidor que recibe y reparte los mensajes por tópico. Usamos el broker público de HiveMQ: `broker.hivemq.com:1883`. La Pico W y el gateway nunca se conectan directamente entre sí.

**R3. ¿Cuáles son los tópicos?**
Base: `ds8/cadenafrio/cf-ds8-zcmr`.
- La Pico W publica en `telemetria`, `estado`, `eventos` y `conexion`.
- Escucha en `comandos`.
- El gateway se suscribe a todos con `#`.

**R4. ¿Qué QoS usan?**
QoS 1 para comandos y conexión (no se pueden perder) y QoS 0 para telemetría (llega otra cada 10 s).

**R5. ¿Qué es un mensaje retenido?**
El broker guarda el último mensaje del tópico y se lo da al instante a quien se suscriba después. Lo usamos en `estado` y `conexion`.

**R6. ¿Qué es el Last Will?**
Un mensaje que la Pico W deja al conectarse: "si desaparezco, publica `offline`". Si muere de golpe, HiveMQ lo publica por ella.

**R7. ¿Qué es una marca de tiempo atómica?**
Una hora tomada de un reloj de referencia: los servidores NTP se sincronizan con relojes atómicos. La Pico W ajusta su RTC por NTP y marca **cada** lectura y evento en UTC al instante en que ocurre.

**R8. ¿Por qué la hora la pone el dispositivo?**
Porque un dato guardado durante un corte llega tarde. Con la hora del dispositivo, el histórico muestra cuándo **pasó**, no cuándo llegó.

**R9. ¿Y si NTP no funciona?**
NTP usa UDP, que algunas redes bloquean (el simulador a veces lo hace). Tenemos un respaldo: leer la hora del encabezado `Date` de un servidor web por TCP. Si tampoco hay, la lectura va con `ts: null` y el gateway usa su propia hora (`origen_hora = 'gateway'`).

**R10. ¿Qué es el almacenamiento local resiliente?**
*Store-and-forward*:
1. Si no se puede publicar, el mensaje se guarda en `pendientes.jsonl` en la flash.
2. Al volver la conexión, se reenvían en lotes de 10, marcados como `diferido`.
3. Se borran del archivo solo los que se enviaron.

**R11. ¿Por qué la escritura es atómica?**
Para reescribir el archivo se escribe un `.tmp` y se **renombra**, que es una operación atómica. Si se va la luz a mitad, queda el archivo viejo o el nuevo completo, nunca uno corrupto. Una línea a medias se ignora al leer.

**R12. ¿Sobrevive a un reinicio?**
Sí: está en la flash. Al arrancar, `AlmacenLocal` cuenta los pendientes y los reenvía cuando hay conexión.

**R13. ¿Qué es el interruptor de arriba?**
Un botón de prueba para la demo: cierra el socket MQTT de golpe, como una caída real. Así se ve el *store-and-forward* sin tener que desconectar nada.

**R14. ¿Cómo se reconecta?**
MQTT reintenta cada 5 s y el WiFi cada 20 s. El gateway usa la reconexión automática de paho-mqtt.

**R15. ¿Por qué incluyeron `umqtt_simple.py`?**
El firmware de la Pico W en Wokwi no trae `umqtt`. Incluimos la copia oficial de micropython-lib (licencia MIT), sin modificar el protocolo. Si el firmware ya lo trae, se usa ese.

**R16. ¿Cómo se conecta el gateway a Adafruit IO?**
MQTT con TLS en el puerto 8883, con usuario y clave del `.env`. Cada feed es un tópico `usuario/feeds/clave`.

**R17. ¿Por qué cada 20 segundos?**
El plan gratuito permite 30 datos por minuto. Con 3 sensores cada 20 s son 9 por minuto, y deja margen para los cambios de estado y las alertas.

**R18. ¿Qué es el eco y cómo lo evitan?**
Cuando el gateway mueve un toggle para reflejar el estado real, Adafruit se lo devuelve. El gateway recuerda lo que él publicó y lo ignora; si no, lo tomaría como una orden.

**R19. ¿Por qué en la universidad no funciona?**
Esa red bloquea los puertos 1883 y 8883 y solo deja pasar la web (443). Usamos el hotspot del celular, y el gateway se reconecta solo.

**R20. ¿Dónde está la clave de Adafruit?**
Solo en `.env`, en la PC. Está en `.gitignore`, no se sube a GitHub, y la Pico W no la conoce.

---

## 5. Estefanny Zambrano: base de datos e históricos

**Z1. ¿Qué tablas tienen?**
- `dispositivos`
- `lecturas`
- `eventos`
- `comandos`
- `excursiones`
- `lotes`

**Z2. ¿Por qué cada lectura tiene dos horas?**
`timestamp` es cuándo ocurrió (reloj NTP de la Pico W) y `recibido_en` es cuándo llegó al gateway. La diferencia muestra el retraso de los datos que estuvieron en la flash.

**Z3. ¿Qué es la columna `diferido`?**
Vale 1 si el dato vino de la memoria local tras un corte de internet.

**Z4. ¿Qué es el registro de biológicos?**
La tabla `lotes`: código, producto, cantidad, vencimiento, nevera y estado (`apto`, `en_revision` o `descartado`).

**Z5. ¿Qué pasa con los lotes en una excursión?**
El gateway, en **una sola transacción**, crea la excursión y pasa a `en_revision` todos los lotes aptos de esa nevera, guardando qué excursión los afectó (`excursion_id`). Después alguien los libera o los descarta desde la CLI.

**Z6. ¿Qué es una transacción?**
Un grupo de operaciones que se guarda completo o no se guarda. En Python, `with conexion:` hace commit si todo sale bien y rollback si hay un error.

**Z7. ¿Cómo calculan la duración de una excursión?**
Al llegar el evento de fin, se resta la hora de inicio de la de fin y se guarda en `duracion_s`.

**Z8. ¿Qué consultas de históricos tienen?**
Once, en `consultas.sql`:
- últimas lecturas y rango de fechas;
- resumen de 24 h con el **% en rango**;
- promedios por hora;
- excursiones;
- lotes y días para vencer;
- lotes con su excursión (JOIN);
- aperturas de puerta por día;
- historial de alertas;
- comandos por origen;
- lecturas diferidas con su retraso.

**Z9. ¿Cómo leen el JSON de los eventos?**
Con `json_extract(detalle, '$.nivel')`. SQLite lo trae incluido.

**Z10. ¿Por qué un Lock en `database.py`?**
Los callbacks de MQTT corren en hilos distintos y una conexión de SQLite no se debe usar desde dos hilos a la vez.

**Z11. ¿Qué restricciones de integridad tienen?**
- `CHECK` en los estados (comandos, lotes) y en `cantidad >= 0`.
- Claves foráneas hacia `dispositivos` y `excursiones`.
- `PRIMARY KEY` en el código del lote, para que no se repita.

**Z12. ¿Qué índices usan y por qué?**
Por dispositivo y fecha en `lecturas`, por tipo y fecha en `eventos`, y por estado en `comandos` y `lotes`. Aceleran las consultas por rango de fechas y por estado.

---

## 6. Preguntas de "qué pasaría si…"

**P1. ¿Y si la temperatura sale del rango un segundo y vuelve?** *(Edwin)*
Se pone amarillo y arranca la tolerancia de 10 s. Al volver, el temporizador se cancela: no hay excursión.

**P2. ¿Y si se abre la puerta durante una excursión?** *(Edwin)*
La cerradura está bloqueada, así que no debería poder abrirse. Si se fuerza, el sensor lo detecta y suma la alarma de puerta.

**P3. ¿Y si hay excursión mientras no hay internet?** *(Arturo)*
La Pico W actúa igual (alarma y bloqueo) y guarda el evento en la flash con su hora. Al volver la conexión llega al gateway, que crea la excursión con la **hora real de inicio** y pone los lotes en revisión. En Alertas aparece "[recuperado]".

**P4. ¿Y si mandan un comando mientras la Pico W está apagada?** *(Estefanny)*
Queda `pendiente` en la tabla `comandos`, porque nunca llega el ack. Así se sabe qué órdenes no se cumplieron.

**P5. ¿Y si alguien cambia el umbral a algo absurdo?** *(Edwin)*
El slider del dashboard limita el valor entre 4 y 12 °C. Por la CLI se acepta cualquier número, y es una mejora pendiente validar rangos en el dispositivo.

**P6. ¿Cuántas neveras soporta?** *(Alberto)*
El tópico incluye el ID del dispositivo y la BD guarda `dispositivo_id` en todo, así que se pueden agregar más neveras con otro ID. El gateway se suscribiría a `ds8/cadenafrio/+/#`.

---

## 7. Si algo falla durante la demo

| Situación | Qué decir y hacer | Quién |
|---|---|---|
| El gateway no muestra "Conectado" | La red bloquea MQTT. Conectar la PC al **hotspot del celular**: el gateway se reconecta solo | Arturo |
| Wokwi tarda en conectar el WiFi o la hora | "El WiFi simulado a veces tarda. El código reintenta solo." Esperar | Arturo |
| La consola dice `NTP no disponible; probando HTTP` | "El simulador bloqueó UDP y entró el respaldo por HTTP. La hora sigue siendo exacta" | Arturo |
| El dashboard tarda | "Enviamos a la nube cada 20 segundos por el límite del plan gratuito." Mostrar Wokwi | Arturo |
| Un control del dashboard no responde | Revisar el modo: en AUTO el compresor se rechaza a propósito. Mostrar el aviso en Alertas | Edwin |
| La cerradura no abre | "Hay una excursión activa: la cuarentena lo impide." Es correcto | Edwin |
| La simulación se detiene | Pestaña de Wokwi en segundo plano: volver a mostrarla | Alberto |

## 8. "Muéstrenme en el código…"

| Piden | Archivo | Qué señalar |
|---|---|---|
| Las interrupciones | `dispositivo/sensores.py`, `main.py` | `Pin.irq(trigger=IRQ_RISING \| IRQ_FALLING)` y `_isr_boton` |
| Los temporizadores | `dispositivo/temporizadores.py` | `Timer.PERIODIC` y `Timer.ONE_SHOT` |
| El bus de eventos | `dispositivo/event_bus.py` | `emitir`, `suscribir`, `despachar` |
| La histéresis | `dispositivo/controlador.py` | `_regla_compresor` |
| La excursión | `dispositivo/controlador.py` | `on_lectura` → `retardos["excursion"]` → `on_excursion_confirmada` |
| La hora NTP | `dispositivo/reloj.py` | `sincronizar` y `marca_tiempo` |
| El almacenamiento resiliente | `dispositivo/almacen_local.py` | `guardar`, `reenviar` y `_reescribir` (temporal + `os.rename`) |
| El cliente MQTT y el Last Will | `dispositivo/red.py` | `set_last_will`, `subscribe(...comandos, qos=1)` |
| La transacción de excursión y lotes | `gateway/database.py` | `abrir_excursion` |
| El eco | `gateway/enlace_adafruit.py` | `_eco` en `publicar` y `_al_recibir` |
