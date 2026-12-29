# Simulador Educacional Fit for Purpose (F4P)

Demonstra em aula o processo do F4P, de David J. Anderson e Alexei Zheglov: estratégia, captação de cards, Box Score e Matriz A-Z com prática do aluno.

## Instalar

Requer Python 3.10 ou superior.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Rodar

```bash
streamlit run app.py
```

Abre em <http://localhost:8501>, acessível só no próprio computador.

## Testar

```bash
python -m pytest
```

## Versão online (Vercel)

O `Dockerfile.vercel` publica o app a cada push na `main`. Online, cada visitante usa uma cópia temporária dos cenários, que some ao recarregar a página ou quando o servidor reinicia. Para guardar os cards da turma, rode localmente.

## Roteiro de aula

1. **Estratégia & Cenários:** escolha o cenário e use **Duplicar** para trabalhar em uma cópia.
2. **Cards F4P & Contadores:** filtre por segmento ou por Fit, Neutro e Unfit, e cadastre cards ao vivo.
3. **Box Score:** veja o geral e o expandido por segmento.
4. **Matriz A-Z:** a turma posiciona os segmentos ou as narrativas e depois clica em **Revelar Matriz F4P / Comparar**.
5. **Fim:** baixe o resumo da sessão (`.md`), na aba 4, e o cenário (`.json`), em **Exportar**.

O público-alvo dos segmentos fica escondido na aba 1 até a revelação. O posicionamento fica só em memória: recarregar a página o apaga, a menos que você exporte o cenário.

**Resetar** volta à versão original e apaga os cards adicionados e o posicionamento. Em cópias e cenários importados, a versão original é a do momento em que foram criados.

O cenário escolhido na aba 1 vale para todas as abas e fica no endereço da página (`?cenario=...`), então continua ativo ao recarregar. Trocar de cenário limpa os filtros e o posicionamento do anterior: exporte antes, se quiser guardá-lo.

## Importar e exportar

- **Exportar** gera um `.json` com os cards da aula e `posicionamento_alunos`.
- **Importar** aceita `.json` em UTF-8 de até 2 MB. Os erros aparecem em lista e nada é gravado enquanto houver problema.
- Se o nome já existir, mude o nome ou confirme a sobrescrita, que troca também a versão usada pelo reset.

Para testar: exporte `seguradora`, importe o arquivo baixado com outro nome e confira se os cards e o posicionamento voltaram. Para ver os erros, mude uma nota para 9 no arquivo e importe de novo.

## Regras de cálculo

- **Classes:** 4 e 5 Fit, 3 Neutro, 1 e 2 Unfit.
- **Aderência:** a classe com mais cards no segmento. No modo por narrativa, vale a nota do próprio card. Empate entre as mais votadas vira Neutro e aparece sinalizado.
- **Percentuais:** uma casa decimal, ajustados para cada linha somar exatamente 100%.
- **Propósitos identificados:** valor informado em `metadados_pesquisa`, não contado a partir dos cards.
- **Respondentes:** um novo card soma 1 pessoa, salvo se a opção "nova pessoa" for desmarcada. Se os respondentes passarem dos convidados, o total de convidados acompanha.

## Criar um cenário

Importe um `.json` pelo app ou coloque-o em `scenarios/`, usando `scenarios/saas.json` como modelo. Ele é validado ao abrir, e os erros aparecem na tela.

- `criterios_produto`: lista com `id`, `nome` e `hipotese`.
- `criterios`, em cada card: ids dos critérios que a justificativa cita.
- `posicionamento_alunos` (opcional): gerado pela exportação.
- `segmentos`: cada um com `dentro_publico_alvo` (`true` ou `false`).

As versões usadas pelo reset ficam em `scenarios/originais/`. Se editar à mão um cenário que já tem original, edite também o arquivo de lá.

O cenário `saas.json` é fictício. Os critérios associados aos cards da seguradora são uma interpretação das justificativas e podem ser ajustados no JSON.
