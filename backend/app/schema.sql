PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- Campanias. Siempre hay a lo mas una ORIGEN activa y una ACTUAL activa.
CREATE TABLE IF NOT EXISTS campania (
    id          INTEGER PRIMARY KEY,
    nombre      TEXT    NOT NULL,
    rol         TEXT    NOT NULL CHECK (rol IN ('ORIGEN', 'ACTUAL')),
    activa      INTEGER NOT NULL DEFAULT 1,
    total_rutas INTEGER NOT NULL DEFAULT 0,
    creada_en   TEXT    NOT NULL,
    creada_por  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_campania_activa ON campania (rol, activa);

-- Cada archivo Excel procesado.
CREATE TABLE IF NOT EXISTS carga (
    id              INTEGER PRIMARY KEY,
    campania_id     INTEGER NOT NULL REFERENCES campania (id) ON DELETE CASCADE,
    ruta            INTEGER,          -- NULL cuando es la carga de la campania de origen
    archivo         TEXT    NOT NULL,
    hash_archivo    TEXT    NOT NULL,
    usuario         TEXT    NOT NULL,
    cargada_en      TEXT    NOT NULL,
    filas           INTEGER NOT NULL,
    filas_ignoradas INTEGER NOT NULL DEFAULT 0,
    advertencias    TEXT    NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS ix_carga_campania ON carga (campania_id, ruta);

-- Renglones tal como venian en el archivo (sin deduplicar): la deduplicacion
-- se aplica al calcular, asi no se pierde evidencia de pago ni trazabilidad.
CREATE TABLE IF NOT EXISTS cuenta_registro (
    id          INTEGER PRIMARY KEY,
    campania_id INTEGER NOT NULL REFERENCES campania (id) ON DELETE CASCADE,
    carga_id    INTEGER NOT NULL REFERENCES carga (id) ON DELETE CASCADE,
    ruta        INTEGER NOT NULL,
    division    TEXT    NOT NULL DEFAULT '',
    zona        INTEGER,
    nodama      TEXT    NOT NULL,
    periodo     TEXT    NOT NULL DEFAULT '',
    saldo       REAL    NOT NULL DEFAULT 0,
    morosidad   TEXT    NOT NULL DEFAULT '',
    pago        REAL    NOT NULL DEFAULT 0,
    fila        INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_registro_campania      ON cuenta_registro (campania_id);
CREATE INDEX IF NOT EXISTS ix_registro_campania_ruta ON cuenta_registro (campania_id, ruta);
CREATE INDEX IF NOT EXISTS ix_registro_nodama        ON cuenta_registro (campania_id, nodama);

-- Rutas de la campania actual que ya cerraron.
CREATE TABLE IF NOT EXISTS ruta_cerrada (
    campania_id INTEGER NOT NULL REFERENCES campania (id) ON DELETE CASCADE,
    ruta        INTEGER NOT NULL,
    carga_id    INTEGER NOT NULL REFERENCES carga (id) ON DELETE CASCADE,
    cerrada_en  TEXT    NOT NULL,
    usuario     TEXT    NOT NULL,
    PRIMARY KEY (campania_id, ruta)
);

CREATE TABLE IF NOT EXISTS usuario (
    id           INTEGER PRIMARY KEY,
    usuario      TEXT    NOT NULL UNIQUE,
    nombre       TEXT    NOT NULL DEFAULT '',
    hash_pwd     TEXT    NOT NULL,
    rol          TEXT    NOT NULL CHECK (rol IN ('ADMIN', 'OPERADOR', 'CONSULTA')),
    activo       INTEGER NOT NULL DEFAULT 1,
    creado_en    TEXT    NOT NULL,
    ultimo_acceso TEXT
);

-- Bitacora de auditoria: quien subio que archivo, de que ruta y cuando.
CREATE TABLE IF NOT EXISTS auditoria (
    id      INTEGER PRIMARY KEY,
    ts      TEXT NOT NULL,
    usuario TEXT NOT NULL,
    accion  TEXT NOT NULL,
    detalle TEXT NOT NULL DEFAULT '',
    ip      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_auditoria_ts ON auditoria (ts DESC);
