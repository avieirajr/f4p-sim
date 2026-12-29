"""Simulador educacional Fit for Purpose (F4P). Execute com: streamlit run app.py"""

from __future__ import annotations

import os
import shutil
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

import streamlit as st

from core import f4p_engine as f4p
from core.repository import PASTA_PADRAO, ErroCenario, Repositorio

ONLINE = os.environ.get("F4P_ONLINE") == "1"

ROTULOS = {
    f4p.VERDE: "● Adequado (5 e 4)",
    f4p.AMARELO: "◆ Neutro (3)",
    f4p.VERMELHO: "▲ Inadequado (2 e 1)",
}
SIMBOLOS = {f4p.VERDE: "●", f4p.AMARELO: "◆", f4p.VERMELHO: "▲"}
EXPLICACOES = {
    f4p.VERDE: "Serviço adequado para sua finalidade.",
    f4p.AMARELO: "Serviço neutro ou medíocre.",
    f4p.VERMELHO: "Serviço não adequado ao propósito.",
}

ESTILO = """<style>
.f4p-barra {display:flex; gap:2px; height:2rem; margin:.25rem 0 .75rem}
.f4p-barra div {border-radius:4px; text-align:center; line-height:2rem; overflow:hidden; white-space:nowrap}
.f4p-verde {background:#0aac23; color:#0b0b0b}
.f4p-amarelo {background:#fbb315; color:#0b0b0b}
.f4p-vermelho {background:#dc3c3d; color:#fff}
.f4p-matriz {width:100%; border-collapse:separate; border-spacing:6px; table-layout:fixed}
.f4p-matriz th {padding:.5rem; text-align:center}
.f4p-matriz td {padding:.75rem; vertical-align:top; height:9rem; border-radius:6px; background:#f4f4f4}
.f4p-matriz td.f4p-ocupada {background:#fff; box-shadow:0 0 0 3px #0b0b0b}
.f4p-seg {margin-top:.6rem; padding:.35rem .5rem; border-radius:4px; font-weight:600}
</style>"""

FAIXA_DA_ADERENCIA = {nivel: faixa for faixa, nivel in f4p.ADERENCIA_DA_FAIXA.items()}


def pct(valor: float) -> str:
    """Formata percentual no padrão brasileiro."""
    return f"{valor:.1f}%".replace(".", ",")


def md(texto: str) -> str:
    """Escapa texto vindo do JSON para uso em Markdown."""
    return "".join(f"\\{c}" if c in r"\`*_{}[]()<>#+-.!|~$:" else c for c in texto)


def barra(score: f4p.BoxScore) -> str:
    """Barra empilhada de 100% em HTML."""
    partes = [
        f'<div class="f4p-{faixa}" style="width:{score.percentual[faixa]}%" '
        f'title="{ROTULOS[faixa]}: {score.contagem[faixa]} ({pct(score.percentual[faixa])})">'
        f"{SIMBOLOS[faixa]} {pct(score.percentual[faixa])}</div>"
        for faixa in f4p.FAIXAS
        if score.contagem[faixa]
    ]
    return f'<div class="f4p-barra">{"".join(partes)}</div>'


def linha_tabela(score: f4p.BoxScore) -> dict[str, str | int]:
    """Colunas de contagem e percentual de uma linha do Box Score."""
    colunas: dict[str, str | int] = {
        ROTULOS[f]: f"{score.contagem[f]} ({pct(score.percentual[f])})" for f in f4p.FAIXAS
    }
    return {**colunas, "Total": f"{score.total} ({pct(sum(score.percentual.values()))})"}


def aba_estrategia(dados: f4p.Cenario) -> None:
    st.subheader("Contexto e fatos estratégicos")
    for fato in dados["contexto_estrategia"]:
        st.info(md(fato))
    st.subheader("Segmentos")
    for nome, segmento in dados["segmentos"].items():
        lado = "Dentro" if segmento["dentro_publico_alvo"] else "Fora"
        st.markdown(f"**{md(nome)}** ({lado} do público-alvo): {md(str(segmento.get('descricao', '')))}")


