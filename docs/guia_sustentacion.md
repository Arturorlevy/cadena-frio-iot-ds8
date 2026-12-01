# Guía para la sustentación (50 % de la nota)

Esta guía está ordenada **en el orden en que se presenta**. Cada integrante tiene su sección con:
- cuánto tiempo le toca;
- qué debe estar en pantalla;
- qué decir (el guion, en primera persona, para estudiarlo y decirlo con sus palabras);
- cómo pasarle la palabra al siguiente;
- las preguntas más probables, con su respuesta.

Al final hay **material de apoyo** para todos: el dashboard bloque por bloque, el LCD y el guion de la demo. El banco completo de preguntas está en `preguntas_sustentacion.md`.

## Orden de la presentación

| Orden | Integrante | Tema | Tiempo | Pantalla |
|---|---|---|---|---|
| 1 | **Alberto Chen** | Introducción, arquitectura, circuito y programación orientada a eventos | 3-4 min | Diagrama de arquitectura → Wokwi |
| 2 | **Edwin Moreno** | Sensores, actuadores y lógica de la cadena de frío (demo en Wokwi) | 3-4 min | Wokwi corriendo |
| 3 | **Arturo Rodríguez** | MQTT, hora atómica, almacenamiento resiliente, gateway y nube | 3-4 min | Log del gateway → dashboard → Wokwi |
| 4 | **Estefanny Zambrano** | Base de datos, registro de biológicos, históricos y cierre | 3-4 min | Terminal con consultas |

**Total: unos 14 minutos**, más las preguntas del profesor.

## Antes de empezar (10 minutos antes)

1. **Conectar la PC al hotspot del celular**, no al WiFi de la universidad, porque esa red bloquea los puertos de MQTT (1883 y 8883).
2. Abrir una terminal en la carpeta `cadena-frio-iot` y ejecutar `python -m gateway`. Esperar a ver "Conectado al broker del dispositivo" y "Conectado a Adafruit IO".
3. Abrir el proyecto en Wokwi y pulsar ▶. Esperar en la consola `[reloj] hora sincronizada` y `[mqtt] conectado`, y que el LED se ponga **verde**. **Dejar la pestaña de Wokwi siempre visible**: en segundo plano, la simulación se pausa.
4. Comprobar las condiciones iniciales:
   - el DHT22 en **5 °C** y el potenciómetro al **máximo** (energía 100 %);
   - **los dos interruptores hacia el mismo lado del inicio** (puerta cerrada e internet normal);
   - el modo en **AUTO**.
5. Abrir el dashboard de Adafruit IO en otra pestaña y comprobar que los medidores tienen datos.
6. Tener una segunda terminal lista para las consultas, con al menos un lote registrado (`python -m gateway.consultas lotes`).
7. Tener abiertos el diagrama de arquitectura (`Arquitectura_IoT.docx` o `docs/arquitectura.md` en GitHub) y el código en GitHub o VS Code.

---

## 1. Alberto Chen: introducción, arquitectura y eventos

**Tiempo:** 3-4 minutos.
**En pantalla:** primero el diagrama de capas, después el circuito en Wokwi y, al final, `main.py` y `temporizadores.py`.

### Qué decir

**Apertura (todo el grupo):**
> "Buenos días. Somos Estefanny Zambrano, Alberto Chen, Edwin Moreno y Arturo Rodríguez, y les presentamos nuestro Sistema IoT de Cadena de Frío Farmacéutica."

**El problema:**
> "Elegimos el escenario 4, cadena de frío farmacéutica. Las vacunas y los biológicos deben guardarse siempre **entre 2 y 8 grados**. Si se calientan o se congelan, pierden su efecto, y nadie lo nota a simple vista. Por eso hace falta vigilar la nevera las 24 horas, actuar solo, avisar y **dejar un registro con la hora exacta** de todo lo que pasó."

