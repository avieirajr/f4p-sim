"""Regras de cálculo do framework Fit for Purpose (F4P). Funções puras, sem E/S."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

Cenario = dict[str, Any]
Cartao = dict[str, Any]

VERDE, AMARELO, VERMELHO = "verde", "amarelo", "vermelho"
FAIXAS = (VERDE, AMARELO, VERMELHO)

SATISFATORIO = "Satisfatório (+)"
NEUTRO = "Neutro (0)"
INSATISFATORIO = "Insatisfatório (-)"
ADERENCIAS = (INSATISFATORIO, NEUTRO, SATISFATORIO)
ADERENCIA_DA_FAIXA = {VERDE: SATISFATORIO, AMARELO: NEUTRO, VERMELHO: INSATISFATORIO}

# Chave: (dentro_publico_alvo, aderência)
RECOMENDACOES = {
    (True, SATISFATORIO): "Manter, estimular e aprimorar",
    (True, NEUTRO): "Melhorar e ajustar",
    (True, INSATISFATORIO): "Pivotar?",
    (False, SATISFATORIO): "Aumentar / Revisitar estratégia?",
    (False, NEUTRO): "Manter o foco?",
    (False, INSATISFATORIO): "Descontinuar / Não priorizar",
}

CAMPOS_TEXTO_CARTAO = ("segmento", "proposito", "justificativa", "narrativa")


@dataclass(frozen=True)
class BoxScore:
    """Contagem e percentual de cartões por faixa."""

    contagem: dict[str, int]
    percentual: dict[str, float]
    total: int


@dataclass(frozen=True)
class Posicao:
    """Posição de um segmento na Matriz A-Z."""

    segmento: str
    dentro_publico_alvo: bool
    aderencia: str
    empate: bool
    recomendacao: str
    box_score: BoxScore


def faixa_da_nota(nota: int) -> str:
    """Converte a nota (1 a 5) em faixa: 5-4 verde, 3 amarelo, 2-1 vermelho."""
    if type(nota) is not int or not 1 <= nota <= 5:
        raise ValueError(f"Nota deve ser um inteiro de 1 a 5 (recebido: {nota!r}).")
    if nota >= 4:
        return VERDE
    return AMARELO if nota == 3 else VERMELHO


def percentuais(contagem: dict[str, int]) -> dict[str, float]:
    """Percentuais com 1 casa decimal que somam exatamente 100 (maiores restos)."""
    total = sum(contagem.values())
    if total == 0:
        return {chave: 0.0 for chave in contagem}
    decimos = {chave: valor * 1000 // total for chave, valor in contagem.items()}
    por_resto = sorted(contagem, key=lambda c: contagem[c] * 1000 % total, reverse=True)
    for chave in por_resto[: 1000 - sum(decimos.values())]:
        decimos[chave] += 1
    return {chave: valor / 10 for chave, valor in decimos.items()}


def box_score(cartoes: list[Cartao]) -> BoxScore:
    """Calcula o Box Score de uma lista de cartões."""
    contagem = dict.fromkeys(FAIXAS, 0)
    for cartao in cartoes:
        contagem[faixa_da_nota(cartao["nota"])] += 1
    return BoxScore(contagem, percentuais(contagem), len(cartoes))


def taxa_resposta(responderam: int, convidadas: int) -> float:
    """Taxa de resposta em %, com 1 casa decimal (0 se ninguém foi convidado)."""
    return round(100 * responderam / convidadas, 1) if convidadas else 0.0


def box_score_expandido(cartoes: list[Cartao], *campos: str) -> dict[tuple[str, ...], BoxScore]:
    """Box Score por grupo de `campos` (padrão: segmento). Cada linha soma 100%."""
    grupos: dict[tuple[str, ...], list[Cartao]] = {}
    for cartao in cartoes:
        grupos.setdefault(tuple(cartao[c] for c in campos or ("segmento",)), []).append(cartao)
    return {chave: box_score(grupo) for chave, grupo in grupos.items()}


def aderencia(score: BoxScore) -> tuple[str, bool]:
    """Aderência pela faixa predominante e se houve empate; todo empate vira Neutro."""
    if score.total == 0:
        raise ValueError("Não há cartões para calcular a aderência.")
    maior = max(score.contagem.values())
    lideres = [faixa for faixa in FAIXAS if score.contagem[faixa] == maior]
    if len(lideres) > 1:
        return NEUTRO, True
    return ADERENCIA_DA_FAIXA[lideres[0]], False


def matriz_az(cenario: Cenario) -> list[Posicao]:
    """Posiciona na Matriz A-Z cada segmento que tem cartões."""
    posicoes = []
    for (segmento,), score in box_score_expandido(cenario["cartoes_f4p"]).items():
        dentro = cenario["segmentos"][segmento]["dentro_publico_alvo"]
        nivel, empate = aderencia(score)
        posicoes.append(
            Posicao(segmento, dentro, nivel, empate, RECOMENDACOES[dentro, nivel], score)
        )
    return posicoes


def cartoes_do_criterio(cartoes: list[Cartao], criterio_id: str) -> list[Cartao]:
    """Cartões cuja justificativa foi relacionada ao critério."""
    return [c for c in cartoes if criterio_id in c.get("criterios", [])]


def _texto(valor: object) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


def _contagem(valor: object) -> bool:
    return type(valor) is int and valor >= 0


def validar_cartao(cartao: object, segmentos: dict[str, Any], criterios: set[str]) -> list[str]:
    """Lista os erros de um cartão (vazia se for válido)."""
    if not isinstance(cartao, dict):
        return ["o cartão deve ser um objeto"]
    erros = [f"campo obrigatório vazio: {c}" for c in CAMPOS_TEXTO_CARTAO if not _texto(cartao.get(c))]
    try:
        faixa_da_nota(cartao.get("nota"))  # type: ignore[arg-type]
    except ValueError as erro:
        erros.append(str(erro))
    if _texto(cartao.get("segmento")) and cartao["segmento"] not in segmentos:
        erros.append(f"segmento não cadastrado: {cartao['segmento']}")
    usados = cartao.get("criterios", [])
    if not isinstance(usados, list) or not all(isinstance(c, str) for c in usados):
        erros.append("criterios deve ser uma lista de ids")
    else:
        erros += [f"critério não cadastrado: {c}" for c in usados if c not in criterios]
    return erros


def validar_cenario(dados: object) -> list[str]:
    """Valida o schema do cenário e devolve a lista de erros (vazia se for válido)."""
    if not isinstance(dados, dict):
        return ["O cenário deve ser um objeto JSON."]
    erros: list[str] = []
    if not _texto(dados.get("cenario")):
        erros.append("cenario: informe o nome do cenário.")
    contexto = dados.get("contexto_estrategia")
    if not isinstance(contexto, list) or not all(_texto(f) for f in contexto):
        erros.append("contexto_estrategia: deve ser uma lista de textos.")

    meta = dados.get("metadados_pesquisa")
    campos_meta = ("pessoas_convidadas", "pessoas_responderam", "propositos_identificados")
    if not isinstance(meta, dict) or not all(_contagem(meta.get(c)) for c in campos_meta):
        erros.append(f"metadados_pesquisa: informe inteiros >= 0 em {', '.join(campos_meta)}.")
    elif meta["pessoas_responderam"] > meta["pessoas_convidadas"]:
        erros.append("metadados_pesquisa: há mais pessoas que responderam do que convidadas.")

    segmentos = dados.get("segmentos")
    if not isinstance(segmentos, dict) or not segmentos:
        erros.append("segmentos: cadastre ao menos um segmento.")
        segmentos = {}
    for nome, segmento in segmentos.items():
        if not isinstance(segmento, dict) or type(segmento.get("dentro_publico_alvo")) is not bool:
            erros.append(f"segmentos/{nome}: dentro_publico_alvo deve ser true ou false.")

    criterios = dados.get("criterios_produto", [])
    if not isinstance(criterios, list) or not all(
        isinstance(c, dict) and all(_texto(c.get(k)) for k in ("id", "nome", "hipotese"))
        for c in criterios
    ):
        erros.append("criterios_produto: cada critério precisa de id, nome e hipotese.")
        criterios = []
    ids_criterios = {c["id"] for c in criterios}
    if len(ids_criterios) != len(criterios):
        erros.append("criterios_produto: há ids repetidos.")

    cartoes = dados.get("cartoes_f4p")
    if not isinstance(cartoes, list):
        return [*erros, "cartoes_f4p: deve ser uma lista."]
    ids = [c.get("id") for c in cartoes if isinstance(c, dict)]
    if not all(type(i) is int for i in ids):
        erros.append("cartoes_f4p: todo cartão precisa de um id inteiro.")
    elif len(set(ids)) != len(ids):
        erros.append("cartoes_f4p: há ids repetidos.")
    for posicao, cartao in enumerate(cartoes, 1):
        erros += [f"cartão {posicao}: {e}" for e in validar_cartao(cartao, segmentos, ids_criterios)]
    return erros
