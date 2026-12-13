# Fitness Lab

A modular, self-hosted sports lab. Raspberry Pi stations capture video and sensor data, a local server processes it, and a sport-agnostic core lets each discipline plug in as a module.

**Status: early development (phase 0).** The measurement modules are not implemented yet.

## What works today
- Core: data model, REST API, module registry, migrations, authenticated MQTT bridge and live WebSocket
- SDK: manifest schema, events, worker context, frame timing
- Edge agent for Raspberry Pi 5: capture profiles, segmented recording, environment sensor (tested with a simulated camera; real Pi validation pending)
- Infrastructure: Docker Compose stack, TLS, Mosquitto ACLs, Grafana, time sync, install scripts

## Roadmap
1. Camera-only velocity-based training (bar speed and path)
2. Jump and plyometric analysis
3. Running and cycling biomechanics with 2D pose estimation

## Development
Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --all-packages
uv run pytest
```

Server and station setup (in Spanish): [docs/instalacion.md](docs/instalacion.md).

## Contributing
Issues and pull requests are welcome.

## License
[MIT](LICENSE)