def aba_cartoes(repo: Repositorio, id_cenario: str, dados: f4p.Cenario) -> None:
    criterios = {c["id"]: c["nome"] for c in dados.get("criterios_produto", [])}
    with st.expander("➕ Adicionar cartão"):
        # Chave nova após salvar: limpa o formulário só quando o cartão foi aceito.
        with st.form(f"novo_cartao_{id_cenario}_{st.session_state.get('salvos', 0)}"):
            segmento = st.selectbox("Segmento", list(dados["segmentos"]))
            proposito = st.text_input("Propósito do cliente")
            nota = st.radio("Nota", [1, 2, 3, 4, 5], index=None, horizontal=True)
            justificativa = st.text_area("Justificativa da nota em relação ao propósito")
            narrativa = st.text_area("Narrativa")
            usados = st.multiselect(
                "Critérios de produto citados", list(criterios), format_func=criterios.get,
                placeholder="Nenhum",
            )
            nova_pessoa = st.checkbox("É uma nova pessoa respondendo", value=True)
            enviado = st.form_submit_button("Salvar cartão", type="primary")
        if enviado:
            cartao = {
                "segmento": segmento, "proposito": proposito.strip(), "nota": nota,
                "justificativa": justificativa.strip(), "narrativa": narrativa.strip(),
                "criterios": usados,
            }
            if erros := f4p.validar_cartao(cartao, dados["segmentos"], set(criterios)):
                st.error("Revise o cartão:\n\n- " + "\n- ".join(erros))
            else:
                novo_id = repo.adicionar_cartao(id_cenario, cartao, nova_pessoa)
                st.session_state["salvos"] = st.session_state.get("salvos", 0) + 1
                st.session_state["aviso"] = f"Cartão {novo_id} salvo."
                st.rerun()

    col1, col2 = st.columns(2)
    segmentos = col1.multiselect("Filtrar por segmento", list(dados["segmentos"]), placeholder="Todos")
    notas = col2.multiselect("Filtrar por nota", [1, 2, 3, 4, 5], placeholder="Todas")
    visiveis = [
        c for c in dados["cartoes_f4p"]
        if (not segmentos or c["segmento"] in segmentos) and (not notas or c["nota"] in notas)
    ]
    st.caption(f"{len(visiveis)} de {len(dados['cartoes_f4p'])} cartões")
    colunas = st.columns(2)
    for i, c in enumerate(visiveis):
        with colunas[i % 2].container(border=True):
            faixa = f4p.faixa_da_nota(c["nota"])
            st.html(f'{ESTILO}<div class="f4p-seg f4p-{faixa}">{ROTULOS[faixa]} · Nota {c["nota"]}</div>')
            st.markdown(f"**{md(c['proposito'])}**")
            st.caption(f"Cartão {c['id']} · {md(c['segmento'])}")
            st.markdown(f"**Justificativa:** {md(c['justificativa'])}")
            st.markdown(f"**Narrativa:** {md(c['narrativa'])}")
            if c.get("criterios"):
                st.caption("Critérios: " + md(", ".join(criterios[x] for x in c["criterios"])))


def aba_box_score(dados: f4p.Cenario) -> None:
    meta = dados["metadados_pesquisa"]
    colunas = st.columns(4)
    colunas[0].metric("Propósitos identificados", meta["propositos_identificados"])
    colunas[1].metric("Pessoas que responderam", meta["pessoas_responderam"])
    colunas[2].metric("Pessoas convidadas", meta["pessoas_convidadas"])
    colunas[3].metric(
        "Taxa de resposta",
        pct(f4p.taxa_resposta(meta["pessoas_responderam"], meta["pessoas_convidadas"])),
    )
    score = f4p.box_score(dados["cartoes_f4p"])
    st.subheader(f"Box Score geral ({score.total} cartões)")
    for coluna, faixa in zip(st.columns(3), f4p.FAIXAS):
        coluna.metric(ROTULOS[faixa], f"{score.contagem[faixa]} ({pct(score.percentual[faixa])})")
        coluna.caption(EXPLICACOES[faixa])
    st.html(ESTILO + barra(score))


