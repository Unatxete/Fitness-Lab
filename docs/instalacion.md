# Instalación automática del laboratorio

Tres comandos, todos desde el servidor. Se pueden repetir sin romper nada (tras un `git pull`, por ejemplo).
Estado: el paso 1 está **verificado en el servidor real** (2026-12-09). Los pasos 2 y 3 solo se han probado con
estación simulada: el primer uso con la Pi real hay que registrarlo en CLAUDE.md §15.

## Requisitos
- **Servidor:** Ubuntu 24.04 (Server o Desktop), con internet y el repositorio clonado. IP fija o reservada en el
  router. Si tiene varias tarjetas de red, indica la del lab con `--lan-ip <IP>` (o `export LAN_IP=<IP>`).
- **Raspberry Pi 5:** Raspberry Pi OS Lite 64 bits grabado con Raspberry Pi Imager (usuario con `sudo`, SSH
  activado), con **cable de red y con internet** (el setup instala paquetes con `apt` y `pip`). La Pi 5 no tiene
  reloj propio: si la hora está muy desfasada, `apt` puede quejarse hasta que chrony sincronice.
  Cámara IMX708 conectada con el cable de Pi 5 y refrigeración puesta.
- Servidor y Pi en la misma red (en este lab, `10.10.10.0/24`). El servidor es la fuente de hora de la Pi.
- Tu clave SSH copiada a la Pi, **desde el servidor**: `ssh-copy-id <usuario>@<ip-pi>`.

## 1. Servidor
```bash
sudo ./infra/setup_server.sh          # opciones: --lan-ip <IP>  --no-gpu
```
Instala Docker, chrony, el driver NVIDIA y NVIDIA Container Toolkit; crea `.env` con secretos aleatorios, los
certificados TLS y el usuario MQTT del núcleo; arranca el stack y ejecuta `verify_server.sh`.
- Si hay que instalar el driver de NVIDIA, **se detiene pidiendo reiniciar**: reinicia y vuelve a lanzarlo. Con
  Secure Boot activado, acepta *Enroll MOK* en el arranque; si no, el driver no carga y `nvidia-smi` falla.
- Cierra sesión y vuelve a entrar una vez para usar `docker` sin `sudo`.
- Comprobación suelta en cualquier momento: `./infra/scripts/verify_server.sh`.

## 2. Dar de alta una Raspberry Pi
```bash
./infra/scripts/add_station.sh pi5 <usuario>@<ip-pi>            # Pi con cámara
./infra/scripts/add_station.sh pi5 <usuario>@<ip-pi> --sim      # cámara simulada (sin cámara montada)
./infra/scripts/add_station.sh pi5 <usuario>@<ip-pi> --verify   # además, las comprobaciones de hardware (§15)
```
Crea la contraseña MQTT de la estación, copia el código y las credenciales por SSH (nunca la clave privada de la CA),
instala todo en la Pi y espera a que aparezca online. Pide la contraseña de `sudo` de la Pi una vez.
- La primera conexión SSH acepta la huella de la Pi automáticamente. Si regrabas la Pi con la misma IP, SSH se
  queja de que la huella cambió: el script imprime el `ssh-keygen -R <ip>` que hace falta.
- Activar I2C (sensor de ambiente) exige reiniciar la Pi: si falta `/dev/i2c-1`, el script **reinicia la Pi una vez**
  y espera a que vuelva.
- Con `--verify`, el log de hardware queda en la Pi, en `/var/log/fitlab/verify_<fecha>.log`.
- Volver a lanzarlo rota la contraseña MQTT y actualiza el código. Si falla a medias, relánzalo entero.

## 3. Comprobar el laboratorio entero
```bash
./infra/scripts/lab_check.sh pi5          # con --sim si la Pi usa la cámara simulada
```
Graba 10 s (`DURATION=20` para más) y comprueba: estación online con el reloj sincronizado, sesión cerrada, clips
subidos, **< 1 % de fotogramas perdidos** (pts) y reproducción en MP4. Sale con `LAB OK` o con el número de fallos.
Con `--no-env` no falla por la falta de datos del sensor BME280 (si aún no está montado).
Es el criterio de "Hecho cuando" de la fase 0 mientras no haya dashboard.

