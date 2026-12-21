"""Process entry point: wires config, the Redis client, the handler
registry, and the internal API client, then runs the consumer loop
forever (ADR-0044, Phase 1 of worker/docs/plan-worker-scaffolding.md).
"""

from __future__ import annotations

import logging

from worker import config
from worker.consumer import Consumer
from worker.handlers import checklist_pdf_export, echo, minute_pdf_export, observations_pdf_export
from worker.platform import redisclient, storage
from worker.platform.internal_api import InternalAPIClient
from worker.registry import HandlerRegistry


def build_consumer(cfg: config.Config) -> Consumer:
    redis_client = redisclient.new(cfg.redis_url)
    storage_client = storage.new_client(cfg.spaces_key, cfg.spaces_secret, cfg.spaces_region)

    registry = HandlerRegistry()
    registry.register(echo.JOB_TYPE, echo.handle)
    registry.register(
        checklist_pdf_export.JOB_TYPE,
        checklist_pdf_export.build_handler(storage_client, cfg.spaces_bucket),
    )
    registry.register(
        minute_pdf_export.JOB_TYPE,
        minute_pdf_export.build_handler(storage_client, cfg.spaces_bucket),
    )
    registry.register(
        observations_pdf_export.JOB_TYPE,
        observations_pdf_export.build_handler(storage_client, cfg.spaces_bucket),
    )

    internal_api = InternalAPIClient(cfg.internal_api_base_url, cfg.internal_api_secret)

    return Consumer(redis_client, registry, internal_api)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    consumer = build_consumer(config.load())
    consumer.run_forever()


if __name__ == "__main__":
    main()
