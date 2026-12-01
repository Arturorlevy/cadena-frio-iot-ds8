"""
reloj.py - Hora "atómica" del dispositivo (NTP, con respaldo por HTTP).

Los servidores de hora de internet se sincronizan con relojes atómicos.
Al conectarse, la Pico W ajusta su reloj interno (RTC) a la hora UTC
exacta. Desde ese momento CADA lectura y CADA evento lleva una marca de
tiempo generada en el propio dispositivo, en el instante real en que
ocurrió, aunque el mensaje se envíe minutos después (por ejemplo, si
estuvo guardado en la memoria local durante una caída de internet).

Dos métodos, en orden:
  1. NTP (UDP, puerto 123) con pool.ntp.org: el estándar.
  2. Respaldo HTTP (TCP, puerto 80): el encabezado "Date" de la respuesta
     de un servidor web (que a su vez está sincronizado por NTP). Se usa
     cuando la red bloquea UDP, como ocurre en el simulador Wokwi.

Formato de las marcas: ISO-8601 en UTC, por ejemplo "2026-11-30T21:05:09Z".
"""

import socket
import time

from machine import RTC

try:
    import ntptime
except ImportError:
    ntptime = None

sincronizado = False
metodo = None

_MESES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def sincronizar(servidor_ntp, servidor_http="google.com"):
    """Ajusta el RTC a la hora UTC. Devuelve True si lo logra (no lanza errores)."""
    global sincronizado, metodo
    if ntptime is not None:
        try:
            ntptime.host = servidor_ntp
            ntptime.timeout = 2
            ntptime.settime()
            sincronizado, metodo = True, "NTP"
        except Exception as e:
            print("[reloj] NTP no disponible ({}); probando HTTP".format(e))
    if not sincronizado:
        try:
            _desde_http(servidor_http)
            sincronizado, metodo = True, "HTTP"
        except Exception as e:
            print("[reloj] no se pudo obtener la hora:", e)
    if sincronizado:
        print("[reloj] hora sincronizada por {}: {}".format(metodo, marca_tiempo()))
    return sincronizado


def _desde_http(servidor):
    """Lee el encabezado 'Date: Mon, 30 Nov 2026 21:05:09 GMT' y ajusta el RTC."""
    s = socket.socket()
    s.settimeout(5)
    try:
        s.connect(socket.getaddrinfo(servidor, 80)[0][-1])
        s.send(b"HEAD / HTTP/1.0\r\nHost: " + servidor.encode() + b"\r\n\r\n")
        cabecera = s.recv(1024).decode()
    finally:
        s.close()
    for linea in cabecera.split("\r\n"):
        if linea.lower().startswith("date:"):
            # ['Date:', 'Mon,', '30', 'Nov', '2026', '21:05:09', 'GMT']
            p = linea.split()
            dia, mes, anio = int(p[2]), _MESES.index(p[3]) + 1, int(p[4])
            hh, mm, ss = [int(x) for x in p[5].split(":")]
            # RTC.datetime: (año, mes, día, día_semana, hora, min, seg, subseg)
            RTC().datetime((anio, mes, dia, 0, hh, mm, ss, 0))
            return
    raise ValueError("respuesta sin encabezado Date")


def marca_tiempo():
    """Marca de tiempo UTC del instante actual, o None si aún no hay hora."""
    if not sincronizado:
        return None
    a, m, d, hh, mm, ss = time.gmtime()[:6]
    return "{:04d}-{:02d}-{:02d}T{:02d}:{:02d}:{:02d}Z".format(a, m, d, hh, mm, ss)


def hora_local(zona_h):
    """Hora local "HH:MM" para el LCD, o "--:--" si aún no hay hora."""
    if not sincronizado:
        return "--:--"
    hh, mm = time.gmtime(time.time() + zona_h * 3600)[3:5]
    return "{:02d}:{:02d}".format(hh, mm)