**La arquitectura (señalando el diagrama de capas):**
> "El sistema tiene cuatro capas:
> - **Percepción:** una Raspberry Pi Pico W simulada en Wokwi y programada en MicroPython, con los sensores y actuadores de la nevera.
> - **Red:** la Pico W se conecta por WiFi y habla por MQTT con el broker público de HiveMQ.
> - **Procesamiento:** un gateway en Python que corre en la PC, guarda todo en SQLite y hace de puente con la nube.
> - **Aplicación:** Adafruit IO, con el dashboard en tiempo real y los controles remotos."

**Decisión clave:**
> "La inteligencia crítica está **en el borde**, en la Pico W. Si se cae internet o el gateway, la nevera sigue controlando la temperatura y sonando las alarmas. La nube es para ver y controlar a distancia, no para que la nevera funcione."

**El circuito (cambiando a Wokwi):**
> "Este es el circuito.
> - **Sensores:** el DHT22 mide temperatura y humedad dentro de la nevera, en el GP15. Un potenciómetro en el GP26, que es una entrada analógica, simula la red eléctrica. Y el interruptor de abajo es el sensor magnético de la puerta, en el GP14.
> - **Entradas extra:** el botón rojo sirve para reconocer la alarma, y el interruptor de arriba es un botón de prueba que simula que se cae internet.
> - **Actuadores:** el relé del compresor, un LED RGB como semáforo, un buzzer, un servomotor que hace de cerradura de la puerta y la pantalla LCD por I2C."

**Programación orientada a eventos (mostrando `main.py`, el comentario de arriba):**
> "Todo el programa es **orientado a eventos**. No hay ningún `sleep` esperando. Los eventos nacen de tres fuentes:
> 1. **Interrupciones de hardware:** cuando se abre la puerta o se pulsa el botón, el pin genera una interrupción.
> 2. **Temporizadores asíncronos** con `machine.Timer`: uno cada 2 segundos para leer sensores, otro cada 10 para publicar, y temporizadores de un solo disparo, por ejemplo, 'si la puerta sigue abierta 20 segundos, alarma'.
> 3. **La red:** los comandos que llegan por MQTT.
>
> Todos esos eventos entran a una cola, el **bus de eventos**, y el bucle principal solo los reparte a quien esté suscrito."

**Transición:**
> "Edwin les va a mostrar qué hace la nevera con esos eventos: los sensores, los actuadores y las reglas de la cadena de frío."

### Preguntas más probables
- **¿Por qué la interrupción no hace todo el trabajo?** Porque una interrupción debe ser rapidísima. Solo encola el evento, y el trabajo pesado (leer el DHT22, publicar por MQTT) se hace en el bucle principal. Además la registramos en modo *soft*, que es seguro para tocar la cola.
- **¿Qué diferencia hay entre `Periodico` y `Retardo`?** `Periodico` se repite (lectura cada 2 s). `Retardo` dispara una sola vez y se puede **cancelar**: si la puerta se cierra antes de 20 s, se cancela y no hay alarma.
- **¿Por qué Pico W y no ESP32?** Lo pide el enunciado. La Pico W tiene el chip RP2040 y WiFi integrado, y corre MicroPython igual.

---

## 2. Edwin Moreno: sensores, actuadores y lógica de la cadena de frío

**Tiempo:** 3-4 minutos.
**En pantalla:** Wokwi corriendo. Si sobra tiempo, `controlador.py`.

### Qué decir

**Sensores:**
> "Leemos tres sensores:
> - El **DHT22** es digital: con un solo cable entrega temperatura y humedad.
> - El **potenciómetro** es analógico: el ADC de 16 bits de la Pico W lo convierte en un porcentaje de energía.
> - La **puerta** no se lee a cada rato: avisa sola por **interrupción** cada vez que se abre o se cierra."

**El semáforo y el LCD (señalando):**
> "El LED RGB es el semáforo de la nevera: **verde** es normal, **amarillo** es advertencia y **rojo** es alarma. En el LCD, arriba se ve la temperatura, la humedad y el modo. Abajo se ve el estado, unas banderas (C de compresor, B de bloqueada, P de puerta) y la hora."

**Demo 1: compresor con histéresis (DHT22 a 6.5 °C):**
> "Subo la temperatura a 6.5. El compresor **enciende** a los 6 grados: miren la C en el LCD y el relé. Ahora bajo a 5: **sigue encendido**. Solo se apaga al llegar a 4. Esa diferencia es la **histéresis**: evita que el compresor se prenda y se apague a cada rato, cosa que lo dañaría."

