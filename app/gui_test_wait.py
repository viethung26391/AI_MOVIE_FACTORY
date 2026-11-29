"""GUI smoke helpers. Only tests import this module; no production side effects."""
import time


def cooperative_wait(ms):
    # Qt's qWait can starve Python workers on Windows. Pump events and yield the GIL.
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        raise RuntimeError('QApplication required')
    deadline = time.monotonic() + ms / 1000
    while True:
        app.processEvents()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(0.01, remaining))


def wait_until(predicate, timeout=5, *, details=lambda: '', interval_ms=20):
    deadline = time.monotonic() + timeout
    while True:
        if predicate():
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError('Timeout: ' + str(details()))
        cooperative_wait(min(interval_ms, remaining * 1000))
