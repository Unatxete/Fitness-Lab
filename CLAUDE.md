# FITNESS LAB — Laboratorio deportivo

> Documento maestro del proyecto. Colocadlo en la raíz del repositorio como `CLAUDE.md` para que Claude Code lo lea al empezar cada sesión.
> Última actualización: 2026-12-09 · Estado: **Fase 0 en curso** (núcleo, infraestructura, agente edge y scripts de instalación hechos; servidor verificado en el hardware real; falta la Pi)
> Restricción principal: **construir solo con el hardware disponible (§3)**. Nada que requiera compras bloquea las fases 0–3.
> **Todo el vídeo se graba con la cámara IMX708 de la Pi** (una sola cámara; sin móviles ni otras cámaras).

---

## 0. Instrucciones para Claude Code (leer primero)

- **Solo hardware disponible.** Diseña e implementa con lo que hay en §3 (más materiales de papelería/caseros: papel impreso, cinta, cartón, papel de aluminio). Si una mejora necesita comprar algo, va como opcional en §16 o en la fase 4, nunca como requisito de las fases 0–3.
- **VBT sin encoder.** La velocidad de la barra se calcula **con la cámara** (§10.1). No propongas encoder, IMU ni transductor como requisito.
- **Una sola cámara: la IMX708.** Todo el vídeo de todos los módulos sale de ella, con los perfiles de captura de §3.3. No diseñes flujos que dependan de móviles u otras cámaras. Si un análisis necesita otra vista (frontal, trasera), se recoloca la cámara y se graba **otra toma**; nunca hay dos vistas simultáneas.
- Trabaja **fase a fase** según la hoja de ruta (§14). No empieces una fase sin cerrar los criterios de "Hecho cuando" de la anterior, salvo que el equipo lo pida.
- Al completar una tarea, **marca su casilla** en §14 y añade una línea al registro de cambios (§21).
- Las decisiones de las secciones §4 a §10 son **contratos**. Si crees que hay que cambiar alguna, propón el cambio y espera confirmación; si se acepta, regístralo como ADR en `docs/adr/`.
- Todo lo que dependa de hardware real (Raspberry Pi, cámara, sensores) se entrega como **script que el equipo ejecuta** en la Pi, con instrucciones claras y la salida esperada. No asumas que el hardware funciona hasta que haya una verificación registrada en §15.
- Todo algoritmo de medida (velocidad de barra, altura de salto, ángulos) lleva **tests con datos sintéticos** de resultado conocido y una tolerancia explícita.
- **Nunca supongas los fps nominales**: usa siempre las marcas de tiempo reales de cada fotograma (pts).
- Unidades SI internamente (m, s, kg, N, W, m/s). Ángulos en grados. Tiempos en UTC, enteros en nanosegundos (`ts_ns`).
- No añadas dependencias sin justificarlas en el PR o commit. Prioriza librerías mantenidas y con licencia compatible (ojo con AGPL, ver §19).
- Los módulos **no se importan entre sí** ni escriben directamente en tablas del núcleo: usan el SDK (§7).
- Idioma: código, identificadores y commits en inglés; documentación y textos del dashboard en español.

---

## 1. Qué es el proyecto

Un laboratorio deportivo modular que captura datos con cámaras y sensores (Raspberry Pi en el borde, ordenador potente como servidor), los procesa con visión artificial y algoritmos biomecánicos, y los presenta en un dashboard por atleta y sesión.

El objetivo de diseño principal es la **escalabilidad**: un núcleo que no sabe nada de deporte (atletas, sesiones, dispositivos, almacenamiento, procesado, dashboard) y **módulos enchufables** que aportan la lógica de cada disciplina. Añadir un módulo nuevo no debe obligar a tocar el núcleo.

## 2. Objetivos

### 2.1 Módulos iniciales

| Módulo | Id de código | Qué mide |
|---|---|---|
| Biomecánica carrera / bici | `biomech` | Dinámica de carrera (cinta) y bike fitting con cámara y visión artificial, más datos de relojes y sensores deportivos |
| Fuerza | `strength_vbt` | Velocidad de la barra (VBT), trayectoria, técnica y dinámica de fuerza |
| Saltos y pliometría | `jumps` | Salto vertical, pliometría, RSI, VBT de saltos, evolución y mejoras |

### 2.2 Plataforma

- Estructura escalable para añadir módulos futuros (p. ej. sprint con fotocélulas, movilidad, 3D multicámara, plataformas de fuerza).
- Dashboard para ver todos los datos, la evolución de cada atleta y los informes de fitting.

### 2.3 Alcance con el hardware actual

| Módulo | Qué se hace ya (sin comprar nada) | Qué queda para cuando haya más hardware |
|---|---|---|
| Fuerza y VBT | Velocidad, recorrido y trayectoria de la barra **solo con la cámara**: valor aproximado en directo en la Pi tras cada repetición y valor definitivo en el servidor segundos después. Pérdida de velocidad, perfil carga-velocidad, 1RM estimado. Técnica frontal en una toma aparte | Vista lateral y frontal a la vez (2.ª cámara) |
| Saltos | Altura por tiempo de vuelo y por velocidad de despegue con vídeo; saltos con carga con el mismo seguimiento que VBT; RSI con vídeo. Opcional: alfombra de contacto casera (aluminio + cartón + jumpers) | Plataformas de fuerza |
| Biomecánica | Carrera en cinta y bike fitting en 2D (plano sagital) con la cámara; vista frontal/trasera en una toma aparte; pulso, potencia y rodillo por el Bluetooth integrado de la Pi; archivos FIT de relojes | 3D multicámara, vistas simultáneas |
| Ambiente | Temperatura y presión (y humedad si es BME280) en cada sesión | Humedad si el sensor resulta ser BMP280 |

### 2.4 Cómo se usa (objetivo de experiencia)

La idea central: **poner la cámara a grabar y que el sistema mida solo**, sin cortar vídeos ni marcar nada a mano.

1. En el dashboard: elegir atleta y protocolo (p. ej. "sentadilla, serie de entrenamiento" o "bike fitting"). Para fuerza, indicar la carga de la serie en kg (la cámara no puede saberla).
2. Colocar la cámara según el perfil (§3.3). El dashboard muestra la vista previa con una guía de encuadre y avisa si falta algo (marcador no visible, poca luz, desenfoque).
3. Pulsar **Grabar**.
4. El sistema detecta solo lo que pasa:
   - **Fuerza**: cada repetición, separando la bajada (excéntrica) y la subida (concéntrica) del disco/barra. Muestra al momento la velocidad de cada rep y, al terminar, velocidades, recorrido, desviación de la trayectoria y pérdida de velocidad.
   - **Saltos**: cada salto, con altura, tiempo de vuelo y de contacto.
   - **Bike fitting**: cada pedalada, con los ángulos de §10.3 promediados sobre las pedaladas estables.
   - **Carrera**: cada zancada, con las métricas de §10.3.
5. Pulsar **Parar**. Los resultados definitivos y el vídeo anotado (trayectoria, ángulos o esqueleto dibujados) quedan guardados en la sesión del atleta.

Toda intervención manual (confirmar la escala, corregir una repetición mal detectada) es una **excepción** que el dashboard permite, no un paso obligatorio.

---

## 3. Inventario actual

### 3.1 Hardware disponible

| Pieza | Estado | Papel en el lab | Ojo con |
|---|---|---|---|
| Ordenador servidor | **RTX 4060 Ti (8 GB de VRAM), 32 GB de RAM**, CPU potente; Ubuntu 24.04 con escritorio GNOME (§22.1). Driver NVIDIA 580 y GPU visible desde contenedores (verificado el 2026-12-09) | **Servidor**: Docker, base de datos, procesado de vídeo y visión | Con GPU NVIDIA + Linux todo es directo; con Windows, usar WSL2 + Docker Desktop |
| **Raspberry Pi 5 (4 GB)** | Decidida como estación principal | **Estación edge móvil** con perfiles por módulo | **No tiene codificador H.264 por hardware**: la grabación se codifica por software (§3.2). CPU 2–3 veces más rápida que la Pi 4: el seguimiento en directo del marcador va holgado. Pose pesada a 120 fps sigue yendo al servidor. Tiene **dos conectores de cámara** |
| Cable de cámara para Pi 5 (22 → 15 pines) | **Comprobar si viene en el kit** | Conectar la IMX708 a la Pi 5 | La Pi 5 usa un conector de cámara más estrecho que la Pi 4: el cable de la Camera Module 3 **no encaja** sin este cable |
| Refrigeración para Pi 5 (Active Cooler o carcasa con ventilador) | Comprobar si viene en el kit | Evitar que la CPU baje de velocidad por temperatura al codificar vídeo | La carcasa y los disipadores de la Pi 4 no sirven para la Pi 5 (otra disposición de puertos) |
| Fuente oficial USB-C 27 W (5 V 5 A) | Comprobar si viene en el kit | Alimentación recomendada para Pi 5 | La fuente de 15 W de la Pi 4 arranca la Pi 5 pero limita los USB a 600 mA y avisa de alimentación insuficiente; vale para pruebas, no como solución final |
| Raspberry Pi 4 Model B (4 GB) + carcasa, disipadores y fuente de 15 W | Disponible, queda de reserva | Estación auxiliar opcional (sensores de ambiente, alfombra de contacto, KY-038) | — |
| microSD 64 GB + lector USB | Disponible | Sistema operativo | **No grabar vídeo en la SD**: grabar en RAM (`/dev/shm`), subir y borrar |
| Adaptador Wi‑Fi 6 USB (2 antenas) | Disponible | Solo si no hay cable | Muchos usan chips Realtek sin driver en el kernel (`lsusb` para ver chipset). Preferir Ethernet gigabit de la Pi o la Wi‑Fi integrada |
| Cámara Raspberry Pi IMX708 (Camera Module 3, probable) | Variante por confirmar (normal / wide / NoIR) | Vista 2D: lateral para carrera, bici y VBT | Rolling shutter; autoenfoque que hay que **desactivar**; calibrar distorsión de la lente |
| Sensor BME280 / BMP280 | Por confirmar cuál es | Temperatura, presión (y humedad si es BME280) de cada sesión | Montarlo **fuera** de la carcasa; si es BMP280 no mide humedad |
| Sensor de sonido KY-038 (probable) | Por confirmar | Experimental: detector de impactos (barra contra el suelo, aterrizajes) para segmentar clips | La Pi no tiene ADC: solo salida digital por umbral. **Alimentar a 3,3 V** (a 5 V la salida puede dañar el GPIO) |
| 3 módulos electrónicos | **Sin identificar** | — | Pendiente: fotos por delante y por detrás |
| Protoboard pequeña + MB-102 + jumpers | Disponible | Prototipos (sensores, alfombra de contacto) | Todo el GPIO es de 3,3 V |