## Qué se comunica y cómo
| Canal | Protección |
|---|---|
| MQTT 8883 (comandos, estado, telemetría, resultados en directo) | TLS con la CA del laboratorio, usuario por estación y ACL |
| HTTPS 8000 (subida de segmentos + pts) | TLS con la misma CA y cabecera `X-API-Key` |
| NTP 123/udp | El servidor es la única fuente de la Pi |

Docker publica los puertos 8883 y 8000 saltándose `ufw`: lo que los protege es el TLS y la autenticación, no el
cortafuegos. No los expongas a internet.

## Si la cámara no se detecta
`rpicam-hello --list-cameras` debe listar `imx708`. Si dice "No cameras available":
1. Las cámaras CSI de la Pi 5 solo se detectan **al arrancar**: conecta o recoloca el cable con la Pi apagada (cable de
   Pi 5, 22→15 pines, bien encajado) y reinicia.
2. Si sigue sin aparecer, fuerza el controlador del sensor (en esta Pi, con la cámara en el conector **CAM1**, el
   autodetectado no la veía y esto lo arregló; usa `cam0` si está en el otro conector):
   ```bash
   sudo cp /boot/firmware/config.txt /boot/firmware/config.txt.fitlab-bak
   sudo sed -i 's/^camera_auto_detect=1/camera_auto_detect=0/' /boot/firmware/config.txt
   echo 'dtoverlay=imx708,cam1' | sudo tee -a /boot/firmware/config.txt   # al final, bajo [all]
   sudo reboot
   ```
   Si el overlay no ayuda, en `dmesg | grep imx708` aparece `failed to read chip id`: el problema es el cable o el contacto.
   Con la versión gran angular el overlay es `imx708_wide`.

## Subida de vídeo por Wi-Fi
El agente graba a unos 12 Mbit/s y sube cada segmento mientras sigue grabando. Por el Wi-Fi del hotspot la subida va algo
más lenta que la grabación (en una toma de 60 s, dos segmentos llegaron 15-20 s después de parar): no se pierde nada,
pero se forma cola en la RAM de la Pi (máximo 1 GB). `lab_check.sh` espera a que llegue todo el vídeo antes de juzgarlo.
Para tomas largas usa **cable de red**.

## Si cambia la IP del servidor
La IP va dentro del certificado y en la configuración de cada Pi. Reserva la IP en el router para que no cambie. Si
cambia de todos modos (otra red, otro router):
1. En el servidor: `sudo ./infra/setup_server.sh --lan-ip <IP-nueva>`. Reemite el certificado y **reinicia mosquitto y
   la API** para que lo carguen.
2. Para cada Pi: `./infra/scripts/add_station.sh <id> <usuario>@<ip-pi>`.

## Problemas típicos
- `add_station.sh` no ve la estación: en la Pi, `journalctl -u fitlab-agent -n 50`. El agente abre la cámara al empezar
  una grabación, no al arrancar: si la cámara falla, el agente publica un evento `capture.error` por MQTT, lo
  escribe en su log y `lab_check.sh` falla con "no segment arrived within 30 s".
- "CERTIFICATE_VERIFY_FAILED": la IP del servidor cambió. Ver la sección anterior.
- `chronyc waitsync` del setup de la Pi puede tardar hasta unos 5 minutos si el servidor aún no está sincronizado.
- Si `gen_certs.sh` avisa de que regenera la CA (era una versión antigua sin `keyUsage`), todas las Pi necesitan
  el `ca.crt` nuevo: relanza `add_station.sh` para cada una.
- La unidad systemd de la Pi limita la memoria a 2 GB y cuenta `/dev/shm` (el búfer de vídeo, 1 GB como máximo).
- Volumen `redis-data` de Redis 7.4+ y Valkey 8: ver `docs/adr/0002-valkey-instead-of-redis.md`.
