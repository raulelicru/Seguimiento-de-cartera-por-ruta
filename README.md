# Seguimiento de cartera por ruta

Aplicación web para el análisis de movimiento de cartera **ruta por ruta** (disponible el mismo día
que cierra cada ruta) y de **campaña completa** (se desbloquea cuando cierran todas las rutas).

Implementa la especificación técnica v2 del equipo de cobranza: reglas de estatus, tratamiento
especial de Mora 3, validaciones de cuadre, exportación a Excel, tablero compartido y bitácora de
auditoría.

---

## 1. Puesta en marcha

Requisitos: Python 3.11 o superior.

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # pegar en APP_SECRET_KEY
# definir también APP_ADMIN_PASSWORD (contraseña del primer administrador)

./run.sh            # crea el entorno virtual, instala dependencias y levanta el servidor
```

La app queda en `http://127.0.0.1:8000`. Al primer arranque se crea el usuario administrador
indicado en `.env`; si no se define `APP_ADMIN_PASSWORD`, se genera una contraseña temporal que se
imprime en el log del servicio.

### Datos de prueba

```bash
python3 tools/generar_datos_demo.py --salida datos_demo
```

Genera `campania_origen.xlsx` (10 rutas) y `ruta_1.xlsx … ruta_10.xlsx` con las variaciones reales
de los archivos: alias `Dama`, columna extra `Campaña`, fila final vacía y cuentas duplicadas.

### Flujo de uso

1. **Configuración → Campaña de origen**: subir el archivo completo de la campaña ya cerrada. De ahí
   se detecta cuántas rutas deben cerrar.
2. **Configuración → Campaña actual**: nombrar la campaña en curso (ej. `2026,14`).
3. **Subir ruta del día**: cada vez que cierra una ruta se sube su archivo (una sola ruta por
   archivo). El Reporte por Ruta queda listo de inmediato y el avance del Reporte General se
   recalcula. Volver a subir la misma ruta reemplaza los datos anteriores.
4. **Reporte General**: muestra el avance (`3 de 10 rutas cerradas`) y se desbloquea al cerrar todas.
5. **Configuración → Cerrar campaña**: fusiona las rutas subidas, las convierte en la nueva campaña
   de origen y deja la app lista para el siguiente ciclo.

---

## 2. Reglas de negocio implementadas

### Lectura del archivo (sección 3 de la especificación)

* Las columnas se identifican **por nombre de encabezado, no por posición**.
* Alias aceptados: `NoDama` / `Dama`, `AnioCampaniaSaldo` / `Periodo`, `SaldoDama` / `Saldo`,
  `Morosidad` / `Temporalidad`, entre otros (`backend/app/excel_in.py`, diccionario `ALIAS`).
* La columna extra `Campaña` de los archivos de ruta diaria se ignora.
* Se ignoran las filas sin identificador de cuenta (fila de cierre de archivo).
* Si falta una columna obligatoria, **el archivo se rechaza** con un mensaje que dice exactamente
  cuál falta; no se guarda nada.
* Un archivo de ruta diaria con más de una ruta se rechaza indicando qué rutas trae.

### Deduplicación (sección 4)

La unidad de análisis es el `NoDama` único.

| Dato | Regla |
| --- | --- |
| Ruta, División, Zona, Saldo, Morosidad | Del registro con el `AnioCampaniaSaldo` más reciente |
| Evidencia de pago | Se revisan **todos** los registros: si cualquiera tiene `Pago > 0`, la cuenta tiene evidencia de pago |
| Dos registros del mismo periodo con datos distintos | **Advertencia de calidad de datos** en el reporte (no se elige en silencio ni se falla) |

### Estatus (sección 5)

| Estatus | Condición |
| --- | --- |
| CONTINÚA | Aparece en los datos disponibles de la campaña actual |
| PAGÓ | No aparece, la comparación es completa y tiene evidencia de pago |
| SIN PAGO | No aparece, la comparación es completa y no tiene evidencia de pago |
| PENDIENTE | No aparece y la comparación **no** es completa (solo Reporte General) |
| NUEVA | Aparece en la campaña actual y no existe en **ningún** registro de la de origen |

