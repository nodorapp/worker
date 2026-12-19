# Plan de arranque — Worker Python (solo plomería)

> Para la sesión local, contra un repo nuevo `nodorapp/worker`. Leer primero ADR-0004 y ADR-0044
> antes de tocar nada. **A propósito, este plan no incluye ningún job real** (ni PDF export ni
> procesamiento de fotos) — eso se construye cuando exista el primer caso concreto; lo de abajo
> es solo el contrato genérico, ya listo para recibirlo.

## Fase 0 — Repo y runtime ✅

- [x] Repo `nodorapp/worker`, Python (gestor de dependencias uv),
      Dockerfile mínimo.
- [x] Cliente de Redis Streams (`redis-py`), cliente S3-compatible (`boto3` u otro) apuntando al
      mismo bucket Spaces que ya usa `nodora/api`.
- [x] CI mínimo (lint + test).

## Fase 1 — Consumer genérico ✅

- [x] Loop `XREADGROUP` sobre `nodora:jobs:worker` / grupo `nodora-worker`.
- [x] Registro de handlers por `job_type` (diccionario `str -> callable`), sin ningún handler
      real todavía — solo la estructura de dispatch y un handler "echo"/de prueba para verificar
      el pipeline end-to-end.
- [x] Manejo de `attempt`, `XAUTOCLAIM` para redelivery de consumers caídos, tope de 3 intentos.
      Nota de implementación: un entry de Stream es inmutable, así que el conteo real de
      reintentos no es el campo `attempt` del envelope (que Go escribe en 0 y nunca vuelve a
      tocar) sino el delivery-count propio de Redis para ese entry (vía `XPENDING`).
- [x] Cliente HTTP interno para `POST /internal/jobs/{id}/complete` y `.../fail`, con el secreto
      compartido de servicio-a-servicio. Decisión de implementación (no estaba fijada en
      ADR-0044): el secreto va en un header `X-Internal-Secret`, deliberadamente distinto del
      esquema `Authorization: Bearer <JWT>` de usuario final (ADR-0019), para que los dos
      mecanismos de auth nunca se puedan confundir. El worker lee esto de
      `INTERNAL_API_BASE_URL`/`INTERNAL_API_SECRET` — la Fase 2 (lado Go) debe exponer el
      endpoint bajo ese mismo header.

## Fase 2 — Lado Go ✅

- [x] Migración: tabla `jobs` (`status`, `result_object_key`, `error_message`, `attempt`,
      timestamps). `nodora/api`, `internal/migrations/00013_jobs.sql`, en la rama `feature/worker`.
- [x] Paquete `internal/platform/jobqueue` (o nombre similar): `Enqueue(ctx, jobType, payload,
      idempotencyKey)` que inserta la fila + hace `XADD`.
- [x] Endpoints internos `POST /internal/jobs/{id}/complete` y `.../fail` (auth por secreto
      compartido vía header `X-Internal-Secret`, ver nota de Fase 1 — no auth de usuario final).
- [x] Endpoint público `GET /jobs/{id}` para que el cliente haga polling. Nota de implementación:
      sin ownership check — mismo patrón ya usado en `nodora/api` para `DownloadURL` (un UUID
      no adivinable es el único gate), ya que `Enqueue` no recibe contexto de caller/organización.
      Ver `nodora/api`'s `plan.md`, Fase 10, para la verificación completa (tests contra Postgres
      y Redis reales + smoke test HTTP manual).

## Fase 3 — Verificación end-to-end ✅

- [x] Con el handler "echo" de Fase 1: encolar desde Go, confirmar que el worker lo recoge,
      llama al callback, y el cliente ve `completed` vía polling. Esto es la prueba de que la
      plomería completa funciona, sin necesidad de ningún job real todavía.
- [x] Simular un fallo (handler que lanza excepción) y confirmar que el reintento + el tope de
      3 intentos + el `status=failed` final se comportan como se diseñó.

Verificado con los dos binarios reales corriendo a la vez (Go en `nodorapp/api`, el consumer de
Python en `nodorapp/worker`) contra Postgres/Redis desechables, no con mocks de ningún lado:
`jobqueue.Queue.Enqueue` encoló un job `echo` y uno `boom` (handler de prueba que siempre lanza,
registrado solo para esta verificación — no es parte del set de handlers real que
`worker.main.build_consumer` instala); el consumer real (`worker.consumer.Consumer`) los recogió
por `XREADGROUP`, llamó de vuelta a los endpoints internos reales con el `X-Internal-Secret` real,
y `GET /jobs/{id}` (con un access token real, HMAC-firmado con el mismo secreto que usa
`auth.RequireAuth`) devolvió `completed` con `result_object_key="echo/phase3-e2e"` para el
primero y, tras exactamente 3 invocaciones del handler (confirmadas por un contador en el propio
handler de prueba, redelivery forzado con `CLAIM_MIN_IDLE_MS=0` en vez de esperar el timeout real),
`failed` con el `error_message` del handler para el segundo. Infraestructura desechable (ambos
contenedores, el binario de Go, el puerto temporal usado porque el `:8080` de este equipo ya
tenía la instancia de desarrollo real corriendo) limpiada después; no se tocó la base de datos de
desarrollo real en ningún momento.

## Diferido (hasta que exista el primer caso concreto)

- El primer `job_type` real (PDF de checklist/minuta, o procesamiento de fotos) y su payload
  específico
- Escalar a más de un replica del worker
- Webhook/push al cliente en vez de polling, si algún job real resulta tardado
