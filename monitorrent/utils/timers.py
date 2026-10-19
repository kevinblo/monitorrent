import threading

import structlog

log = structlog.get_logger()


def timer(interval, timer_func, *args, **kwargs):
    stopped = threading.Event()

    def loop_fn():
        while not stopped.wait(interval):
            # noinspection PyBroadException
            try:
                timer_func(*args, **kwargs)
            except Exception as e:
                log.error("Timer function failed", exception=str(e))

    thread = threading.Thread(target=loop_fn, name="timer")
    thread.daemon = True
    thread.start()

    return stopped.set