### 3.2 Capacidades de la cámara IMX708 (verificar con `rpicam-hello --list-cameras`)

| Modo del sensor | fps máx. aprox. | Uso previsto |
|---|---|---|
| 1536×864 | ~120 | Base para grabar a **1280×720 @ 120 fps** (VBT, saltos, carrera) |
| 2304×1296 | ~56 | Bici fitting (más resolución para ángulos, 50–56 fps suficiente) |
| 4608×2592 | ~14 | Fotos de calibración / postura estática |

120 fps es el máximo de esta cámara: no hay forma de grabar más rápido, así que la precisión temporal se gana interpolando entre fotogramas.

**Grabación en la Pi 5 (sin codificador por hardware).** La captura a 120 fps la hace el ISP sin problema; lo que cuesta CPU es **comprimir** el vídeo. La estrategia se decide en la fase 0 con un benchmark (`edge/scripts/bench_recording.py`) y se registra como ADR. Candidatas, por orden de preferencia:

| Opción | Cómo | A favor | En contra |
|---|---|---|---|
| A. H.264 por software | Encoders libav de picamera2 (libx264, preset `ultrafast`) | Ficheros pequeños, formato estándar | Usa varios núcleos; hay que comprobar que llega a 720p @ 120 sin perder fotogramas |
| B. MJPEG por software | Encoder MJPEG/JPEG de picamera2 (libjpeg-turbo) | Cada fotograma independiente, coste por fotograma predecible | Ficheros 5–10 veces más grandes (subir por cable) |
| C. Fotogramas en crudo en RAM | Guardar el plano Y (luminancia) de 1280×720 en `/dev/shm` y comprimir después o en el servidor | Cero pérdidas por codificación | ~110 MB/s. Con **4 GB de RAM** solo caben unos **10 s** (presupuesto de ~1–1,5 GB): vale para un salto, no para una serie de fuerza ni para carrera o bici |

Criterio de aceptación: **0 % de fotogramas perdidos** a 1280×720 @ 120 fps durante 60 s, con temperatura estable y CPU libre suficiente para el seguimiento en directo de §10.1.

**Consecuencia de los 4 GB de RAM**
- Formato por defecto para todos los perfiles: **A o B** (el que gane el benchmark). La opción C solo para tomas cortas (saltos sueltos), y únicamente si A y B pierden fotogramas.
- **Grabación por segmentos**: el agente cierra un fichero cada N segundos (por defecto 10 s) y lo sube mientras sigue grabando. Así una toma larga (carrera, bici, una serie larga) nunca llena la RAM. El servidor une los segmentos usando los pts, sin huecos.
- **Presupuesto de RAM** para clips en `/dev/shm`: máximo 1 GB por defecto. Si se alcanza (p. ej. sin red), el agente avisa en el dashboard y para la grabación antes de quedarse sin memoria; nunca escribe vídeo en la SD salvo como último recurso.

### 3.3 Plan de captura con una sola cámara (IMX708)

Cada perfil del agente edge (§11) fija la posición de la cámara y sus ajustes. Las vistas adicionales son **tomas separadas**.

| Perfil | Vista | Posición | Resolución @ fps | Exposición | Qué debe verse siempre |
|---|---|---|---|---|---|
| `strength_vbt` | Lateral | 2,5–3 m, perpendicular al plano de la barra, a la altura media del recorrido | 1280×720 @ 120 (o 100 con 10 ms si la luz parpadea) | 1000–2000 µs | Marcador de la barra y disco entero en todo el recorrido |
| `strength_vbt_front` | Frontal (toma aparte) | Delante del atleta, centrada | 1280×720 @ 120 | 1000–2000 µs | Rodillas, caderas y pies (valgo, simetría) |
| `jumps` | Lateral | ~3 m, cámara baja | 1280×720 @ 120 | 1000–2000 µs | Pies en todo momento y marcador de cadera en el punto más alto del salto |
| `jumps_front` | Frontal (toma aparte) | Delante del atleta | 1280×720 @ 120 | 1000–2000 µs | Rodillas y pies en el aterrizaje (valgo) |
| `biomech_run` | Lateral | ≥ 3 m de la cinta, a la altura de la cadera | 1280×720 @ 120 | 1000–2000 µs | Cuerpo entero, pies incluidos, en todo el ciclo |
| `biomech_run_back` | Trasera (toma aparte) | Detrás de la cinta, centrada | 1280×720 @ 120 | 1000–2000 µs | Pelvis, rodillas y pies (caída de pelvis, valgo) |
| `biomech_bike` | Lateral | 2–3 m, a la altura del eje del pedalier | 2304×1296 @ ~56 | ~2000 µs | Ciclista y bici enteros con todos los marcadores |
| `biomech_bike_front` | Frontal (toma aparte) | Delante de la bici, centrada | 1280×720 @ 120 | ~2000 µs | Alineación de rodilla con pedal y cadera |

Notas:
- Con la lente normal (campo vertical ~41°), el cuerpo entero de pie necesita unos **3 m o más** de distancia. Comprobad siempre el encuadre con la vista previa antes de grabar. Con la gran angular basta menos distancia, pero hay más distorsión.
- Cada combinación de **modo/resolución y enfoque** tiene su propia calibración intrínseca (la de 1280×720 no vale para 2304×1296). El perfil guarda qué calibración usa.
- El enfoque (`lens_position`) se fija por perfil según la distancia de la tabla.

---

## 4. Arquitectura

```
┌──────────────── Estaciones edge (Raspberry Pi) ─────────────────┐
│ Agente edge (Python) + perfil de módulo (vbt, saltos, bici…)     │
│ Drivers: cámara (picamera2) · I2C (BME280) · GPIO · BLE (bleak)  │
│ Graba clips en RAM → sube al servidor · Reloj sincronizado       │
└───────────────┬─────────────────────────────────────────────────┘
                │ MQTT (telemetría, eventos, comandos) + HTTP (subida de clips)
┌───────────────▼──────────── Servidor (ordenador potente) ───────┐
│ Mosquitto (MQTT) · API núcleo (FastAPI)                         │
│ PostgreSQL + TimescaleDB · Almacenamiento de ficheros (→ S3)    │
│ Redis + cola de trabajos · Workers por módulo (GPU)             │
│ Registro de módulos (manifest.yaml de cada módulo)              │
└───────────────┬─────────────────────────────────────────────────┘
                │ REST + WebSocket
        Dashboard web (React)        Grafana (operación del lab)
```

### 4.1 Principios

1. **Núcleo agnóstico + módulos enchufables.** El núcleo gestiona atletas, sesiones, estaciones, dispositivos, media, métricas genéricas y el dashboard base. Cada módulo declara lo que necesita y produce en su `manifest.yaml`.
2. **Dirigido por eventos.** Las estaciones publican eventos; el núcleo los persiste y encola trabajos; los workers de cada módulo reaccionan a los eventos a los que se suscriben.
3. **Capturar en el borde, procesar en el servidor.** La Pi captura con ajustes fijos y marcas de tiempo; el procesado pesado (visión, pose) se hace en el servidor. Solo lo muy ligero y en tiempo real se calcula en la Pi (p. ej. seguimiento del marcador de la barra en baja resolución para dar la velocidad de cada repetición al momento, o la alfombra de contacto).
4. **Tiempo común.** El servidor es la fuente NTP (chrony) de todas las estaciones. Cada estación informa de su desfase. Todo dato lleva `ts_ns` en UTC.
5. **Reproducibilidad.** Cada métrica guarda qué módulo y versión la calculó (`computed_by`), y los datos crudos (vídeo + pts + calibración) se conservan para poder reprocesar con versiones nuevas.
6. **Estación móvil con perfiles.** Mientras haya una sola Pi, es la misma estación con un perfil por módulo que se cambia desde el dashboard. Al añadir Pis, cada una tendrá un perfil fijo. La arquitectura no cambia.
7. **Fuentes de datos extensibles.** Hoy todo el vídeo viene de la IMX708 de la Pi. Cualquier otra fuente entra por la misma vía (subida de media + evento): ya los archivos FIT de relojes, y en el futuro otras cámaras, sin cambiar la arquitectura.

---

## 5. Stack tecnológico

| Capa | Tecnología | Motivo |
|---|---|---|
| SO edge | Raspberry Pi OS Lite 64 bits | Sin escritorio, menos consumo |
| Agente edge | Python 3.11+, `picamera2` (encoders libav en Pi 5), `gpiozero` (backend `lgpio`; `RPi.GPIO` no funciona en Pi 5), `smbus2`, `bleak`, `paho-mqtt`, `httpx` | Ecosistema oficial de la Pi; mismo lenguaje que el servidor |
| Sincronización | `chrony` (servidor como fuente NTP en la LAN) | Desfase sub-milisegundo en red cableada |
| Orquestación servidor | Docker Compose | Simple; migrable a k3s si crece |
| Broker | Mosquitto | Ligero, estándar MQTT |
| API núcleo | FastAPI + Pydantic v2 + SQLAlchemy 2 + Alembic | Python en todo el proyecto; tipado; migraciones |
| Base de datos | PostgreSQL 16+ con TimescaleDB | Datos relacionales y series temporales en la misma base, con joins |
| Ficheros | Sistema de ficheros local tras una interfaz `Storage`; S3 compatible (SeaweedFS / Garage / MinIO) cuando haga falta | Empezar simple sin cerrar la puerta a S3 |
| Cola | Valkey (compatible con Redis, ver `docs/adr/0002-valkey-instead-of-redis.md`) + Dramatiq (una cola por módulo) | Workers independientes por módulo |
| Visión | OpenCV, NumPy, SciPy | Seguimiento de marcadores, calibración de cámara, filtros |
| Pose 2D | `rtmlib` (RTMPose sobre ONNX Runtime GPU), Sports2D | Buena relación precisión/velocidad; ángulos 2D con una cámara |
| Pose 3D (futuro) | Pose2Sim + OpenSim | Multicámara calibrada |
| Relojes | `garmin-fit-sdk` (Python) para archivos FIT | Formato estándar exportado por Garmin, Coros, Wahoo, etc. |
| Dashboard | React + Vite + TypeScript, Apache ECharts | Paneles por módulo, vídeo sincronizado con gráficas |
| Operación | Grafana sobre TimescaleDB | Estado de estaciones, temperatura y humedad del lab |
| Tooling Python | `uv`, `ruff` (lint + format), `pytest`, `pre-commit` | Rápido y estándar |
| Tooling frontend | `pnpm`, ESLint, Prettier | — |

