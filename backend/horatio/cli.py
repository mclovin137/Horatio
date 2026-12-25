"""Comandos de operação (`horatio`) e dos evals (`horatio-evals`).

Cada comando importa só o que usa, para `horatio --help` e `horatio migrate` não carregarem
modelos de embedding à toa. A montagem do sistema fica em `horatio/composicao.py`.
"""

import logging
from pathlib import Path
from typing import Annotated

import typer

from horatio.nucleo.config import config

app = typer.Typer(help="Horatio: comandos de operação.", no_args_is_help=True)
evals = typer.Typer(help="Horatio: evals com modelos reais (fora do pytest).", no_args_is_help=True)
app.add_typer(evals, name="evals")
cache = typer.Typer(help="Cache da busca.", no_args_is_help=True)
app.add_typer(cache, name="cache")
historico = typer.Typer(help="Prazo do histórico do chat.", no_args_is_help=True)
app.add_typer(historico, name="historico")


def _configurar_logs() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # O INFO do httpx escreve a URL inteira, e a busca do Ariel leva a nota e o CT-e nela.
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _gravar_em_arquivo(relatorio, saida: Path | None) -> None:
    """A rodada em JSON, para `horatio-evals comparar`."""
    import json

    if saida is None or relatorio is None:
        return
    conteudo = {
        "contexto": relatorio.contexto,
        "resumo": relatorio.resumo,
        "casos": relatorio.casos,
    }
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps(conteudo, ensure_ascii=False, default=str), encoding="utf-8")


Saida = Annotated[Path | None, typer.Option(help="Grava também a rodada neste JSON.")]


def _salvar(eval: str, relatorio, *, sem_salvar: bool) -> None:
    """Grava a execução completa no banco do `.env`, para a Tela de Avaliação mostrar."""
    if sem_salvar:
        return
    if relatorio is None:
        typer.echo("execução não gravada: a rodada não gerou relatório")
        return
    import psycopg

    from horatio.evals.execucoes import salvar_completa
    from horatio.nucleo.banco import conectar

    try:
        with conectar(config().database_url, autocommit=True) as conn:
            execucao_id = salvar_completa(
                conn,
                eval,
                contexto=relatorio.contexto,
                resumo=relatorio.resumo,
                casos=relatorio.casos,
            )
    except psycopg.Error as exc:
        typer.echo(f"execução não gravada: {exc}")
        return
    typer.echo(f"execução gravada: {execucao_id}")


@app.command()
def migrate() -> None:
    """Cria as tabelas da fila, das Conversas e do LangGraph (checkpointer e Store)."""
    from horatio.nucleo.migracao import migrar

    aplicadas = migrar(config().database_url)
    typer.echo(f"migrações aplicadas: {', '.join(aplicadas) or 'nenhuma nova'}")


@app.command()
def ingest(
    embedder: str = typer.Option(None, help="minilm | openai (padrão: EMBEDDER do .env)"),
    chunker: str = typer.Option(None, help="recursivo | markdown | semantico"),
    todas: bool = typer.Option(False, "--todas", help="Ingere as seis combinações."),
    sem_colbert: bool = typer.Option(False, "--sem-colbert", help="Não gera o vetor ColBERT."),
    recriar: bool = typer.Option(False, "--recriar", help="Apaga a coleção e indexa tudo."),
    pasta: Annotated[Path | None, typer.Option(help="Outra pasta de documentos.")] = None,
) -> None:
    """Indexa no Qdrant os documentos novos ou mudados, numa coleção por (embedder, chunker)."""
    from qdrant_client import QdrantClient

    from horatio.rag.chunkers import criar_chunker
    from horatio.rag.colecao import todas_as_combinacoes
    from horatio.rag.embedders import criar_embedder
    from horatio.rag.ingestao import PASTA_PADRAO, ingerir

    cfg = config()
    client = QdrantClient(url=cfg.qdrant_url)
    combinacoes = (
        todas_as_combinacoes() if todas else [(embedder or cfg.embedder, chunker or cfg.chunker)]
    )
    for nome_embedder, nome_chunker in combinacoes:
        emb = criar_embedder(nome_embedder, cfg)
        chk = criar_chunker(nome_chunker, embed=emb.embed)
        r = ingerir(
            pasta or PASTA_PADRAO, client, emb, chk, com_colbert=not sem_colbert, recriar=recriar
        )
        typer.echo(
            f"{nome_embedder} + {nome_chunker}: {r.chunks} trechos; documentos: {r.indexados} "
            f"indexado(s), {r.iguais} sem mudança, {r.removidos} removido(s)"
        )


