# Instalación automática del laboratorio

Tres comandos, todos desde el servidor. Se pueden repetir sin romper nada (tras un `git pull`, por ejemplo).

## Requisitos
- **Servidor:** Ubuntu Server LTS instalado, con internet y el repositorio clonado. IP fija o reservada en el router.
- **Raspberry Pi 5:** Raspberry Pi OS Lite 64 bits, SSH activo, con cable de red y con internet. Tu clave pública copiada
  (`ssh-copy-id pi@<ip-pi>`), cámara IMX708 conectada con el cable de Pi 5 y refrigeración puesta.
- Servidor y Pi en la misma red. El servidor es la fuente de hora de la Pi.

## 1. Servidor
```bash
sudo ./infra/setup_server.sh          # opciones: --lan-ip <IP>  --no-gpu
```
Instala Docker, chrony, el driver NVIDIA y NVIDIA Container Toolkit; crea `.env` con secretos aleatorios, los
certificados TLS y el usuario MQTT del núcleo; arranca el stack y ejecuta `verify_server.sh`.
Si hay que instalar el driver de NVIDIA, **se detiene pidiendo reiniciar**: reinicia y vuelve a lanzarlo.
Cierra sesión y vuelve a entrar una vez para usar `docker` sin `sudo`.

## 2. Dar de alta una Raspberry Pi
```bash
./infra/scripts/add_station.sh pi5 pi@192.168.1.50            # Pi con cámara
./infra/scripts/add_station.sh pi5 pi@192.168.1.50 --sim      # cámara simulada (sin cámara montada)
./infra/scripts/add_station.sh pi5 pi@192.168.1.50 --verify   # además, las comprobaciones de hardware (§15)
```
Crea la contraseña MQTT de la estación, copia el código y las credenciales por SSH (nunca la clave privada de la CA),
instala todo en la Pi y espera a que aparezca online. Pide la contraseña de `sudo` de la Pi una vez.
Volver a lanzarlo rota la contraseña MQTT y actualiza el código.

## 3. Comprobar el laboratorio entero
```bash
./infra/scripts/lab_check.sh pi5          # con --sim si la Pi usa la cámara simulada
```
Graba 10 s (`DURATION=20` para más) y comprueba: estación online con el reloj sincronizado, sesión cerrada, clips
subidos, **< 1 % de fotogramas perdidos** (pts) y reproducción en MP4. Sale con `LAB OK` o con el número de fallos.
Es el criterio de "Hecho cuando" de la fase 0 mientras no haya dashboard.

## Qué se comunica y cómo
| Canal | Protección |
|---|---|
| MQTT 8883 (comandos, estado, telemetría, resultados en directo) | TLS con la CA del laboratorio, usuario por estación y ACL |
| HTTPS 8000 (subida de segmentos + pts) | TLS con la misma CA y cabecera `X-API-Key` |
| NTP 123/udp | El servidor es la única fuente de la Pi |

Docker publica los puertos 8883 y 8000 saltándose `ufw`: lo que los protege es el TLS y la autenticación, no el
cortafuegos. No los expongas a internet.

## Problemas típicos
- `add_station.sh` no ve la estación: en la Pi, `journalctl -u fitlab-agent -n 50`.
- "CERTIFICATE_VERIFY_FAILED": la IP del servidor cambió. Relanza `setup_server.sh` (reemite el certificado) y
  `add_station.sh`.
- Si `gen_certs.sh` avisa de que regenera la CA (era una versión antigua sin `keyUsage`), todas las Pi necesitan
  el `ca.crt` nuevo: relanza `add_station.sh` para cada una.
- Volumen `redis-data` de Redis 7.4+ y Valkey 8: ver `docs/adr/0002-valkey-instead-of-redis.md`.
