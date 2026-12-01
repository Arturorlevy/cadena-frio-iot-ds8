# Arquitectura IoT — Cadena de Frío Farmacéutica

## 1. Vista general (capas)

El sistema sigue la arquitectura IoT de capas: **percepción → red → procesamiento y almacenamiento → aplicación**.

```mermaid
flowchart LR
    subgraph P["Capa de percepción - Raspberry Pi Pico W en Wokwi (MicroPython)"]
        S1[DHT22<br/>temp + humedad] --> C
        S2[Potenciómetro ADC<br/>red eléctrica] --> C
        S3[Sensor de puerta] -->|IRQ| C
        B[Botón ACK] -->|IRQ| C
        T[machine.Timer<br/>2 s · 10 s · 20 s · 10 s] --> C
        C{{Controlador<br/>+ bus de eventos}}
        C --> A1[Relé compresor]
        C --> A2[LED RGB estado]
        C --> A3[Buzzer PWM]
        C --> A4[Servo cerradura]
        C --> A5[LCD 16x2]
        C <--> F[(Flash<br/>pendientes.jsonl)]
        R[RTC con hora NTP] --> C
    end

    subgraph RED["Capa de red"]
        H[(Broker MQTT<br/>HiveMQ público<br/>:1883)]
    end

    subgraph G["Capa de procesamiento - Gateway Python (PC)"]
        ED[enlace_dispositivo] <--> SV[servicio<br/>orquestador]
        SV <--> DB[(SQLite<br/>cadena_frio.db)]
        SV <--> EA[enlace_adafruit]
        CLI[CLI consultas<br/>y lotes] --> DB
    end

    subgraph N["Capa de aplicación - Nube"]
        AIO[(Adafruit IO<br/>MQTT/TLS :8883)]
        D[Dashboard<br/>gráficas + medidores + controles]
        AIO <--> D
    end

    C <-->|WiFi · MQTT| H
    H <-->|MQTT| ED
    EA <-->|MQTT TLS| AIO
```

**¿Por qué un gateway?** La Pico W habla con un broker MQTT liviano (HiveMQ), como pide el enunciado. El gateway agrega lo que un microcontrolador no hace bien:

- guardar el histórico en SQL y llevar el **registro de biológicos** (lotes);
- mantener las credenciales de la nube fuera del dispositivo;
- respetar el límite de Adafruit IO (30 datos por minuto en el plan gratuito);
- llevar la trazabilidad de cada comando.

Es el patrón **edge/fog gateway**. La inteligencia crítica, es decir las reglas de la cadena de frío, se queda **en el borde** (la Pico W): si se cae internet, la nevera sigue protegida.

## 2. Flujo de datos

### 2.1 Telemetría (dispositivo → nube)

```mermaid
sequenceDiagram
    participant T as Timer 2 s / 10 s
    participant P as Pico W (main.py)
    participant H as HiveMQ
    participant G as Gateway
    participant DB as SQLite
    participant A as Adafruit IO

    loop cada 2 s (tick_lectura)
        T->>P: emitir("tick_lectura")
        P->>P: leer sensores → emitir("lectura") → controlador
        opt cambia un actuador o el nivel
            P->>H: /eventos {ts, tipo, detalle}
            P->>H: /estado (retenido)
        end
    end
    loop cada 10 s (tick_publicacion)
        T->>P: emitir("tick_publicacion")
        P->>P: agrega ts = hora NTP (UTC)
        P->>H: /telemetria (JSON)
        H->>G: /telemetria
        G->>DB: INSERT INTO lecturas (timestamp = ts del dispositivo)
        opt pasaron ≥ 20 s desde el último envío a la nube
            G->>A: cf-temperatura, cf-humedad, cf-energia
        end
    end
```

### 2.2 Comando remoto (nube → dispositivo)