* **Reporte por Ruta**: la comparación siempre es completa el día que cierra la ruta → nunca hay
  pendientes.
* **Reporte General**: mientras falten rutas, lo que no aparece queda PENDIENTE. La API devuelve
  `null` en *Pagaron*, *Retiradas sin pago*, rankings, detalle de retiradas y desglose por
  temporalidad — así es imposible mostrar un número parcial como definitivo.

### Mora 3 (sección 6)

Se reporta aparte: `MORA 3 – CONTINÚA`, `MORA 3 – RETIRADA POR PAGO`,
`MORA 3 – SALIDA DE ASIGNACIÓN` (y `MORA 3 – PENDIENTE` mientras la campaña está en curso), más el
conteo de cuentas nuevas que ya entran en Mora 3. El % de recuperación se muestra tal cual sale de
cada ruta, sin supuestos.

### Validaciones de cuadre

Cada reporte incluye la diferencia, que debe dar 0:

* `Total = Continúan + Pagaron + Retiradas sin pago` (o `Total = Continúan + Pendientes` en curso).
* `Total Mora 3 = Continúan + Retiradas por pago + Salida de asignación`.
* Una columna de diferencia por cada zona y por cada ruta.

### Criterio de saldos

En el Análisis Monetario cada renglón indica de qué campaña sale el saldo: las categorías del
universo de origen (Continúan, Pagaron, Retiradas, Mora 3) usan el **saldo de origen** —es el monto
que se movió— y las cuentas Nuevas usan el **saldo de la campaña actual**, porque solo existen ahí.
El detalle de pago parcial muestra ambos saldos y el monto abonado.

---

## 3. Estructura de los reportes

**Reporte por Ruta** (todas las secciones salen resueltas; las que dan 0 se muestran igual, para que
las rutas sean comparables entre sí):

1. Resumen General + validación
2. Retiradas sin pago por temporalidad (IM, MNI, Mora 1, Mora 2, Mora 3)
3. Pago parcial dentro de Continúan
4. Resumen Mora 3 + validación
5. Análisis monetario
6. Por Zona
7. Detalle — Retiradas sin pago (mayor a menor saldo, con totales)
8. Detalle — Pago parcial
9. Advertencias de calidad de datos

**Reporte General**: las mismas secciones a nivel campaña, más **Por Ruta** y **Rankings**
(Top 10 rutas por recuperación y Top 10 zonas por salida sin pago, incluyendo todos los empates de
la posición de corte).

---

## 4. Exportación a Excel

Botón *Exportar a Excel* en ambos reportes. Cada sección va en su propia hoja, con formato de moneda
y porcentaje. El nombre del archivo incluye la ruta (si aplica) y las dos campañas:

```
Reporte_Ruta3_2026-13_vs_2026-14.xlsx
Reporte_General_2026-13_vs_2026-14.xlsx
Reporte_General_2026-13_vs_2026-14_PARCIAL.xlsx   ← campaña en curso
```

---

## 5. Arquitectura

```
backend/app/
  excel_in.py     Lectura y validación de los Excel de entrada (alias, tipos, rechazos)
  domain.py       Reglas puras: normalización, deduplicación, resolución de estatus
  reports.py      Construcción de las secciones del reporte (ruta y general)
  export_xlsx.py  Exportación a Excel
  services.py     Casos de uso: cargar campañas, subir rutas, cerrar ciclo, calcular reportes
  db.py/schema.sql  SQLite compartido (una sola fuente de verdad) + auditoría
  auth.py/security.py  Sesiones firmadas, hash PBKDF2, roles
  main.py         API HTTP (FastAPI) y servidor del tablero
frontend/         Tablero web sin build (HTML + CSS + JS)
backend/tests/    Pruebas automatizadas
tools/            Generador de datos de ejemplo
```

* Los renglones se guardan **tal como vienen** (sin deduplicar) y el cálculo se hace al vuelo en cada
  consulta: el volumen es de miles de cuentas por campaña, no requiere caché, y se conserva la
  trazabilidad y la evidencia de pago completa.