@cache.command("limpar")
def cache_limpar() -> None:
    """Esquece os trechos guardados. Rode ao publicar mudanças no código da busca ou no prompt do
    filtro: mudanças nos documentos e na configuração já são percebidas sozinhas."""
    from horatio.nucleo.banco import conectar
    from horatio.rag.cache import limpar

    with conectar(config().database_url, autocommit=True) as conn:
        typer.echo(f"perguntas esquecidas: {limpar(conn)}")


@historico.command("situacao")
def historico_situacao() -> None:
    """Quantas conversas existem, quantas já venceram e quantas ficam por causa de um chamado."""
    from horatio.composicao import prazos_do_historico
    from horatio.conversas.historico import situacao
    from horatio.nucleo.banco import conectar

    prazos = prazos_do_historico(config())
    with conectar(config().database_url, autocommit=True) as conn:
        agora = situacao(conn, prazos)
    for nome, dias in (("prazo", prazos.dias), ("prazo com chamado", prazos.com_chamado)):
        typer.echo(f"{nome}: {f'{dias} dias' if dias else 'não apaga'}")
    typer.echo(f"conversas: {agora.conversas}")
    typer.echo(f"vencidas, que serão apagadas: {agora.vencidas}")
    typer.echo(f"paradas além do prazo, mas com chamado: {agora.guardadas_por_chamado}")


@historico.command("apagar")
def historico_apagar(
    sim: bool = typer.Option(False, "--sim", help="Não pede confirmação."),
) -> None:
    """Apaga agora as conversas vencidas, sem volta. O worker já faz isso de hora em hora."""
    from horatio.composicao import prazos_do_historico
    from horatio.conversas.historico import apagar_vencidas, situacao
    from horatio.nucleo.banco import conectar

    prazos = prazos_do_historico(config())
    with conectar(config().database_url, autocommit=True) as conn:
        vencidas = situacao(conn, prazos).vencidas
        if vencidas and not sim:
            typer.confirm(f"Apagar {vencidas} conversa(s) para sempre?", abort=True)
        total = 0
        while apagadas := apagar_vencidas(conn, prazos):
            total += apagadas
    typer.echo(f"conversas apagadas: {total}")


@app.command("gerar-chave")
def gerar_chave() -> None:
    """Imprime uma chave aleatória para CHAVE_DAS_SESSOES."""
    import secrets

    typer.echo(secrets.token_urlsafe(48))


@app.command()
def api(host: str = "0.0.0.0", port: int = 8000) -> None:
    """Sobe a API HTTP (FastAPI). Com `--host ::`, escuta IPv6 e IPv4 na mesma porta: há
    redes internas só com IPv6 em que o healthcheck chega por IPv4."""
    import uvicorn

    from horatio.composicao import montar_api

    _configurar_logs()
    aplicacao = montar_api(config())
    # Nunca o uvloop: fechar a conexão do LISTEN logo depois de abrir, como faz um navegador que sai
    # da página, aborta o processo inteiro. Ver tests/integracao/test_quedas_do_stream.py.
    laco = "asyncio"
    if host != "::":
        uvicorn.run(aplicacao, host=host, port=port, loop=laco)
        return
    servidor = uvicorn.Server(uvicorn.Config(aplicacao, host=host, port=port, loop=laco))
    sock = _socket_ipv6_e_ipv4(port)
    logging.getLogger(__name__).info("api escutando em [::]:%d, IPv6 e IPv4", port)
    servidor.run(sockets=[sock])


def _socket_ipv6_e_ipv4(port: int):
    """Um socket em `::` que aceita IPv6 e IPv4 (este chega como `::ffff:a.b.c.d`). Quando o
    próprio uvicorn abre `::`, o asyncio liga o IPV6_V6ONLY, e o IPv4 fica de fora."""
    import socket

    sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    sock.bind(("::", port))
    return sock


