"""Simulador educacional Fit for Purpose (F4P). Execute com: streamlit run app.py"""

from __future__ import annotations

import os
import shutil
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

import streamlit as st

from core import f4p_engine as f4p
from core.ai_access import Acesso, ErroAcesso, acesso_configurado
from core.ai_evaluator import aplicar_avaliacoes, avaliar_segmentos, provedor_configurado
from core.f4p_engine import pct
from core.repository import (
    PASTA_PADRAO, ErroCenario, Repositorio, exportar, gerar_id, ler_importacao,
)

ONLINE = os.environ.get("F4P_ONLINE") == "1"

SIMBOLOS = {f4p.FIT: "●", f4p.NEUTRO: "◆", f4p.UNFIT: "▲"}
ROTULOS = {c: f"{SIMBOLOS[c]} {c} ({f4p.NOTAS_DA_CLASSE[c]})" for c in f4p.CLASSES}
NOTAS = {f4p.FIT: "4 e 5", f4p.NEUTRO: "3", f4p.UNFIT: "1 e 2"}
TODAS = "Todas"
EXPLICACOES = {
    f4p.FIT: "Adequado à finalidade.",
    f4p.NEUTRO: "Neutro ou medíocre.",
    f4p.UNFIT: "Inadequado ao propósito.",
}
CLASSE_DA_ADERENCIA = {nivel: classe for classe, nivel in f4p.ADERENCIA_DA_CLASSE.items()}

ESTILO = """<style>
.f4p-barra {display:flex; gap:2px; height:2rem; margin:.25rem 0 .75rem}
.f4p-barra div {border-radius:4px; text-align:center; line-height:2rem; overflow:hidden; white-space:nowrap}
.f4p-Fit {background:#0aac23; color:#0b0b0b}
.f4p-Neutro {background:#fbb315; color:#0b0b0b}
.f4p-Unfit {background:#dc3c3d; color:#fff}
.f4p-aluno {background:#fff; color:#0b0b0b; border:2px solid #474747}
.f4p-matriz {width:100%; border-collapse:separate; border-spacing:6px; table-layout:fixed; font-size:.9rem}
.f4p-matriz th {padding:.35rem; text-align:center; overflow-wrap:break-word}
.f4p-matriz th:first-child {width:5rem}
.f4p-matriz td {padding:.5rem; vertical-align:top; height:8rem; border-radius:6px; background:#f0f0f0}
.f4p-seg {margin-top:.4rem; padding:.25rem .5rem; border-radius:4px; font-weight:600; overflow-wrap:anywhere}
</style>"""

ItemMatriz = tuple[str, bool, str, str]  # rótulo, dentro, aderência, classe CSS


def md(texto: str) -> str:
    """Escapa texto vindo do JSON para uso em Markdown."""
    return "".join(f"\\{c}" if c in r"\`*_{}[]()<>#+-.!|~$:" else c for c in texto)


def barra(score: f4p.BoxScore) -> str:
    """Barra empilhada de 100% em HTML."""
    partes = [
        f'<div class="f4p-{classe}" style="width:{score.percentual[classe]}%" '
        f'title="{ROTULOS[classe]}: {score.contagem[classe]} ({pct(score.percentual[classe])})">'
        f"{SIMBOLOS[classe]} {pct(score.percentual[classe])}</div>"
        for classe in f4p.CLASSES
        if score.contagem[classe]
    ]
    return f'<div class="f4p-barra">{"".join(partes)}</div>'


def linha_tabela(score: f4p.BoxScore) -> dict[str, str]:
    """Colunas de contagem e percentual de uma linha do Box Score."""
    colunas = {
        ROTULOS[c]: f"{score.contagem[c]} ({pct(score.percentual[c])})" for c in f4p.CLASSES
    }
    return {**colunas, "Total": f"{score.total} ({pct(sum(score.percentual.values()))})"}


