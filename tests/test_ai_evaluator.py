"""Testes da avaliação do público-alvo por IA, com o provedor simulado."""

import copy
import io
import json
from time import time
from urllib.error import HTTPError, URLError

import pytest
from streamlit.testing.v1 import AppTest

from core import ai_evaluator as ia
from core import f4p_engine as f4p
from core.ai_access import Acesso
from core.repository import PASTA_PADRAO, Repositorio

LIBERADO = Acesso(liberado_ate=float("inf"))
BOA = {
    "segmento": "Vida",
    "dentro_publico_alvo": True, "confianca": "alta",
    "evidencia_no_contexto": "Fato citado", "justificativa_didatica": "Porque sim",
}


@pytest.fixture
def dados():
    return Repositorio(PASTA_PADRAO / "originais").carregar("seguradora")


@pytest.fixture(autouse=True)
def sem_chaves(monkeypatch):
    for variavel in (*ia.PROVEDORES, "IA_MODELO"):
        monkeypatch.delenv(variavel, raising=False)
    monkeypatch.setattr(ia, "urlopen", lambda *a, **k: pytest.fail("chamou a rede"))
    ia._consultar.cache_clear()
    yield
    ia._consultar.cache_clear()


@pytest.fixture
def provedor(monkeypatch):
    """Simula o provedor: guarda os pedidos e devolve `conteudo`, ou levanta `erro`."""
    class Provedor:
        conteudo, erro, pedidos = json.dumps(BOA), None, []

        def abrir(self, pedido, timeout):
            self.pedidos.append(pedido)
            if self.erro:
                raise self.erro
            corpo = {"choices": [{"message": {"content": self.conteudo}}]}
            return io.BytesIO(json.dumps(corpo).encode())

    simulado = Provedor()
    simulado.pedidos = []
    monkeypatch.setenv("GEMINI_API_KEY", "chave-teste")
    monkeypatch.setattr(ia, "urlopen", simulado.abrir)
    return simulado


def test_resposta_valida_e_cache(provedor):
    argumentos = (["Fato"], "Vida", "Descrição")
    assert ia.avaliar_publico_alvo_por_ia(*argumentos, LIBERADO) == BOA
    assert ia.avaliar_publico_alvo_por_ia(*argumentos, LIBERADO) == BOA
    assert len(provedor.pedidos) == 1
    enviado = json.loads(provedor.pedidos[0].data)["messages"][1]["content"]
    assert all(t in enviado for t in ("Fato", "Vida", "Descrição"))


def test_notas_e_narrativas_nao_sao_enviadas(provedor, dados):
    for cartao in dados["cartoes_f4p"]:
        cartao.update(nota=5, justificativa="TEXTO-DO-CARD", narrativa="TEXTO-DO-CARD")
    ia.avaliar_segmentos(dados, LIBERADO)
    for cartao in dados["cartoes_f4p"]:
        cartao["nota"] = 1
    ia.avaliar_segmentos(dados, LIBERADO)
    assert len(provedor.pedidos) == 3  # mudar a nota não muda o texto enviado
    for pedido in provedor.pedidos:
        sistema, usuario = json.loads(pedido.data)["messages"]
        assert sistema["content"] == ia.SYSTEM_PROMPT_F4P
        assert "TEXTO-DO-CARD" not in usuario["content"]


def test_segmento_devolvido_e_o_avaliado(provedor, dados):
    assert all(nome == a["segmento"] for nome, a in ia.avaliar_segmentos(dados, LIBERADO).items())


@pytest.mark.parametrize("acesso", [None, Acesso(), Acesso(liberado_ate=time() - 1)])
def test_sem_permissao_nao_chama_o_provedor(provedor, dados, acesso):
    avaliacoes = ia.avaliar_segmentos(dados, acesso)
    assert all(a["origem"] == "json" and "autorizado" in a["motivo"] for a in avaliacoes.values())
    assert not provedor.pedidos