```mermaid
sequenceDiagram
    participant U as Usuario (dashboard)
    participant A as Adafruit IO
    participant G as Gateway
    participant DB as SQLite
    participant H as HiveMQ
    participant P as Pico W

    U->>A: toggle "Cerradura bloqueada" = NO (OFF)
    A->>G: Danvart/feeds/cf-cerradura = OFF
    G->>G: ¿es eco de una sincronización? No → es una orden
    G->>DB: INSERT INTO comandos (estado = 'pendiente') → id 7
    G->>H: /comandos {"id":7,"accion":"set","actuador":"cerradura","valor":0} (QoS 1)
    H->>P: /comandos
    P->>P: controlador valida (¿hay excursión? → rechazar)
    P->>H: /eventos {tipo: comando, id: 7, resultado: ejecutado | rechazado}
    P->>H: /estado (retenido)
    H->>G: ack + estado
    G->>DB: UPDATE comandos SET estado = 'ejecutado' WHERE id = 7
    G->>A: sincroniza los toggles con el estado real
```

### 2.3 Programación orientada a eventos en la Pico W

Todo lo que pasa en el dispositivo es un **evento**. Nadie espera con `sleep`: las interrupciones y los temporizadores encolan eventos en el bus y el bucle principal solo los despacha.

```mermaid
flowchart LR
    subgraph Origenes["Orígenes de eventos"]
        I1[IRQ puerta<br/>ambos flancos] --> Q
        I2[IRQ botón ACK<br/>flanco de bajada] --> Q
        T1[Timer periódico 2 s] -->|tick_lectura| Q
        T2[Timer periódico 10 s] -->|tick_publicacion| Q
        T3[Timer 1 disparo 20 s] -->|puerta_excedida| Q
        T4[Timer 1 disparo 10 s] -->|excursion_confirmada| Q
        M[MQTT /comandos] -->|comando| Q
    end
    Q[(Cola del<br/>EventBus)] --> L{{Bucle principal<br/>mqtt.revisar + bus.despachar}}
    L --> CT[controlador]
    CT -->|alerta · excursion · actuador ·<br/>comando_procesado · estado_cambiado| L
    L --> PUB[Publicar MQTT<br/>o guardar en flash]
    L --> LCD[Actualizar LCD]
```

**Ejemplo, la puerta.** Al abrirse, la interrupción emite `irq_puerta`. El controlador marca la ADVERTENCIA (LED amarillo) e **inicia un temporizador de un disparo de 20 s**:
- si la puerta se cierra antes, el temporizador se cancela;
- si vence, emite `puerta_excedida` y se declara la ALARMA (LED rojo y buzzer).

Así, el tiempo se mide sin bloquear el programa.

### 2.4 Almacenamiento local resiliente (store-and-forward)

```mermaid
sequenceDiagram
    participant P as Pico W
    participant F as Flash (pendientes.jsonl)
    participant H as HiveMQ
    participant G as Gateway

    Note over P,H: Internet caído (interruptor de prueba o falla real)
    P->>P: publicar() falla
    P->>F: append {"t":"telemetria","d":{ts, temperatura...}}
    P->>F: append {"t":"eventos","d":{ts, tipo:"excursion"...}}
    Note over P: LCD muestra M001, M002...
    Note over P,H: Internet vuelve
    P->>H: reconecta (MQTT + Last Will)
    loop cada 2 s, lotes de 10
        P->>F: leer los más antiguos
        P->>H: publicar con "diferido": true (ts original)
        P->>F: reescritura ATÓMICA (archivo .tmp + rename)
    end
    H->>G: mensajes diferidos
    G->>G: timestamp = ts original · recibido_en = ahora
```

- Cada mensaje conserva su **marca de tiempo original**, generada por el RTC sincronizado por NTP. Por eso el histórico queda en el orden real de los hechos aunque los datos lleguen tarde.
- La reescritura del archivo es **atómica**: se escribe un temporal y se renombra. Un corte de luz deja el archivo viejo o el nuevo completo, nunca uno a medias.
- El archivo está en flash: **sobrevive a un reinicio** de la Pico W. Tiene un límite de 300 mensajes; si se llena, se descartan los más antiguos.

## 3. Modelo de datos

