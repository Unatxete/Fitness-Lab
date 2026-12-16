# ADR 0001 — Formato de grabación en la Pi 5: H.264 por software (opción A)

- Estado: aceptado (2026-12-16)
- Contexto: la Pi 5 no tiene codificador H.264 por hardware (CLAUDE.md §3.2). Criterio de aceptación: 0 % de
  fotogramas perdidos a 1280×720 @ 120 fps durante 60 s, con temperatura estable y CPU libre para el seguimiento en directo.
- Medición: `edge/scripts/bench_recording.py`, Pi 5 de 4 GB, IMX708, sensor fijado a 1536×864, YUV420. Datos en `docs/adr/0001-data/`.

| Opción | Duración | Fotogramas | Perdidos | CPU media / máx | Temp. máx | Fichero | Resultado |
|---|---|---|---|---|---|---|---|
| A. libav H.264 (ultrafast) | 60 s | 7198 | 0 % | 34,6 % / 50,4 % | 62,0 °C | 332 MB | **cumple** |
| B. MJPEG | 60 s | 6839 | **2,4 %** | 68,3 % | **77,9 °C** | **1566 MB** | no cumple |
| C. Y crudo en RAM | 10 s | 1182 | 0 % | 6,7 % / 9,0 % | 53,2 °C | 1089 MB | cumple solo en tomas cortas |

`throttled=0x0` en A y C. La primera pasada de B dio 1355 fotogramas sin huecos y el script la marcó como válida: era una captura
cortada a la mitad que el script no detectaba. Se corrigió `bench_recording.py` (exige que los fotogramas cubran el tiempo medido) y B se repitió.

- Decisión: **A es el formato por defecto de todos los perfiles.** Segmentos de 10 s, como ya hace el agente.
  B queda descartada (pierde fotogramas, calienta y supera el presupuesto de RAM). C solo para tomas sueltas muy cortas.
- Consecuencias:
  - C ocupa ~109 MB/s: 10 s ya superan `max_buffer_mb: 1024`. Limitar C a ≤ 8 s, o subir el presupuesto solo para esa toma.
  - A deja ~50 % de CPU libre en el peor momento, suficiente para el seguimiento en directo de §10.1 (a comprobar en la fase 1).
  - Falta una toma larga (varios minutos) para confirmar que la temperatura se estabiliza por debajo de 70 °C.
