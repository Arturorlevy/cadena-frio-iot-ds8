"""
controlador.py - Lógica de control de la cadena de frío.

Reacciona a eventos (lecturas, puerta, temporizadores, botón, comandos) y
decide qué hacer con los actuadores. No toca GPIO directamente: recibe los
actuadores y temporizadores ya creados, así que también funciona en una PC
con objetos simulados (ver herramientas/simulador_dispositivo.py).

Reglas principales (vacunas y biológicos: rango seguro +2 °C a +8 °C)
------------------------------------------------------------------------
* Compresor (modo AUTO): enciende a >= 6 °C y apaga a <= 4 °C (histéresis).
  Si hay corte de energía, el compresor no puede funcionar.
* Excursión de temperatura: si la temperatura sale del rango 2-8 °C se
  inicia un temporizador de tolerancia (10 s). Si al vencer sigue fuera,
  se declara EXCURSIÓN: alarma, y la cerradura se bloquea (el lote queda
  en cuarentena hasta que alguien lo revise).
* Puerta: al abrirse (interrupción) se arranca un temporizador de 20 s. Si
  vence con la puerta aún abierta -> alarma.
* Energía: por debajo del 20 % se considera corte eléctrico -> alarma.

Niveles de estado (LED RGB): NORMAL (verde), ADVERTENCIA (amarillo),
ALARMA (rojo + buzzer). El botón físico o el comando "silenciar" apagan
el buzzer (alarma reconocida) sin ocultar la alarma.
"""

MODO_AUTO = "auto"
MODO_MANUAL = "manual"

NORMAL = "NORMAL"
ADVERTENCIA = "ADVERTENCIA"
ALARMA = "ALARMA"
COLOR_NIVEL = {NORMAL: "verde", ADVERTENCIA: "amarillo", ALARMA: "rojo"}

# Actuadores que se pueden mover con el comando "set"
ACTUADORES_CONTROLABLES = ("compresor", "cerradura")