def matriz_html(itens: list[ItemMatriz], recomendar: bool) -> str:
    """Matriz A-Z em HTML com os itens em seus quadrantes."""
    html = [ESTILO, '<table class="f4p-matriz"><tr><td style="background:none;height:auto"></td>']
    html += [f'<th scope="col">{nivel}</th>' for nivel in f4p.ADERENCIAS]
    html.append("</tr>")
    for dentro in (True, False):
        html.append(f'<tr><th scope="row">{f4p.lado(dentro)} do Público-Alvo</th>')
        for nivel in f4p.ADERENCIAS:
            html.append("<td>")
            if recomendar:
                html.append(f"<em>{f4p.RECOMENDACOES[dentro, nivel]}</em>")
            html += [
                f'<div class="f4p-seg {css}">{escape(rotulo)}</div>'
                for rotulo, d, n, css in itens
                if (d, n) == (dentro, nivel)
            ]
            html.append("</td>")
        html.append("</tr>")
    return "".join(html) + "</table>"


# --- Estado da sessão ---------------------------------------------------------------


def abrir_repositorio() -> Repositorio:
    """Pasta local ou, no modo online, uma cópia temporária exclusiva da sessão."""
    if not ONLINE:
        return Repositorio()
    if "pasta" not in st.session_state:
        pasta = TemporaryDirectory(prefix="f4p-")
        shutil.copytree(PASTA_PADRAO, pasta.name, dirs_exist_ok=True)
        st.session_state["pasta"] = pasta
    return Repositorio(Path(st.session_state["pasta"].name))


def definir_posicionamento(id_cenario: str, dados: f4p.Posicionamento) -> None:
    """Troca o posicionamento em memória, volta ao Modo Aluno e recria os botões."""
    st.session_state[f"pos_{id_cenario}"] = {
        tipo: dict(dados.get(tipo, {})) for tipo in (f4p.SEGMENTOS, f4p.CARTOES)
    }
    st.session_state[f"revelado_{id_cenario}"] = False
    st.session_state["versao"] = st.session_state.get("versao", 0) + 1


def posicionamento_atual(id_cenario: str, dados: f4p.Cenario) -> f4p.Posicionamento:
    """Posicionamento da sessão; na primeira vez, o que veio no arquivo."""
    if f"pos_{id_cenario}" not in st.session_state:
        definir_posicionamento(id_cenario, dados.get("posicionamento_alunos", {}))
    return st.session_state[f"pos_{id_cenario}"]


def trocar_cenario(novo: str) -> None:
    """Define o cenário ativo e descarta o estado transitório do anterior."""
    anterior = st.session_state.get("cenario_ativo_id")
    if anterior and anterior != novo:
        for chave in ("pos", "revelado", "filtro_segmento", "filtro_classe", "tipo", "ia", "avaliacoes"):
            st.session_state.pop(f"{chave}_{anterior}", None)
    st.session_state["cenario_ativo_id"] = novo


def cenario_ativo(ids: list[str]) -> str:
    """Id do cenário ativo: sessão, depois endereço da página, depois o padrão."""
    if "ir_para" in st.session_state:
        trocar_cenario(st.session_state.pop("ir_para"))
    pedido = st.session_state.get("cenario_ativo_id") or st.query_params.get("cenario")
    if pedido not in ids:
        padrao = "seguradora" if "seguradora" in ids else ids[0]
        if pedido:
            st.warning(f"O cenário “{md(pedido)}” não está mais disponível. Abri “{padrao}”.")
        pedido = padrao
    trocar_cenario(pedido)
    # No endereço, o cenário sobrevive a recarregar a página e a reconexões do servidor.
    if st.query_params.get("cenario") != pedido:
        st.query_params["cenario"] = pedido
    return pedido


def concluir(aviso: str, ir_para: str | None = None) -> None:
    """Guarda o aviso, seleciona o cenário indicado e recarrega a página."""
    st.session_state["aviso"] = aviso
    if ir_para:
        st.session_state["ir_para"] = ir_para
    st.rerun()


# --- Aba 1 --------------------------------------------------------------------------


