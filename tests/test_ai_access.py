"""Testes do código de acesso à IA, com relógio e e-mail simulados."""

import smtplib

import pytest
from streamlit.testing.v1 import AppTest

from core import ai_access as acesso_ia
from core import ai_evaluator as ia
from core.ai_access import Acesso, ErroAcesso
from core.repository import PASTA_PADRAO


class Relogio:
    agora = 1_000_000.0

    def __call__(self):
        return self.agora


@pytest.fixture
def relogio(monkeypatch):
    simulado = Relogio()
    monkeypatch.setattr(acesso_ia, "time", simulado)
    return simulado


@pytest.fixture(autouse=True)
def caixa(monkeypatch):
    """Simula o SMTP e devolve as mensagens enviadas."""
    mensagens = []

    class Servidor:
        def __init__(self, *args, **kwargs): ...
        def __enter__(self): return self
        def __exit__(self, *args): ...
        def ehlo(self): ...
        def auth_plain(self): ...
        def auth(self, metodo, funcao):
            assert (self.user, self.password) == ("eu@exemplo.com", "abcdefgh")
        def send_message(self, mensagem): mensagens.append(mensagem)

    monkeypatch.setattr(smtplib, "SMTP_SSL", Servidor)
    monkeypatch.setattr(acesso_ia, "_ultimo_envio", 0.0)
    monkeypatch.setenv("SMTP_USER", "eu@exemplo.com")
    monkeypatch.setenv("SMTP_APP_PASSWORD", "abcd efgh")
    monkeypatch.setenv("AI_APPROVER_EMAIL", "aprovador@exemplo.com")
    return mensagens


@pytest.fixture
def pedido(relogio, caixa, monkeypatch):
    monkeypatch.setattr(acesso_ia.secrets, "randbelow", lambda limite: 42)
    acesso = Acesso()
    acesso.solicitar()
    return acesso


def test_codigo_tem_4_digitos(monkeypatch):
    assert all(len(c) == 4 and c.isdigit() for c in (acesso_ia.gerar_codigo() for _ in range(200)))
    monkeypatch.setattr(acesso_ia.secrets, "randbelow", lambda limite: 7)
    assert acesso_ia.gerar_codigo() == "0007"


def test_email_leva_o_codigo_ao_aprovador(pedido, caixa, monkeypatch, relogio):
    assert caixa[0]["To"] == "aprovador@exemplo.com" and "0042" in caixa[0].get_content()
    assert "0042" not in repr(pedido)
    monkeypatch.delenv("AI_APPROVER_EMAIL")
    relogio.agora += 120
    pedido.solicitar()
    assert caixa[1]["To"] == acesso_ia.APROVADOR_PADRAO


def test_valida_no_prazo_e_libera_por_20_minutos(pedido, relogio):
    assert not pedido.liberado()
    relogio.agora += 20 * 60 - 1
    pedido.validar(" 0042 ")
    assert pedido.liberado() and pedido.segundos_restantes() == 1200
    relogio.agora += 1200
    assert not pedido.liberado() and pedido.segundos_restantes() == 0


def test_codigo_serve_uma_vez(pedido):
    pedido.validar("0042")
    with pytest.raises(ErroAcesso, match="Solicite"):
        pedido.validar("0042")


def test_codigo_expira_em_20_minutos(pedido, relogio):
    relogio.agora += 20 * 60
    with pytest.raises(ErroAcesso, match="expirou"):
        pedido.validar("0042")
    assert not pedido.liberado()


def test_bloqueia_apos_5_tentativas(pedido):
    for digitado in ("1111", "42", "", "çççç"):
        with pytest.raises(ErroAcesso, match="incorreto"):
            pedido.validar(digitado)
    with pytest.raises(ErroAcesso, match="bloqueado"):
        pedido.validar("9999")
    with pytest.raises(ErroAcesso):
        pedido.validar("0042")
    assert not pedido.liberado()


def test_codigo_de_uma_sessao_nao_serve_em_outra(pedido):
    with pytest.raises(ErroAcesso):
        Acesso().validar("0042")


def test_intervalo_de_envio_vale_para_todas_as_sessoes(pedido, relogio, caixa):
    relogio.agora += 119
    for acesso in (pedido, Acesso()):
        with pytest.raises(ErroAcesso, match="Aguarde"):
            acesso.solicitar()
    relogio.agora += 1
    Acesso().solicitar()
    assert len(caixa) == 2


@pytest.mark.parametrize("falha,mensagem", [
    (smtplib.SMTPAuthenticationError(535, b"segredo"), "recusou o login"),
    (UnicodeEncodeError("ascii", "segredo", 0, 1, "x"), "recusou o login"),
    (TimeoutError("segredo"), "Não foi possível enviar"),
])
def test_falha_de_envio_nao_cria_codigo(relogio, monkeypatch, falha, mensagem):
    def recusar(*args, **kwargs):
        raise falha
    monkeypatch.setattr(smtplib, "SMTP_SSL", recusar)
    acesso = Acesso()
    with pytest.raises(ErroAcesso) as erro:
        acesso.solicitar()
    assert mensagem in str(erro.value) and "segredo" not in str(erro.value)
    assert not acesso.codigo


@pytest.fixture
def app(monkeypatch):
    """App revelado, com chave de IA e avaliação simulada."""
    monkeypatch.setenv("F4P_ONLINE", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "chave-teste")
    chamadas = []
    monkeypatch.setattr(ia, "_consultar", lambda entrada: chamadas.append(entrada) or {
        "dentro_publico_alvo": True, "confianca": "alta",
        "evidencia_no_contexto": "Fato", "justificativa_didatica": "Porque",
    })
    app = AppTest.from_file(str(PASTA_PADRAO.parent / "app.py"), default_timeout=30).run()
    app.session_state["revelado_seguradora"] = True
    app.run()
    app.toggle(key="ia_seguradora").set_value(True).run()
    return app, chamadas


def clicar(app, rotulo):
    next(b for b in app.button if b.label == rotulo).click().run()


def test_tela_pede_o_codigo_antes_de_chamar_a_ia(app, caixa):
    app, chamadas = app
    clicar(app, "Solicitar código de acesso")
    assert len(caixa) == 1 and not chamadas
    codigo = app.session_state["acesso_ia"].codigo
    campo = lambda: next(t for t in app.text_input if "4 dígitos" in t.label)
    campo().set_value("abcd")
    clicar(app, "Validar")
    assert any("incorreto" in e.value for e in app.error) and not chamadas
    campo().set_value(codigo)
    clicar(app, "Validar")
    assert len(chamadas) == 3 and any("liberado por mais" in c.value for c in app.caption)
    assert not app.exception


def test_tela_sem_smtp_segue_no_json(app, monkeypatch):
    app, chamadas = app
    monkeypatch.delenv("SMTP_USER")
    app.run()
    assert any("não está configurado" in i.value for i in app.info)
    assert not any(b.label == "Solicitar código de acesso" for b in app.button)
    assert not chamadas and not app.exception
