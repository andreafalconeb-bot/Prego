# Sistema de Reconocimiento de Placas para Estacionamiento

Sistema para un estacionamiento **sin barrera** que reconoce placas con cámaras
estándar, decide automáticamente si una lectura es una entrada nueva, una
salida, o el mismo vehículo maniobrando (reingreso dentro de un período
configurable), guarda una foto con fecha/hora impresas de cada evento, emite
tickets de entrada, genera reportes diarios en Excel y permite auditar lo
cobrado en caja contra lo que el sistema detectó.

Esta primera entrega es un **sistema completo y funcional** (backend, base de
datos, reglas de negocio, consola web) probado con cámaras/impresora
simuladas. La arquitectura está lista para conectar cámaras y una impresora
térmica reales sin rediseñar nada — ver [Conectar hardware real](#conectar-hardware-real).

## Índice

- [Cómo funciona la regla de reingreso](#cómo-funciona-la-regla-de-reingreso)
- [Arquitectura](#arquitectura)
- [Poner en marcha (desarrollo)](#poner-en-marcha-desarrollo)
- [Uso de la consola](#uso-de-la-consola)
- [Probar el reconocimiento con un video](#probar-el-reconocimiento-con-un-video)
- [Conectar hardware real](#conectar-hardware-real)
- [Auditoría de tickets](#auditoría-de-tickets)
- [Variables de entorno](#variables-de-entorno)
- [Pruebas](#pruebas)
- [Roadmap sugerido](#roadmap-sugerido)

## Cómo funciona la regla de reingreso

Este es el corazón del sistema (implementado en
`backend/app/services/visit_service.py`, con pruebas en
`backend/tests/test_visit_service.py`):

1. **Cámara de entrada lee una placa.**
   - Si el vehículo no tiene ninguna estadía abierta ni una salida reciente:
     se crea una **visita nueva**, se asigna un número de ticket y —si la
     impresora está habilitada— se imprime.
   - Si el vehículo **salió hace menos de N minutos** (configurable en
     Configuración → Regla de reingreso, por defecto 10): se reabre la misma
     visita. **No se genera ticket nuevo.** La visita conserva la hora de la
     *primera* entrada y, si vuelve a salir, se actualiza con la hora de la
     *última* salida.
   - Si el vehículo ya está marcado como "dentro" (dos lecturas de entrada sin
     salida entre medio): se registra como anomalía, sin crear una visita
     duplicada ni un ticket nuevo.
2. **Cámara de salida lee una placa.**
   - Si hay una visita abierta para esa placa: se marca la hora de salida
     (la visita queda "tentativamente afuera" hasta que se sepa si regresa
     dentro del período configurado).
   - Si no hay ninguna visita abierta: se registra como anomalía (salida sin
     entrada previa), útil para detectar plizas/errores en la auditoría.

Cada lectura, sin importar el resultado, se guarda en `detection_events` con
su foto (fecha/hora/placa/cámara impresas sobre la imagen) para trazabilidad
completa.

### Pago al llegar (tarifa plana del día)

Si se habilita en Configuración → Pago al llegar, el operador puede cobrar
la tarifa del día apenas el vehículo entra (botón "Marcar pagado al llegar"
en el detalle de la visita), en vez de esperar a la salida. Eso:

- Autoriza **una** salida automática, válida hasta el fin del día de
  calendario (según la zona horaria configurada) — pensado para que, una vez
  tengamos la API de la Vehicle Database de la cámara, esa placa se agregue
  ahí como `Temporary vehicle` con esa misma validez.
- Es de un solo uso: si el vehículo vuelve a entrar el mismo día, **siempre**
  se trata como una entrada y un ticket nuevos (no aplica la regla de
  reingreso de arriba, aunque vuelva dentro de los minutos de gracia) — así
  no se puede reusar la misma autorización para entrar y salir repetidas
  veces sin pagar de nuevo.

### Override manual (emergencia)

En el Simulador hay una sección "Override manual" para cuando la cámara no
lee la placa o el sistema no responde (ej. botón/llave física del operador
en la barrera). Exige motivo y foto, y siempre queda marcado como anomalía
atado al usuario logueado — nunca pasa como una lectura automática normal.

### Pantalla de caseta (display remoto)

Como el sistema no imprime tickets, en `Cámaras` cada cámara de entrada/salida
tiene un enlace **"Ver pantalla"** que abre `/display/:cameraId` — una página
pública (sin login) pensada para correr a pantalla completa en un monitor
físico en la caseta. Se actualiza sola cada 4 segundos contra
`GET /api/public/display/{camera_id}` y muestra:

- **Entrada:** la placa recién leída, la hora, y el aviso de que no hay
  ticket impreso (con la recomendación de fotografiar la pantalla, para
  quien no se sabe su placa).
- **Salida:** la placa, el tiempo total de estadía y si ya está pagada al
  llegar o pendiente de cobro en caja.
- Si no hubo ninguna lectura en los últimos 2 minutos, vuelve sola a un
  estado neutro ("Esperando el próximo vehículo") en vez de mostrar para
  siempre el último auto que pasó.

No requiere token ni sesión: lo que muestra (una placa y una hora) es
exactamente lo mismo que ya ve cualquiera parado frente a la cámara.

### Abonados (puesto fijo con cupo compartido)

En `Abonados` se crean grupos de placas que comparten un cupo de vehículos
simultáneos — cubre dos casos que son en realidad el mismo:

- **Una persona con varios autos propios** (ej. 3-4 placas), pero solo un
  puesto: se crea un grupo con `cupo = 1` y esas placas como miembros. Nunca
  puede haber más de uno de sus autos adentro a la vez.
- **Una empresa o clínica vecina con varias plazas reservadas** para un pool
  más grande de empleados/pacientes (ej. 4 plazas, 15 placas habilitadas):
  mismo concepto con `cupo = 4` y 15 placas como miembros.

Cada grupo también tiene un horario — **24 horas**, **diurno** o
**nocturno** (con su propia franja configurable, ej. 19:00-07:00) — para
cubrir abonos que solo aplican de día o de noche.

Cuando entra un vehículo cuya placa pertenece a un grupo activo (y está
dentro de su horario), la visita queda etiquetada con ese grupo. Si ya hay
tantos vehículos del grupo adentro como su cupo permite, **no se bloquea
físicamente la entrada** (el software no controla la barrera todavía) — pero
la visita se marca como anomalía con el detalle de qué grupo superó su cupo,
para que el operador lo revise. Además, la pantalla de entrada (ver
"Pantalla de caseta" arriba) le avisa al conductor que su grupo está al tope
y que puede entrar como visitante normal pagando tarifa, o retirarse sin
cargo — ver la siguiente sección.

### Anulación por salida rápida (sin barrera física)

Como el sistema no tiene barrera que impida físicamente el paso, un vehículo
puede ser leído en la entrada y simplemente retroceder e irse — ya sea
porque no había cupo en su grupo de abonados, porque no pudo maniobrar, o
por cualquier otro motivo. Configuración → "Anulación por salida rápida"
define dos períodos de gracia independientes: uno para visitantes normales
(por defecto 3 min — maniobra fallida) y otro, más largo, para un abonado
que llegó sin cupo (por defecto 5 min — es una decisión informada por el
aviso en pantalla, no solo una maniobra). Si el mismo vehículo sale de
nuevo dentro de su ventana correspondiente, **la visita se anula
automáticamente** (estado `CANCELLED`): no se cobra, no cuenta como
anomalía, y si pertenecía a un grupo de abonados, libera el cupo de
inmediato para el siguiente.

Si en cambio el vehículo vuelve a entrar dentro de la regla de reingreso
normal (en vez de irse del todo), la anulación se deshace automáticamente y
la estadía continúa como un reingreso normal de la misma visita. La
anulación nunca aplica a un override manual del operador ni a una visita ya
pagada al llegar — esas estadías siempre quedan como una salida real.

### Política de tarifas

Prego calcula automáticamente el **monto esperado** de cada visita (campo
`expected_amount`), como referencia para el operador y para la auditoría —
el cobro real en caja sigue siendo manual (ver "Tickets y auditoría" más
abajo), esto solo dice cuánto debería cobrarse.

**Visitantes normales:** Configuración → "Tarifa de visitantes" define un
primer bloque a tarifa plana (por defecto 60 min = $50), luego una fracción
por cada tramo de minutos adicional (por defecto cada 15 min = $10), hasta
un tope diario (por defecto $300). El tope se cobra **una sola vez por
estadía continua**, sin importar cuántos días calendario cruce — una
entrada de noche que sale a la mañana siguiente paga el mismo tope que una
de unas horas. "Pago al llegar" siempre cobra exactamente ese tope diario
(ya no se tipea un monto a mano), para que pagar al llegar y quedarse todo
el día pagando al salir sean el mismo número.

**Abonados dentro de su cupo:** $0 — ya está cubierto por la cuota del
grupo, no se cobra por visita. Si un abonado entra **sin cupo libre** y
decide quedarse como visitante normal (en vez de irse dentro de la
ventana de gracia), se le cobra la tarifa de visitante normal como a
cualquiera.

**Cuota de abonados:** cada grupo (ver "Abonados" arriba) tiene un precio
de referencia por puesto reservado (por defecto $1,500/mes) más un recargo
por cada placa habilitada que exceda la cantidad de puestos (por defecto
$300/mes) — ej. una clínica con 4 puestos y 15 placas paga 4×$1,500 +
11×$300. Es solo informativo: el cobro real de la cuota se gestiona fuera
de Prego (ej. transferencia mensual).

## Arquitectura

```
Prego/
├── backend/                  FastAPI + SQLAlchemy + SQLite
│   ├── app/
│   │   ├── models.py         Camera, Visit, DetectionEvent, TicketCharge, Setting, User
│   │   ├── services/
│   │   │   ├── visit_service.py     Regla de negocio de entrada/salida/reingreso
│   │   │   ├── ticket_service.py    Numeración e impresión de tickets
│   │   │   ├── report_service.py    Reportes Excel (openpyxl)
│   │   │   ├── audit_service.py     Conciliación visitas vs. cobros
│   │   │   ├── photo_service.py     Marca de fecha/hora sobre la foto
│   │   │   ├── alpr/                Motor de reconocimiento de placas (intercambiable)
│   │   │   └── printer/             Impresora de tickets (intercambiable)
│   │   └── routers/          Endpoints REST (/api/...)
│   ├── scripts/camera_worker.py     Referencia para conectar una cámara real
│   ├── seed.py                Datos de demostración
│   └── tests/                 pytest (lógica de negocio, reportes, auditoría)
└── frontend/                  Consola web (React + Vite + TypeScript)
    └── src/pages/             Panel, Registros, Simulador, Cámaras, Reportes, Auditoría, Configuración
```

**Por qué esta arquitectura:** el reconocimiento de placas y la impresión son
los dos puntos que van a cambiar según el hardware que compren (marca de
cámara, modelo de impresora). Por eso ambos están detrás de una interfaz
(`ALPREngine`, `TicketPrinter`) con una implementación "simulada" activa hoy y
una implementación real ya escrita pero inactiva hasta instalar el hardware —
así el resto del sistema (reglas de negocio, reportes, consola, auditoría) no
depende de tener cámaras físicas conectadas para funcionar y probarse.

## Poner en marcha (desarrollo)

Requisitos: Python 3.11+, Node 20+.

### Backend

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python seed.py          # opcional: crea cámaras/visitas/cobros de ejemplo
uvicorn app.main:app --reload --port 8000
```

Al arrancar por primera vez se crean automáticamente:
- Usuario administrador `admin` / `admin123` (defínelo con la variable de
  entorno `PARKING_ADMIN_PASSWORD` **antes** del primer arranque en
  producción).
- Dos cámaras de ejemplo: "Entrada Principal" y "Salida Principal".
- Configuración por defecto (umbral de reingreso: 10 minutos).

### Frontend

```bash
cd frontend
npm install
cp .env.example .env.local   # ajusta VITE_API_BASE_URL si el backend no está en localhost:8000
npm run dev
```

Abre `http://localhost:5173` e inicia sesión con `admin` / `admin123`.

## Uso de la consola

- **Panel**: vehículos dentro ahora mismo, entradas/salidas/tickets/reingresos/anomalías de hoy.
- **Registros**: historial de visitas con filtros por placa/estado/fecha; cada
  fila abre el detalle con la línea de tiempo de detecciones y sus fotos.
- **Simulador de cámara**: como todavía no hay cámaras conectadas, esta
  pantalla deja enviar una lectura de placa (con foto opcional) tal como lo
  haría una cámara real, para probar las reglas y generar actividad de
  demostración.
- **Cámaras**: alta/baja de cámaras y su rol (Entrada/Salida), con el campo
  de URL de transmisión (RTSP) ya listo para cuando se conecten físicamente.
- **Reportes**: descarga en Excel por día o por rango de fechas (una fila por
  vehículo/estadía, ya con la regla de reingreso aplicada).
- **Tickets y auditoría**: registrar lo cobrado en caja y comparar contra las
  entradas/salidas del sistema — muestra qué entró y no se cobró, y qué se
  cobró sin una entrada correspondiente.
- **Configuración**: nombre del estacionamiento, minutos del umbral de
  reingreso, y datos de la impresora térmica.

## Probar el reconocimiento con un video

Dentro de **Simulador de cámara** hay una sección "Analizar video": subís un
video corto (por ejemplo grabado con el celular apuntando a un auto) y el
sistema extrae varios fotogramas e intenta leer la placa automáticamente,
usando OpenCV (para ubicar la zona con forma de placa) + Tesseract OCR de
código abierto — implementado en
`backend/app/services/alpr/tesseract_engine.py` y
`backend/app/services/video_service.py`.

Es importante entender qué es y qué no es esta función:

- **Es** una forma de probar la idea de "lectura automática" con tus propios
  videos antes de invertir en una cámara ALPR, sin necesitar hardware.
- **No es** tan precisa como una cámara ALPR entrenada específicamente para
  placas (como OpenALPR, ver más abajo): un OCR genérico acierta bien con
  buena luz, ángulo de frente y buena resolución, y falla más con reflejos,
  ángulos pronunciados o poca nitidez.
- Por eso la consola siempre te muestra varios fotogramas con sus lecturas
  candidatas (y su nivel de confianza) para que elijas y confirmes vos cuál
  usar — nunca se manda una placa directamente sin que la veas.

Requiere el binario `tesseract-ocr` instalado en el servidor (no alcanza con
el paquete de Python `pytesseract`):

```bash
apt-get install tesseract-ocr tesseract-ocr-spa   # español; agregá el paquete de tu idioma
```

Si no está instalado, la consola muestra un aviso claro en vez de fallar.

## Conectar hardware real

### Cámaras (reconocimiento de placas)

El sistema no depende de una marca de cámara: cualquier cámara IP estándar
que exponga un stream RTSP (o una cámara USB) sirve, porque el reconocimiento
ocurre en software (OpenALPR u otro motor) sobre los frames del video, no en
la cámara misma.

1. Instala OpenALPR (o el motor ALPR que prefieran) en la máquina que tendrá
   acceso de red a las cámaras.
2. `pip install -r backend/requirements-hardware.txt` (agrega OpenCV; ver
   comentario sobre `openalpr` en ese archivo).
3. Define `PARKING_ALPR_ENGINE=openalpr` y las variables de configuración de
   OpenALPR — ver `backend/app/services/alpr/openalpr_engine.py`.
4. Ejecuta `backend/scripts/camera_worker.py` (un proceso por cámara, o
   adaptarlo para varias) apuntando al stream RTSP y al backend. Este script
   es una referencia funcional, no un servicio de producción terminado:
   agrégale reconexión automática y ejecútalo bajo un supervisor de procesos.

Mientras tanto, la pantalla **Simulador de cámara** de la consola cumple ese
rol para pruebas y demostraciones.

### Cámara ANPR con reconocimiento propio (ej. TGW), vía webhook

Algunas cámaras ANPR (p. ej. las de Shenzhen TigerWong / TGW) hacen el
reconocimiento de placa en la cámara misma y empujan el resultado por HTTP a
un servidor que uno controla, en vez de requerir que nosotros procesemos el
video. Para esas cámaras no hace falta OpenALPR ni `camera_worker.py`: basta
con configurar la cámara para que llame a Prego directamente.

1. En la consola, ve a **Cámaras** y crea (o usa) la cámara de entrada/salida
   correspondiente. Cada cámara tiene su propia URL de webhook con un token
   secreto — copiala con el botón "Copiar URL" de esa fila.
2. Configura la cámara (vía su API `SetSubscribe`, con `subscribeFlag`
   `BASE_SUBSCRIBE` y `smartType` `VEHICLE`) para que su `serverAddress`
   apunte a esa URL copiada
   (`http://<host-de-prego>/api/tgw/alarm/<id-de-la-cámara>/<token>`).
3. A partir de ahí, cada vez que la cámara lee una placa hace un `POST` con
   el XML del evento `SendAlarmData` a esa URL; Prego lo interpreta
   (`backend/app/services/tgw_integration.py`) y aplica exactamente la misma
   regla de entrada/salida/reingreso, foto con sello de fecha/hora, y ticket
   que cualquier otra detección.
4. Si el token se filtra o querés invalidar la URL anterior, usá el botón
   "Regenerar" en esa misma fila — la URL vieja deja de funcionar al
   instante.

Esto es independiente del software propio de la cámara (su panel de
administración, licencia, etc.): solo usamos su webhook documentado, así que
no depende de ese software para seguir funcionando.

### Lector (RFID/tarjetas), para más adelante

El modelo de datos no asume que la única fuente de "quién entra" sea la
cámara: `DetectionEvent` guarda cualquier lectura de placa con su cámara y
resultado. Agregar un lector de proximidad más adelante implica un nuevo tipo
de evento de entrada que reutiliza exactamente la misma lógica de
`visit_service` (mismo umbral de reingreso, mismo ticket, mismo reporte).

### Impresora de tickets (ESC/POS)

1. `pip install -r backend/requirements-hardware.txt` (agrega
   `python-escpos` y `pyusb`).
2. En Configuración → Impresora de tickets: habilítala, elige "Red" (IP:puerto,
   normalmente `9100`) o "USB" (`vendor_id:product_id` en hex), y guarda.
3. Prueba con el Simulador de cámara: cada "entrada nueva" dispara la
   impresión real. Si algo falla en la impresora, el sistema no se detiene —
   cae de vuelta al modo simulado y lo deja registrado en los logs del
   backend (`app.services.printer`), para que nunca se bloquee el flujo de
   vehículos entrando.

### Reductor de velocidad

Es una medida física recomendada dado que el estacionamiento no tiene
barrera; no requiere integración con el sistema.

## Auditoría de tickets

El estacionamiento hoy llena tickets a mano; esta consola no reemplaza esa
operación de un día para otro, sino que permite **cruzarla contra lo que el
sistema detectó**. En "Tickets y auditoría":

- El personal registra cada cobro (placa, monto, N° de ticket de papel si
  aplica).
- El sistema empareja automáticamente cada cobro con la visita de esa placa
  cuya salida ocurrió cerca en el tiempo (ventana de tolerancia de ~20
  minutos, pensada para el tiempo entre que el vehículo sale y se paga en
  caja).
- El reporte de auditoría del día muestra:
  - **Entradas sin cobro registrado** → posible fuga de ingresos o ticket que
    falta capturar.
  - **Cobros sin una entrada correspondiente** → posible error de captura
    (placa mal tecleada, ticket de otro día, etc.).

## Variables de entorno

| Variable | Default | Descripción |
|---|---|---|
| `PARKING_DATABASE_URL` | sqlite en `backend/data/parking.db` | Cadena de conexión (cambiar a Postgres en producción si crece el volumen) |
| `PARKING_SECRET_KEY` | `dev-secret-change-me` | Firma de tokens JWT — **cambiar en producción** |
| `PARKING_ADMIN_PASSWORD` | `admin123` | Contraseña del usuario admin creado en el primer arranque |
| `PARKING_PHOTO_STORAGE_DIR` | `backend/storage/photos` | Carpeta donde se guardan las fotos con marca de fecha/hora |
| `PARKING_ALPR_ENGINE` | `mock` | `mock` (por defecto) u `openalpr` |
| `VITE_API_BASE_URL` (frontend) | `http://localhost:8000` | URL del backend |

## Pruebas

```bash
cd backend
source venv/bin/activate
python -m pytest -q
```

Cubren específicamente la lógica que más importa: reingreso dentro/fuera del
umbral configurable, anomalías, generación de reportes Excel y conciliación
de auditoría.

## Roadmap sugerido

- Conectar cámaras reales (ver arriba) y correr el `camera_worker.py` en
  producción con supervisión de procesos.
- Conectar la impresora térmica física.
- Migrar de SQLite a Postgres si el volumen de vehículos/día lo justifica.
- Lector de proximidad/RFID como método de entrada adicional (el modelo de
  datos ya lo soporta, ver arriba).
- Notificaciones (ej. cuando una anomalía se registra) por correo o Slack.