def painel_importar(repo: Repositorio) -> None:
    chave = st.session_state.get("envios", 0)
    arquivo = st.file_uploader("Arquivo do cenário (.json, até 2 MB)", type="json", key=f"envio_{chave}")
    if arquivo is None:
        return
    try:
        dados = ler_importacao(arquivo.getvalue())
    except ErroCenario as erro:
        st.error(str(erro))
        return
    st.success(
        f"Arquivo válido: {md(dados['cenario'])}, com {len(dados['cartoes_f4p'])} cards "
        f"e {len(dados['segmentos'])} segmentos."
    )
    nome = st.text_input("Salvar como", value=Path(arquivo.name).stem, key=f"nome_{arquivo.file_id}")
    novo_id = gerar_id(nome)
    sobrescrever = False
    if novo_id and repo.existe(novo_id):
        st.warning(f"Já existe o cenário “{novo_id}”. Mude o nome acima ou confirme a sobrescrita.")
        sobrescrever = st.checkbox(
            f"Sobrescrever “{novo_id}”, inclusive a versão usada pelo reset", key=f"sobre_{novo_id}"
        )
    if st.button("Importar cenário", type="primary"):
        try:
            repo.importar(dados, nome, sobrescrever)
        except ErroCenario as erro:
            st.error(str(erro))
            return
        definir_posicionamento(novo_id, dados.get("posicionamento_alunos", {}))
        st.session_state["envios"] = chave + 1
        concluir("Cenário importado.", novo_id)


def painel_duplicar(repo: Repositorio, id_cenario: str) -> None:
    with st.form("duplicar", clear_on_submit=True):
        nome = st.text_input("Nome da cópia", placeholder="Ex.: Seguradora - Turma 1")
        if st.form_submit_button("Duplicar cenário"):
            try:
                novo_id = repo.duplicar(id_cenario, nome)
            except ErroCenario as erro:
                st.error(str(erro))
                return
            definir_posicionamento(novo_id, {})
            concluir("Cópia criada e selecionada.", novo_id)


def painel_resetar(repo: Repositorio, id_cenario: str) -> None:
    st.write("Volta à versão original: apaga os cards adicionados, as mudanças no contexto e o posicionamento dos alunos.")
    if not repo.pode_resetar(id_cenario):
        st.caption("Este cenário ainda não foi alterado.")
    elif st.button("Confirmar reset", type="primary"):
        try:
            repo.resetar(id_cenario)
        except ErroCenario as erro:
            st.error(str(erro))
            return
        definir_posicionamento(id_cenario, {})
        concluir("Cenário resetado.")


def gravar_contexto(repo: Repositorio, id_cenario: str, fatos: list[str], aviso: str) -> None:
    try:
        repo.salvar_contexto(id_cenario, fatos)
    except ErroCenario as erro:
        st.error(str(erro))
        return
    concluir(aviso)


def painel_contexto(repo: Repositorio, id_cenario: str, fatos: list[str]) -> None:
    """Lista os fatos estratégicos, com inserção, alteração e exclusão."""
    for i, fato in enumerate(fatos):
        # O texto na chave evita agir sobre outro fato se a lista mudou em outra sessão.
        chave = f"{id_cenario}_{i}_{fato}"
        texto, alterar, excluir = st.columns([8, 1, 1], vertical_alignment="center")
        texto.info(md(fato))
        with alterar.popover("Alterar", width="stretch", key=f"alterar_{chave}"):
            with st.form(f"form_{chave}", border=False):
                novo = st.text_area(
                    "Fato estratégico", value=fato, key=f"texto_{chave}", width=500, height=150
                )
                if st.form_submit_button("Salvar alteração", type="primary"):
                    gravar_contexto(
                        repo, id_cenario, [*fatos[:i], novo, *fatos[i + 1:]], "Fato alterado."
                    )
        with excluir.popover("Excluir", width="stretch", key=f"excluir_{chave}"):
            st.write("Excluir este fato do contexto?")
            if st.button("Confirmar exclusão", type="primary", key=f"confirmar_{chave}"):
                gravar_contexto(repo, id_cenario, fatos[:i] + fatos[i + 1:], "Fato excluído.")
    if not fatos:
        st.caption("Nenhum fato cadastrado.")
    # A chave muda com a quantidade: limpa o campo e fecha o painel depois de inserir.
    chave = f"{id_cenario}_{len(fatos)}"
    with st.popover("➕ Inserir fato", key=f"inserir_{chave}"):
        with st.form(f"form_inserir_{chave}", border=False):
            novo = st.text_area(
                "Novo fato estratégico", key=f"texto_inserir_{chave}", width=500, height=150
            )
            if st.form_submit_button("Inserir", type="primary"):
                gravar_contexto(repo, id_cenario, [*fatos, novo], "Fato inserido.")


