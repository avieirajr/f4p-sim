"""Testes do código de acesso à IA, com relógio simulado."""

import base64

import pytest
from streamlit.testing.v1 import AppTest

from core import ai_access as acesso_ia
from core import ai_evaluator as ia
from core.ai_access import Acesso, ErroAcesso
from core.repository import PASTA_PADRAO

SEGREDO = b"12345678901234567890"  # segredo dos exemplos da RFC 6238


class Relogio:
    agora = 1_800_000_000.0

    def __call__(self):
        return self.agora


@pytest.fixture(autouse=True)
def relogio(monkeypatch):
    simulado = Relogio()
    monkeypatch.setattr(acesso_ia, "time", simulado)
    monkeypatch.setattr(acesso_ia, "_erros_totais", [])
    monkeypatch.setenv("AI_ACCESS_SECRET", base64.b32encode(SEGREDO).decode())
    return simulado


def codigo(relogio, segundos=0):
    """Código que o aplicativo mostraria daqui a `segundos`."""
    return acesso_ia.codigo_totp(SEGREDO, int((relogio.agora + segundos) // 30))


def errar(acesso, vezes):
    for _ in range(vezes):
        with pytest.raises(ErroAcesso, match="incorreto"):
            acesso.validar("abc")


@pytest.mark.parametrize("instante,esperado", [
    (59, "287082"), (1111111109, "081804"), (1111111111, "050471"),
    (1234567890, "005924"), (2000000000, "279037"), (20000000000, "353130"),
])
def test_codigo_confere_com_a_rfc_6238(instante, esperado):
    assert acesso_ia.codigo_totp(SEGREDO, instante // 30) == esperado


def test_segredo_gerado_e_aceito_mesmo_com_espacos_e_minusculas(monkeypatch):
    segredo = acesso_ia.gerar_segredo()
    assert len(segredo) == 16 and segredo != acesso_ia.gerar_segredo()
    monkeypatch.setenv("AI_ACCESS_SECRET", " ".join((segredo[:4], segredo[4:])).lower())
    assert acesso_ia._segredo() == base64.b32decode(segredo)


@pytest.mark.parametrize("valor", ["", "curto", "ABCD", "senha-com-traço!", "11111111111111111"])
def test_segredo_ausente_ou_invalido_nao_libera(monkeypatch, valor):
    monkeypatch.setenv("AI_ACCESS_SECRET", valor)
    assert not acesso_ia.acesso_configurado()
    with pytest.raises(ErroAcesso, match="configurado"):
        Acesso().validar("000000")


def test_libera_por_20_minutos(relogio):
    acesso, atual = Acesso(), codigo(relogio)
    assert not acesso.liberado()
    acesso.validar(f"{atual[:3]} {atual[3:]}")
    assert acesso.liberado() and acesso.segundos_restantes() == 1200
    relogio.agora += 1200
    assert not acesso.liberado() and acesso.segundos_restantes() == 0


@pytest.mark.parametrize("segundos,aceito", [(-300, True), (30, True), (-330, False), (60, False)])
def test_prazo_do_codigo(relogio, segundos, aceito):
    acesso = Acesso()
    if aceito:
        acesso.validar(codigo(relogio, segundos))
    else:
        with pytest.raises(ErroAcesso, match="expirado"):
            acesso.validar(codigo(relogio, segundos))
    assert acesso.liberado() is aceito


def test_mesmo_codigo_serve_para_a_turma(relogio):
    for _ in range(40):
        Acesso().validar(codigo(relogio))


@pytest.mark.parametrize("digitado", ["", "çççççç", "12345", "1234567"])
def test_codigo_malformado_e_recusado(digitado):
    with pytest.raises(ErroAcesso, match="incorreto"):
        Acesso().validar(digitado)


def test_sessao_bloqueia_apos_5_erros_e_volta_em_10_minutos(relogio):
    acesso = Acesso()
    errar(acesso, 5)
    with pytest.raises(ErroAcesso, match="Muitas"):
        acesso.validar(codigo(relogio))
    Acesso().validar(codigo(relogio))  # as outras sessões seguem
    relogio.agora += 600
    acesso.validar(codigo(relogio))


def test_novas_sessoes_nao_burlam_o_limite_total(relogio):
    for _ in range(20):
        errar(Acesso(), 1)
    with pytest.raises(ErroAcesso, match="Muitas"):
        Acesso().validar(codigo(relogio))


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


def informar(app, valor):
    next(t for t in app.text_input if "6 dígitos" in t.label).set_value(valor)
    next(b for b in app.button if b.label == "Validar").click().run()


def test_tela_pede_o_codigo_antes_de_chamar_a_ia(app, relogio):
    app, chamadas = app
    informar(app, "abcdef")
    assert any("incorreto" in e.value for e in app.error) and not chamadas
    informar(app, codigo(relogio))
    assert len(chamadas) == 3 and any("liberado por mais" in c.value for c in app.caption)
    assert not app.exception


def test_tela_sem_segredo_segue_no_json(app, monkeypatch):
    app, chamadas = app
    monkeypatch.delenv("AI_ACCESS_SECRET")
    app.run()
    assert any("não está configurado" in i.value for i in app.info)
    assert not any("6 dígitos" in t.label for t in app.text_input)
    assert not chamadas and not app.exception