def aba_expandido(dados: f4p.Cenario) -> None:
    st.caption(" · ".join(ROTULOS.values()) + ". Cada linha soma 100%.")
    linhas = f4p.box_score_expandido(dados["cartoes_f4p"])
    st.html(ESTILO + "".join(
        f"<strong>{escape(seg)}</strong> ({score.total} cartões){barra(score)}"
        for (seg,), score in linhas.items()
    ))
    st.dataframe(
        [{"Segmento": seg, **linha_tabela(score)} for (seg,), score in linhas.items()],
        hide_index=True,
    )
    with st.expander("Detalhar por propósito"):
        detalhe = f4p.box_score_expandido(dados["cartoes_f4p"], "segmento", "proposito")
        st.dataframe(
            [
                {"Segmento": seg, "Propósito": prop, **linha_tabela(score)}
                for (seg, prop), score in sorted(detalhe.items())
            ],
            hide_index=True,
        )


def aba_matriz(dados: f4p.Cenario) -> None:
    posicoes = f4p.matriz_az(dados)
    html = [ESTILO, '<table class="f4p-matriz"><tr><th></th>']
    html += [f'<th scope="col">{nivel}</th>' for nivel in f4p.ADERENCIAS]
    html.append("</tr>")
    for dentro in (True, False):
        html.append(f'<tr><th scope="row">{"Dentro" if dentro else "Fora"} do Público-Alvo</th>')
        for nivel in f4p.ADERENCIAS:
            aqui = [p for p in posicoes if (p.dentro_publico_alvo, p.aderencia) == (dentro, nivel)]
            html.append(f'<td class="{"f4p-ocupada" if aqui else ""}">{f4p.RECOMENDACOES[dentro, nivel]}')
            html += [
                f'<div class="f4p-seg f4p-{FAIXA_DA_ADERENCIA[nivel]}">'
                f'{escape(p.segmento)}{" (empate)" if p.empate else ""}</div>'
                for p in aqui
            ]
            html.append("</td>")
        html.append("</tr>")
    st.html("".join(html) + "</table>")
    st.caption(
        "A aderência é a faixa com mais cartões no segmento. "
        "Empate entre as faixas mais votadas é tratado como Neutro."
    )
    st.subheader("Desdobramento")
    for p in posicoes:
        lado = "Dentro" if p.dentro_publico_alvo else "Fora"
        aviso = " (empate)" if p.empate else ""
        st.markdown(
            f"**{md(p.segmento)}**: {lado} + {md(p.aderencia)}{aviso} → *{p.recomendacao}*"
        )
    if vazios := set(dados["segmentos"]) - {p.segmento for p in posicoes}:
        st.caption("Sem cartões, fora da matriz: " + md(", ".join(sorted(vazios))))


def aba_criterios(dados: f4p.Cenario) -> None:
    criterios = dados.get("criterios_produto", [])
    if not criterios:
        st.info("Este cenário não tem critérios. Inclua `criterios_produto` no JSON.")
    st.html(ESTILO)
    for criterio in criterios:
        cartoes = f4p.cartoes_do_criterio(dados["cartoes_f4p"], criterio["id"])
        st.subheader(f"{md(criterio['nome'])} ({len(cartoes)} cartões)")
        st.markdown(f"**Hipótese:** {md(criterio['hipotese'])}")
        if cartoes:
            st.html(barra(f4p.box_score(cartoes)))
            with st.expander("Ver justificativas"):
                for c in sorted(cartoes, key=lambda c: c["nota"]):
                    st.markdown(f"**Nota {c['nota']}** · {md(c['segmento'])}: {md(c['justificativa'])}")


