import logging


def run_with_watchdog(fn) -> None:
    try:
        fn()
    except KeyboardInterrupt:
        logging.warning("Watchdog: received keyboard interrupt, shutting down.")
