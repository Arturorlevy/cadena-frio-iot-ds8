# Configuración de la plataforma Cloud — Adafruit IO

## 1. Cuenta y clave

1. Cree una cuenta gratuita en <https://io.adafruit.com>.
2. Haga clic en el ícono de **llave (My Key)** arriba a la derecha.
3. Copie el **Username** y la **Active Key** en el archivo `.env`:

   ```
   AIO_USERNAME=su_usuario
   AIO_KEY=aio_xxxxxxxxxxxxxxxxxxxx
   ```

> ⚠️ La clave **no** se sube a GitHub (`.env` está en `.gitignore`). Si se filtra, se regenera desde la misma ventana.

## 2. Creación automática (recomendado)

Con `.env` configurado, este comando crea los 10 feeds y el dashboard "Cadena de Frío IoT" con todos sus bloques, usando la API REST de Adafruit IO:

```bash
python herramientas/configurar_adafruit.py
```

Además, deja el dashboard **público** (solo lectura para visitantes) y con fondo claro. Las secciones 3 y 4 describen lo que crea, por si prefieren hacerlo a mano.

## 3. Feeds

Un *feed* es un canal de datos. El plan gratuito permite **10 feeds** y **30 datos por minuto**, y este proyecto usa exactamente 10.

| Feed (clave) | Tipo | Lo escribe | Uso en el dashboard |
|---|---|---|---|
| `cf-temperatura` | telemetría | gateway (cada 20 s) | Gráfica de línea y medidor |
| `cf-humedad` | telemetría | gateway (cada 20 s) | Gráfica de línea |
| `cf-energia` | telemetría | gateway (cada 20 s) | Gráfica y medidor |
| `cf-puerta` | estado | gateway (al cambiar) | Indicador: rojo = abierta |
| `cf-nivel` | estado | gateway (al cambiar) | Texto: NORMAL / ADVERTENCIA / ALARMA |
| `cf-compresor` | control | usuario ↔ gateway | Toggle ON/OFF |
| `cf-cerradura` | control | usuario ↔ gateway | Toggle "Cerradura bloqueada" SI/NO |
| `cf-modo` | control | usuario ↔ gateway | Toggle AUTO/MANUAL |
| `cf-temp-max` | control | usuario ↔ gateway | Slider de 4 a 12 °C |
| `cf-alertas` | texto | gateway | Bitácora (*stream*) de alertas, excursiones y comandos rechazados |

## 4. Dashboard

**Dashboards → New Dashboard** → nombre "Cadena de Frío IoT". Luego, en el ícono ⚙️ → **Create New Block**:

| Bloque | Feed | Configuración |
|---|---|---|
| **Line Chart** "Temperatura de la nevera" | `cf-temperatura` | Historial de 1 hora, eje Y de -2 a 16 |
| **Line Chart** "Humedad y energía" | `cf-humedad`, `cf-energia` | Historial de 1 hora |
| **Gauge** "Temperatura" | `cf-temperatura` | Mín -5, máx 15. Advertencias en 2 y 8 |
| **Gauge** "Energía" | `cf-energia` | Mín 0, máx 100. Advertencia en 20 |
| **Text** "Estado" | `cf-nivel` | Tamaño de letra grande |
| **Indicator** "Puerta abierta" | `cf-puerta` | Rojo si = 1, verde si no |
| **Toggle** "Modo" | `cf-modo` | On: `AUTO` · Off: `MANUAL` |
| **Toggle** "Compresor" | `cf-compresor` | On: `ON` · Off: `OFF` |
| **Toggle** "Cerradura bloqueada" | `cf-cerradura` | Texto On: `SI` (valor ON) · Texto Off: `NO` (valor OFF) |
| **Slider** "Temp. máxima permitida" | `cf-temp-max` | Mín 4, máx 12, paso 0.5 |
| **Stream** "Alertas" | `cf-alertas` | Con hora |

## 5. Cómo funciona la conexión

- **Protocolo:** MQTT sobre TLS en `io.adafruit.com:8883`. El usuario es `AIO_USERNAME` y la contraseña es `AIO_KEY`.
- **Tópicos:** `<usuario>/feeds/<feed>`. Ejemplo: `Danvart/feeds/cf-temperatura`.
- **Límite de tasa:**
  - los 3 sensores se envían cada `AIO_INTERVALO_S` = 20 s, o sea 9 datos por minuto;
  - los feeds de estado solo se actualizan **cuando cambian**;
  - las lecturas **diferidas** (las que vienen de la memoria local) van solo a la BD, no a la nube.

  Si se excede el límite, Adafruit avisa por `<usuario>/throttle` y el gateway lo muestra en el log.
- **Sincronización:** cuando la Pico W cambia algo por su cuenta (el compresor en AUTO, o la cerradura por una excursión), el gateway actualiza el toggle para que el dashboard muestre el estado real. Esos ecos se ignoran para no confundirlos con órdenes del usuario.
- **Red:** si la red bloquea los puertos 1883 y 8883 (como la WiFi de la universidad), conecte la PC al hotspot del celular.

## 6. Prueba rápida

1. Inicie Wokwi (o el simulador) y luego `python -m gateway`.
2. En el log debe aparecer `Conectado a Adafruit IO`, y a los ~20 s se mueven los medidores.
3. Ponga **Modo** en `MANUAL` y encienda el **Compresor**: el relé de Wokwi conmuta.
4. Vuelva a `AUTO` e intente apagar el compresor. Se rechaza: aparece "Comando rechazado…" en Alertas y el toggle vuelve solo a su estado real.
5. Suba el DHT22 a 12 °C: a los 10 s el Estado pasa a ALARMA, "Cerradura bloqueada" pasa a SI y en Alertas aparece "EXCURSION #1… lote(s) en revision".
6. `python -m gateway.consultas comandos` y `python -m gateway.consultas excursiones` muestran todo registrado en SQLite.
