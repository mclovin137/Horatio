"""Documentos da Base de Conhecimento, em Markdown ou PDF, com quatro metadados cada."""

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import frontmatter
import yaml
from pydantic import BaseModel

from horatio.rag.filtro import Publico


class Metadados(BaseModel):
    """`publico` não tem valor padrão de propósito: um documento sem ele não é carregado, em
    vez de aparecer para todo mundo."""

    categoria: str
    publico: Publico
    tipo: str
    vigencia: str


class Documento(Metadados):
    nome: str
    titulo: str
    texto: str


def carregar_documentos(pasta: Path) -> list[Documento]:
    """Lê todo `*.md` e `*.pdf` da pasta; o nome do documento é o nome do arquivo. O Markdown
    traz os metadados no frontmatter; o PDF, num arquivo ao lado com o mesmo nome e `.yaml`."""
    caminhos = sorted(c for c in Path(pasta).iterdir() if c.suffix.lower() in LEITORES)
    return [LEITORES[c.suffix.lower()](c) for c in caminhos]


def _de_markdown(caminho: Path) -> Documento:
    post = frontmatter.load(caminho)
    texto = post.content.strip()
    return _montar(caminho, post.metadata, texto, titulo_de(texto))


def _de_pdf(caminho: Path) -> Documento:
    from pypdf import PdfReader

    ao_lado = caminho.with_suffix(".yaml")
    if not ao_lado.exists():
        raise FileNotFoundError(f"{caminho.name} precisa dos metadados em {ao_lado.name}")
    metadados = yaml.safe_load(ao_lado.read_text(encoding="utf-8")) or {}
    titulo = str(metadados.pop("titulo", caminho.stem))
    paginas = [limpar_pagina(p.extract_text() or "") for p in PdfReader(caminho).pages]
    texto = "\n\n".join(f"## Página {n}\n\n{t}" for n, t in enumerate(paginas, 1) if t)
    if not texto:
        raise ValueError(f"{caminho.name} não tem texto: é um PDF digitalizado, que precisa de OCR")
    return _montar(caminho, metadados, f"# {titulo}\n\n{texto}", titulo)


LEITORES = {".md": _de_markdown, ".pdf": _de_pdf}


def _montar(caminho: Path, metadados: Mapping[str, Any], texto: str, titulo: str) -> Documento:
    return Documento(
        **{chave: str(valor) for chave, valor in metadados.items()},
        nome=caminho.name,
        titulo=titulo,
        texto=texto,
    )


def limpar_pagina(texto: str) -> str:
    """O PDF quebra a linha onde a página acaba, e às vezes no meio da palavra."""
    texto = re.sub(r"(\w)-\n(\w)", r"\1\2", texto)
    texto = re.sub(r"(?<![.!?:;\n])\n(?!\n)", " ", texto)
    return re.sub(r"[ \t]+", " ", texto).strip()


def titulo_de(texto: str) -> str:
    primeira = texto.partition("\n")[0]
    return primeira.removeprefix("# ").strip() if primeira.startswith("# ") else ""
