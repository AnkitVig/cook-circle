"""Background worker entrypoint.

Job leasing (FOR UPDATE SKIP LOCKED) and the outbox land with the first feature that needs them.
"""

import structlog

log = structlog.get_logger()


def main() -> None:
    log.info("worker.start", jobs_registered=0)


if __name__ == "__main__":
    main()