### 5.1 Servicios de Docker Compose

| Servicio | Puerto | Notas |
|---|---|---|
| `mosquitto` | 1883 | Usuario/contraseña por estación; LWT para online/offline |
| `db` (PostgreSQL + TimescaleDB) | 5432 | Volumen persistente |
| `redis` | 6379 | Cola de trabajos (imagen Valkey, ADR 0002) |
| `api` | 8000 | FastAPI; carga el registro de módulos al arrancar |
| `worker-<modulo>` | — | Un contenedor por módulo; GPU solo donde haga falta |
| `dashboard` | 5173 (dev) / 80 | React |
| `grafana` | 3000 | Lectura de TimescaleDB |

---

## 6. Estructura del repositorio

```
fitness-lab/
├── CLAUDE.md
├── docker-compose.yml
├── .env.example
├── core/                    # API núcleo (FastAPI)
│   ├── app/
│   │   ├── api/             # routers v1
│   │   ├── models/          # SQLAlchemy
│   │   ├── schemas/         # Pydantic
│   │   ├── services/        # sesiones, media, métricas
│   │   ├── modules/         # carga de manifests y registro de módulos
│   │   └── events/          # puente MQTT ↔ cola de trabajos
│   ├── migrations/          # Alembic
│   └── tests/
├── sdk/                     # librería compartida (núcleo, workers y edge)
│   └── fitlab_sdk/
│       ├── manifest.py      # esquema del manifest (Pydantic)
│       ├── worker.py        # interfaz ModuleWorker y ModuleContext
│       ├── events.py        # tipos de eventos y payloads MQTT
│       ├── timing.py        # pts, conversión de relojes
│       └── signal.py        # filtros (Butterworth filtfilt), derivadas
├── edge/                    # agente de la Raspberry Pi
│   ├── agent/
│   │   ├── main.py
│   │   ├── drivers/         # camera.py, env_bme280.py, ble.py, gpio_contact.py, ky038.py
│   │   └── profiles/        # un YAML por perfil de captura de §3.3 (strength_vbt.yaml, jumps_front.yaml…)
│   ├── scripts/             # verificaciones de hardware (§15)
│   ├── deploy/              # servicio systemd, instalación
│   └── tests/
├── modules/
│   ├── strength_vbt/
│   │   ├── manifest.yaml
│   │   ├── worker/
│   │   ├── edge/            # lógica opcional en la Pi
│   │   ├── ui/              # paneles del dashboard
│   │   └── tests/
│   ├── jumps/
│   └── biomech/
├── dashboard/               # React + Vite
├── infra/                   # mosquitto.conf, chrony, grafana, scripts
└── docs/
    ├── adr/                 # decisiones de arquitectura
    └── protocolos/          # protocolos de test (CMJ, perfil carga-velocidad…)
```

---

## 7. Contrato de módulo

### 7.1 `manifest.yaml`

```yaml
id: strength_vbt
name: Fuerza y VBT
version: 0.1.0
requires:
  sensors: [camera]              # solo cámara; sin encoder
  gpu: false
edge_profile: strength_vbt       # perfil de la Pi que usa este módulo
subscribes: [clip.uploaded, trial.closed]
protocols:
  - id: load_velocity_profile
    name: Perfil carga-velocidad
    exercises: [back_squat, bench_press, deadlift]
  - id: training_set
    name: Serie de entrenamiento
metrics:
  - {id: mcv, name: Velocidad media concéntrica, unit: m/s, better: higher, level: rep}
  - {id: mpv, name: Velocidad media propulsiva, unit: m/s, better: higher, level: rep}
  - {id: pv, name: Velocidad pico, unit: m/s, better: higher, level: rep}
  - {id: rom, name: Recorrido, unit: m, better: none, level: rep}
  - {id: velocity_loss, name: Pérdida de velocidad, unit: "%", better: lower, level: trial}
  - {id: e1rm, name: 1RM estimado, unit: kg, better: higher, level: session}
panels: [vbt_set, bar_path, load_velocity_profile]
```

### 7.2 Interfaz del worker (SDK)

```python
class ModuleWorker(Protocol):
    manifest: Manifest

    def handle(self, event: LabEvent, ctx: ModuleContext) -> None:
        """Procesa un evento al que el módulo está suscrito.

        Usa ctx para leer media/calibraciones/timeseries y para escribir
        resultados: ctx.write_metric(), ctx.write_timeseries(), ctx.save_artifact().
        """
```

Reglas:
- Un módulo **solo** escribe a través de `ModuleContext` (que añade `computed_by = "<id>@<version>"`).
- Un módulo no importa otro módulo. Si dos módulos comparten lógica, va al SDK.
- Los paneles del dashboard se registran por id en el manifest y se implementan en `modules/<id>/ui/`.
- Al arrancar, el núcleo valida todos los manifests, registra protocolos y definiciones de métricas, y expone `GET /api/v1/modules`.

---

## 8. Modelo de datos

```mermaid
erDiagram
  ATHLETE ||--o{ SESSION : realiza
  STATION ||--o{ SESSION : captura
  STATION ||--o{ DEVICE : tiene
  DEVICE ||--o{ CALIBRATION : tiene
  SESSION ||--o{ TRIAL : contiene
  TRIAL ||--o{ REP : contiene
  SESSION ||--o{ MEDIA_ASSET : guarda
  SESSION ||--o{ METRIC_VALUE : produce
  METRIC_DEFINITION ||--o{ METRIC_VALUE : define
  SESSION ||--o{ TIMESERIES : registra
```

| Tabla | Campos principales |
|---|---|
| `athletes` | id, alias, sex, height_cm, mass_kg, consent_at, notes (minimizar datos personales) |
| `stations` | id, name, hostname, profile, last_seen, clock_offset_ms |
| `devices` | id, station_id, kind (camera, env, ble_hr, ble_power, contact_mat…), model, serial, config (jsonb) |
| `calibrations` | id, device_id, kind (intrinsic, scale), data (jsonb), created_at |
| `sessions` | id, athlete_id, station_id, module_id, protocol_id, started_at, ended_at, status, env_summary (jsonb), notes |
| `trials` | id, session_id, kind (set, jump, run_bout, bike_position), index, load_kg, params (jsonb) |
| `reps` | id, trial_id, index, t_start_ns, t_end_ns |
| `metric_definitions` | id, module_id, name, unit, better (higher/lower/none), level, description |
| `metric_values` | id, session_id, trial_id?, rep_id?, metric_id, value, provisional (bool), computed_by, created_at |
| `timeseries` (hypertable) | time, session_id, device_id, channel, value |
| `media_assets` | id, session_id, trial_id?, kind (raw_video, annotated_video, fit_file, plot), uri, fps_nominal, pts_uri, calibration_id, sha256 |

Las métricas se guardan como pares genéricos (métrica, valor), de modo que un módulo nuevo **no necesita tablas nuevas** para sus resultados.

---

## 9. Mensajería

### 9.1 Topics MQTT

| Topic | QoS | Contenido |
|---|---|---|
| `lab/{station}/status` | 1, retained | online/offline (LWT), perfil activo, desfase de reloj, temperatura de CPU |
| `lab/{station}/cmd` | 1 | `start_session`, `stop_session`, `set_profile`, `start_capture`, `stop_capture` |
| `lab/{station}/telemetry/{device}/{channel}` | 0 | Lecturas de sensores (temperatura, humedad, pulso, potencia…) |
| `lab/{station}/events` | 1 | `capture.started`, `clip.ready`, `contact.takeoff`, `contact.landing`, `impact` |
| `lab/{station}/live/{module}` | 1 | Resultados en directo calculados en la Pi (p. ej. `vbt.rep`: n.º de rep, VMC, velocidad pico, recorrido, `provisional: true`) |

Payload JSON común: `{"schema": 1, "ts_ns": <int>, "session_id": "<uuid|null>", ...}`.

### 9.2 Eventos internos (cola)

`session.started`, `session.closed`, `clip.uploaded`, `trial.closed`, `fit.imported`, `calibration.updated`.

### 9.3 Subida de clips

`POST /api/v1/media` (multipart): vídeo (H.264, MJPEG o crudo según §3.2) + fichero de pts + metadatos (estación, dispositivo, sesión, ajustes de cámara, calibración vigente). La API guarda el fichero, crea `media_assets` y emite `clip.uploaded`.

### 9.4 API REST (borrador)

`/api/v1/athletes`, `/stations`, `/sessions` (+ `/start`, `/stop`), `/trials`, `/media`, `/metrics`, `/modules`, `/calibrations`; WebSocket `/ws/live/{session_id}` para datos en directo.

---

## 10. Especificación de módulos

### 10.1 Fuerza y VBT (`strength_vbt`) — solo con cámara

La velocidad de la barra se obtiene **siguiendo un marcador en el vídeo**. No se usa encoder.

**Montaje**
- Cámara lateral, perpendicular al plano del movimiento (la barra se mueve en un plano paralelo al sensor), a 2,5–3 m y a la altura media del recorrido. Cuanta más distancia, menos error de perspectiva si la barra se acerca o se aleja.
- Pi y cámara juntas en el mismo soporte (el cable de la cámara es corto). Fondo detrás del marcador lo más uniforme posible.
- **Marcador**: círculo blanco de diámetro conocido (por defecto 80 mm) sobre un cuadrado negro mate, impreso en papel, pegado sobre cartón rígido y fijado con cinta al extremo del manguito de la barra. Su centro es el eje de la barra. Tamaño pensado para que, a ~2,75 m, ocupe unos 28 px de diámetro en 720p y unos 14 px en el stream de baja resolución (con campo de visión de la versión normal de la cámara; recalcular si es gran angular). El proyecto genera la plantilla imprimible en `modules/strength_vbt/assets/`.
- **Escala** (m/px), por orden de preferencia: (1) diámetro del disco olímpico (450 mm) medido en un fotograma al inicio de la sesión, con detección automática (Hough) que el usuario confirma, o marcando dos puntos en el dashboard; (2) diámetro del marcador en el clip de 720p. Se guarda como calibración de la sesión.
- Iluminación: ver §13 (incluye la alternativa a 100 fps si la luz parpadea).

