#!/usr/bin/env bash
# Testa, faz commit e push; o push dispara o deploy automático.
# Uso: ./deploy.sh ["mensagem do commit"]
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
MENSAGEM="${1:-chore: atualização manual $(date '+%d/%m/%Y %H:%M')}"

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "✗ Esta pasta não é um repositório git." >&2
    exit 1
fi

PENDENTES="$(git status --porcelain)"
# Commits locais ainda não enviados, por exemplo de um push que falhou.
NAO_ENVIADOS="$(git rev-list --count '@{upstream}..HEAD' 2>/dev/null || echo 0)"
if [[ -z "$PENDENTES" && "$NAO_ENVIADOS" == 0 ]]; then
    echo "Nada para enviar: não há mudanças."
    exit 0
fi

if [[ -d tests ]]; then
    PYTHON=python3
    for candidato in .venv/bin/python venv/bin/python; do
        if [[ -x "$candidato" ]]; then PYTHON="$candidato"; break; fi
    done
    echo "→ Rodando os testes..."
    if ! "$PYTHON" -m pytest -q; then
        echo "✗ Deploy cancelado: os testes falharam ou o pytest não está instalado. Nada foi enviado." >&2
        exit 1
    fi
fi

if [[ -n "$PENDENTES" ]]; then
    git add .
    echo "→ Arquivos do commit:"
    git diff --cached --stat
    git commit -m "$MENSAGEM"
fi

echo "→ Enviando para o GitHub..."
if ! git push; then
    echo "✗ O push falhou. O commit está salvo aqui: resolva o erro acima e rode ./deploy.sh de novo." >&2
    exit 1
fi
echo "✓ Push concluído na branch $(git branch --show-current). O deploy automático foi disparado."