def aba_estrategia(
    repo: Repositorio, ids: list[str], id_cenario: str, dados: f4p.Cenario | None
) -> None:
    # O seletor só reflete o cenário ativo; quem manda é cenario_ativo_id.
    st.session_state["seletor_cenario"] = id_cenario
    st.selectbox(
        "Cenário", ids, key="seletor_cenario",
        on_change=lambda: trocar_cenario(st.session_state["seletor_cenario"]),
    )
    colunas = st.columns(4)
    with colunas[0].popover("Importar", width="stretch"):
        painel_importar(repo)
    with colunas[1].popover("Exportar", width="stretch", disabled=dados is None):
        if dados is not None:
            st.write("Inclui os cards adicionados e o posicionamento dos alunos.")
            st.download_button(
                "Baixar cenário (.json)", exportar(dados, posicionamento_atual(id_cenario, dados)),
                file_name=f"{id_cenario}.json", mime="application/json", type="primary",
            )
    with colunas[2].popover("Duplicar", width="stretch", disabled=dados is None):
        painel_duplicar(repo, id_cenario)
    with colunas[3].popover("Resetar", width="stretch"):
        painel_resetar(repo, id_cenario)
    if ONLINE:
        st.caption(
            "Versão online: suas alterações são só suas e somem ao recarregar a página. "
            "Exporte o cenário para guardá-las."
        )
    if dados is None:
        return
    st.subheader("Contexto e fatos estratégicos")
    painel_contexto(repo, id_cenario, dados["contexto_estrategia"])
    st.subheader("Segmentos")
    revelado = st.session_state.get(f"revelado_{id_cenario}", False)
    for nome, segmento in dados["segmentos"].items():
        lado = f" ({f4p.lado(segmento['dentro_publico_alvo'])} do público-alvo)" if revelado else ""
        st.markdown(f"**{md(nome)}**{lado}: {md(str(segmento.get('descricao', '')))}")
    if not revelado:
        st.caption("O público-alvo de cada segmento aparece aqui depois de revelar a Matriz F4P.")


# --- Aba 2 --------------------------------------------------------------------------


def contadores(dados: f4p.Cenario) -> None:
    """Respondentes e quantidades por classe."""
    meta = dados["metadados_pesquisa"]
    colunas = st.columns(4)
    colunas[0].metric("Convidados", meta["pessoas_convidadas"])
    colunas[1].metric("Respondentes", meta["pessoas_responderam"])
    colunas[2].metric(
        "Taxa de resposta",
        pct(f4p.taxa_resposta(meta["pessoas_responderam"], meta["pessoas_convidadas"])),
    )
    colunas[3].metric("Propósitos identificados", meta["propositos_identificados"])
    score = f4p.box_score(dados["cartoes_f4p"])
    for coluna, classe in zip(st.columns(3), f4p.CLASSES):
        coluna.metric(ROTULOS[classe], f"{score.contagem[classe]} ({pct(score.percentual[classe])})")
        coluna.caption(EXPLICACOES[classe])


def formulario_card(repo: Repositorio, id_cenario: str, dados: f4p.Cenario) -> None:
    criterios = {c["id"]: c["nome"] for c in dados.get("criterios_produto", [])}
    # Chave nova após salvar: limpa o formulário só quando o card foi aceito.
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
        enviado = st.form_submit_button("Salvar card", type="primary")
    if not enviado:
        return
    cartao = {
        "segmento": segmento, "proposito": proposito.strip(), "nota": nota,
        "justificativa": justificativa.strip(), "narrativa": narrativa.strip(),
        "criterios": usados,
    }
    if erros := f4p.validar_cartao(cartao, dados["segmentos"], set(criterios)):
        st.error("Revise o card:\n\n- " + "\n- ".join(erros))
        return
    try:
        novo_id = repo.adicionar_cartao(id_cenario, cartao, nova_pessoa)
    except ErroCenario as erro:
        st.error(str(erro))
        return
    st.session_state["salvos"] = st.session_state.get("salvos", 0) + 1
    concluir(f"Card {novo_id} salvo.")