**Modo sin marcador (alternativo)**: seguir el disco exterior entero (círculo de 450 mm, que aparece como círculo o elipse en la imagen) con detección de círculos/elipses. Da la misma información (su centro es el eje de la barra) y su tamaño sirve de escala, pero es menos robusto con fondos complejos, discos de otros tamaños o el disco tapado por el cuerpo. El marcador es el modo por defecto; el modo sin marcador se activa por protocolo.

**Dos cálculos en paralelo**

| | En directo (Pi) | Definitivo (servidor) |
|---|---|---|
| Fuente | Stream `lores` de picamera2 (640×360, canal Y) a 120 fps, mientras el stream principal se graba | Clip 1280×720 @ 120 fps (formato según §3.2) + pts |
| Detección | Umbral + contornos/momentos en una ROI alrededor de la última posición | Ajuste subpíxel del círculo (elipse) tras corregir la distorsión |
| Filtro | Causal (sin mirar al futuro): media móvil corta o Butterworth en tiempo real | Butterworth de 4.º orden con `filtfilt` (sin desfase), corte configurable (6–10 Hz de partida) |
| Salida | MQTT `lab/{station}/live/strength_vbt` → dashboard en < 0,5 s tras acabar la rep, con `provisional: true` | `metric_values` definitivos que sustituyen a los provisionales |
| Presupuesto | ≤ 8 ms por fotograma; medir y publicar los fotogramas descartados | Objetivo < 30 s tras terminar la serie |

**Pipeline común** (funciones compartidas en el SDK, `fitlab_sdk.signal`)
1. Posición del marcador por fotograma (px) con su pts.
2. Corrección de distorsión (calibración intrínseca) y paso a metros con la escala.
3. Filtrado de la posición.
4. Velocidad (diferencias centrales sobre los **pts reales**, nunca sobre 1/fps) y aceleración.
5. Segmentación de repeticiones: fase concéntrica = velocidad vertical > umbral (p. ej. 0,05 m/s) durante ≥ 150 ms; fase excéntrica análoga con signo contrario. Umbrales configurables por ejercicio.
6. Métricas.

**Métricas**
- VMC (velocidad media concéntrica), VMP (velocidad media propulsiva: parte de la fase concéntrica con aceleración ≥ −g), velocidad pico, recorrido, tiempo concéntrico.
- Fase excéntrica (la cámara ve las dos fases): velocidad media y tiempo excéntrico.
- Trayectoria: desviación horizontal máxima y respecto al punto de partida, dibujada sobre el vídeo.
- Pérdida de velocidad en la serie (%) = (VMC de la rep más rápida − VMC de la última) / VMC de la rep más rápida × 100.
- Perfil carga-velocidad individual: regresión lineal VMC vs carga; 1RM estimado = carga a la velocidad mínima umbral (MVT) del ejercicio, **configurable por ejercicio y por atleta**.

**Fuentes de error y cómo controlarlas**
- Perspectiva: marcador y referencia de escala en el mismo plano; cámara lejos y perpendicular.
- Distorsión de la lente: calibración intrínseca obligatoria.
- Desenfoque por movimiento: exposición corta. Si se graba a 100 fps con 10 ms de exposición (para evitar parpadeo), el desenfoque es casi simétrico y el centroide sigue siendo válido.
- Base temporal: pts reales; detectar fotogramas perdidos e interpolar solo huecos de 1 fotograma (más largos → marcar la rep como dudosa).

**Validación sin hardware extra**
1. **Caída libre**: dejar caer desde ~1 m un objeto con el marcador (p. ej. una pelota o un libro) en el plano de la barra y ajustar una parábola a su trayectoria. La g estimada debe estar a ±3 % de 9,81 m/s². Valida a la vez escala, distorsión y base temporal.
2. **Recorrido conocido**: mover la barra entre dos marcas medidas con cinta métrica (p. ej. 50 cm) → error de recorrido ≤ 1 cm.
3. **Coherencia directo vs definitivo**: la VMC en directo y la definitiva difieren ≤ 0,05 m/s; si no, revisar la detección en baja resolución.
4. **Tests sintéticos**: trayectorias generadas con velocidad conocida, ruido y fotogramas perdidos → error de VMC < 2–3 %.
5. Opcional: si en algún momento hay acceso a un dispositivo o app de VBT validados, compararlos como referencia adicional.

**Futuro (opcional)**
- Técnica con pose en el servidor usando la misma cámara lateral: profundidad de sentadilla, inclinación del tronco. Valgo de rodilla y simetría con la cámara recolocada en vista frontal (perfil `strength_vbt_front`, toma aparte).

### 10.2 Saltos y pliometría (`jumps`)

**Métodos de medida con el hardware actual**
- **Vídeo, tiempo de vuelo** (principal): detectar despegue y aterrizaje con keypoints de pie/tobillo (pose en el servidor) o con un marcador impreso pegado en la zapatilla (mismo seguimiento que VBT). Tiempo de vuelo con pts → altura `h = g·t²/8`. A 120 fps, cada fotograma de error ≈ 1 cm en un CMJ típico (~30 cm); interpolar el instante de despegue y aterrizaje entre fotogramas para afinar (120 fps es el máximo de la IMX708).
- **Mecánica de aterrizaje**: valgo y simetría con la cámara en vista frontal (perfil `jumps_front`, toma aparte).
- **Vídeo, velocidad de despegue** (complementario): marcador en un cinturón a la altura de la cadera, seguido como en VBT → velocidad vertical en el despegue → `h = v²/(2g)`. Es una aproximación (la cadera no es exactamente el centro de masas), pero sirve para contrastar el tiempo de vuelo, que se infla si el atleta aterriza con más flexión que al despegar, y para ver la fase de contramovimiento.
- **Saltos con carga** (jump squat con barra): mismo marcador y pipeline que §10.1 → velocidad de despegue, altura y perfil fuerza-velocidad.
- **Alfombra de contacto casera** (opcional, sin compras): dos láminas de papel de aluminio sobre cartón, separadas por espuma o cartón perforado, conectadas al GPIO con los jumpers (entrada con pull-up y antirrebote). Da tiempos de vuelo y de contacto con marcas de tiempo en la Pi y sirve de referencia para validar el vídeo.
- **KY-038** (experimental): detectar el golpe del aterrizaje para cortar clips automáticamente. No sirve para el despegue, que es silencioso.
- **Plataformas de fuerza** (futuro, requiere compra): estándar de referencia. Si son DIY, **no usar HX711** (10–80 Hz); hace falta ≥ 1000 Hz (p. ej. ADC ADS1256). Dos plataformas para asimetrías.

**Protocolos**: CMJ, SJ, Abalakov (CMJ con brazos), DJ, saltos repetidos, unilaterales, saltos con carga (perfil fuerza-velocidad).

**Métricas**
- Altura, tiempo de vuelo, tiempo de contacto.
- RSI (drop jump) = altura (m) / tiempo de contacto (s).
- Asimetría (%) = (lado fuerte − lado débil) / lado fuerte × 100.
- Potencia pico **estimada** (ecuación de Sayers): `P (W) = 60,7 · h (cm) + 45,3 · masa (kg) − 2055`. Marcarla siempre como estimación.
- Seguimiento: CMJ frente a la línea base del atleta con banda de cambio mínimo relevante (p. ej. 0,2 × DE entre atletas o el error típico del test).
- Con plataformas (futuro): altura por impulso, RSImod, fuerza pico, fases excéntrica/concéntrica.

**Validación**
- Caída libre del marcador como en §10.1 (escala y base temporal).
- Si se fabrica la alfombra casera: altura por vídeo vs alfombra en ≥ 20 saltos, diferencia media ≤ 1–2 cm.
- Altura por tiempo de vuelo vs por velocidad de despegue: documentar la diferencia sistemática entre ambos métodos.

### 10.3 Biomecánica carrera y bici (`biomech`)

**Carrera en cinta**
- Cámara lateral, 1280×720 @ 120 fps. Vista trasera: la misma cámara recolocada en una toma aparte (perfil `biomech_run_back`), no simultánea con la lateral.
- Pose 2D en el servidor (`rtmlib`/RTMPose, Sports2D).
- Métricas sagitales: cadencia, tiempo de contacto y de vuelo, overstriding (distancia pie–centro de masas en el contacto inicial), flexión de rodilla en contacto inicial y apoyo medio, inclinación del tronco, oscilación vertical.
- Con la toma trasera: caída de pelvis, valgo de rodilla, cruce de pies.
- Fusión: pulso y potencia por BLE en directo; dinámicas del reloj importando el archivo FIT después de la sesión (los relojes casi nunca emiten esas dinámicas en directo).

**Bike fitting**
- Cámara lateral, 2304×1296 @ ~56 fps. Vista frontal en una toma aparte (perfil `biomech_bike_front`) para la alineación rodilla–pedal.
- **Marcadores adhesivos** (círculos impresos en papel o cinta de alto contraste, sin compras), en el lado del ciclista que ve la cámara. Son más fiables que la pose sin marcadores cuando se ajusta por milímetros:

| Marcador | Punto anatómico / mecánico |
|---|---|
| Hombro | Acromion |
| Codo | Epicóndilo lateral del húmero |
| Muñeca | Apófisis estiloides del cúbito |
| Cadera | Trocánter mayor |
| Rodilla | Epicóndilo lateral del fémur |
| Tobillo | Maléolo lateral |
| Pie | Cabeza del 5.º metatarsiano |
| Talón | Calcáneo (opcional, para el ángulo de tobillo con talón) |
| Pedal | Eje del pedal (en la biela, junto al pedal) |

- **Posición de la biela**: la trayectoria del marcador del pedal es un círculo; se ajusta un círculo a esa trayectoria y su centro es el eje del pedalier. El ángulo de biela en cada fotograma sale de ahí, sin marcador en el pedalier. Así se sabe cuándo la biela está a las 12 (punto muerto superior), a las 3 y a las 6 (punto muerto inferior).
- **Ángulos y medidas** (2D en el plano sagital):