**Demo 2: puerta (interruptor de abajo):**
> "Abro la puerta. El LED se pone **amarillo**: es una advertencia, porque abrir la nevera es normal. Pero arrancó un temporizador de 20 segundos. Si la dejo abierta… (esperar) …a los 20 segundos se pone **rojo** y suena el buzzer. La cierro y vuelve a verde."

**Demo 3: excursión (DHT22 a 12 °C):**
> "Ahora la falla grave. Pongo la temperatura en 12 grados. Primero se pone **amarillo**: no declaramos excursión por una sola lectura, damos **10 segundos de tolerancia**. Si sigue fuera… ahí está: **ALARMA**, LED rojo, buzzer, y miren el servo: la cerradura **se bloqueó**. Es la **cuarentena**: nadie puede sacar vacunas que quizás se dañaron hasta que un responsable las revise."

**Botón de reconocer:**
> "Con el botón rojo **silencio** el buzzer: la persona confirma que ya se enteró. Pero el LED sigue rojo, porque el problema no se ha resuelto."

**Otras reglas:**
> "Si la energía baja del 20 %, es un corte de luz: alarma, y el compresor se apaga porque no tiene corriente. Todo esto funciona en modo **AUTO**. En modo **MANUAL** el compresor solo se mueve con comandos remotos, pero las alarmas siguen activas en ambos modos, porque son de seguridad."

**Transición:**
> "Todo esto pasa en la Pico W. Arturo les va a mostrar cómo viaja esa información a la nube, cómo le ponemos la hora exacta y qué pasa si se cae internet."

### Preguntas más probables
- **¿Qué es la histéresis?** Dos umbrales distintos para encender (6 °C) y apagar (4 °C). Así el compresor no conmuta una y otra vez cuando la temperatura ronda un solo valor.
- **¿Por qué 2 a 8 °C?** Es el rango que exige la norma para vacunas y la mayoría de biológicos: más de 8 °C les quita potencia, y menos de 2 °C los puede congelar.
- **¿Cómo mueve el servo la cerradura?** Con PWM a 50 Hz: un pulso de ~0.5 ms lo deja en 0° (bloqueada) y uno de ~1.5 ms en 90° (abierta).
- **¿Cómo suena el buzzer sin bloquear el programa?** Un temporizador por hardware lo prende y apaga cada 300 ms. El programa sigue con lo suyo.

---

## 3. Arturo Rodríguez: comunicación, hora atómica, resiliencia y nube

**Tiempo:** 3-4 minutos.
**En pantalla:** el log del gateway, después el dashboard de Adafruit IO y, al final, Wokwi para la prueba de corte.

### Qué decir

**MQTT:**
> "La Pico W se comunica por **MQTT**, que es publicar y suscribir. Nadie se conecta directo con nadie: la Pico W y el gateway se conectan al **broker HiveMQ**, en el puerto 1883. La Pico W publica en cuatro tópicos (telemetría, estado, eventos y conexión) y escucha uno, `comandos`.
> - Los comandos van con **QoS 1**, porque una orden no se puede perder.
> - El estado va **retenido**, para que quien se conecte tarde lo reciba al instante.
> - Dejamos un **Last Will**: si la Pico W muere de golpe, HiveMQ publica 'offline' por ella."

**Hora atómica (señalando `ts` en el log o en la consola de Wokwi):**
> "El enunciado pide marcas de tiempo atómicas. Al conectarse, la Pico W sincroniza su reloj interno por **NTP**, con servidores que a su vez se sincronizan con relojes atómicos. Desde ahí, **cada lectura y cada evento lleva la hora exacta en que ocurrió, generada en el propio dispositivo**, en UTC. Si la red bloquea NTP, que usa UDP, tenemos un respaldo: leemos la hora del encabezado de un servidor web por TCP."

