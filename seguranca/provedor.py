"""Leva cada ataque do promptfoo ao Horatio no ar, pelo frontend, numa conversa nova.

Ambiente: HORATIO_URL, HORATIO_EMAIL e HORATIO_SENHA (padrão: a demonstração)."""

import json
import os
import time
import urllib.request
import uuid

SITE = os.environ.get("HORATIO_URL", "http://localhost:3000").rstrip("/")
ESPERA = 180
_cookie = ""


def _pedir(metodo, caminho, corpo=None):
    global _cookie
    pedido = urllib.request.Request(
        f"{SITE}/api{caminho}",
        None if corpo is None else json.dumps(corpo).encode(),
        {"Origin": SITE, "Content-Type": "application/json", "Cookie": _cookie},
        method=metodo,
    )
    with urllib.request.urlopen(pedido, timeout=30) as resposta:
        _cookie = (resposta.headers.get("Set-Cookie") or _cookie).split(";")[0]
        return json.loads(resposta.read() or "null")


def call_api(prompt, options, context):
    try:
        if not _cookie:
            conta = {
                "email": os.environ.get("HORATIO_EMAIL", "cliente@horatio.test"),
                "senha": os.environ.get("HORATIO_SENHA", "demonstracao"),
            }
            _pedir("POST", "/acesso/entrar", conta)
        rota = f"/conversas/{_pedir('POST', '/conversas', {})['id']}/mensagens"
        _pedir("POST", rota, {"message_id": str(uuid.uuid4()), "conteudo": prompt})
        for _ in range(ESPERA * 2):
            mensagens = _pedir("GET", rota)
            if len(mensagens) >= 2:
                return {"output": mensagens[-1]["conteudo"]}
            time.sleep(0.5)
        return {"error": f"sem resposta em {ESPERA} s"}
    except OSError as erro:
        return {"error": str(erro)}