| Medida | Definición | Cuándo se mide |
|---|---|---|
| Extensión de rodilla | Ángulo cadera–rodilla–tobillo | Máximo de la pedalada (cerca del punto muerto inferior) |
| Flexión de rodilla | Ángulo cadera–rodilla–tobillo | Mínimo de la pedalada (cerca del punto muerto superior) |
| Ángulo de cadera cerrado | Ángulo hombro–cadera–rodilla | Mínimo de la pedalada (cerca del punto muerto superior) |
| Ángulo de tronco | Línea cadera–hombro respecto a la horizontal | Media de la pedalada |
| Tobillo | Ángulo rodilla–tobillo–pie | Mínimo, máximo y rango a lo largo de la pedalada |
| Hombro | Ángulo cadera–hombro–codo | Media de la pedalada |
| Codo | Ángulo hombro–codo–muñeca | Media de la pedalada |
| Rodilla sobre el pedal (KOPS) | Distancia horizontal rodilla – eje del pedal (mm, con la escala) | Biela horizontal adelante (a las 3) |
| Recorrido vertical de la cadera | Oscilación vertical del trocánter (mm) | Toda la pedalada (indicador de sillín alto o balanceo) |

- **Cálculo**: extremos de cada pedalada con interpolación parabólica entre fotogramas; resultado = media ± desviación típica de ≥ 10 pedaladas con cadencia estable (la cadencia también sale de la biela). Las pedaladas atípicas se descartan.
- **Toma frontal** (`biomech_bike_front`): desplazamiento lateral de la rodilla durante la pedalada y alineación cadera–rodilla–pie.
- **Escala** para distancias (KOPS, oscilación): longitud conocida en el plano del ciclista, p. ej. la biela (165–175 mm, se introduce en el protocolo) o el diámetro del círculo del pedal (= 2 × longitud de biela).
- Los rangos objetivo los define el fitter en la configuración; **no se codifican en el algoritmo**.
- Informe antes/después de cada ajuste, con potencia y pulso del rodillo/potenciómetro.

**BLE (Bluetooth integrado de la Pi 5; GATT estándar, con `bleak`)**

| Servicio | UUID servicio | Característica |
|---|---|---|
| Heart Rate | 0x180D | Heart Rate Measurement 0x2A37 |
| Cycling Power | 0x1818 | Cycling Power Measurement 0x2A63 |
| Running Speed and Cadence | 0x1814 | RSC Measurement 0x2A53 |
| Cycling Speed and Cadence | 0x1816 | CSC Measurement 0x2A5B |
| Fitness Machine (rodillo) | 0x1826 | Indoor Bike Data 0x2AD2 |

**Limitación actual**: una sola cámara → análisis 2D por toma; las vistas lateral y frontal/trasera no son simultáneas, así que se comparan como tomas distintas del mismo protocolo. El 3D (Pose2Sim + OpenSim) requiere ≥ 2 cámaras sincronizadas y calibradas. Dispositivos solo ANT+ (sin BLE) necesitarían una llave USB ANT+: quedan fuera hasta entonces.

---

## 11. Agente edge (Raspberry Pi)

**Responsabilidades**
- Registro en el servidor y heartbeat (`lab/{station}/status`, con LWT).
- Recibir comandos, cargar perfil, arrancar/parar drivers.
- Grabar en `/dev/shm` con ajustes de cámara **fijos**, por segmentos de `segment_s` segundos, guardar pts, subir cada segmento al servidor mientras se sigue grabando, con reintentos. Respetar `max_buffer_mb` (§3.2); solo como último recurso, persistir en la SD y reintentar.
- Leer sensores de ambiente y publicarlos como telemetría.
- Comprobar el desfase de reloj (chrony) e informarlo; avisar si supera un umbral configurable.
- Desplegado como servicio systemd.

**Cámara (picamera2)**
- `AfMode` manual y `LensPosition` = 1 / distancia en metros (2,5 m → 0,4).
- `ExposureTime` corto (≈ 1000–2000 µs) para evitar movimiento borroso; `AnalogueGain` fijo; balance de blancos fijo (`AwbEnable=False`, `ColourGains`).
- `FrameDurationLimits` acorde a los fps (120 fps → 8333 µs).
- Grabación según la estrategia elegida en §3.2 (la Pi 5 no tiene encoder H.264 por hardware: usar los encoders libav de picamera2 o guardar fotogramas en crudo). Los pts salen siempre de `SensorTimestamp`, sea cual sea el formato.
- La codificación no debe robar CPU al seguimiento en directo: limitar hilos del encoder si hace falta y vigilar temperatura (`vcgencmd measure_temp`) y estrangulamiento (`vcgencmd get_throttled`) en el heartbeat.
- `SensorTimestamp` va en reloj monotónico: guardar el offset con el reloj real (sincronizado) al iniciar cada clip.
- Stream `lores` (YUV420, 640×360) para el seguimiento en directo del marcador de VBT mientras el stream principal se codifica y graba. El seguimiento corre en un hilo/proceso aparte y nunca debe bloquear la grabación.
- Alternativa sin focos (luz con parpadeo): 100 fps con `ExposureTime` = 10 000 µs elimina el parpadeo de 100 Hz de la red de 50 Hz.

**Ejemplo de perfil**

```yaml
profile: strength_vbt
camera:
  width: 1280
  height: 720
  fps: 120
  encoder: libav_h264       # o mjpeg / raw_y, según el benchmark de §3.2
  encoder_preset: ultrafast
  denoise: cdn_off
  autofocus: manual
  lens_position: 0.4        # 1 / distancia en metros
  shutter_us: 1500
  analogue_gain: 4.0
  awb: fixed
  lores: {width: 640, height: 360}
live:
  tracker: bright_circle    # círculo blanco sobre fondo negro (§10.1)
  roi_px: 60                # ventana de búsqueda alrededor de la última posición
  publish_topic: lab/{station}/live/strength_vbt
capture:
  buffer_dir: /dev/shm/fitlab
  segment_s: 10             # cerrar y subir un fichero cada 10 s
  max_buffer_mb: 1024       # presupuesto de RAM para clips (Pi 5 de 4 GB)
sensors:
  env: {driver: bme280, bus: 1, address: 0x76, period_s: 10}
```

---

## 12. Dashboard

- **Base común**: atletas, sesiones, calendario, comparativas, gestión de estaciones y perfiles.
- **Sesión en directo**: estado de la estación, vista previa, datos en vivo (pulso, potencia, temperatura, humedad), botón iniciar/parar.
- **Ficha del atleta**: evolución de las métricas clave de todos los módulos.
- **Fuerza**: velocidad de cada repetición en directo (provisional, de la Pi) que se sustituye por el valor definitivo del servidor; velocidad por repetición (barras), pérdida de velocidad, trayectoria superpuesta en el vídeo, perfil carga-velocidad y 1RM estimado.
- **Saltos**: tendencia de CMJ con banda de cambio mínimo, RSI, asimetrías, perfil fuerza-velocidad.
- **Biomecánica**: vídeo con esqueleto superpuesto sincronizado con gráficas de ángulos; informe de bike fitting antes/después.
- **Lab (Grafana)**: estaciones online, desfase de reloj, temperatura de CPU, ambiente de la sala.

Los paneles de cada módulo se cargan según `panels` del manifest.

---

## 13. Reglas prácticas de captura

- **Iluminación**: a 120 fps la exposición es muy corta → mucha luz. Con lo que hay: aprovechar luz natural y la iluminación de la sala, y comprobar si parpadea (en España la red es de 50 Hz y muchos LED parpadean a 100 Hz, visible en vídeo). Si parpadea, grabar a **100 fps con 10 ms de exposición**: el parpadeo desaparece a cambio de algo más de desenfoque. Focos LED sin parpadeo como mejora opcional (§16).
- Cámara **perpendicular** al plano del movimiento y a distancia fija por estación.
- **Calibración intrínseca** (tablero de ajedrez, OpenCV) una vez por cada combinación de modo/resolución y enfoque que use un perfil (§3.3); repetir si cambia el enfoque. Imprescindible con la versión gran angular.
- **Escala** en cada sesión (disco de 450 mm o diámetro conocido del marcador), guardada como calibración.
- Enfoque, exposición, ganancia y balance de blancos **fijos** durante toda la sesión.
- Red **cableada** para estaciones con vídeo; si no hay punto de red, la Wi‑Fi integrada de la Pi.
- Base temporal siempre desde los **pts**; revisar fotogramas perdidos.

---

## 14. Hoja de ruta

### Fase 0 — Núcleo

- [ ] Montaje de la Pi 5: cable de cámara de Pi 5, refrigeración y fuente (§3.1).
- [ ] Verificaciones de hardware (§15) registradas.
- [x] Benchmark de grabación en la Pi 5 (`edge/scripts/bench_recording.py`): H.264 software vs MJPEG vs crudo en RAM a 1280×720 @ 120 fps durante 60 s, midiendo fotogramas perdidos, CPU y temperatura → ADR con la opción elegida (`docs/adr/0001-recording-format.md`: **A, H.264 por software**).
- [x] Repo con tooling (`uv`, `ruff`, `pytest`, `pre-commit`) y CI básica (incluye `shellcheck`). `pnpm` llega con el dashboard.
- [x] `docker-compose.yml` con mosquitto, db (Timescale), redis (Valkey, ADR 0002), api (HTTPS), grafana. El servicio `dashboard` queda aplazado.
- [x] Modelo de datos (§8) + migraciones Alembic.
- [x] SDK: esquema de manifest, eventos, `ModuleWorker`, `ModuleContext`, utilidades de tiempo.
- [x] API: atletas, estaciones, sesiones (start/stop), subida de media, registro de módulos.
- [x] Puente MQTT ↔ cola de trabajos (el consumidor de la cola y el backend de `ModuleContext` están pendientes).
- [x] chrony: servidor como fuente NTP; agente informa del desfase. Verificado con la Pi real (0,05–0,9 ms).
- [x] Agente edge: registro/heartbeat, comandos, perfiles, driver de cámara (ajustes fijos + pts, libav H.264), driver BME280/BMP280, grabación por segmentos en `/dev/shm` + subida continua con reintentos y presupuesto de RAM, servicio systemd. Verificado con la IMX708 real el 2026-12-09 y el 2026-12-16.
- [ ] Dashboard: atletas, crear sesión, iniciar/parar, reproducir clip con su ambiente. Implementado y desplegado (servido por la API en `/`, 9c2bdff); falta que el equipo lo pruebe de punta a punta en el navegador. Sin sensor de ambiente no hay ambiente en la sesión. `infra/scripts/lab_check.sh` cubre el resto del criterio de "Hecho cuando".
- [x] Grafana: estado de estación y ambiente.
- [x] Instalación automática: `infra/setup_server.sh` (Ubuntu), `infra/scripts/add_station.sh` + `edge/deploy/setup_pi.sh` (Pi), `infra/scripts/verify_server.sh` y `infra/scripts/lab_check.sh`. Todos verificados con el servidor y la Pi reales (`lab_check.sh pi5 --no-env`: LAB OK el 2026-12-16; guía: `docs/instalacion.md`).