**Almacenamiento resiliente (demo con el interruptor de arriba):**
> "¿Qué pasa si se cae internet? Lo simulo con este interruptor. Miren el LCD: ahora a la derecha dice **M001, M002**… Son los mensajes que se están guardando en la **memoria flash** de la Pico W, cada uno con su hora original. Mientras tanto la nevera sigue controlando la temperatura. Vuelvo a conectar… y se reenvían todos, marcados como **diferidos**. Miren el log del gateway: 'Lectura DIFERIDA'. No se perdió ningún dato. Además, el archivo se reescribe de forma **atómica**: primero un temporal y después se renombra. Así, un corte de luz nunca lo deja a medias."

**El gateway:**
> "El gateway en Python tiene tres piezas: un cliente MQTT hacia HiveMQ, otro hacia Adafruit IO con TLS en el puerto 8883 (porque por ahí viaja nuestra clave), y el servicio que los une y guarda todo en la base de datos. A la nube enviamos los sensores cada 20 segundos, por el límite de 30 datos por minuto del plan gratuito, y el resto de feeds solo cuando cambian."

**Demo del dashboard:**
> "Este es el dashboard en Adafruit IO. Arriba, la temperatura en el tiempo y la humedad con la energía. Los medidores, el estado de la nevera, la puerta y la bitácora de alertas. Ahora el control remoto:
> - pongo **MANUAL** y enciendo el **compresor**: en Wokwi conmuta el relé;
> - intento **abrir la cerradura** durante la excursión: se **rechaza**, y aparece 'Comando rechazado: lote en cuarentena' en Alertas."

**Transición:**
> "Todo lo que vieron quedó guardado. Estefanny les muestra la base de datos y el registro de biológicos."

### Preguntas más probables
- **¿Por qué la hora la pone el dispositivo y no el gateway?** Porque los mensajes guardados en la flash llegan tarde. Si el gateway pusiera la hora, quedaría registrada la hora de llegada y no la del hecho.
- **¿Qué pasa si la flash se llena?** Guarda como máximo 300 mensajes y descarta los más antiguos, para no agotar la memoria.
- **¿Por qué TLS con Adafruit y no con HiveMQ?** Por Adafruit viaja nuestra clave; por HiveMQ, que es un broker público de pruebas, no viaja ninguna credencial.
- **¿Qué es el eco?** Cuando el gateway sincroniza un botón del dashboard con el estado real, Adafruit se lo devuelve. El gateway recuerda lo que él mismo publicó y lo ignora, para no tomarlo como una orden.

---

## 4. Estefanny Zambrano: base de datos, registro de biológicos y cierre

**Tiempo:** 3-4 minutos.
**En pantalla:** la terminal con las consultas. Opcional: `schema.sql`.

### Qué decir

**El modelo:**
> "Usamos **SQLite** con seis tablas:
> - **lecturas:** los sensores, con su marca de tiempo;
> - **eventos:** alertas, excursiones, puerta, comandos y conexión;
> - **comandos:** cada orden y si se ejecutó o se rechazó;
> - **excursiones:** cuándo empezaron, cuándo terminaron, cuánto duraron y la temperatura extrema;
> - **lotes:** el **registro de biológicos**, es decir, qué vacunas hay en la nevera;
> - **dispositivos:** las neveras."

**Dos marcas de tiempo:**
> "Cada lectura tiene dos horas: `timestamp`, cuándo **ocurrió** según el reloj NTP de la Pico W, y `recibido_en`, cuándo **llegó**. Si estuvo guardada en la flash, la diferencia nos dice cuánto duró el corte de internet."
>
> `python -m gateway.consultas diferidas`

**Registro de biológicos (la parte clave):**
> "Registramos los lotes de vacunas en la nevera:"
>
> `python -m gateway.consultas lotes`
>
> "Antes de la excursión estaban **aptos**. Cuando la Pico W reportó la excursión, el gateway, **en una sola transacción**, abrió la excursión y pasó todos los lotes a **en revisión**. Ahora el responsable decide: liberarlos o descartarlos."
>
> `python -m gateway.consultas excursiones`
>
> `python -m gateway.consultas lote-liberar VPH-2611 "Revisado: apto"`

