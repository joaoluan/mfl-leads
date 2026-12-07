"""Acesso ao navegador local compartilhado pelas fontes."""

import json
import os
import subprocess
import time
import urllib.request
import urllib.error
from contextlib import contextmanager


def api(metodo: str, caminho: str, corpo: dict | None = None, *, timeout: int = 90) -> dict:
    pedido = urllib.request.Request(
        os.environ.get("MFL_CAMOFOX_URL", "http://127.0.0.1:9377") + caminho,
        method=metodo, headers={"Content-Type": "application/json"},
        data=json.dumps(corpo).encode() if corpo is not None else None,
    )
    with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
        return json.load(resposta)


@contextmanager
def durante_coleta():
    """Liga o serviço sob demanda e só o desliga se esta coleta o iniciou."""
    servico = "camofox.service"
    iniciado = subprocess.run(["systemctl", "--user", "is-active", "--quiet", servico]).returncode != 0
    if iniciado:
        subprocess.run(["systemctl", "--user", "start", servico], check=True)
    try:
        limite = time.monotonic() + 30
        while True:
            try:
                api("GET", "/health", timeout=2)
                break
            except (urllib.error.URLError, TimeoutError):
                if time.monotonic() >= limite:
                    raise RuntimeError("Camofox não ficou pronto em 30 segundos") from None
                time.sleep(0.5)
        yield
    finally:
        if iniciado:
            subprocess.run(["systemctl", "--user", "stop", servico], check=True)