def painel_criterios(dados: f4p.Cenario) -> None:
    criterios = dados.get("criterios_produto", [])
    if not criterios:
        st.info("Este cenário não tem critérios. Inclua `criterios_produto` no JSON.")
    for criterio in criterios:
        cartoes = f4p.cartoes_do_criterio(dados["cartoes_f4p"], criterio["id"])
        st.markdown(f"**{md(criterio['nome'])}** ({len(cartoes)} cards): {md(criterio['hipotese'])}")
        if cartoes:
            st.html(ESTILO + barra(f4p.box_score(cartoes)))


def aba_cards(repo: Repositorio, id_cenario: str, dados: f4p.Cenario) -> None:
    contadores(dados)
    with st.expander("➕ Adicionar card"):
        formulario_card(repo, id_cenario, dados)
    with st.expander("Critérios de produto"):
        painel_criterios(dados)
    col1, col2 = st.columns(2)
    segmentos = col1.multiselect(
        "Filtrar por segmento", list(dados["segmentos"]), placeholder="Todos",
        key=f"filtro_segmento_{id_cenario}",
    )
    todos = dados["cartoes_f4p"]
    do_segmento = f4p.box_score(f4p.filtrar(todos, segmentos))
    rotulos = {TODAS: f"Todas ({do_segmento.total})"} | {
        c: f"{SIMBOLOS[c]} {c} - {NOTAS[c]} ({do_segmento.contagem[c]})" for c in f4p.CLASSES
    }
    chave_classe = f"filtro_classe_{id_cenario}"
    # Regravar mantém a escolha quando as quantidades dos rótulos mudam.
    st.session_state[chave_classe] = st.session_state.get(chave_classe, TODAS)
    escolha = col2.radio(
        "Filtrar por classificação", list(rotulos), format_func=rotulos.get, horizontal=True,
        key=chave_classe,
    )
    nomes = {c["id"]: c["nome"] for c in dados.get("criterios_produto", [])}
    visiveis = f4p.filtrar(todos, segmentos, None if escolha == TODAS else escolha)
    resumo = f"Exibindo {len(visiveis)} de {len(todos)} cards"
    if escolha != TODAS:
        resumo += f" — {escolha} ({NOTAS[escolha]})"
    if segmentos:
        resumo += f" · {', '.join(segmentos)}"
    st.markdown(f"**{md(resumo)}**")
    colunas = st.columns(2)
    for i, c in enumerate(visiveis):
        with colunas[i % 2].container(border=True):
            classe = f4p.classificar_nota(c["nota"])
            st.html(
                f'{ESTILO}<div class="f4p-seg f4p-{classe}">'
                f'{SIMBOLOS[classe]} {classe} · Nota {c["nota"]}</div>'
            )
            st.markdown(f"**{md(c['proposito'])}**")
            st.caption(f"Card {c['id']} · {md(c['segmento'])}")
            st.markdown(f"**Justificativa:** {md(c['justificativa'])}")
            st.markdown(f"**Narrativa:** {md(c['narrativa'])}")
            if c.get("criterios"):
                st.caption("Critérios: " + md(", ".join(nomes[x] for x in c["criterios"])))


# --- Aba 3 --------------------------------------------------------------------------


def aba_box_score(
    repo: Repositorio, ids: list[str], id_cenario: str, dados: f4p.Cenario
) -> None:
    score = f4p.box_score(dados["cartoes_f4p"])
    st.caption("Legenda: " + " · ".join(ROTULOS.values()))
    st.subheader(f"Geral ({score.total} cards)")
    st.html(ESTILO + barra(score))
    st.dataframe([linha_tabela(score)], hide_index=True)

    st.subheader("Expandido por segmento")
    linhas = f4p.box_score_expandido(dados["cartoes_f4p"])
    st.html(ESTILO + "".join(
        f"<strong>{escape(seg)}</strong> ({s.total} cards){barra(s)}"
        for (seg,), s in linhas.items()
    ))
    st.dataframe(
        [{"Segmento": seg, **linha_tabela(s)} for (seg,), s in linhas.items()], hide_index=True
    )
    with st.expander("Detalhar por propósito"):
        detalhe = f4p.box_score_expandido(dados["cartoes_f4p"], "segmento", "proposito")
        st.dataframe(
            [
                {"Segmento": seg, "Propósito": prop, **linha_tabela(s)}
                for (seg, prop), s in sorted(detalhe.items())
            ],
            hide_index=True,
        )
    with st.expander("Comparar cenários"):
        comparar_cenarios(repo, ids, id_cenario)


