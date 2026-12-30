"""Testes das regras do F4P e da persistência dos cenários."""

import copy
import json
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core import f4p_engine as f4p
from core.repository import (
    LIMITE_IMPORTACAO, PASTA_PADRAO, ErroCenario, Repositorio, exportar, ler_importacao,
)

ORIGINAIS = PASTA_PADRAO / "originais"
DIFERENTE = (
    "{0} da raiz difere de scenarios/originais/. O app lê scenarios/: "
    "repita a edição em scenarios/ e em scenarios/originais/."
)


def cartoes(*notas: int, segmento: str = "A") -> list[dict]:
    return [{"nota": n, "segmento": segmento} for n in notas]


@pytest.fixture
def repo(tmp_path):
    shutil.copy(ORIGINAIS / "seguradora.json", tmp_path)
    return Repositorio(tmp_path)


@pytest.fixture
def seguradora() -> dict:
    return json.loads((ORIGINAIS / "seguradora.json").read_text(encoding="utf-8"))


def resposta(dentro: bool, aderencia: str) -> dict:
    return {"dentro_publico_alvo": dentro, "aderencia": aderencia}


NOVO = {
    "segmento": "Vida", "proposito": "P", "nota": 3,
    "justificativa": "J", "narrativa": "N", "criterios": ["prazo"],
}


@pytest.mark.parametrize("nota,classe", [
    (5, f4p.FIT), (4, f4p.FIT), (3, f4p.NEUTRO), (2, f4p.UNFIT), (1, f4p.UNFIT),
])
def test_classificar_nota(nota, classe):
    assert f4p.classificar_nota(nota) == classe


@pytest.mark.parametrize("nota", [0, 6, 3.5, "4", True, None])
def test_nota_invalida(nota):
    with pytest.raises(ValueError):
        f4p.classificar_nota(nota)


def test_box_score_da_seguradora(seguradora):
    score = f4p.box_score(seguradora["cartoes_f4p"])
    assert score.contagem == {"Fit": 7, "Neutro": 4, "Unfit": 9}
    assert score.percentual == {"Fit": 35.0, "Neutro": 20.0, "Unfit": 45.0}
    assert f4p.taxa_resposta(20, 35) == 57.1


def test_percentuais_sempre_somam_100():
    for v in range(8):
        for a in range(8):
            for r in range(8):
                if v + a + r:
                    p = f4p.percentuais({"Fit": v, "Neutro": a, "Unfit": r})
                    assert round(sum(p.values()), 1) == 100.0


def test_sem_dados():
    assert f4p.box_score([]).percentual == dict.fromkeys(f4p.CLASSES, 0.0)
    assert f4p.taxa_resposta(0, 0) == 0.0
    with pytest.raises(ValueError):
        f4p.aderencia(f4p.box_score([]))


def test_expandido_por_segmento_e_proposito(seguradora):
    linhas = f4p.box_score_expandido(seguradora["cartoes_f4p"])
    assert linhas[("Educação",)].contagem == {"Fit": 1, "Neutro": 0, "Unfit": 9}
    assert linhas[("Vida",)].total == 6 and linhas[("Financeiro",)].total == 4
    detalhe = f4p.box_score_expandido(seguradora["cartoes_f4p"], "segmento", "proposito")
    assert len(detalhe) == 20