@app.command()
def worker(uma_vez: bool = typer.Option(False, "--uma-vez", help="Esvazia a fila e sai.")) -> None:
    """Consome a fila, executa o grafo e publica os eventos por NOTIFY."""
    from horatio.composicao import montar_executor, montar_manutencao
    from horatio.fila.worker import rodar_worker

    _configurar_logs()
    cfg = config()
    rodar_worker(
        cfg.database_url,
        montar_executor(cfg),
        uma_vez=uma_vez,
        manutencao=montar_manutencao(cfg),
    )


def _ligar_prompts_do_langfuse() -> None:
    """O eval mede o prompt que está em produção: liga a fonte do Langfuse antes de carregar
    qualquer prompt (no agente, quem liga é o `Sistema`)."""
    from horatio.observabilidade.langfuse import Observabilidade

    Observabilidade(config())


@evals.command("rag")
def evals_rag(
    so_retrieval: bool = typer.Option(
        False, "--so-retrieval", help="Só Recall@5 e MRR, sem gerador nem juiz."
    ),
    amostra: int = typer.Option(None, "--amostra", help="Usa só as N primeiras perguntas."),
    sem_salvar: bool = typer.Option(False, "--sem-salvar", help="Não grava a execução."),
    saida: Saida = None,
) -> None:
    """Recall@5 e MRR por variante (embedder, chunker, reranker, self-querying) e juiz."""
    from horatio.evals.rag import rodar

    _ligar_prompts_do_langfuse()
    relatorio = rodar(config(), so_retrieval=so_retrieval, amostra=amostra)
    _gravar_em_arquivo(relatorio, saida)
    if amostra is not None:
        typer.echo("execução parcial (--amostra) não é gravada")
        return
    _salvar("rag", relatorio, sem_salvar=sem_salvar)


@evals.command("agente")
def evals_agente(
    amostra: int = typer.Option(None, "--amostra", help="Usa só os N primeiros cenários."),
    sem_salvar: bool = typer.Option(False, "--sem-salvar", help="Não grava a execução."),
    particao: str = typer.Option(None, "--particao", help="dev | teste (padrão: as duas)."),
    ids: str = typer.Option("", "--ids", help="Só estes cenários, separados por vírgula."),
    saida: Saida = None,
) -> None:
    """Um turno do grafo real por cenário: intenção, Ação e desfecho por código, e o juiz."""
    from horatio.composicao import Sistema
    from horatio.evals.agente import rodar
    from horatio.nucleo.banco import criar_pool

    cfg = config()
    with criar_pool(cfg.database_url) as pool:
        escolhidos = [i.strip() for i in ids.split(",") if i.strip()]
        relatorio = rodar(
            cfg, Sistema(cfg, pool), amostra=amostra, particao=particao, ids=escolhidos
        )
    _gravar_em_arquivo(relatorio, saida)
    if amostra is not None or particao is not None or ids:
        typer.echo("execução parcial não é gravada no banco")
        return
    _salvar("agente", relatorio, sem_salvar=sem_salvar)


@evals.command("calibracao")
def evals_calibracao(
    seed: int = typer.Option(0, "--seed", help="Seed da divisão treino/dev/teste."),
    sem_salvar: bool = typer.Option(False, "--sem-salvar", help="Não grava a execução."),
) -> None:
    """Juiz contra rótulos humanos: TPR, TNR, matriz, desacordos e Rogan-Gladen com IC."""
    from horatio.evals.calibracao import rodar

    _ligar_prompts_do_langfuse()
    _salvar("juiz", rodar(config(), seed=seed), sem_salvar=sem_salvar)