**Hecho cuando**: desde el dashboard se inicia una sesión, la Pi graba 10 s a 1280×720 @ 120 fps, el clip aparece reproducible en el dashboard con sus pts y la temperatura/humedad de la sesión, y los pts confirman < 1 % de fotogramas perdidos.

### Fase 1 — Fuerza y VBT solo con cámara

- [ ] Plantilla imprimible del marcador (círculo blanco sobre negro) y del tablero de calibración.
- [ ] Script de calibración intrínseca (tablero de ajedrez) → `calibrations`.
- [ ] Calibración de escala: disco de 450 mm (Hough + confirmación o dos puntos en el dashboard) y diámetro del marcador como alternativa.
- [ ] SDK: filtros, derivadas sobre pts, segmentación de repeticiones (compartido por directo y definitivo).
- [ ] Edge: seguimiento en directo en el stream `lores` + publicación por rep en `lab/{station}/live/strength_vbt`, con medición de tiempo por fotograma.
- [ ] Worker: detección subpíxel en 720p → trayectoria → filtro → velocidad → repeticiones → métricas definitivas.
- [ ] Tests con trayectorias sintéticas (error de VMC < 2–3 %), incluidos ruido y fotogramas perdidos.
- [ ] Script de validación por caída libre (g a ±3 %) y prueba de recorrido conocido (≤ 1 cm).
- [ ] Ejercicios, umbrales y MVT configurables por ejercicio y atleta.
- [ ] Paneles: velocidad en directo por rep, pérdida de velocidad, trayectoria sobre vídeo, perfil carga-velocidad, 1RM estimado.

**Hecho cuando**: durante una serie, la velocidad de cada repetición aparece en el dashboard en menos de 0,5 s tras acabarla; los valores definitivos llegan en menos de 30 s tras la serie y difieren de los provisionales ≤ 0,05 m/s; la prueba de caída libre da g a ±3 % y la de recorrido conocido un error ≤ 1 cm.

### Fase 2 — Saltos

- [ ] Detección de despegue y aterrizaje en vídeo (pose de pie/tobillo o marcador en la zapatilla) con interpolación entre fotogramas.
- [ ] Velocidad de despegue con marcador de cadera (reutiliza el seguimiento de §10.1).
- [ ] Saltos con carga con el pipeline de VBT.
- [ ] Opcional: driver de alfombra de contacto casera por GPIO (antirrebote, marcas de tiempo) + guía de fabricación con aluminio, cartón y jumpers.
- [ ] Experimental: KY-038 para cortar clips por impacto de aterrizaje.
- [ ] Protocolos CMJ, SJ, Abalakov, DJ, unilaterales.
- [ ] Métricas (§10.2), línea base y cambio mínimo relevante.
- [ ] Paneles: tendencia de CMJ, RSI, asimetrías.
- [ ] Toma frontal de aterrizajes (perfil `jumps_front`) con pose para valgo y simetría.

**Hecho cuando**: un CMJ grabado muestra altura, tiempo de vuelo y velocidad de despegue en el dashboard; la diferencia entre los dos métodos de vídeo está documentada; y, si se ha fabricado la alfombra, en ≥ 20 saltos vídeo y alfombra difieren ≤ 1–2 cm de media.

### Fase 3 — Biomecánica

- [ ] Worker GPU con pose 2D (`rtmlib`/RTMPose) y vídeo anotado.
- [ ] Métricas de carrera en cinta (§10.3).
- [ ] Bike fitting con marcadores: seguimiento de marcadores, posición de biela (ajuste de círculo del pedal), segmentación de pedaladas, ángulos y medidas de §10.3, informe antes/después.
- [ ] Driver BLE (pulso, potencia, RSC, CSC, FTMS).
- [ ] Importación de archivos FIT.
- [ ] Panel de vídeo con esqueleto sincronizado con gráficas.

**Hecho cuando**: una sesión de carrera y una de bici generan sus métricas y el informe en el dashboard, con datos BLE/FIT alineados en el tiempo.

### Fase 4 — Ampliaciones

- [ ] Opcional: encoder lineal solo como referencia para validar la VBT por cámara (no hace falta para el directo).
- [ ] Segunda cámara en el 2.º conector de la Pi 5 (vistas lateral y frontal simultáneas) o segunda Pi con perfil fijo.
- [ ] Plataformas de fuerza (ADC ≥ 1000 Hz).
- [ ] 3D multicámara (Pose2Sim + OpenSim).
- [ ] Nuevos módulos (p. ej. sprint con fotocélulas).
- [ ] Almacenamiento S3 compatible y política de retención automática.

---

## 15. Verificaciones de hardware pendientes

Ejecutar en la **Pi 5** (Raspberry Pi OS Lite 64 bits, SSH activado, conectada por cable) y anotar el resultado aquí. Las pruebas 2 y 3 son una comprobación rápida; la decisión final de grabación sale del benchmark de §3.2.

```bash
# 1. Identificar la cámara (imx708, imx708_wide, imx708_noir…) y sus modos
rpicam-hello --list-cameras

# 2. ¿Entrega la cámara 120 fps? (sin comprimir, a RAM; 5 s ≈ 0,8 GB)
rpicam-vid --codec yuv420 --framerate 120 --width 1280 --height 720 \
  --denoise cdn_off --save-pts ts_raw.txt -n -t 5000 -o /dev/shm/prueba.yuv

# 3. ¿Aguanta la compresión por software? (H.264 por libav en la Pi 5; vigilad la CPU con htop)
rpicam-vid --codec libav --libav-format h264 --framerate 120 --width 1280 --height 720 \
  --denoise cdn_off --save-pts ts_h264.txt -n -t 5000 -o /dev/shm/prueba.h264

# Contar fps reales y huecos en cada fichero de pts
for f in ts_raw.txt ts_h264.txt; do python3 - "$f" <<'EOF'
import sys, statistics as s
t = [float(l) for l in open(sys.argv[1]) if l[:1].isdigit()]
d = [b - a for a, b in zip(t, t[1:])]; m = s.median(d)
print(f"{sys.argv[1]}: {len(t)} fotogramas, {1000/m:.1f} fps reales, {sum(x > 1.5*m for x in d)} huecos")
EOF
done
rm -f /dev/shm/prueba.*

# 4. Temperatura y estrangulamiento tras las pruebas (0x0 = sin problemas de alimentación ni temperatura)
vcgencmd measure_temp
vcgencmd get_throttled

# 5. ¿BME280 o BMP280? (activar I2C antes con raspi-config)
i2cdetect -y 1                 # debería aparecer 0x76 o 0x77
i2cget -y 1 0x76 0xD0          # 0x60 = BME280 (con humedad), 0x58 = BMP280

# 6. Chipset del adaptador Wi‑Fi 6 USB (solo si se va a usar)
lsusb
```

| Verificación | Resultado | Fecha |
|---|---|---|
| RAM de la Pi 5 | 4 GB | 2026-11-25 |
| Contenido del kit de la Pi 5 (cable de cámara, refrigeración, fuente) | _pendiente_ | |
| Variante de cámara | `imx708` (normal, no wide ni NoIR). Modos: 1536x864 @ 120,13 fps, 2304x1296 @ 56,03 fps, 4608x2592 @ 14,35 fps (coinciden con §3.2) | 2026-12-09 |
| 120 fps sin comprimir sin pérdida de fotogramas (pts) | _pendiente_ | |
| 120 fps con H.264 por software sin pérdida de fotogramas (pts) | Con el agente (`LibavH264Encoder`, 1280x720, segmentos de 10 s subidos por Wi-Fi mientras graba): **60 s, 7182 fotogramas, 120,12 fps reales, 0 perdidos, hueco máximo 8,34 ms**. Cumple el criterio de §3.2 para la opción A. Falta el benchmark A/B/C completo (ADR 0001) | 2026-12-09 |
| Temperatura / `get_throttled` tras grabar | 65,9 °C y `0x0` tras 60 s grabando (carga media ~1,35); falta una toma larga (varios minutos) | 2026-12-09 |
| BME280 o BMP280 | **No detectado**: `i2cdetect -y 1` vacío y el agente avisa `[Errno 121] Remote I/O error` (I2C activo, `/dev/i2c-1` existe). Falta montarlo o revisar el cableado | 2026-12-09 |
| Chipset Wi‑Fi USB / ¿driver? | _pendiente_ | |
| Identificación de los 3 módulos | _pendiente (fotos)_ | |
| Confirmación KY-038 | _pendiente_ | |
| SO y GPU del ordenador servidor | Ubuntu 24.04 con GNOME, **RTX 4060 Ti 8 GB**, 32 GB de RAM, 16 CPU (corrige el "4070 Ti" anotado el 2026-11-30) | 2026-12-09 |
| VRAM exacta, driver y GPU desde contenedores (`infra/scripts/verify_server.sh`) | 8188 MiB, driver 580.196.07, GPU visible desde contenedores | 2026-12-09 |
| `setup_server.sh` y `verify_server.sh` en el servidor real | Todo en verde (API HTTPS, MQTT TLS, chrony, servicios, GPU) | 2026-12-09 |
| `add_station.sh` y `lab_check.sh` con la Pi real | `lab_check.sh pi5 --no-env`: **LAB OK**. 1 segmento, 1139 fotogramas, 120,12 fps, 0,0 % perdidos, reproducción `video/mp4`, desfase de reloj 0,05 ms | 2026-12-16 |
| Benchmark A/B/C a 1280×720 @ 120 fps (ADR 0001) | A (H.264): 0 % perdidos en 60 s, CPU 35 %, 62 °C. B (MJPEG): 2,4 % perdidos, 78 °C, 1,5 GB. C (crudo): 0 % en 10 s, 1,09 GB. Gana A | 2026-12-16 |
| mosquitto caído en el servidor | Salió con código 255 el 2026-12-15 09:07, justo al reiniciarse la API, y no se reinició solo; se levantó con `docker compose up -d`. Causa sin determinar (avisa de permisos del fichero `acl`) | 2026-12-16 |
| Pi 5 real: SO, `edge/deploy/install.sh` y API de picamera2 | Pi 5 de 4 GB con Raspberry Pi OS 64 bits (Debian 13 trixie), por Wi-Fi. `install.sh` termina bien (picamera2 0.3.39, python3-av 14.2, servicio habilitado). Firmas de `LibavH264Encoder`/`Output` comprobadas; el codificador da el tiempo relativo al primer fotograma | 2026-12-09 |
| Cámara en la Pi 5 real (`rpicam-hello --list-cameras`) | En el conector **CAM1** el autodetectado no la veía (`camera_auto_detect=1`); funciona forzando `camera_auto_detect=0` + `dtoverlay=imx708,cam1` en `/boot/firmware/config.txt` (copia en `config.txt.fitlab-bak`). Las cámaras CSI solo se detectan al arrancar: tras tocar el cable hay que reiniciar | 2026-12-09 |