@pytest.mark.parametrize("notas,esperado", [
    ((5, 4, 1), (f4p.SATISFATORIO, False)),
    ((3, 3, 5), (f4p.ADERENCIA_NEUTRA, False)),
    ((1, 2, 3), (f4p.INSATISFATORIO, False)),
    ((5, 1), (f4p.ADERENCIA_NEUTRA, True)),
    ((5, 3), (f4p.ADERENCIA_NEUTRA, True)),
    ((3, 1), (f4p.ADERENCIA_NEUTRA, True)),
    ((5, 3, 1), (f4p.ADERENCIA_NEUTRA, True)),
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
    assert seguradora == origem, DIFERENTE.format("f4p_dados_seguradora.json")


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
    lambda d: d.update(posicionamento_alunos=[]),
    lambda d: d.update(posicionamento_alunos={"segmentos": {"Pets": resposta(True, f4p.SATISFATORIO)}}),
    lambda d: d.update(posicionamento_alunos={"segmentos": {"Vida": {"aderencia": "alta"}}}),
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


def test_contexto_salva_valida_e_reseta(repo):
    antes = repo.carregar("seguradora")
    repo.salvar_contexto("seguradora", ["  Fato novo  "])
    assert repo.carregar("seguradora") == {**antes, "contexto_estrategia": ["Fato novo"]}
    with pytest.raises(ErroCenario, match="Escreva"):
        repo.salvar_contexto("seguradora", ["Outro", "  "])
    assert repo.carregar("seguradora")["contexto_estrategia"] == ["Fato novo"]
    repo.salvar_contexto("seguradora", [])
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


@pytest.mark.parametrize("segmento,dentro,aderencia,recomendacao", [
    ("Vida", True, "Satisfatório (+)", "Manter, estimular e aprimorar"),
    ("Financeiro", True, "Neutro (0)", "Melhorar e ajustar"),
    ("Educação", False, "Insatisfatório (-)", "Descontinuar / Não priorizar"),
])
def test_matriz_da_seguradora(seguradora, segmento, dentro, aderencia, recomendacao):
    p = f4p.gabarito(seguradora, f4p.SEGMENTOS)[segmento]
    assert (p.dentro_publico_alvo, p.aderencia, p.recomendacao) == (dentro, aderencia, recomendacao)


def test_comparacao_acerto_divergencia_e_sem_resposta(seguradora):
    aluno = {"segmentos": {
        "Vida": resposta(True, f4p.SATISFATORIO),
        "Educação": resposta(True, f4p.SATISFATORIO),
    }}
    itens = {c.gabarito.rotulo: c for c in f4p.comparar(seguradora, f4p.SEGMENTOS, aluno)}
    assert itens["Vida"].acertou and not itens["Vida"].explicacoes
    aderencia, publico = itens["Educação"].explicacoes
    assert "Unfit (notas 1 e 2): 9 de 10 cards (90,0%)" in aderencia
    assert "Insatisfatório (-)" in aderencia and "Fora do Público-Alvo" in publico
    assert not itens["Financeiro"].acertou and itens["Financeiro"].resposta is None


def test_comparacao_explica_empate():
    cenario = {"segmentos": {"A": {"dentro_publico_alvo": True}}, "cartoes_f4p": cartoes(5, 1)}
    aluno = {"segmentos": {"A": resposta(True, f4p.SATISFATORIO)}}
    (item,) = f4p.comparar(cenario, f4p.SEGMENTOS, aluno)
    assert "empate entre Fit e Unfit" in item.explicacoes[0]


def test_gabarito_por_card_usa_a_nota_do_card(seguradora):
    # Card 1: nota 4 em um segmento de maioria Unfit.
    assert f4p.gabarito(seguradora, f4p.CARTOES)["1"].aderencia == f4p.SATISFATORIO
    (item, *_) = f4p.comparar(
        seguradora, f4p.CARTOES, {"cartoes": {"1": resposta(False, f4p.INSATISFATORIO)}}
    )
    assert "Fit (notas 4 e 5)" in item.explicacoes[0]


def test_exportar_e_reimportar_sem_perdas(repo):
    repo.adicionar_cartao("seguradora", NOVO)
    dados = repo.carregar("seguradora")
    aluno = {"segmentos": {"Vida": resposta(True, f4p.SATISFATORIO)},
             "cartoes": {"21": resposta(False, f4p.ADERENCIA_NEUTRA)}}
    lido = ler_importacao(exportar(dados, aluno).encode())
    assert lido == {**dados, "posicionamento_alunos": aluno}
    novo_id = repo.importar(lido, "Turma Ção")
    assert novo_id == "turma-cao" and repo.carregar(novo_id) == lido
    assert "posicionamento_alunos" not in json.loads(exportar(lido, {}))
    assert "posicionamento_alunos" not in repo.carregar(repo.duplicar(novo_id, "Outra"))


def test_importar_exige_confirmacao_para_sobrescrever(repo):
    antes = repo.carregar("seguradora")
    novo = {**antes, "cenario": "Outro"}
    with pytest.raises(ErroCenario, match="Já existe"):
        repo.importar(novo, "seguradora")
    assert repo.carregar("seguradora") == antes
    repo.importar(novo, "seguradora", sobrescrever=True)
    repo.resetar("seguradora")
    assert repo.carregar("seguradora")["cenario"] == "Outro"


@pytest.mark.parametrize("conteudo,mensagem", [
    (b"{", "linha 1"),
    (b"\xff\xfe", "UTF-8"),
    (b'{"cenario": "\\ud800"}', "UTF-8"),
    (b"[]", "objeto JSON"),
    (b"{}", "segmentos"),
    (b"[" * 200_000, "interpretado"),
    (b" " * (LIMITE_IMPORTACAO + 1), "2 MB"),
])
def test_importacao_invalida_gera_erro_legivel(conteudo, mensagem):
    with pytest.raises(ErroCenario, match=mensagem):
        ler_importacao(conteudo)


def test_importacao_aceita_o_json_original_e_bom():
    origem = (PASTA_PADRAO.parent / "f4p_dados_seguradora.json").read_bytes()
    assert ler_importacao(b"\xef\xbb\xbf" + origem)["cartoes_f4p"]


def test_resumo_da_sessao(seguradora):
    texto = f4p.resumo_sessao(
        seguradora, {"segmentos": {"Vida": resposta(True, f4p.SATISFATORIO)}}
    )
    assert "Acertos: 1 de 1 respondidos." in texto
    assert "Descontinuar / Não priorizar" in texto and "sem resposta" in texto
    assert "por narrativa" not in texto
    assert "Neutro (nota 3): 4 de 20 (20,0%)" in texto


def test_cenario_ksd_rh_36():
    dados = Repositorio(ORIGINAIS).carregar("ksd_rh_36")
    origem = (PASTA_PADRAO.parent / "f4p_dados_ksd_rh_36.json").read_bytes()
    assert dados == ler_importacao(origem), DIFERENTE.format("f4p_dados_ksd_rh_36.json")
    score = f4p.box_score(dados["cartoes_f4p"])
    assert score.contagem == {"Fit": 19, "Neutro": 7, "Unfit": 10} and score.total == 36


def test_filtro_combinado():
    todos = Repositorio(ORIGINAIS).carregar("ksd_rh_36")["cartoes_f4p"]
    assert len(f4p.filtrar(todos, [])) == 36
    assert len(f4p.filtrar(todos, [], f4p.UNFIT)) == 10
    assert len(f4p.filtrar(todos, ["Cargo e Salário"])) == 8
    assert len(f4p.filtrar(todos, ["Cargo e Salário"], f4p.UNFIT)) == 7


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("F4P_ONLINE", "1")  # cópia temporária: não toca em scenarios/
    return AppTest.from_file(str(PASTA_PADRAO.parent / "app.py"), default_timeout=30)


def test_cenario_persiste_e_filtro_mostra_quantidades(app):
    app.run()
    app.selectbox(key="seletor_cenario").select("ksd_rh_36").run()
    filtro = app.radio(key="filtro_classe_ksd_rh_36")
    assert filtro.options == [
        "Todas (36)", "● Fit - 4 e 5 (19)", "◆ Neutro - 3 (7)", "▲ Unfit - 1 e 2 (10)",
    ]
    filtro.set_value(f4p.UNFIT).run()
    assert any("Exibindo 10 de 36 cards" in m.value for m in app.markdown)
    app.multiselect(key="filtro_segmento_ksd_rh_36").select("Cargo e Salário").run()
    filtro = app.radio(key="filtro_classe_ksd_rh_36")
    assert filtro.value == f4p.UNFIT and filtro.options[0] == "Todas (8)"
    [b for b in app.button if b.label.startswith("Revelar")][0].click().run()
    assert app.session_state["cenario_ativo_id"] == "ksd_rh_36"
    assert "ksd_rh_36" in app.query_params["cenario"]  # texto ou lista, conforme a versão
    app.selectbox(key="seletor_cenario").select("seguradora").run()
    assert app.radio(key="filtro_classe_seguradora").value == "Todas"
    assert "revelado_ksd_rh_36" not in app.session_state
    assert not app.exception


def test_tela_insere_altera_e_exclui_fatos(app):
    def fatos():
        nome = app.session_state["pasta"].name
        return Repositorio(Path(nome)).carregar("seguradora")["contexto_estrategia"]

    def clicar(rotulo, posicao=0):
        [b for b in app.button if b.label == rotulo][posicao].click().run()

    app.run()
    antes = fatos()
    clicar("Inserir")
    assert any("Escreva" in e.value for e in app.error) and fatos() == antes
    [t for t in app.text_area if t.label == "Novo fato estratégico"][0].set_value("Fato A")
    clicar("Inserir")
    assert fatos() == [*antes, "Fato A"]
    assert [t for t in app.text_area if t.label == "Novo fato estratégico"][0].value == ""
    [t for t in app.text_area if t.label == "Fato estratégico"][1].set_value("Fato B")
    clicar("Salvar alteração", 1)
    assert fatos() == [antes[0], "Fato B", *antes[2:], "Fato A"]
    clicar("Confirmar exclusão", 0)
    assert fatos() == ["Fato B", *antes[2:], "Fato A"]
    for _ in fatos():
        clicar("Confirmar exclusão")
    assert fatos() == [] and any("Nenhum fato" in c.value for c in app.caption)
    assert not app.exception


def test_cenario_vem_do_endereco(app):
    app.query_params["cenario"] = "ksd_rh_36"
    app.run()
    assert app.session_state["cenario_ativo_id"] == "ksd_rh_36"


def test_cenario_indisponivel_avisa(app):
    app.query_params["cenario"] = "sumiu"
    app.run()
    assert app.session_state["cenario_ativo_id"] == "seguradora"
    assert "sumiu" in app.warning[0].value
