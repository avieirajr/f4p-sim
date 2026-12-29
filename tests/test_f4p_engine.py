"""Testes das regras do F4P e da persistência dos cenários."""

import copy
import json
import shutil

import pytest

from core import f4p_engine as f4p
from core.repository import PASTA_PADRAO, ErroCenario, Repositorio

ORIGINAIS = PASTA_PADRAO / "originais"


def cartoes(*notas: int, segmento: str = "A") -> list[dict]:
    return [{"nota": n, "segmento": segmento} for n in notas]


@pytest.fixture
def repo(tmp_path):
    shutil.copy(ORIGINAIS / "seguradora.json", tmp_path)
    return Repositorio(tmp_path)


@pytest.fixture
def seguradora() -> dict:
    return json.loads((ORIGINAIS / "seguradora.json").read_text(encoding="utf-8"))


NOVO = {
    "segmento": "Vida", "proposito": "P", "nota": 3,
    "justificativa": "J", "narrativa": "N", "criterios": ["prazo"],
}


@pytest.mark.parametrize("nota,faixa", [
    (5, f4p.VERDE), (4, f4p.VERDE), (3, f4p.AMARELO), (2, f4p.VERMELHO), (1, f4p.VERMELHO),
])
def test_faixa_da_nota(nota, faixa):
    assert f4p.faixa_da_nota(nota) == faixa


@pytest.mark.parametrize("nota", [0, 6, 3.5, "4", True, None])
def test_nota_invalida(nota):
    with pytest.raises(ValueError):
        f4p.faixa_da_nota(nota)


def test_box_score_da_seguradora(seguradora):
    score = f4p.box_score(seguradora["cartoes_f4p"])
    assert score.contagem == {"verde": 7, "amarelo": 4, "vermelho": 9}
    assert score.percentual == {"verde": 35.0, "amarelo": 20.0, "vermelho": 45.0}
    assert f4p.taxa_resposta(20, 35) == 57.1


def test_percentuais_sempre_somam_100():
    for v in range(8):
        for a in range(8):
            for r in range(8):
                if v + a + r:
                    p = f4p.percentuais({"verde": v, "amarelo": a, "vermelho": r})
                    assert round(sum(p.values()), 1) == 100.0


def test_sem_dados():
    assert f4p.box_score([]).percentual == dict.fromkeys(f4p.FAIXAS, 0.0)
    assert f4p.taxa_resposta(0, 0) == 0.0
    with pytest.raises(ValueError):
        f4p.aderencia(f4p.box_score([]))


def test_expandido_por_segmento_e_proposito(seguradora):
    linhas = f4p.box_score_expandido(seguradora["cartoes_f4p"])
    assert linhas[("Educação",)].contagem == {"verde": 1, "amarelo": 0, "vermelho": 9}
    assert linhas[("Vida",)].total == 6 and linhas[("Financeiro",)].total == 4
    detalhe = f4p.box_score_expandido(seguradora["cartoes_f4p"], "segmento", "proposito")
    assert len(detalhe) == 20


@pytest.mark.parametrize("notas,esperado", [
    ((5, 4, 1), (f4p.SATISFATORIO, False)),
    ((3, 3, 5), (f4p.NEUTRO, False)),
    ((1, 2, 3), (f4p.INSATISFATORIO, False)),
    ((5, 1), (f4p.NEUTRO, True)),
    ((5, 3), (f4p.NEUTRO, True)),
    ((3, 1), (f4p.NEUTRO, True)),
    ((5, 3, 1), (f4p.NEUTRO, True)),
])
def test_aderencia_e_empates(notas, esperado):
    assert f4p.aderencia(f4p.box_score(cartoes(*notas))) == esperado


@pytest.mark.parametrize("dentro,nota,recomendacao", [
    (True, 5, "Manter, estimular e aprimorar"),
    (True, 3, "Melhorar e ajustar"),
    (True, 1, "Pivotar?"),
    (False, 5, "Aumentar / Revisitar estratégia?"),
    (False, 3, "Manter o foco?"),
    (False, 1, "Descontinuar / Não priorizar"),
])
def test_seis_celulas_da_matriz(dentro, nota, recomendacao):
    cenario = {"segmentos": {"A": {"dentro_publico_alvo": dentro}}, "cartoes_f4p": cartoes(nota)}
    (posicao,) = f4p.matriz_az(cenario)
    assert (posicao.dentro_publico_alvo, posicao.recomendacao) == (dentro, recomendacao)


def test_migracao_preserva_os_dados_de_origem(seguradora):
    origem = json.loads((PASTA_PADRAO.parent / "f4p_dados_seguradora.json").read_text("utf-8"))
    del seguradora["criterios_produto"]
    for cartao in seguradora["cartoes_f4p"]:
        del cartao["criterios"]
    assert seguradora == origem


@pytest.mark.parametrize("alterar", [
    lambda d: d.pop("segmentos"),
    lambda d: d["metadados_pesquisa"].update(pessoas_responderam=99),
    lambda d: d["segmentos"]["Vida"].update(dentro_publico_alvo="sim"),
    lambda d: d["cartoes_f4p"][0].update(nota=6),
    lambda d: d["cartoes_f4p"][0].update(proposito="  "),
    lambda d: d["cartoes_f4p"][0].update(segmento="Pets"),
    lambda d: d["cartoes_f4p"][0].update(criterios=["inexistente"]),
    lambda d: d["cartoes_f4p"][1].update(id=1),
    lambda d: d["cartoes_f4p"].append("texto"),
])
def test_validacao_recusa_cenario_invalido(seguradora, alterar):
    dados = copy.deepcopy(seguradora)
    assert f4p.validar_cenario(dados) == []
    alterar(dados)
    assert f4p.validar_cenario(dados)


def test_cenarios_distribuidos_sao_validos():
    originais = Repositorio(ORIGINAIS)
    assert {"saas", "seguradora"} <= set(originais.listar())
    for id_cenario in originais.listar():
        originais.carregar(id_cenario)


def test_adicionar_e_resetar(repo):
    antes = repo.carregar("seguradora")
    assert not repo.pode_resetar("seguradora")
    assert repo.adicionar_cartao("seguradora", NOVO) == 21
    assert repo.carregar("seguradora")["metadados_pesquisa"]["pessoas_responderam"] == 21
    repo.adicionar_cartao("seguradora", NOVO, nova_pessoa=False)
    assert repo.carregar("seguradora")["metadados_pesquisa"]["pessoas_responderam"] == 21
    repo.resetar("seguradora")
    assert repo.carregar("seguradora") == antes


def test_cartao_invalido_nao_altera_o_arquivo(repo):
    antes = repo.carregar("seguradora")
    with pytest.raises(ErroCenario):
        repo.adicionar_cartao("seguradora", {**NOVO, "narrativa": ""})
    assert repo.carregar("seguradora") == antes


def test_duplicar_e_independente(repo):
    repo.adicionar_cartao("seguradora", NOVO)
    copia = repo.duplicar("seguradora", "../Turma Ação 1")
    assert copia == "turma-acao-1"
    repo.adicionar_cartao(copia, NOVO)
    assert len(repo.carregar("seguradora")["cartoes_f4p"]) == 21
    repo.resetar(copia)
    assert len(repo.carregar(copia)["cartoes_f4p"]) == 21
    with pytest.raises(ErroCenario):
        repo.duplicar("seguradora", "Turma Ação 1")


def test_json_corrompido_gera_erro_legivel(repo):
    (repo.pasta / "ruim.json").write_text("{", encoding="utf-8")
    with pytest.raises(ErroCenario, match="ruim.json"):
        repo.carregar("ruim")