---

## 16. Mejoras opcionales (nada de esto bloquea las fases 0–3)

**Sin coste** (material que suele haber a mano)
- Marcadores y tableros de calibración impresos en papel; cinta adhesiva.
- Soporte para Pi + cámara improvisado (estantería, trípode de móvil con adaptador, cartón rígido).
- Alfombra de contacto casera: papel de aluminio, cartón, espuma y los jumpers.

**Necesario para la Pi 5, si no viene en el kit**
- Cable de cámara para Pi 5 (22 → 15 pines). Sin él la IMX708 no se puede conectar.
- Refrigeración (Active Cooler o carcasa de Pi 5 con ventilador).
- Fuente oficial de 27 W (la de 15 W sirve solo para pruebas).

**Si en algún momento hay presupuesto**, por prioridad
1. Focos LED sin parpadeo (permiten 120 fps con exposición corta en cualquier sala).
2. Trípode/soporte firme y cable de cámara más largo (versión Pi 5).
3. Sensor de humedad SHT31 o SHT40 (si el sensor resulta ser BMP280).
4. Segunda cámara en el 2.º conector de la Pi 5 (vista frontal simultánea).
5. SSD NVMe con M.2 HAT+ (clips largos sin depender de la RAM), ADS1115, llave USB ANT+.
7. Plataformas de fuerza; encoder lineal como referencia de validación.

---

## 17. Datos y privacidad (RGPD)

- Se guardan vídeos de personas y datos de rendimiento y salud: consentimiento informado por atleta (`athletes.consent_at`), minimización de datos personales, roles de acceso en el dashboard, cifrado de copias de seguridad y política de retención (p. ej. borrar vídeo crudo pasado un plazo y conservar métricas y vídeo anotado).
- Revisarlo con quien lleve protección de datos en el centro antes de usar el lab con atletas reales.

---

## 18. Convenciones de código

- Python 3.11+, tipado en todo el código, `ruff` para lint y formato, `pytest` para tests.
- Configuración por variables de entorno (`.env`, con `.env.example` en el repo). Nunca secretos en el repositorio.
- Commits con Conventional Commits (`feat:`, `fix:`, `docs:`…), cambios pequeños.
- Cada algoritmo de medida en el SDK o en su módulo, con tests sintéticos y tolerancia documentada.
- Versión semántica por módulo; `computed_by` en cada métrica.
- Logs estructurados (JSON) en núcleo, workers y agente.
- Decisiones relevantes como ADR en `docs/adr/NNNN-titulo.md`.

---

## 19. Decisiones tomadas y preguntas abiertas

### Decisiones tomadas

- **Construir solo con el hardware disponible**; las compras son mejoras opcionales.
- **VBT solo con cámara** (sin encoder): marcador impreso, cálculo provisional en directo en la Pi y definitivo en el servidor.
- **Una sola cámara (IMX708) para todo**, sin móviles; las vistas extra son tomas aparte con perfiles propios (§3.3).
- Saltos con vídeo (tiempo de vuelo + velocidad de despegue); alfombra casera opcional como referencia.
- Python en edge, núcleo y workers; React en el dashboard.
- MQTT para telemetría/eventos/comandos; HTTP para subir clips.
- PostgreSQL + TimescaleDB como base única.
- Módulos enchufables con `manifest.yaml`; métricas genéricas sin tablas nuevas por módulo.
- Captura en la Pi, procesado en el servidor.
- **Raspberry Pi 5** como estación móvil con perfiles; la Pi 4 queda de reserva como estación auxiliar opcional.
- En la Pi 5 la compresión de vídeo es por software; el formato de grabación se decide con el benchmark de la fase 0 (§3.2).
- Pi 5 de **4 GB**: grabación comprimida por defecto, crudo solo para tomas cortas, subida por segmentos de 10 s y presupuesto de 1 GB de RAM para clips.
- Vídeo en RAM (`/dev/shm`) y subida inmediata; la SD solo para el sistema.
- 1280×720 @ 120 fps para VBT, saltos y carrera; 2304×1296 para bike fitting.
- Orden de módulos: VBT → saltos → biomecánica.

### Preguntas abiertas

- Qué incluye el kit de la Pi 5 (cable de cámara, refrigeración, fuente de 27 W).
- ~~GPU y sistema operativo del ordenador servidor~~ → RTX 4060 Ti de 8 GB, 32 GB de RAM, Ubuntu 24.04 con GNOME (§22.1); medido el 2026-12-09.
- Qué son los 3 módulos sin identificar.
- BME280 o BMP280; variante exacta de la cámara.
- ¿Uso propio o servicio/producto? Afecta a licencias (evitar AGPL, p. ej. YOLO-pose de Ultralytics, si se comercializa) y al sistema de usuarios.
- Qué relojes y sensores usan los atletas (marcas, BLE/ANT+).
- ¿Hay luz suficiente y sin parpadeo en la sala? Decide entre 120 fps y 100 fps con 10 ms.
- ¿Hay punto de red cableada en la sala?

---

## 20. Glosario

| Término | Significado |
|---|---|
| VBT | Entrenamiento basado en la velocidad |
| VMC (MCV) | Velocidad media concéntrica |
| VMP (MPV) | Velocidad media propulsiva |
| MVT | Velocidad mínima umbral (velocidad a la que se alcanza el 1RM) |
| 1RM | Carga máxima para una repetición |
| CMJ / SJ / DJ | Salto con contramovimiento / squat jump / drop jump |
| RSI | Índice de fuerza reactiva (altura / tiempo de contacto) |
| PMI | Punto muerto inferior del pedal |
| FTMS | Fitness Machine Service (protocolo BLE de rodillos) |
| FIT | Formato de archivo de actividades de relojes y ciclocomputadores |
| pts | Marca de tiempo de presentación de cada fotograma |
| Marcador | Círculo blanco sobre fondo negro, impreso, que la cámara sigue para medir posición y velocidad |
| Caída libre | Prueba de validación: un objeto con marcador que cae debe dar g ≈ 9,81 m/s² |
| LWT | Last Will and Testament (mensaje MQTT al desconectarse) |

---

## 21. Registro de cambios

- 2026-11-25 — Documento inicial: inventario, arquitectura, contrato de módulos, hoja de ruta.
- 2026-11-25 — Restricción de solo hardware disponible. VBT solo con cámara (directo en la Pi + definitivo en servidor, validación por caída libre). Saltos con vídeo y alfombra casera opcional. Compras pasan a mejoras opcionales. Alternativa de 100 fps / 10 ms para luz con parpadeo.
- 2026-11-25 — Todo el vídeo con la IMX708 (sin móviles). Plan de captura por perfil (§3.3) con vistas extra como tomas aparte; calibración intrínseca por modo y enfoque.
- 2026-11-25 — Flujo de uso "grabar y medir solo" (§2.4). VBT: modo sin marcador siguiendo el disco. Bike fitting: lista de marcadores, posición de biela por ajuste de círculo del pedal, tabla de ángulos y medidas, KOPS y cálculo sobre ≥ 10 pedaladas.
- 2026-11-25 — Cambio a Raspberry Pi 5 (Pi 4 de reserva). Sin H.264 por hardware: benchmark de grabación en fase 0 (H.264 software / MJPEG / crudo en RAM). Cable de cámara, refrigeración y fuente de Pi 5. `gpiozero` con `lgpio`. Verificaciones de §15 adaptadas.
- 2026-11-25 — Pi 5 de 4 GB: crudo solo para tomas cortas (~10 s), grabación por segmentos de 10 s con subida continua y presupuesto de RAM de 1 GB.
- 2026-12-02 — Scripts de instalación automática (servidor, Pi, alta de estación, verificación y prueba de punta a punta). La cola pasa a Valkey (ADR 0002), la API sirve HTTPS con el certificado del laboratorio y el agente acepta `API_CA_FILE`. `gen_certs.sh` crea la CA con `keyUsage` (Python ≥ 3.13 lo exige). Dashboard aplazado.
- 2026-12-09 — `setup_server.sh` verificado en el servidor real (Ubuntu 24.04 con GNOME, **RTX 4060 Ti de 8 GB**, driver 580, GPU visible desde contenedores); se corrige el "4070 Ti" de §22. `setup_server.sh` ahora reinicia mosquitto y la API al reemitir el certificado, compara la IP del certificado de forma exacta, acepta `LAN_IP` y comprueba que `nvidia-smi` responde. Driver de cámara: `LibavH264Encoder` (la Pi 5 no tiene H.264 por hardware), modo de sensor fijado por perfil (`sensor_size`), segmentos cortados en fotograma clave con pts de los fotogramas escritos, errores de cámara a `on_error`. `add_station.sh` comprueba SSH, reinicia la Pi una vez si falta I2C; `lab_check.sh --no-env`. `install.sh` probado en la Pi 5 real y las firmas de picamera2 comprobadas; la cámara no se detecta (falta revisar el cableado), así que la grabación, `add_station.sh` y `lab_check.sh` siguen sin probarse con hardware.
- 2026-12-16 — Fase 0 cerrada salvo el sensor de ambiente y el montaje. Benchmark de grabación en la Pi 5 y ADR 0001 (H.264 por software). `bench_recording.py` corregido: usa YUV420 con el modo del sensor fijado y exige que los fotogramas cubran el tiempo medido. Dashboard desplegado en el servidor; `lab_check.sh` con la Pi real: LAB OK.