@evals.command("comparar")
def evals_comparar(
    antes: Annotated[list[Path], typer.Option(help="Rodada da versão atual; repita a opção.")],
    depois: Annotated[list[Path], typer.Option(help="Rodada da versão nova; repita a opção.")],
) -> None:
    """Compara duas versões caso a caso. Sai com 1 se a nova piorou no que não pode piorar."""
    from horatio.evals.comparacao import comparar, ler_casos, mesmo_juiz, relatorio

    com_juiz = mesmo_juiz([*antes, *depois])
    if not com_juiz:
        typer.echo("o juiz mudou entre as rodadas: as notas dele ficam fora da comparação\n")
    pareadas = comparar(
        [ler_casos(c) for c in antes], [ler_casos(c) for c in depois], com_juiz=com_juiz
    )
    if not pareadas:
        typer.echo("nenhum caso em comum entre as rodadas", err=True)
        raise typer.Exit(2)
    typer.echo(relatorio(pareadas))
    if any(p.piorou for p in pareadas):
        raise typer.Exit(1)


@evals.command("dataset-lora")
def evals_dataset_lora(
    pasta: Annotated[Path, typer.Option(help="Onde gravar.")] = Path("coletados/lora"),
) -> None:
    """Grava as respostas aprovadas no painel como dataset de fine-tuning (treino e validação)."""
    from horatio.conversas.revisao import casos_revisados
    from horatio.evals.dataset_lora import MINIMO, exportar
    from horatio.nucleo.banco import conectar

    with conectar(config().database_url, autocommit=True) as conn:
        contagem = exportar(casos_revisados(conn), pasta)
    for nome, linhas in contagem.items():
        typer.echo(f"{pasta / nome}: {linhas} exemplo(s)")
    if sum(contagem.values()) < MINIMO:
        typer.echo(f"ainda é pouco para treinar: junte ao menos {MINIMO} respostas aprovadas")


@evals.command("relatorio")
def evals_relatorio() -> None:
    """A última rodada completa de cada eval contra as metas, em markdown."""
    from horatio.evals.execucoes import EVALS, ultima_completa
    from horatio.evals.relatorio_final import montar
    from horatio.nucleo.banco import conectar

    with conectar(config().database_url, autocommit=True) as conn:
        typer.echo(montar({nome: ultima_completa(conn, nome) for nome in EVALS}))


@evals.command("exportar")
def evals_exportar(
    pasta: Annotated[Path, typer.Option(help="Onde gravar os CSVs.")] = Path("coletados"),
) -> None:
    """Grava em CSV as respostas revisadas na central, no formato dos goldens."""
    from horatio.conversas.revisao import casos_revisados
    from horatio.evals.exportacao import exportar
    from horatio.nucleo.banco import conectar

    with conectar(config().database_url, autocommit=True) as conn:
        casos = casos_revisados(conn)
    for nome, linhas in exportar(casos, pasta).items():
        typer.echo(f"{pasta / nome}: {linhas} caso(s)")


prompts = typer.Typer(
    help="Prompts no Langfuse, com o arquivo do código como fallback.", no_args_is_help=True
)
app.add_typer(prompts, name="prompts")


@prompts.command("publicar")
def prompts_publicar(
    rotulo: str = typer.Option("production", help="Rótulo que a versão nova recebe."),
) -> None:
    """Sobe ao Langfuse cada prompt do código cujo texto mudou, como versão nova com o rótulo."""
    from horatio.observabilidade.langfuse import Observabilidade
    from horatio.prompts import NOMES, prompt_do_arquivo

    cliente = Observabilidade(config()).cliente
    if cliente is None:
        typer.echo("Sem LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY no .env.", err=True)
        raise typer.Exit(1)
    for nome in NOMES:
        local = prompt_do_arquivo(nome)
        try:
            atual = cliente.get_prompt(nome, label=rotulo, cache_ttl_seconds=0, max_retries=0)
        except Exception:
            atual = None
        if atual is not None and str(atual.prompt).strip() == local.texto:
            typer.echo(f"{nome}: igual ao Langfuse (v{atual.version})")
            continue
        novo = cliente.create_prompt(
            name=nome,
            prompt=local.texto,
            labels=[rotulo],
            type="text",
            config={"versao_no_codigo": local.versao},
            commit_message=f"horatio/prompts/{nome}.md, versão {local.versao}",
        )
        typer.echo(f"{nome}: publicado como v{novo.version} ({rotulo})")


if __name__ == "__main__":
    app()