def aba_comparar(repo: Repositorio, ids: list[str]) -> None:
    escolhidos = st.multiselect("Cenários", ids, default=ids[:4], placeholder="Escolha")
    linhas, barras = [], [ESTILO]
    for id_cenario in escolhidos:
        try:
            dados = repo.carregar(id_cenario)
        except ErroCenario as erro:
            st.warning(str(erro))
            continue
        meta = dados["metadados_pesquisa"]
        score = f4p.box_score(dados["cartoes_f4p"])
        barras.append(f"<strong>{escape(dados['cenario'])}</strong>{barra(score)}")
        linhas.append({
            "Cenário": dados["cenario"], **linha_tabela(score),
            "Taxa de resposta": pct(
                f4p.taxa_resposta(meta["pessoas_responderam"], meta["pessoas_convidadas"])
            ),
        })
    if linhas:
        st.html("".join(barras))
        st.dataframe(linhas, hide_index=True)


def abrir_repositorio() -> Repositorio:
    """Pasta local ou, no modo online, uma cópia temporária exclusiva da sessão."""
    if not ONLINE:
        return Repositorio()
    if "pasta" not in st.session_state:
        pasta = TemporaryDirectory(prefix="f4p-")
        shutil.copytree(PASTA_PADRAO, pasta.name, dirs_exist_ok=True)
        st.session_state["pasta"] = pasta
    return Repositorio(Path(st.session_state["pasta"].name))


def barra_lateral(repo: Repositorio, ids: list[str]) -> str:
    """Escolha, duplicação e reset do cenário; devolve o id escolhido."""
    with st.sidebar:
        st.title("Simulador F4P")
        if ONLINE:
            st.caption("Versão online: suas alterações são só suas e somem ao recarregar a página.")
        if "ir_para" in st.session_state:
            st.session_state["cenario"] = st.session_state.pop("ir_para")
        elif "cenario" not in st.session_state and "seguradora" in ids:
            st.session_state["cenario"] = "seguradora"
        id_cenario = st.selectbox("Cenário", ids, key="cenario")
        with st.form("duplicar", clear_on_submit=True):
            nome = st.text_input("Nome da cópia", placeholder="Ex.: Seguradora - Turma 1")
            if st.form_submit_button("Duplicar cenário"):
                try:
                    st.session_state["ir_para"] = repo.duplicar(id_cenario, nome)
                    st.session_state["aviso"] = "Cópia criada e selecionada."
                    st.rerun()
                except ErroCenario as erro:
                    st.error(str(erro))
        with st.popover("Resetar cenário", disabled=not repo.pode_resetar(id_cenario)):
            st.write("Volta à versão original e apaga os cartões adicionados.")
            if st.button("Confirmar reset", type="primary"):
                try:
                    repo.resetar(id_cenario)
                    st.session_state["aviso"] = "Cenário resetado."
                    st.rerun()
                except ErroCenario as erro:
                    st.error(str(erro))
    return id_cenario


def main() -> None:
    """Monta a página."""
    st.set_page_config(page_title="Simulador F4P", page_icon="🎯", layout="wide")
    repo = abrir_repositorio()
    ids = repo.listar()
    if not ids:
        st.error("Nenhum cenário encontrado na pasta scenarios/.")
        return
    id_cenario = barra_lateral(repo, ids)
    if aviso := st.session_state.pop("aviso", None):
        st.toast(aviso)
    try:
        dados = repo.carregar(id_cenario)
    except ErroCenario as erro:
        st.error(str(erro))
        return
    st.header(md(dados["cenario"]))
    abas = st.tabs(
        ["1. Estratégia", "2. Cartões F4P", "3. Box Score", "4. Expandido",
         "5. Matriz A-Z", "6. Critérios", "Comparar"]
    )
    with abas[0]:
        aba_estrategia(dados)
    with abas[1]:
        aba_cartoes(repo, id_cenario, dados)
    with abas[2]:
        aba_box_score(dados)
    with abas[3]:
        aba_expandido(dados)
    with abas[4]:
        aba_matriz(dados)
    with abas[5]:
        aba_criterios(dados)
    with abas[6]:
        aba_comparar(repo, ids)


main()