* SQLite en modo WAL cubre de sobra la concurrencia de un equipo de operaciones. Si más adelante se
  quiere PostgreSQL, el único módulo a tocar es `db.py`: el resto no conoce el motor.

### API

| Método | Ruta | Rol |
| --- | --- | --- |
| POST | `/api/auth/login`, `/api/auth/logout`, `/api/auth/password` | — |
| GET | `/api/estado` | cualquiera |
| POST | `/api/campania/origen` (multipart: `archivo`, `nombre`, `reemplazar`) | ADMIN |
| POST | `/api/campania/actual` | ADMIN, OPERADOR |
| POST | `/api/campania/cerrar` | ADMIN |
| POST | `/api/campania/retencion` (`{"dias": 365}`) | ADMIN |
| POST | `/api/rutas` (multipart: `archivo`) | ADMIN, OPERADOR |
| DELETE | `/api/rutas/{ruta}` | ADMIN |
| GET | `/api/reportes/ruta/{ruta}`, `/api/reportes/general` | cualquiera |
| GET | `/api/reportes/ruta/{ruta}/excel`, `/api/reportes/general/excel` | cualquiera |
| GET | `/api/auditoria`, `/api/usuarios` · POST `/api/usuarios` | ADMIN |

Documentación interactiva en `/docs` mientras se desarrolla.

---

## 6. Seguridad y datos sensibles

`NoDama`, `SaldoDama` y `Pago` son datos sensibles. Lo que la aplicación ya resuelve:

* **Control de acceso** por usuario y rol: `ADMIN` (configura y cierra campañas), `OPERADOR` (sube
  rutas y consulta), `CONSULTA` (solo lectura). Sin sesión válida no se expone ningún dato.
* Contraseñas con PBKDF2-SHA256 (240 000 iteraciones) y sesión en cookie `HttpOnly`, `SameSite=Lax`
  y `Secure` (desactivable solo con `APP_COOKIE_SEGURA=0` para desarrollo local).
* **Bitácora de auditoría**: quién subió qué archivo, de qué ruta y cuándo — incluidos los intentos
  de acceso fallidos, las exportaciones y los cambios de configuración. Visible en la pestaña
  *Auditoría*.
* **Retención**: `POST /api/campania/retencion` elimina las campañas archivadas con más de N días.
  Conviene ejecutarla desde un cron con la política que defina el negocio.

Lo que debe resolverse en el despliegue (infraestructura interna de la empresa):

* **HTTPS obligatorio**: publicar detrás de nginx/IIS con certificado interno; el servicio de
  aplicación escucha solo en `127.0.0.1`.
* **Cifrado en reposo**: el archivo `APP_DB_PATH` debe vivir en un volumen cifrado (BitLocker, LUKS o
  equivalente) e incluirse en el respaldo cifrado del área.
* La aplicación no debe exponerse fuera de la red interna.

Ejemplo de servicio systemd:

```ini
[Unit]
Description=Seguimiento de cartera por ruta
After=network.target

[Service]
User=cartera
WorkingDirectory=/opt/cartera
EnvironmentFile=/opt/cartera/.env
ExecStart=/opt/cartera/.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

---

## 7. Pruebas

```bash
pip install -r requirements-dev.txt
python3 -m pytest backend/tests -q
```

Cubren: alias y variaciones de los archivos, rechazos por columna faltante y por archivo con varias
rutas, reglas de deduplicación y de evidencia de pago, aritmética y validaciones de los reportes
(diferencia = 0), bloqueo del Reporte General mientras faltan rutas, desbloqueo al cerrar todas,
empates en rankings, reemplazo de una ruta ya subida, exportación a Excel, cierre de campaña,
control de acceso por rol y bitácora de auditoría.

Los reportes en Excel validados a mano para las rutas 1, 3, 5, 7 y 9 sirven como caso de prueba de
aceptación: subir esos archivos y comparar totales, validaciones y desglose por zona contra lo que
produce la app.
