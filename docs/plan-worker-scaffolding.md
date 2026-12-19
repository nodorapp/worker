# Plan de arranque — Worker Python (solo plomería)

> Para la sesión local, contra un repo nuevo `nodorapp/worker`. Leer primero ADR-0004 y ADR-0044
> antes de tocar nada. **A propósito, este plan no incluye ningún job real** (ni PDF export ni
> procesamiento de fotos) — eso se construye cuando exista el primer caso concreto; lo de abajo
> es solo el contrato genérico, ya listo para recibirlo.

## Fase 0 — Repo y runtime

- [ ] Repo `nodorapp/worker`, Python (gestor de dependencias uv),
      Dockerfile mínimo.
- [ ] Cliente de Redis Streams (`redis-py`), cliente S3-compatible (`boto3` u otro) apuntando al
      mismo bucket Spaces que ya usa `nodora/api`.
- [ ] CI mínimo (lint + test).

## Fase 1 — Consumer genérico

- [ ] Loop `XREADGROUP` sobre `nodora:jobs:worker` / grupo `nodora-worker`.
- [ ] Registro de handlers por `job_type` (diccionario `str -> callable`), sin ningún handler
      real todavía — solo la estructura de dispatch y un handler "echo"/de prueba para verificar
      el pipeline end-to-end.
- [ ] Manejo de `attempt`, `XAUTOCLAIM` para redelivery de consumers caídos, tope de 3 intentos.
- [ ] Cliente HTTP interno para `POST /internal/jobs/{id}/complete` y `.../fail`, con el secreto
      compartido de servicio-a-servicio.

## Fase 2 — Lado Go

- [ ] Migración: tabla `jobs` (`status`, `result_object_key`, `error_message`, `attempt`,
      timestamps).
- [ ] Paquete `internal/platform/jobqueue` (o nombre similar): `Enqueue(ctx, jobType, payload,
      idempotencyKey)` que inserta la fila + hace `XADD`.
- [ ] Endpoints internos `POST /internal/jobs/{id}/complete` y `.../fail` (auth por secreto
      compartido, no auth de usuario final).
- [ ] Endpoint público `GET /jobs/{id}` para que el cliente haga polling.

## Fase 3 — Verificación end-to-end

- [ ] Con el handler "echo" de Fase 1: encolar desde Go, confirmar que el worker lo recoge,
      llama al callback, y el cliente ve `completed` vía polling. Esto es la prueba de que la
      plomería completa funciona, sin necesidad de ningún job real todavía.
- [ ] Simular un fallo (handler que lanza excepción) y confirmar que el reintento + el tope de
      3 intentos + el `status=failed` final se comportan como se diseñó.

## Diferido (hasta que exista el primer caso concreto)

- El primer `job_type` real (PDF de checklist/minuta, o procesamiento de fotos) y su payload
  específico
- Escalar a más de un replica del worker
- Webhook/push al cliente en vez de polling, si algún job real resulta tardado