def test_troca_de_provedor_e_modelo(provedor, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.setenv("OPENAI_API_KEY", "outra")
    monkeypatch.setenv("IA_MODELO", "modelo-x")
    ia.avaliar_publico_alvo_por_ia(["F"], "S", "D", LIBERADO)
    pedido = provedor.pedidos[0]
    assert "api.openai.com" in pedido.full_url
    assert pedido.get_header("Authorization") == "Bearer outra"
    assert json.loads(pedido.data)["model"] == "modelo-x"


@pytest.mark.parametrize("conteudo", [
    None, "não é json", "[]", "{}",
    json.dumps({**BOA, "dentro_publico_alvo": "true"}),
    json.dumps({**BOA, "confianca": "total"}),
    json.dumps({**BOA, "evidencia_no_contexto": " "}),
])
def test_resposta_invalida_usa_o_json(provedor, dados, conteudo):
    provedor.conteudo = conteudo
    avaliacoes = ia.avaliar_segmentos(dados, LIBERADO)
    assert {a["origem"] for a in avaliacoes.values()} == {"json"}


@pytest.mark.parametrize("codigo,falhas,chamadas,origem", [
    (503, 2, 3, "ia"), (503, 9, 4, "json"), (429, 9, 1, "json"), (400, 9, 1, "json"),
])
def test_repete_so_erros_passageiros(provedor, dados, monkeypatch, codigo, falhas, chamadas, origem):
    dados["cartoes_f4p"] = [c for c in dados["cartoes_f4p"] if c["segmento"] == "Vida"]
    esperas = []
    monkeypatch.setattr(ia, "sleep", esperas.append)
    responder = provedor.abrir

    def instavel(pedido, timeout):
        provedor.erro = HTTPError("u", codigo, "x", {}, None) if len(provedor.pedidos) < falhas else None
        return responder(pedido, timeout)
    monkeypatch.setattr(ia, "urlopen", instavel)
    assert ia.avaliar_segmentos(dados, LIBERADO)["Vida"]["origem"] == origem
    assert len(provedor.pedidos) == chamadas and len(esperas) == chamadas - 1


def test_sem_chave_usa_o_json(dados):
    for nome, a in ia.avaliar_segmentos(dados, LIBERADO).items():
        assert set(BOA) <= set(a) and a["origem"] == "json" and "chave" in a["motivo"]
        assert a["dentro_publico_alvo"] is dados["segmentos"][nome]["dentro_publico_alvo"]


@pytest.mark.parametrize("erro", [URLError("sem rede"), TimeoutError("demorou")])
def test_erro_de_rede_usa_o_json_e_nao_fica_em_cache(provedor, dados, erro):
    provedor.erro = erro
    assert {a["origem"] for a in ia.avaliar_segmentos(dados, LIBERADO).values()} == {"json"}
    provedor.erro = None
    assert {a["origem"] for a in ia.avaliar_segmentos(dados, LIBERADO).values()} == {"ia"}


@pytest.mark.parametrize("tipo", [f4p.SEGMENTOS, f4p.CARTOES])
def test_ia_so_altera_o_eixo_y(provedor, dados, tipo):
    for segmento in dados["segmentos"].values():
        segmento["dentro_publico_alvo"] = False  # a IA simulada responde Dentro para todos
    antes = copy.deepcopy(dados)
    avaliado = ia.aplicar_avaliacoes(dados, ia.avaliar_segmentos(dados, LIBERADO))
    assert dados == antes
    original, novo = f4p.gabarito(dados, tipo), f4p.gabarito(avaliado, tipo)
    assert original.keys() == novo.keys()
    for chave, p in novo.items():
        assert p.dentro_publico_alvo and not original[chave].dentro_publico_alvo
        assert (p.aderencia, p.box_score) == (original[chave].aderencia, original[chave].box_score)
        assert p.recomendacao == f4p.RECOMENDACOES[True, p.aderencia]


@pytest.fixture
def app_revelado(monkeypatch):
    monkeypatch.setenv("F4P_ONLINE", "1")
    app = AppTest.from_file(str(PASTA_PADRAO.parent / "app.py"), default_timeout=30).run()
    fora = {"dentro_publico_alvo": False, "aderencia": f4p.SATISFATORIO}
    app.session_state["pos_seguradora"] = {f4p.SEGMENTOS: {"Vida": fora}, f4p.CARTOES: {}}
    app.session_state["revelado_seguradora"] = True
    app.session_state["acesso_ia"] = Acesso(liberado_ate=time() + 600)
    return app.run()


def test_tela_mostra_evidencia_e_divergencias(app_revelado, provedor):
    app = app_revelado
    app.toggle(key="ia_seguradora").set_value(True).run()
    itens = [e.value for e in (*app.info, *app.success, *app.warning) if "Avaliação da IA" in e.value]
    assert len(itens) == 3
    assert all("Fato citado" in i and "Porque sim" in i for i in itens)
    assert ["**Educação**" in i for i in itens if "diverge do JSON" in i] == [True]
    assert ["diverge do aluno" in i for i in itens if "**Vida**" in i] == [True]
    assert sum("diverge do aluno" in i for i in itens) == 1
    app.radio(key="tipo_seguradora").set_value(f4p.CARTOES).run()
    assert sum("Avaliação da IA" in i.value for i in app.info) == 20
    assert len(provedor.pedidos) == 3  # cliques não repetem as chamadas
    assert not app.exception


def test_tela_avisa_o_modo_deterministico_e_nao_repete_falhas(app_revelado, provedor):
    app = app_revelado
    provedor.erro = URLError("sem rede")
    app.toggle(key="ia_seguradora").set_value(True).run()
    assert any("Modo determinístico" in w.value for w in app.warning)
    app.radio(key="tipo_seguradora").set_value(f4p.CARTOES).run()
    assert len(provedor.pedidos) == 3
    provedor.erro = None
    app.toggle(key="ia_seguradora").set_value(False).run()
    app.toggle(key="ia_seguradora").set_value(True).run()
    assert not any("Modo determinístico" in w.value for w in app.warning)
    assert not app.exception
