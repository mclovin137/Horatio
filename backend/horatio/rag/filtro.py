"""Os dois filtros da busca e a tradução deles para o Qdrant.

O **obrigatório** é decidido pelo código: quem pergunta só alcança documentos do próprio
público e que já estejam valendo. O **sugerido** (`FiltroDeBusca`) vem do self-querying e serve
só para acertar o alvo: se estreitar demais, é afrouxado um campo por vez. Os dois são tipos
separados de propósito, para o modelo não ter nem como pedir outro público."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any, Literal, get_args

from pydantic import BaseModel, Field, field_validator
from qdrant_client import models

Publico = Literal["cliente", "interno"]
# O que cada público enxerga. Quem não está aqui não enxerga nada (KeyError).
DOCUMENTOS_VISIVEIS: dict[Publico, tuple[Publico, ...]] = {
    "cliente": ("cliente",),
    "interno": ("cliente", "interno"),
}

Categoria = Literal[
    "cotacao",
    "coleta",
    "rastreio",
    "entrega",
    "avaria",
    "atraso",
    "devolucao",
    "documento",
    "cobranca",
    "atendimento",
]
Tipo = Literal["politica", "procedimento"]
OPCOES: dict[str, tuple[str, ...]] = {"categoria": get_args(Categoria), "tipo": get_args(Tipo)}
# Do palpite que mais erra para o que menos erra.
ORDEM_DE_RELAXAMENTO = ("tipo", "categoria")


class FiltroDeBusca(BaseModel):
    """Metadados que a pergunta deixa claros. Campo vazio não filtra."""

    categoria: str | None = Field(default=None, description=", ".join(OPCOES["categoria"]))
    tipo: str | None = Field(default=None, description=", ".join(OPCOES["tipo"]))

    @field_validator("*", mode="before")
    @classmethod
    def _valor_desconhecido_nao_filtra(cls, valor: Any, info: Any) -> Any:
        """O modelo às vezes inventa um valor ou escreve "todas": um filtro que não existe
        esvaziaria a busca, então ele vira campo vazio."""
        return valor if valor in OPCOES[info.field_name] else None

    def vazio(self) -> bool:
        return not self.model_dump(exclude_none=True)

    def relaxamentos(self) -> Iterator["FiltroDeBusca"]:
        """O próprio filtro e, em seguida, versões com um campo a menos por vez, até o vazio."""
        atual = self
        yield atual
        for campo in ORDEM_DE_RELAXAMENTO:
            if getattr(atual, campo) is not None:
                atual = atual.model_copy(update={campo: None})
                yield atual


def _igual(campo: str, valor: str) -> models.FieldCondition:
    return models.FieldCondition(key=campo, match=models.MatchValue(value=valor))


def filtro_obrigatorio(publico: Publico, hoje: date) -> list[models.Condition]:
    """Público e vigência: estão em toda busca e nunca são afrouxados."""
    limite = datetime.combine(hoje, datetime.min.time(), tzinfo=UTC)
    return [
        models.FieldCondition(
            key="publico", match=models.MatchAny(any=list(DOCUMENTOS_VISIVEIS[publico]))
        ),
        models.FieldCondition(key="vigencia", range=models.DatetimeRange(lte=limite)),
    ]


def montar_filtro(sugerido: FiltroDeBusca | None, *, publico: Publico, hoje: date) -> models.Filter:
    """O filtro do Qdrant: o obrigatório e, junto, o que o modelo sugeriu."""
    condicoes = filtro_obrigatorio(publico, hoje)
    for campo, valor in (sugerido.model_dump(exclude_none=True) if sugerido else {}).items():
        condicoes.append(_igual(campo, valor))
    return models.Filter(must=condicoes)