def comparar_cenarios(repo: Repositorio, ids: list[str], ativo: str) -> None:
    linhas, barras = [], [ESTILO]
    escolhidos = st.multiselect(
        "Cenários", ids, default=[ativo], placeholder="Escolha", key=f"comparar_{ativo}"
    )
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


# --- Aba 4 --------------------------------------------------------------------------


def botoes_do_item(chave: str, salvo: dict | None) -> dict | None:
    """Botões dos dois eixos; devolve a resposta quando ambos estão marcados."""
    chave_y, chave_x = f"{chave}_y", f"{chave}_x"
    if salvo:  # o Streamlit descarta o estado de botões que saíram da tela
        st.session_state.setdefault(chave_y, salvo["dentro_publico_alvo"])
        st.session_state.setdefault(chave_x, salvo["aderencia"])
    dentro = st.segmented_control(
        "Público-alvo", [True, False], format_func=f4p.lado, key=chave_y
    )
    nivel = st.segmented_control("Aderência", f4p.ADERENCIAS, key=chave_x)
    if dentro is None or nivel is None:
        return None
    return {"dentro_publico_alvo": dentro, "aderencia": nivel}


def modo_aluno(id_cenario: str, dados: f4p.Cenario, tipo: str, respostas: dict) -> None:
    itens = f4p.gabarito(dados, tipo)
    cartoes = {str(c["id"]): c for c in dados["cartoes_f4p"]}
    esquerda, direita = st.columns([2, 3])
    with esquerda.container(height=620):
        for chave, posicao in itens.items():
            with st.container(border=True):
                if tipo == f4p.CARTOES:
                    c = cartoes[chave]
                    st.markdown(f"**\\#{chave}** “{md(c['narrativa'])}”")
                    st.caption(f"{md(c['segmento'])} · {md(c['proposito'])}")
                else:
                    st.markdown(f"**{md(posicao.rotulo)}**")
                    st.caption(md(str(dados["segmentos"][chave].get("descricao", ""))))
                resposta = botoes_do_item(
                    f"q_{id_cenario}_{st.session_state['versao']}_{tipo}_{chave}",
                    respostas.get(chave),
                )
                if resposta:
                    respostas[chave] = resposta
                else:
                    respostas.pop(chave, None)
    with direita:
        st.html(matriz_html(
            [
                (itens[k].rotulo, r["dentro_publico_alvo"], r["aderencia"], "f4p-aluno")
                for k, r in respostas.items() if k in itens
            ],
            recomendar=False,
        ))
        st.progress(
            len(respostas) / len(itens) if itens else 0.0,
            f"{len(respostas)} de {len(itens)} posicionados",
        )
        if st.button("Revelar Matriz F4P / Comparar", type="primary"):
            st.session_state[f"revelado_{id_cenario}"] = True
            st.rerun()
        if any(respostas) and st.button("Limpar posicionamento"):
            atual = st.session_state[f"pos_{id_cenario}"]
            definir_posicionamento(id_cenario, {**atual, tipo: {}})
            st.rerun()


def bloco_acesso(acesso: Acesso) -> None:
    """Validação do código que libera a IA nesta sessão."""
    with st.container(border=True):
        st.markdown("**A avaliação por IA precisa de autorização.** Até lá, vale o valor do JSON.")
        if not acesso_configurado():
            st.info(
                "O código de acesso não está configurado neste servidor. "
                "O simulador continua funcionando no modo determinístico (JSON)."
            )
            return
        with st.form("codigo_ia", border=False):
            digitado = st.text_input(
                "Digite o código de 6 dígitos", max_chars=7,
                help="Peça o código ao professor. Ele libera a IA por 20 minutos nesta sessão.",
            )
            validar = st.form_submit_button("Validar", type="primary")
        if validar:
            try:
                acesso.validar(digitado)
            except ErroAcesso as erro:
                st.error(str(erro))
            else:
                st.rerun()