```mermaid
erDiagram
    DISPOSITIVOS ||--o{ LECTURAS : registra
    DISPOSITIVOS ||--o{ EVENTOS : genera
    DISPOSITIVOS ||--o{ COMANDOS : recibe
    DISPOSITIVOS ||--o{ EXCURSIONES : sufre
    DISPOSITIVOS ||--o{ LOTES : almacena
    EXCURSIONES ||--o{ LOTES : "pone en revisión"

    DISPOSITIVOS {
        text id PK
        text ultimo_estado "JSON"
        text conexion "online/offline"
        text visto_en
    }
    LECTURAS {
        int id PK
        text dispositivo_id FK
        real temperatura
        real humedad
        real energia
        int puerta_abierta
        int diferido "1 = venía de la flash"
        text timestamp "hora NTP del dispositivo"
        text recibido_en "hora de llegada"
    }
    EVENTOS {
        int id PK
        text tipo "alerta/excursion/puerta/..."
        text detalle "JSON"
        int diferido
        text timestamp
    }
    COMANDOS {
        int id PK
        text origen "adafruit/cli"
        text accion
        text parametro
        text valor
        text estado "pendiente/ejecutado/rechazado"
        text motivo
    }
    EXCURSIONES {
        int id PK
        text limite "max/min"
        real temp_inicio
        real temp_extrema
        text inicio
        text fin
        int duracion_s
        int lotes_afectados
    }
    LOTES {
        text codigo PK
        text producto
        int cantidad
        text vencimiento
        text estado "apto/en_revision/descartado"
        int excursion_id FK
    }
```

**Dos marcas de tiempo por registro:**
- `timestamp` es cuándo **ocurrió**, según el reloj NTP de la Pico W.
- `recibido_en` es cuándo **llegó** al gateway.

Si una lectura estuvo guardada en la flash, la diferencia entre ambas muestra cuánto duró el corte de internet (consulta 11 de `sql/consultas.sql`).

**Transacciones:** abrir una excursión y poner en revisión los lotes de esa nevera ocurre en **una sola transacción** (`BaseDatos.abrir_excursion`). O se guardan las dos cosas o ninguna.

## 4. Tópicos MQTT y QoS

| Tópico | Publica | QoS | Retenido | Motivo |
|---|---|---|---|---|
| `…/telemetria` | Pico W | 0 | No | Llega una nueva cada 10 s |
| `…/estado` | Pico W | 0 | **Sí** | Quien se conecte tarde recibe el estado actual al instante |
| `…/eventos` | Pico W | 0 | No | Si no hay conexión, se guardan en la flash y se reenvían |
| `…/conexion` | Pico W y broker (LWT) | 1 | **Sí** | `offline` automático si la Pico W desaparece |
| `…/comandos` | Gateway | 1 | No | Una orden no se puede perder |

Tópico base: `ds8/cadenafrio/cf-ds8-zcmr`. El gateway se suscribe a `ds8/cadenafrio/cf-ds8-zcmr/#`.

## 5. Decisiones de diseño

| Decisión | Razón |
|---|---|
| Reglas de la cadena de frío **en el dispositivo** | Si se cae internet o el gateway, la nevera sigue protegida |
| Marca de tiempo **en el dispositivo** (NTP) | El histórico refleja el instante real aunque el dato llegue tarde |
| NTP con **respaldo por HTTP** | Algunas redes (como el simulador) bloquean UDP. El encabezado `Date` de un servidor web llega por TCP |
| **Store-and-forward** en flash | Requisito regulatorio: no se puede perder ningún registro de temperatura |
| Temporizador de **tolerancia** antes de la excursión | Una lectura aislada (ruido, puerta abierta un segundo) no debe disparar la alarma |
| **Cuarentena** (cerradura bloqueada) al haber excursión | Nadie debe retirar vacunas posiblemente dañadas hasta que se revisen |
| Interrupciones en modo *soft* que solo encolan eventos | La interrupción debe ser rapidísima; el trabajo pesado se hace en el bucle principal |
| Controlador **sin acceso directo al GPIO** | Se puede probar en una PC con objetos simulados (`herramientas/simulador_dispositivo.py`) |
| `umqtt_simple.py` incluido en el proyecto | El firmware de la Pico W en Wokwi no trae `umqtt`; es la librería oficial de micropython-lib (MIT) |