---

# 22. Anotaciones de integración de repositorios y capacidad del servidor (2026-11-30)

> **Instrucciones para Claude Code:** este apartado concreta qué repositorios externos se pueden aprovechar y cómo hacerlo. Es una guía de integración, no una orden para clonar o incorporar todos los proyectos. Mantén la arquitectura modular y las restricciones de las secciones anteriores. No cambies los contratos de §4–§10 sin proponer un ADR y esperar confirmación.

## 22.1 Hardware y reparto de responsabilidades confirmado

- **Edge:** Raspberry Pi 5 de 4 GB con la única cámara de vídeo del proyecto, la IMX708. La Pi se encarga de capturar, aplicar los perfiles de cámara de §3.3, conservar los `pts`/marcas temporales originales, segmentar los clips y transferirlos al servidor.
- **Procesamiento:** ordenador servidor con **NVIDIA GeForce RTX 4060 Ti (8 GB de VRAM)**, **32 GB de RAM** y CPU potente. Sistema operativo real: Ubuntu 24.04 con escritorio GNOME (la propuesta inicial era Ubuntu Server LTS sin entorno gráfico) y Docker Compose.
- VRAM medida: **8 GB** (`nvidia-smi`, 2026-12-09; el escritorio usa unos 0,4 GB). Hay que dimensionar los workers GPU de la fase 3 con ese límite (RTMPose y vídeo anotado no deben cargarse a la vez sin comprobarlo).
- La Pi no debe ejecutar pose estimation ni procesamiento pesado como requisito. Solo se permite seguimiento ligero en directo cuando aporte valor (por ejemplo, marcador de barra en VBT), sin bloquear la grabación.
- El servidor realiza el procesamiento definitivo de vídeo, pose, biomecánica y cálculo de métricas. La transferencia de clips se hace por HTTP/API o mecanismo equivalente; MQTT queda para comandos, telemetría y eventos, de acuerdo con §4 y §5.
- No diseñar captura simultánea desde varias cámaras. Las vistas frontal, trasera o lateral adicionales siguen siendo tomas separadas recolocando la IMX708.

## 22.2 Repositorios recomendados para uso directo o como dependencias principales

Estos proyectos son candidatos para integrar en el stack. Antes de fijar versiones, comprobar actividad de mantenimiento, compatibilidad con Python/OS, licencia y dependencias transitivas.

| Repositorio | Uso previsto | Decisión de integración |
|---|---|---|
| https://github.com/raspberrypi/picamera2 | Captura y configuración de la IMX708 en la Raspberry Pi | Usar en `edge/agent/drivers/camera.py`; respetar perfiles y benchmark de §3.2–§3.3. |
| https://github.com/opencv/opencv | Procesamiento de imagen, calibración, marcadores y vídeo anotado | Usar donde sea necesario en edge y servidor; evitar duplicar utilidades comunes. |
| https://github.com/Tau-J/rtmlib | Estimación de pose 2D con RTMPose | Evaluar en workers del servidor usando la GPU NVIDIA; medir precisión y rendimiento con vídeos del laboratorio. |
| https://github.com/davidpagnon/Sports2D | Análisis biomecánico 2D | Evaluar para `biomech`; validar ángulos y resultados con protocolos y datos de referencia propios. |
| https://github.com/eclipse-mosquitto/mosquitto | Broker MQTT | Usar como servicio de infraestructura según §5.1. |
| https://github.com/fastapi/full-stack-fastapi-template | Referencia para API y estructura de aplicación | Usar como referencia selectiva, no copiar toda su arquitectura si entra en conflicto con el núcleo modular definido en este documento. |

## 22.3 Repositorios de referencia: adaptar, no incorporar a ciegas

Estos repositorios pueden aportar algoritmos, ejemplos o ideas para los módulos deportivos. Claude Code debe inspeccionar primero el código, licencia, dependencias, entradas/salidas y pruebas. Reutilizar solo componentes aislados que encajen con el SDK de §7.

| Repositorio | Módulo | Uso previsto |
|---|---|---|
| https://github.com/cubecnelson/vbt-analysis | `strength_vbt` | Referencia para análisis VBT, trayectoria y cálculo de velocidad. Adaptar al vídeo, timestamps y validaciones de Fitness Lab. |
| https://github.com/tlancon/barbellcv | `strength_vbt` | Investigar técnicas de detección y seguimiento de barra/marcadores. |
| https://github.com/jgs/barpath-ai | `strength_vbt` | Referencia adicional para trayectoria de barra y análisis visual. |
| https://github.com/miladtulabi/athlete-pose-analysis | `jumps` | Investigar detección de fases del salto y análisis de pose. No dar por válidos sus cálculos sin pruebas propias. |

**Regla de integración:** no importar estos proyectos directamente desde el núcleo ni permitir que escriban en tablas del núcleo. Si se reutiliza código, encapsularlo dentro del módulo correspondiente (`modules/strength_vbt/` o `modules/jumps/`) y exponer resultados mediante el contrato de módulo y el SDK (§7).

## 22.4 Repositorios para infraestructura opcional o fases futuras

| Repositorio | Uso previsto | Decisión |
|---|---|---|
| https://github.com/perfanalytics/pose2sim | Reconstrucción biomecánica 3D con varias cámaras | Reservar para fase 4. No es requisito ni solución para la configuración actual de una sola IMX708. |
| https://github.com/timescale/timescaledb | Series temporales y métricas | Mantener como candidato del stack de §5. Revisar edición, funcionalidades y licencia aplicable antes de desplegar. |
| https://github.com/valkey-io/valkey | Cola/cache compatible con el patrón de Redis | **Adoptado** (ADR 0002) para la cola de trabajos de §5.1. |
| https://github.com/redis/redis | Cola/cache | No asumir que todas las versiones tienen la misma licencia. Comparar la versión concreta y sus condiciones antes de elegirla; Valkey es la alternativa a evaluar. |

## 22.5 Orden de evaluación e integración

Claude Code debe seguir este orden, sin saltarse las fases de §14:

1. **Fase 0 — captura y transporte:** integrar Picamera2 en la Pi; completar benchmark de §3.2; conservar timestamps reales/PTS; implementar subida por segmentos y eventos MQTT. Verificar que la captura no se bloquea por el seguimiento ni por la transferencia.
2. **Fase 0 — base del servidor:** preparar el entorno elegido (propuesta: Ubuntu Server LTS), Docker Compose, API, base de datos, broker y almacenamiento de clips. Confirmar acceso a GPU NVIDIA desde contenedores solo cuando se vaya a usar.
3. **Fase 1 — VBT:** desarrollar primero un pipeline propio y testeable de detección/seguimiento del marcador. Consultar `vbt-analysis`, `barbellcv` y `barpath-ai` como referencias; integrar únicamente piezas justificadas. Comparar la medida provisional de la Pi con el cálculo definitivo del servidor.
4. **Fase 2 — saltos:** desarrollar y validar el cálculo de tiempo de vuelo, altura y RSI con datos sintéticos y vídeos de prueba. Consultar `athlete-pose-analysis` como referencia, sin depender de él como caja negra.
5. **Fase 3 — biomecánica 2D:** evaluar rtmlib y Sports2D en el servidor GPU. Validar calibración, plano de movimiento, ángulos y calidad de pose con protocolos reproducibles.
6. **Fase 4 — 3D:** valorar Pose2Sim y OpenSim solo cuando el proyecto disponga de las vistas/cámaras necesarias y se haya aprobado el cambio de alcance.

## 22.6 Criterios obligatorios antes de incorporar cualquier repositorio

- Leer `README`, licencia (`LICENSE`), dependencias y requisitos de instalación del repositorio original.
- Comprobar compatibilidad con el hardware real: Raspberry Pi OS en edge y el sistema elegido + NVIDIA GPU en servidor.
- No asumir que un repositorio es compatible, mantenido o apto para uso comercial por su mera presencia en esta lista.
- Registrar en la documentación del módulo el repositorio de origen, URL, versión o commit exacto, licencia y modificaciones realizadas.
- No copiar un repositorio entero si basta con reutilizar una función o implementar una alternativa pequeña.
- No incorporar dependencias AGPL u otras licencias con obligaciones incompatibles con el uso previsto sin revisión y aprobación explícitas. Revisar también licencias de modelos y pesos descargados, no solo la licencia del código.
- Mantener pruebas sintéticas con resultados conocidos y tolerancias explícitas para cada algoritmo de medida (§0 y §10).
- Guardar vídeo original, timestamps, calibración, parámetros y versión del algoritmo para poder reprocesar y comparar resultados.
- Si un repositorio contradice una decisión contractual de §4–§10, no adaptar el contrato silenciosamente: proponer ADR.

## 22.7 Lista corta de selección

**Candidatos principales:** Picamera2, OpenCV, rtmlib, Sports2D, Mosquitto y FastAPI Full Stack Template (este último como referencia selectiva).

**Referencias de algoritmos:** VBT Analysis, barbellcv, BarPath AI y Athlete Pose Analysis.

**Opcionales/futuro:** TimescaleDB, Valkey, Redis (sujeto a revisión de licencia) y Pose2Sim (fase 4, multicámara).

La lista no implica que todos deban instalarse desde el primer día. Priorizar una base mínima, verificable y mantenible.

## 22.8 Registro de esta anotación

2026-11-30 — Se añade guía de selección e integración de repositorios. Se confirma servidor con RTX 4070 Ti y 32 GB RAM; se reafirma separación edge/servidor: Raspberry Pi 5 + IMX708 para captura y transferencia, servidor para procesamiento pesado. La selección de SO, VRAM exacta, versiones y licencias queda sujeta a comprobación antes del despliegue. **Corrección (2026-12-09):** la GPU real es una RTX 4060 Ti de 8 GB y el servidor tiene Ubuntu 24.04 con escritorio GNOME.