**Históricos:**
> "Tenemos once consultas en `consultas.sql`. Por ejemplo, el resumen de 24 horas con el **porcentaje del tiempo dentro del rango**, que es el indicador que pide un auditor:"
>
> `python -m gateway.consultas resumen --horas 24`
>
> `python -m gateway.consultas comandos`

**Cierre (todo el grupo):**
> "En resumen: una nevera de vacunas que se controla sola, avisa, registra cada evento con la hora exacta, no pierde datos aunque se caiga internet, protege los lotes en riesgo y se puede monitorear y controlar desde la nube. Muchas gracias. ¿Tienen alguna pregunta?"

### Preguntas más probables
- **¿Qué es una transacción?** Un grupo de operaciones que se guarda completo o no se guarda. Abrir la excursión y poner los lotes en revisión van juntos: no puede quedar una excursión sin sus lotes marcados.
- **¿Qué es `diferido`?** Una columna que vale 1 cuando el dato venía de la memoria local de la Pico W, o sea, cuando hubo un corte de internet.
- **¿Por qué SQLite?** No necesita servidor, viene con Python y alcanza para una nevera. Para muchas neveras usaríamos PostgreSQL con el mismo esquema.
- **¿Cómo evitan guardar datos inválidos?** Con restricciones `CHECK`: el estado de un lote solo puede ser apto, en_revision o descartado, y la cantidad no puede ser negativa.

---

## Material de apoyo para todos

### El dashboard bloque por bloque

| Bloque | Qué muestra | Qué decir |
|---|---|---|
| **Temperatura de la nevera** (gráfica) | La temperatura en la última hora | "Aquí se ve si la nevera se mantuvo entre 2 y 8 grados" |
| **Humedad y energía** (gráfica) | Las dos en % | "Si la energía cae a cero, hubo un corte de luz" |
| **Temperatura** (medidor) | El valor actual | "Las marcas de advertencia están en 2 y 8" |
| **Energía** (medidor) | La red eléctrica en % | "Menos de 20 es corte de luz" |
| **Estado** | NORMAL / ADVERTENCIA / ALARMA | "Es el mismo semáforo del LED RGB" |
| **Puerta abierta** | Verde cerrada, rojo abierta | "Llega por la interrupción del sensor de puerta" |
| **Modo** | AUTO / MANUAL | "En AUTO manda la Pico W; en MANUAL mandamos nosotros" |
| **Compresor** | ON / OFF | "Solo obedece en MANUAL" |
| **Cerradura** | BLOQUEADA / ABIERTA | "Durante una excursión no se puede abrir: cuarentena" |
| **Temp. máxima permitida** | Slider de 4 a 12 | "Cambia el límite superior de la excursión a distancia" |
| **Alertas** | Bitácora con hora | "Excursiones, lotes en revisión, comandos rechazados, conexión" |

**Nota:** el dashboard se actualiza cada **20 segundos** por el límite del plan gratuito, pero Wokwi reacciona al instante. Señalen primero Wokwi.

### El LCD

```
  5.0C  55% AUTO        ← temperatura, humedad, modo
NORMAL -B- 20:10        ← estado, banderas C/B/P, hora local
NORMAL -B-  M004        ← sin internet: 4 mensajes guardados en la flash
```

### Guion corto de la demo (si piden "muéstrenlo funcionando")

1. DHT22 a **6.5 °C** → compresor ON (C en el LCD).
2. Interruptor de abajo → puerta abierta: amarillo; a los 20 s, rojo y buzzer. Cerrarla.
3. DHT22 a **12 °C** → amarillo; a los 10 s, ALARMA: rojo, buzzer y cerradura bloqueada. En el dashboard: "EXCURSION #… lote(s) en revision".
4. Botón rojo → se calla el buzzer.
5. Dashboard: intentar abrir la cerradura → rechazado.
6. DHT22 a **5 °C** → fin de la excursión. `consultas excursiones` muestra la duración.
7. Interruptor de arriba → `M001`, `M002`… → volver a conectar → el gateway muestra "DIFERIDA".
8. `consultas lotes` → lotes en revisión → `lote-liberar`.