def avaliacoes_por_ia(id_cenario: str, dados: f4p.Cenario) -> dict[str, dict]:
    """Botão da avaliação por IA; devolve as avaliações por segmento, ou vazio se desligado."""
    ligado = st.toggle(
        "Avaliar Público-Alvo com IA (baseado no Contexto Estratégico)", key=f"ia_{id_cenario}",
        help="Exige um código de acesso. Envia o contexto e a descrição dos segmentos ao provedor de IA configurado. "
        "A aderência continua calculada pelas notas.",
    )
    chave = f"avaliacoes_{id_cenario}"
    if not ligado:
        st.session_state.pop(chave, None)  # religar tenta de novo o que falhou
        return {}
    acesso = st.session_state.setdefault("acesso_ia", Acesso())
    if acesso.liberado():
        minutos, segundos = divmod(acesso.segundos_restantes(), 60)
        st.caption(f"Acesso à IA liberado por mais {minutos} min {segundos:02d} s.")
    # O que já foi avaliado continua na tela após o prazo: não gera nova chamada.
    if chave not in st.session_state or st.session_state[chave][0] != dados:
        if provedor_configurado() and not acesso.liberado():
            bloco_acesso(acesso)
            return {}
        with st.spinner("Avaliando o público-alvo..."):
            st.session_state[chave] = (dados, avaliar_segmentos(dados, acesso))
    avaliacoes = st.session_state[chave][1]
    if falhas := [nome for nome, a in avaliacoes.items() if a["origem"] == "json"]:
        motivos = " ".join(sorted({avaliacoes[nome]["motivo"] for nome in falhas}))
        st.warning(
            f"Modo determinístico (JSON) usado em: {md(', '.join(falhas))}. {md(motivos)}"
        )
    return avaliacoes


def texto_avaliacao(avaliacao: dict, no_json: bool, resposta: dict | None) -> str:
    """Evidência, justificativa e divergências da avaliação de um segmento, em Markdown."""
    if avaliacao["origem"] == "json":
        return "**Público-alvo:** valor do JSON (modo determinístico)."
    dentro = avaliacao["dentro_publico_alvo"]
    linhas = [
        f"**Avaliação da IA:** {f4p.lado(dentro)} do Público-Alvo "
        f"(confiança {avaliacao['confianca'].replace('media', 'média')})",
        f"**Evidência no contexto:** {md(avaliacao['evidencia_no_contexto'])}",
        f"**Justificativa:** {md(avaliacao['justificativa_didatica'])}",
    ]
    if resposta and resposta["dentro_publico_alvo"] != dentro:
        linhas.append(f"⚠️ **A IA diverge do aluno**, que marcou {f4p.lado(not dentro)}.")
    if no_json != dentro:
        linhas.append(f"⚠️ **A IA diverge do JSON**, que define {f4p.lado(no_json)}.")
    return "\n\n".join(linhas)


