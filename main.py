import sys
import threading

from config import DATA_DIR, ativar_dpi_awareness, registrar_erro

if sys.stdout is None or sys.stderr is None:
    # aberto pelo atalho (pythonw): sem console, as barras de progresso dos downloads iriam quebrar
    DATA_DIR.mkdir(exist_ok=True)
    log = DATA_DIR / "app.log"
    if log.exists() and log.stat().st_size > 2_000_000:
        log.replace(DATA_DIR / "app.log.1")
    sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1)

sys.excepthook = registrar_erro
threading.excepthook = lambda a: registrar_erro(a.exc_type, a.exc_value, a.exc_traceback)
ativar_dpi_awareness()

from app import App  # noqa: E402

if __name__ == "__main__":
    App().iniciar()
