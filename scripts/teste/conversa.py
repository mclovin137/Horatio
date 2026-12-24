#!/usr/bin/env python3
"""Uma conversa inteira no sistema em modo demonstração, pelo frontend, como o navegador faz: login,
pergunta, rastreio, chamado, resposta do atendente e as portas que devem estar fechadas.
Só a biblioteca padrão. Uso: conversa.py [endereço do frontend]"""

import json
import sys
import time
import urllib.error
import urllib.request
import uuid

SITE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000").rstrip("/")


class Navegador:
    def __init__(self):
        self.cookie = ""

    def pedir(self, metodo, caminho, corpo=None, origem=SITE):
        dados = None if corpo is None else json.dumps(corpo).encode()
        cabecalhos = {"Origin": origem, "Content-Type": "application/json", "Cookie": self.cookie}
        pedido = urllib.request.Request(f"{SITE}/api{caminho}", dados, cabecalhos, method=metodo)
        try:
            resposta = urllib.request.urlopen(pedido, timeout=30)
        except urllib.error.HTTPError as erro:
            return erro.code, None
        if novo := resposta.headers.get("Set-Cookie"):
            self.cookie = novo.split(";")[0]
        texto = resposta.read()
        return resposta.status, json.loads(texto) if texto else None

    def entrar(self, quem):
        status, _ = self.pedir(
            "POST", "/acesso/entrar", {"email": f"{quem}@horatio.test", "senha": "demonstracao"}
        )
        assert status == 200, f"login de {quem}: {status}"
        return self

    def mensagens(self, conversa):
        return self.pedir("GET", f"/conversas/{conversa}/mensagens")[1]

    def dizer(self, conversa, texto):
        antes = len(self.mensagens(conversa))
        corpo = {"message_id": str(uuid.uuid4()), "conteudo": texto}
        assert self.pedir("POST", f"/conversas/{conversa}/mensagens", corpo)[0] == 202
        return self.esperar(conversa, antes + 2)

    def esperar(self, conversa, quantas):
        for _ in range(120):
            lista = self.mensagens(conversa)
            if len(lista) >= quantas:
                print("<", lista[-1]["conteudo"][:110].replace("\n", " "))
                return lista[-1]["conteudo"]
            time.sleep(0.5)
        raise AssertionError("sem resposta em 60 s")


cliente, operador = Navegador().entrar("cliente"), Navegador().entrar("operador")
conversa = cliente.pedir("POST", "/conversas", {})[1]["id"]

assert "trânsito" in cliente.dizer(conversa, "onde está a nota 1001?")
assert cliente.dizer(conversa, "qual o prazo para reclamar de avaria?")
assert "chamado" in cliente.dizer(conversa, "quero falar com um atendente")

[chamado] = [c for c in operador.pedir("GET", "/atendente/chamados")[1] if c["conversa_id"] == conversa]
rota = f"/atendente/chamados/{chamado['id']}/resposta"
assert operador.pedir("POST", rota, {"resposta": "A coleta sai hoje."})[0] == 204
assert "A coleta sai hoje." in cliente.esperar(conversa, 7)

fechadas = {
    "sem login": (Navegador().pedir("GET", "/conversas")[0], 401),
    "cliente na central": (cliente.pedir("GET", "/atendente/chamados")[0], 403),
    "conversa de outra pessoa": (operador.pedir("GET", f"/conversas/{conversa}/mensagens")[0], 404),
    "outra origem": (cliente.pedir("POST", "/conversas", {}, origem="https://mau.test")[0], 403),
}
for nome, (veio, esperado) in fechadas.items():
    assert veio == esperado, f"{nome}: {veio}, esperava {esperado}"
print("conversa completa")