class ControladorCadenaFrio:
    def __init__(self, bus, actuadores, umbrales, retardos):
        """
        bus        : EventBus para emitir cambios, alertas y acks.
        actuadores : dict con 'compresor', 'cerradura', 'led', 'buzzer'.
        retardos   : dict con 'puerta' y 'excursion' (objetos Retardo con
                     iniciar(segundos), cancelar() y el atributo .activo).
        """
        self.bus = bus
        self.act = actuadores
        self.umbrales = dict(umbrales)
        self.retardos = retardos

        self.modo = MODO_AUTO
        self.ultima_lectura = None
        self.puerta_abierta = False
        self.puerta_excedida = False
        self.energia_baja = False
        self.excursion = False
        self._extremo = None          # temperatura más alejada durante la excursión
        self.nivel = None
        self.motivos = []
        self._alarmas = []
        self.silenciada = False

    # ------------------------------------------------------------------
    # Manejadores de eventos
    # ------------------------------------------------------------------
    def on_lectura(self, d):
        """Evento 'lectura' (cada 2 s): energía, excursión, compresor y estado."""
        self.ultima_lectura = d
        u = self.umbrales
        t = d["temperatura"]

        # Energía
        baja = d["energia"] < u["energia_min"]
        if baja != self.energia_baja:
            self.energia_baja = baja
            self.bus.emitir("energia", {"corte": baja, "energia": d["energia"]})

        # Excursión de temperatura (con temporizador de tolerancia)
        if self._fuera_de_rango(t):
            if self.excursion:
                if abs(t - self._centro()) > abs(self._extremo - self._centro()):
                    self._extremo = t
            elif not self.retardos["excursion"].activo:
                self.retardos["excursion"].iniciar(u["tolerancia_s"])
        else:
            self.retardos["excursion"].cancelar()
            if self.excursion:
                self._terminar_excursion(t)

        # Compresor
        if self.modo == MODO_AUTO:
            self._regla_compresor(t)
        elif self.energia_baja:
            self._establecer("compresor", False, "sin energia")

        self._evaluar()

    def on_puerta(self, abierta):
        """Evento 'puerta' (nace en la interrupción del sensor magnético)."""
        self.puerta_abierta = abierta
        self.bus.emitir("puerta_cambiada", {"abierta": abierta})
        if abierta:
            self.retardos["puerta"].iniciar(self.umbrales["puerta_max_s"])
        else:
            self.retardos["puerta"].cancelar()
            self.puerta_excedida = False
        self._evaluar()

    def on_puerta_excedida(self, _datos=None):
        """Evento del temporizador: la puerta lleva demasiado tiempo abierta."""
        if self.puerta_abierta:
            self.puerta_excedida = True
            self.bus.emitir("puerta_cambiada", {
                "abierta": True, "excedida": True,
                "segundos": self.umbrales["puerta_max_s"]})
            self._evaluar()

    def on_excursion_confirmada(self, _datos=None):
        """Evento del temporizador: la temperatura siguió fuera de rango."""
        d = self.ultima_lectura
        if self.excursion or d is None or not self._fuera_de_rango(d["temperatura"]):
            return
        t = d["temperatura"]
        self.retardos["excursion"].cancelar()
        self.excursion = True
        self._extremo = t
        self.bus.emitir("excursion", {
            "fase": "inicio", "temperatura": t,
            "limite": "max" if t > self.umbrales["temp_max"] else "min",
            "rango": [self.umbrales["temp_min"], self.umbrales["temp_max"]]})
        # Cuarentena: se bloquea la puerta para que nadie retire el producto
        self._establecer("cerradura", True, "cuarentena")
        self._evaluar()

    def on_boton(self, _datos=None):
        """Evento 'boton' (interrupción): reconocer/silenciar la alarma."""
        self.silenciar("boton")

    def on_comando(self, cmd):
        """Evento 'comando': valida y ejecuta una orden remota y emite el ack."""
        ok, motivo = self._ejecutar_comando(cmd)
        self.bus.emitir("comando_procesado", {
            "id": cmd.get("id"),
            "accion": cmd.get("accion"),
            "resultado": "ejecutado" if ok else "rechazado",
            "motivo": motivo,
        })
        self.bus.emitir("estado_cambiado", self.estado())

    # ------------------------------------------------------------------
    # Operaciones
    # ------------------------------------------------------------------
    def silenciar(self, origen):
        if self.nivel != ALARMA or self.silenciada:
            return False
        self.silenciada = True
        self.act["buzzer"].establecer(False)
        self.bus.emitir("alarma_reconocida", {"origen": origen, "motivos": self.motivos})
        self.bus.emitir("estado_cambiado", self.estado())
        return True

    def cambiar_modo(self, modo, origen):
        if modo == self.modo:
            return
        self.modo = modo
        self.bus.emitir("modo_cambiado", {"modo": modo, "origen": origen})
        if modo == MODO_AUTO and self.ultima_lectura:
            self._regla_compresor(self.ultima_lectura["temperatura"])
        self.bus.emitir("estado_cambiado", self.estado())

    def estado(self):
        """Fotografía del estado actual (se publica en el tópico 'estado')."""
        return {
            "modo": self.modo,
            "nivel": self.nivel,
            "motivos": list(self.motivos),
            "compresor": self.act["compresor"].estado,
            "cerradura": self.act["cerradura"].estado,   # True = bloqueada
            "puerta_abierta": self.puerta_abierta,
            "excursion": self.excursion,
            "silenciada": self.silenciada,
            "umbrales": dict(self.umbrales),
        }

    # ------------------------------------------------------------------
    # Lógica interna
    # ------------------------------------------------------------------
    def _fuera_de_rango(self, t):
        return t < self.umbrales["temp_min"] or t > self.umbrales["temp_max"]

    def _centro(self):
        return (self.umbrales["temp_min"] + self.umbrales["temp_max"]) / 2

    def _terminar_excursion(self, t):
        self.excursion = False
        self.bus.emitir("excursion", {"fase": "fin", "temperatura": t,
                                      "extremo": self._extremo})
        self._extremo = None

    def _regla_compresor(self, t):
        """Control on/off con histéresis entre compresor_on y compresor_off."""
        u = self.umbrales
        encendido = self.act["compresor"].estado
        if self.energia_baja:
            encendido = False            # sin energía el compresor no arranca
        elif t >= u["compresor_on"]:
            encendido = True
        elif t <= u["compresor_off"]:
            encendido = False
        # entre ambos umbrales se mantiene el estado anterior (histéresis)
        self._establecer("compresor", encendido, "auto")

    def _establecer(self, nombre, valor, origen):
        """Cambia un actuador solo si su estado es distinto, y lo notifica."""
        actuador = self.act[nombre]
        if actuador.estado == bool(valor):
            return
        actuador.establecer(bool(valor))
        self.bus.emitir("actuador_cambiado", {
            "actuador": nombre, "valor": bool(valor), "origen": origen})
        self.bus.emitir("estado_cambiado", self.estado())

    def _evaluar(self):
        """Calcula el nivel (NORMAL/ADVERTENCIA/ALARMA) y actualiza LED y buzzer."""
        alarmas, advertencias = [], []
        if self.excursion:
            alarmas.append("excursion de temperatura")
        if self.puerta_excedida:
            alarmas.append("puerta abierta demasiado tiempo")
        if self.energia_baja:
            alarmas.append("corte de energia")
        if self.retardos["excursion"].activo:
            advertencias.append("temperatura fuera de rango")
        if self.puerta_abierta and not self.puerta_excedida:
            advertencias.append("puerta abierta")
        d = self.ultima_lectura
        if d and d["humedad"] > self.umbrales["humedad_max"]:
            advertencias.append("humedad alta")

        nivel = ALARMA if alarmas else (ADVERTENCIA if advertencias else NORMAL)
        motivos = alarmas or advertencias

        # Una alarma NUEVA vuelve a sonar aunque la anterior se hubiera silenciado
        if any(a not in self._alarmas for a in alarmas) or nivel != ALARMA:
            self.silenciada = False
        self._alarmas = alarmas

        self.act["led"].establecer(COLOR_NIVEL[nivel])
        self.act["buzzer"].establecer(nivel == ALARMA and not self.silenciada)

        if nivel != self.nivel or motivos != self.motivos:
            anterior = self.nivel
            self.nivel = nivel
            self.motivos = motivos
            self.bus.emitir("alerta", {"nivel": nivel, "motivos": motivos,
                                       "anterior": anterior})
            self.bus.emitir("estado_cambiado", self.estado())

    def _ejecutar_comando(self, cmd):
        """Devuelve (ok, motivo)."""
        accion = cmd.get("accion")

        if accion == "modo":
            valor = str(cmd.get("valor", "")).lower()
            if valor not in (MODO_AUTO, MODO_MANUAL):
                return False, "modo invalido: {}".format(valor)
            self.cambiar_modo(valor, origen="remoto")
            return True, ""

        if accion == "set":
            nombre = cmd.get("actuador")
            if nombre not in ACTUADORES_CONTROLABLES:
                return False, "actuador desconocido: {}".format(nombre)
            valor = bool(cmd.get("valor"))
            if nombre == "compresor":
                if self.modo != MODO_MANUAL:
                    return False, "el sistema esta en AUTO; cambie a MANUAL"
                if valor and self.energia_baja:
                    return False, "no hay energia para el compresor"
            if nombre == "cerradura" and not valor and self.excursion:
                return False, "lote en cuarentena por excursion"
            self._establecer(nombre, valor, "remoto")
            return True, ""

        if accion == "umbral":
            parametro = cmd.get("parametro")
            if parametro not in self.umbrales:
                return False, "umbral desconocido: {}".format(parametro)
            try:
                self.umbrales[parametro] = float(cmd.get("valor"))
            except (TypeError, ValueError):
                return False, "valor de umbral invalido"
            if self.ultima_lectura:
                self.on_lectura(self.ultima_lectura)
            return True, ""

        if accion == "silenciar":
            if self.silenciar("remoto"):
                return True, ""
            return False, "no hay alarma sonando"

        if accion == "estado":
            return True, ""  # solo pide que se republique el estado

        return False, "accion desconocida: {}".format(accion)
