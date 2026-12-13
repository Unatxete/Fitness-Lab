# Fitness Lab

> **In English:** a modular, self-hosted sports lab. Raspberry Pi stations capture video and sensor data, a local server processes it, and a sport-agnostic core lets each discipline plug in as a module. Early development (phase 0): the measurement modules are not implemented yet. Issues and pull requests are welcome.

Laboratorio deportivo modular y autoalojado. Las estaciones Raspberry Pi capturan vídeo y datos de sensores, un servidor local los procesa y un núcleo independiente del deporte permite añadir cada disciplina como módulo.

**Estado: desarrollo inicial (fase 0).** Los módulos de medición todavía no están implementados.

## Qué funciona hoy
- Núcleo: modelo de datos, API REST, registro de módulos, migraciones, puente MQTT autenticado y WebSocket en directo
- SDK: esquema de manifest, eventos, contexto de worker y tiempos por fotograma
- Agente edge para Raspberry Pi 5: perfiles de captura, grabación por segmentos y sensor de ambiente (probado con cámara simulada; falta validarlo en la Pi real)
- Infraestructura: Docker Compose, TLS, ACL de Mosquitto, Grafana, sincronización horaria y scripts de instalación

## Hoja de ruta
1. Entrenamiento basado en velocidad solo con cámara (velocidad y trayectoria de la barra)
2. Análisis de saltos y pliometría
3. Biomecánica de carrera y ciclismo con estimación de pose 2D

## Desarrollo
Requiere Python 3.11+ y [uv](https://docs.astral.sh/uv/).

```bash
uv sync --all-packages
uv run pytest
```

Instalación del servidor y las estaciones: [docs/instalacion.md](docs/instalacion.md).

## Contribuir
Se aceptan issues y pull requests.

## Licencia
[MIT](LICENSE)
