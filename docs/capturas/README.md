# Capturas

| Archivo | Qué muestra |
|---|---|
| `01_circuito_wokwi.png` | Circuito completo en Wokwi funcionando en estado **NORMAL**: LED verde y LCD `5.0C 55% AUTO / NORMAL -B- 20:10` (B = cerradura bloqueada). La consola muestra la conexión WiFi, la hora sincronizada por NTP y la conexión MQTT |
| `02_excursion_alarma.png` | **Excursión de temperatura** con el DHT22 a 12 °C: tras los 10 s de tolerancia, LED rojo, buzzer sonando, compresor encendido (relé) y LCD `ALARMA CB-` |
| `03_puerta_abierta_alarma.png` | **Puerta abierta más de 20 s**: el temporizador de un disparo venció y se declara la alarma |
| `04_sin_internet_memoria_local.png` | **Corte de internet** (interruptor de prueba): el LCD muestra `M003`, que son 3 mensajes guardados en la memoria flash |
| `05_reconexion_reenvio.png` | **Reconexión**: "4 mensajes reenviados, quedan 0". El LCD vuelve a mostrar la hora |
| `06_gateway_ejecucion.png` | Gateway recibiendo lecturas, eventos y comandos (incluidas las lecturas DIFERIDAS) |
| `07_consultas_sqlite.png` | Consultas de históricos: resumen con % en rango, excursiones y lotes en revisión |
| `08_dashboard_adafruit.png` | Dashboard de Adafruit IO en vivo |
