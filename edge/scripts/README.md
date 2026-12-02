# Scripts de verificación en la Pi 5

> La instalación y configuración de la Pi y del servidor está automatizada: ver [`docs/instalacion.md`](../../docs/instalacion.md). `add_station.sh --verify` ejecuta `verify_hardware.sh`.

Ejecutar en la Pi (Raspberry Pi OS Lite 64 bits, SSH, cable de red). Copiar la carpeta con:

```bash
scp -r edge/scripts pi@<ip-de-la-pi>:~/fitlab-scripts
```

## 1. `verify_hardware.sh` (≈ 1 min)

```bash
sudo apt install -y i2c-tools        # si falta
bash ~/fitlab-scripts/verify_hardware.sh 2>&1 | tee verify_$(date +%F).log
```

Salida esperada:
- Modelo `Raspberry Pi 5 Model B`, 4 GB.
- `rpicam-hello --list-cameras` lista `imx708` (o `imx708_wide` / `imx708_noir`) con el modo `1536x864 [120 fps]`.
- Por cada prueba de vídeo: `... real fps ~120, 0 gaps`.
- `throttled=0x0` y temperatura < 70 °C.
- `chip id: 0x60` → BME280, `0x58` → BMP280.

Pegad el log completo en el chat: rellena la tabla de §15.

## 2. `bench_recording.py` (≈ 4 min con `--all`)

Requiere `picamera2` (`sudo apt install -y python3-picamera2`, ya incluido en Raspberry Pi OS).

```bash
cd ~/fitlab-scripts
python3 bench_recording.py --all --seconds 60 --out bench_recording.json
```

Mide A (H.264 software), B (MJPEG) y C (Y crudo en RAM, limitado a 10 s): fotogramas perdidos,
fps reales, CPU, temperatura y `get_throttled`. Criterio de aceptación (§3.2):
**`dropped_pct == 0` durante 60 s con temperatura estable**. Pasadnos `bench_recording.json`
y se redacta `docs/adr/0001-recording-format.md`.

Consejos: ventilador activo puesto, fuente de 27 W y luz suficiente (no afecta al benchmark,
pero sí a que la imagen no sea todo negro con 1,5 ms de exposición).
