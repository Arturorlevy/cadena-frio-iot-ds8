-- ===========================================================================
-- schema.sql - Base de datos de la Cadena de Frío Farmacéutica (SQLite)
-- El gateway lo ejecuta automáticamente al iniciar (CREATE ... IF NOT EXISTS).
--
-- Marcas de tiempo (hora local, formato 'YYYY-MM-DD HH:MM:SS'):
--   timestamp   -> instante en que OCURRIÓ, medido por el reloj NTP de la
--                  Pico W (si el dispositivo aún no tenía hora, se usa la
--                  hora de recepción y origen_hora = 'gateway').
--   recibido_en -> instante en que llegó al gateway. Si el mensaje estuvo
--                  guardado en la memoria local (diferido = 1), la diferencia
--                  entre ambos muestra cuánto tiempo estuvo sin conexión.
-- ===========================================================================

PRAGMA foreign_keys = ON;

-- Neveras / dispositivos conocidos (se registran solos con su primer mensaje)
CREATE TABLE IF NOT EXISTS dispositivos (
    id            TEXT PRIMARY KEY,
    descripcion   TEXT,
    ultimo_estado TEXT,              -- JSON del último estado reportado
    conexion      TEXT,              -- 'online' / 'offline'
    visto_en      TEXT,
    creado_en     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);

-- Lecturas de sensores con marca de tiempo
CREATE TABLE IF NOT EXISTS lecturas (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo_id TEXT    NOT NULL REFERENCES dispositivos(id),
    temperatura    REAL,             -- °C dentro de la nevera
    humedad        REAL,             -- % humedad relativa
    energia        REAL,             -- % voltaje de la red eléctrica
    puerta_abierta INTEGER,          -- 0 / 1
    uptime_ms      INTEGER,          -- tiempo encendido de la Pico W
    diferido       INTEGER NOT NULL DEFAULT 0,  -- 1 = venía de la memoria local
    origen_hora    TEXT    NOT NULL DEFAULT 'dispositivo'
                   CHECK (origen_hora IN ('dispositivo', 'gateway')),
    timestamp      TEXT    NOT NULL,
    recibido_en    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_lecturas_disp_ts ON lecturas(dispositivo_id, timestamp);

-- Eventos reportados por el dispositivo:
--   alerta, excursion, puerta, energia, actuador, modo, comando (ack),
--   alarma_reconocida, red, conexion, error
CREATE TABLE IF NOT EXISTS eventos (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo_id TEXT    NOT NULL REFERENCES dispositivos(id),
    tipo           TEXT    NOT NULL,
    detalle        TEXT,             -- JSON con los datos del evento
    diferido       INTEGER NOT NULL DEFAULT 0,
    timestamp      TEXT    NOT NULL,
    recibido_en    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_eventos_tipo_ts ON eventos(tipo, timestamp);

-- Comandos enviados al dispositivo y su resultado (ack)
CREATE TABLE IF NOT EXISTS comandos (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo_id TEXT    NOT NULL REFERENCES dispositivos(id),
    origen         TEXT    NOT NULL,  -- 'adafruit', 'cli'
    accion         TEXT    NOT NULL,  -- 'set', 'modo', 'umbral', 'silenciar', 'estado'
    parametro      TEXT,              -- actuador o umbral afectado
    valor          TEXT,
    estado         TEXT    NOT NULL DEFAULT 'pendiente'
                   CHECK (estado IN ('pendiente', 'ejecutado', 'rechazado')),
    motivo         TEXT,              -- razón de rechazo, si aplica
    creado_en      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')),
    resuelto_en    TEXT
);
CREATE INDEX IF NOT EXISTS idx_comandos_estado ON comandos(estado, creado_en);

-- Excursiones de temperatura (salidas del rango +2 / +8 °C)
CREATE TABLE IF NOT EXISTS excursiones (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo_id   TEXT    NOT NULL REFERENCES dispositivos(id),
    limite           TEXT    CHECK (limite IN ('max', 'min')),  -- se pasó por arriba o por abajo
    temp_inicio      REAL,
    temp_extrema     REAL,            -- temperatura más alejada del rango
    inicio           TEXT    NOT NULL,
    fin              TEXT,            -- NULL = excursión en curso
    duracion_s       INTEGER,
    lotes_afectados  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_excursiones_inicio ON excursiones(dispositivo_id, inicio);

-- Registro de biológicos: lotes almacenados en cada nevera
CREATE TABLE IF NOT EXISTS lotes (
    codigo          TEXT PRIMARY KEY,           -- código del lote, p. ej. 'VPH-2611'
    producto        TEXT NOT NULL,              -- nombre de la vacuna o biológico
    cantidad        INTEGER NOT NULL CHECK (cantidad >= 0),  -- dosis / viales
    vencimiento     TEXT NOT NULL,              -- 'YYYY-MM-DD'
    dispositivo_id  TEXT NOT NULL REFERENCES dispositivos(id),
    estado          TEXT NOT NULL DEFAULT 'apto'
                    CHECK (estado IN ('apto', 'en_revision', 'descartado')),
    excursion_id    INTEGER REFERENCES excursiones(id),  -- excursión que lo puso en revisión
    nota            TEXT,
    ingresado_en    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')),
    actualizado_en  TEXT
);
CREATE INDEX IF NOT EXISTS idx_lotes_estado ON lotes(dispositivo_id, estado);
