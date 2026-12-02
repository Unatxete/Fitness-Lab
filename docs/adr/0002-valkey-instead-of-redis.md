# ADR 0002 — Valkey en lugar de Redis para la cola de trabajos

- Estado: aceptado (2026-12-02)
- Contexto: §5/§5.1 fijan Redis como broker de Dramatiq. Desde Redis 7.4 la licencia ya no es BSD (§22.4 pide
  comprobar la licencia de la versión concreta). Valkey es un fork BSD compatible con el protocolo.
- Decisión: la imagen del servicio `redis` pasa a `valkey/valkey:8-alpine`. El nombre del servicio y `REDIS_URL`
  no cambian, así que Dramatiq y el resto del código siguen igual.
- Consecuencias: los datos de la cola son transitorios (no hay migración). Un volumen `redis-data` creado por
  Redis 7.4+ (RDB v12) **no lo carga Valkey 8**: en una máquina que ya lo tenga, copiar `dump.rdb` y recrear el volumen. Si algún día hay que volver a Redis,
  basta cambiar la imagen.
