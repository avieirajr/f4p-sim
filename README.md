# Simulador Educacional Fit for Purpose (F4P)

Demonstra em aula o processo do F4P, de David J. Anderson e Alexei Zheglov: estratégia, captação de cartões, Box Score, Box Score Expandido e Matriz A-Z.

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

O `Dockerfile.vercel` publica o app a cada push na `main`. Online, cada visitante usa uma cópia temporária dos cenários, que some ao recarregar a página ou quando o servidor reinicia. Para guardar os cartões da turma, rode localmente.

## Antes da aula

Na barra lateral, use **Duplicar cenário** para trabalhar em uma cópia, ou **Resetar cenário** para voltar à versão original. O reset de uma cópia volta ao momento em que ela foi criada.

## Regras de cálculo

- **Faixas:** 5 e 4 adequado, 3 neutro, 2 e 1 inadequado.
- **Aderência:** a faixa com mais cartões no segmento. Empate entre as mais votadas vira Neutro e aparece sinalizado.
- **Percentuais:** uma casa decimal, ajustados para cada linha somar exatamente 100%.
- **Propósitos identificados:** valor informado em `metadados_pesquisa`, não contado a partir dos cartões.
- **Respondentes:** um novo cartão soma 1 pessoa, salvo se a opção "nova pessoa" for desmarcada. Se os respondentes passarem dos convidados, o total de convidados acompanha.

## Criar um cenário

Coloque um arquivo `.json` em `scenarios/`, usando `scenarios/saas.json` como modelo. Ele é validado ao abrir, e os erros aparecem na tela.

- `criterios_produto`: lista com `id`, `nome` e `hipotese`.
- `criterios`, em cada cartão: ids dos critérios que a justificativa cita.
- `segmentos`: cada um com `dentro_publico_alvo` (`true` ou `false`).

As versões usadas pelo reset ficam em `scenarios/originais/`. Se editar à mão um cenário que já tem original, edite também o arquivo de lá.

O cenário `saas.json` é fictício. Os critérios associados aos cartões da seguradora são uma interpretação das justificativas e podem ser ajustados no JSON.