def modo_revelacao(
    id_cenario: str, dados: f4p.Cenario, tipo: str, posicionamento: f4p.Posicionamento
) -> None:
    avaliacoes = avaliacoes_por_ia(id_cenario, dados)
    avaliado = aplicar_avaliacoes(dados, avaliacoes)
    comparacoes = f4p.comparar(avaliado, tipo, posicionamento)
    respondidas = [c for c in comparacoes if c.resposta]
    acertos = sum(c.acertou for c in respondidas)
    colunas = st.columns(3)
    colunas[0].metric("Acertos", acertos)
    colunas[1].metric("Divergências", len(respondidas) - acertos)
    colunas[2].metric("Sem resposta", len(comparacoes) - len(respondidas))

    esquerda, direita = st.columns(2)
    with esquerda:
        st.subheader("Posição do aluno")
        st.html(matriz_html(
            [
                (f"{'✓' if c.acertou else '✗'} {c.gabarito.rotulo}",
                 c.resposta["dentro_publico_alvo"], c.resposta["aderencia"], "f4p-aluno")
                for c in respondidas
            ],
            recomendar=True,
        ))
    with direita:
        st.subheader("Gabarito F4P")
        st.html(matriz_html(
            [
                (c.gabarito.rotulo + (" (empate)" if c.gabarito.empate else ""),
                 c.gabarito.dentro_publico_alvo, c.gabarito.aderencia,
                 f"f4p-{CLASSE_DA_ADERENCIA[c.gabarito.aderencia]}")
                for c in comparacoes
            ],
            recomendar=True,
        ))
    st.caption(
        "Segmento: a classe com mais cards define a aderência, e empate vira Neutro. "
        "Narrativa: vale a nota do próprio card e o público-alvo do seu segmento."
    )
    botoes = st.columns(2)
    if botoes[0].button("Voltar ao Modo Aluno", width="stretch"):
        st.session_state[f"revelado_{id_cenario}"] = False
        st.rerun()
    resumo = f4p.resumo_sessao(avaliado, posicionamento)
    if avaliacoes:
        resumo += "\n## Público-alvo avaliado com IA\n" + "".join(
            f"\n### {nome}\n\n"
            f"{texto_avaliacao(a, dados['segmentos'][nome]['dentro_publico_alvo'], posicionamento[f4p.SEGMENTOS].get(nome))}\n"
            for nome, a in avaliacoes.items()
        )
    botoes[1].download_button(
        "Baixar resumo da sessão (.md)", resumo,
        file_name=f"resumo-{id_cenario}.md", mime="text/markdown", width="stretch",
    )

    st.subheader("Item a item")
    # Mesma ordem de comparacoes: por card, a dos cards; por segmento, o próprio rótulo.
    segmentos = (
        [c["segmento"] for c in dados["cartoes_f4p"]] if tipo == f4p.CARTOES
        else [c.gabarito.rotulo for c in comparacoes]
    )
    for c, segmento in zip(comparacoes, segmentos):
        p = c.gabarito
        texto = (
            f"**{md(p.rotulo)}**: {f4p.lado(p.dentro_publico_alvo)} + {md(p.aderencia)} "
            f"→ *{p.recomendacao}*"
        )
        extra = ""
        if segmento in avaliacoes:
            no_json = dados["segmentos"][segmento]["dentro_publico_alvo"]
            extra = "\n\n" + texto_avaliacao(avaliacoes[segmento], no_json, c.resposta)
        if c.resposta is None:
            st.info(f"Sem resposta. {texto}{extra}")
        elif c.acertou:
            st.success(f"✓ Acerto. {texto}{extra}")
        else:
            motivos = "\n".join(f"- {md(e)}" for e in c.explicacoes)
            st.warning(f"✗ Divergência. {texto}\n\n{motivos}{extra}")


def aba_matriz(id_cenario: str, dados: f4p.Cenario) -> None:
    posicionamento = posicionamento_atual(id_cenario, dados)
    tipo = st.radio(
        "O que posicionar", [f4p.SEGMENTOS, f4p.CARTOES], horizontal=True,
        format_func={f4p.SEGMENTOS: "Segmentos", f4p.CARTOES: "Narrativas dos cards"}.get,
        key=f"tipo_{id_cenario}",
    )
    if st.session_state[f"revelado_{id_cenario}"]:
        modo_revelacao(id_cenario, dados, tipo, posicionamento)
    else:
        modo_aluno(id_cenario, dados, tipo, posicionamento[tipo])
    com_cards = {c["segmento"] for c in dados["cartoes_f4p"]}
    if vazios := [s for s in dados["segmentos"] if s not in com_cards]:
        st.caption("Sem cards, fora da matriz: " + md(", ".join(vazios)))


def main() -> None:
    """Monta a página."""
    st.set_page_config(page_title="Simulador F4P", page_icon="🎯", layout="wide")
    repo = abrir_repositorio()
    ids = repo.listar()
    if not ids:
        st.error("Nenhum cenário encontrado na pasta scenarios/.")
        return
    id_cenario = cenario_ativo(ids)
    if aviso := st.session_state.pop("aviso", None):
        st.toast(aviso)

    dados = None
    try:
        dados = repo.carregar(id_cenario)
        st.header(md(dados["cenario"]))
        st.caption(f"Cenário ativo: **{md(id_cenario)}** · {len(dados['cartoes_f4p'])} cards")
    except ErroCenario as erro:
        st.error(str(erro))
    abas = st.tabs([
        "1. Estratégia & Cenários", "2. Cards F4P & Contadores", "3. Box Score",
        "4. Matriz A-Z (Prática do Aluno)",
    ])
    with abas[0]:
        aba_estrategia(repo, ids, id_cenario, dados)
    if dados is None:
        return
    with abas[1]:
        aba_cards(repo, id_cenario, dados)
    with abas[2]:
        aba_box_score(repo, ids, id_cenario, dados)
    with abas[3]:
        aba_matriz(id_cenario, dados)


main()
