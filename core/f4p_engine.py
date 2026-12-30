"""Regras de cálculo do framework Fit for Purpose (F4P). Funções puras, sem E/S."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

Cenario = dict[str, Any]
Cartao = dict[str, Any]

FIT, NEUTRO, UNFIT = "Fit", "Neutro", "Unfit"
CLASSES = (FIT, NEUTRO, UNFIT)

SATISFATORIO = "Satisfatório (+)"
ADERENCIA_NEUTRA = "Neutro (0)"
INSATISFATORIO = "Insatisfatório (-)"
ADERENCIAS = (INSATISFATORIO, ADERENCIA_NEUTRA, SATISFATORIO)
ADERENCIA_DA_CLASSE = {FIT: SATISFATORIO, NEUTRO: ADERENCIA_NEUTRA, UNFIT: INSATISFATORIO}

# Chave: (dentro_publico_alvo, aderência)
RECOMENDACOES = {
    (True, SATISFATORIO): "Manter, estimular e aprimorar",
    (True, ADERENCIA_NEUTRA): "Melhorar e ajustar",
    (True, INSATISFATORIO): "Pivotar?",
    (False, SATISFATORIO): "Aumentar / Revisitar estratégia?",
    (False, ADERENCIA_NEUTRA): "Manter o foco?",
    (False, INSATISFATORIO): "Descontinuar / Não priorizar",
}

NOTAS_DA_CLASSE = {FIT: "notas 4 e 5", NEUTRO: "nota 3", UNFIT: "notas 1 e 2"}

# Tipos de item que o aluno posiciona; são também as chaves de `posicionamento_alunos`.
SEGMENTOS, CARTOES = "segmentos", "cartoes"
Posicionamento = dict[str, dict[str, dict[str, Any]]]

CAMPOS_TEXTO_CARTAO = ("segmento", "proposito", "justificativa", "narrativa")


@dataclass(frozen=True)
class BoxScore:
    """Contagem e percentual de cartões por classe."""

    contagem: dict[str, int]
    percentual: dict[str, float]
    total: int


@dataclass(frozen=True)
class Posicao:
    """Posição calculada (gabarito) de um segmento ou card na Matriz A-Z."""

    rotulo: str
    dentro_publico_alvo: bool
    aderencia: str
    empate: bool
    recomendacao: str
    box_score: BoxScore


@dataclass(frozen=True)
class Comparacao:
    """Resposta do aluno para um item, frente ao gabarito."""

    gabarito: Posicao
    resposta: dict[str, Any] | None
    explicacoes: tuple[str, ...]

    @property
    def acertou(self) -> bool:
        """Verdadeiro se o item foi posicionado e os dois eixos conferem."""
        return self.resposta is not None and not self.explicacoes


def classificar_nota(nota: int) -> str:
    """Converte a nota (1 a 5) em classe: 5-4 Fit, 3 Neutro, 2-1 Unfit."""
    if type(nota) is not int or not 1 <= nota <= 5:
        raise ValueError(f"Nota deve ser um inteiro de 1 a 5 (recebido: {nota!r}).")
    if nota >= 4:
        return FIT
    return NEUTRO if nota == 3 else UNFIT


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
    contagem = dict.fromkeys(CLASSES, 0)
    for cartao in cartoes:
        contagem[classificar_nota(cartao["nota"])] += 1
    return BoxScore(contagem, percentuais(contagem), len(cartoes))


def filtrar(
    cartoes: list[Cartao], segmentos: list[str], classe: str | None = None
) -> list[Cartao]:
    """Cards dos segmentos (vazio = todos) e da classe (None = todas)."""
    return [
        c for c in cartoes
        if (not segmentos or c["segmento"] in segmentos)
        and (classe is None or classificar_nota(c["nota"]) == classe)
    ]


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
    """Aderência pela classe predominante e se houve empate; todo empate vira Neutro."""
    if score.total == 0:
        raise ValueError("Não há cartões para calcular a aderência.")
    maior = max(score.contagem.values())
    lideres = [classe for classe in CLASSES if score.contagem[classe] == maior]
    if len(lideres) > 1:
        return ADERENCIA_NEUTRA, True
    return ADERENCIA_DA_CLASSE[lideres[0]], False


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


def gabarito(cenario: Cenario, tipo: str) -> dict[str, Posicao]:
    """Posições calculadas por item: nome do segmento ou id do card, conforme `tipo`."""
    if tipo == SEGMENTOS:
        return {p.rotulo: p for p in matriz_az(cenario)}
    posicoes = {}
    for cartao in cenario["cartoes_f4p"]:
        dentro = cenario["segmentos"][cartao["segmento"]]["dentro_publico_alvo"]
        score = box_score([cartao])
        nivel, empate = aderencia(score)
        posicoes[str(cartao["id"])] = Posicao(
            f"#{cartao['id']} {cartao['proposito']}", dentro, nivel, empate,
            RECOMENDACOES[dentro, nivel], score,
        )
    return posicoes


def _explicar_aderencia(posicao: Posicao, tipo: str) -> str:
    score = posicao.box_score
    maior = max(score.contagem.values())
    lideres = [classe for classe in CLASSES if score.contagem[classe] == maior]
    if tipo == CARTOES:
        return (
            f"O card foi classificado como {lideres[0]} ({NOTAS_DA_CLASSE[lideres[0]]}), "
            f"o que o posiciona em {posicao.aderencia}."
        )
    if posicao.empate:
        return (
            f"Houve empate entre {' e '.join(lideres)} ({maior} cards cada), "
            f"e todo empate é tratado como {posicao.aderencia}."
        )
    return (
        f"Neste segmento predomina {lideres[0]} ({NOTAS_DA_CLASSE[lideres[0]]}): "
        f"{maior} de {score.total} cards ({pct(score.percentual[lideres[0]])}), o que o desloca para {posicao.aderencia}."
    )


def comparar(cenario: Cenario, tipo: str, posicionamento: Posicionamento) -> list[Comparacao]:
    """Compara o posicionamento do aluno com o gabarito e explica cada divergência."""
    comparacoes = []
    for chave, certo in gabarito(cenario, tipo).items():
        resposta = posicionamento.get(tipo, {}).get(chave)
        explicacoes = []
        if resposta and resposta["aderencia"] != certo.aderencia:
            explicacoes.append(_explicar_aderencia(certo, tipo))
        if resposta and resposta["dentro_publico_alvo"] != certo.dentro_publico_alvo:
            explicacoes.append(
                f"O gabarito posiciona este segmento como {lado(certo.dentro_publico_alvo)} do Público-Alvo."
            )
        comparacoes.append(Comparacao(certo, resposta, tuple(explicacoes)))
    return comparacoes


def pct(valor: float) -> str:
    """Formata percentual no padrão brasileiro."""
    return f"{valor:.1f}%".replace(".", ",")


def lado(dentro: bool) -> str:
    """Nome da linha da matriz."""
    return "Dentro" if dentro else "Fora"


def resumo_sessao(cenario: Cenario, posicionamento: Posicionamento) -> str:
    """Resumo da aula em Markdown: contadores, gabarito, respostas e recomendações."""
    meta = cenario["metadados_pesquisa"]
    score = box_score(cenario["cartoes_f4p"])
    taxa = taxa_resposta(meta["pessoas_responderam"], meta["pessoas_convidadas"])
    linhas = [
        f"# Resumo da sessão F4P: {cenario['cenario']}", "", "## Cards respondidos", "",
        f"- Convidados: {meta['pessoas_convidadas']}",
        f"- Respondentes: {meta['pessoas_responderam']} ({pct(taxa)})",
        *(
            f"- {c} ({NOTAS_DA_CLASSE[c]}): {score.contagem[c]} de {score.total} "
            f"({pct(score.percentual[c])})"
            for c in CLASSES
        ),
    ]
    for tipo, titulo in ((SEGMENTOS, "Matriz A-Z por segmento"), (CARTOES, "Matriz A-Z por narrativa")):
        comparacoes = comparar(cenario, tipo, posicionamento)
        respondidas = [c for c in comparacoes if c.resposta]
        if tipo == CARTOES and not respondidas:
            continue
        acertos = sum(c.acertou for c in respondidas)
        linhas += ["", f"## {titulo}", "", f"Acertos: {acertos} de {len(respondidas)} respondidos."]
        for c in comparacoes:
            p = c.gabarito
            resposta = (
                f"{lado(c.resposta['dentro_publico_alvo'])} + {c.resposta['aderencia']}"
                if c.resposta else "sem resposta"
            )
            situacao = " (acerto)" if c.acertou else " (divergência)" if c.resposta else ""
            linhas += [
                "", f"### {p.rotulo}", "", f"- Aluno: {resposta}{situacao}",
                f"- Gabarito F4P: {lado(p.dentro_publico_alvo)} + {p.aderencia}",
                f"- Recomendação: {p.recomendacao}",
                *(f"- Por quê: {e}" for e in c.explicacoes),
            ]
    return "\n".join(linhas) + "\n"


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
        classificar_nota(cartao.get("nota"))  # type: ignore[arg-type]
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
        if not nome.strip():
            erros.append("segmentos: há um segmento sem nome.")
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
    if "posicionamento_alunos" in dados:
        validos = {SEGMENTOS: set(segmentos), CARTOES: {str(i) for i in ids}}
        erros += _validar_posicionamento(dados["posicionamento_alunos"], validos)
    return erros


def _validar_posicionamento(dados: object, validos: dict[str, set[str]]) -> list[str]:
    if not isinstance(dados, dict) or not set(dados) <= set(validos):
        return ["posicionamento_alunos: use apenas os grupos segmentos e cartoes."]
    erros = []
    for tipo, respostas in dados.items():
        if not isinstance(respostas, dict):
            erros.append(f"posicionamento_alunos/{tipo}: deve ser um objeto.")
            continue
        for chave, resposta in respostas.items():
            local = f"posicionamento_alunos/{tipo}/{chave}"
            if chave not in validos[tipo]:
                erros.append(f"{local}: item não existe no cenário.")
            if (
                not isinstance(resposta, dict)
                or type(resposta.get("dentro_publico_alvo")) is not bool
                or resposta.get("aderencia") not in ADERENCIAS
            ):
                erros.append(
                    f"{local}: informe dentro_publico_alvo (true ou false) e aderencia "
                    f"({', '.join(ADERENCIAS)})."
                )
    return erros
