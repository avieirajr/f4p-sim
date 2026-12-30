"""Controle de acesso à IA por código de aplicativo autenticador (TOTP, RFC 6238).

O professor lê o código no celular e o informa à turma. As permissões e as contagens de erros
ficam na memória do servidor: recarregar a página ou reiniciar o servidor exige um novo código,
e cada instância do servidor conta os erros em separado.

Para criar o segredo: python -m core.ai_access
"""

from __future__ import annotations

import base64
import hmac
import os
import secrets
from dataclasses import dataclass, field
from threading import Lock
from time import time

VALIDADE = 20 * 60
PASSO = 30  # segundos de cada código no aplicativo
PASSOS_ACEITOS = range(-10, 2)  # até 5 min atrás, para a turma digitar, e 1 à frente (relógio)
JANELA_ERROS = 10 * 60
MAX_ERROS_SESSAO = 5
# Vale para todos os visitantes: abrir outra sessão não dá novas tentativas sem fim.
MAX_ERROS_TOTAL = 20

_trava = Lock()
_erros_totais: list[float] = []


class ErroAcesso(Exception):
    """O código não pôde ser validado; a mensagem pode ser exibida."""


def gerar_segredo() -> str:
    """Segredo aleatório de 16 caracteres, no formato aceito pelo Google Authenticator."""
    return base64.b32encode(secrets.token_bytes(10)).decode()


def _segredo() -> bytes | None:
    """Segredo de AI_ACCESS_SECRET, ou None se ausente, inválido ou curto demais."""
    texto = "".join(os.environ.get("AI_ACCESS_SECRET", "").split()).upper().rstrip("=")
    try:
        segredo = base64.b32decode(texto + "=" * (-len(texto) % 8))
    except ValueError:
        return None
    return segredo if len(segredo) >= 10 else None


def acesso_configurado() -> bool:
    """Informa se há um segredo utilizável em AI_ACCESS_SECRET."""
    return _segredo() is not None


def codigo_totp(segredo: bytes, passo: int) -> str:
    """Código de 6 dígitos de um passo de 30 segundos."""
    resumo = hmac.digest(segredo, passo.to_bytes(8, "big"), "sha1")
    inicio = resumo[-1] & 0x0F
    numero = int.from_bytes(resumo[inicio:inicio + 4], "big") & 0x7FFFFFFF
    return f"{numero % 1_000_000:06d}"


def _descartar_antigos(erros: list[float]) -> None:
    erros[:] = [quando for quando in erros if time() - quando < JANELA_ERROS]


@dataclass
class Acesso:
    """Permissão de uso da IA e erros recentes de uma sessão."""

    liberado_ate: float = 0.0
    erros: list[float] = field(default_factory=list)

    def segundos_restantes(self) -> int:
        """Segundos de uso da IA que ainda restam; zero se não autorizado."""
        return max(0, int(self.liberado_ate - time()))

    def liberado(self) -> bool:
        """Verdadeiro enquanto a permissão estiver no prazo."""
        return time() < self.liberado_ate

    def validar(self, digitado: str) -> None:
        """Libera a IA por 20 minutos se o código for atual ou recente."""
        segredo = _segredo()
        if segredo is None:
            raise ErroAcesso("O código de acesso não está configurado neste servidor.")
        informado = "".join(digitado.split()).encode()  # o aplicativo mostra "123 456"
        atual = int(time() // PASSO)
        with _trava:
            _descartar_antigos(self.erros)
            _descartar_antigos(_erros_totais)
            if len(self.erros) >= MAX_ERROS_SESSAO or len(_erros_totais) >= MAX_ERROS_TOTAL:
                raise ErroAcesso("Muitas tentativas inválidas. Aguarde até 10 minutos.")
            if not any(
                hmac.compare_digest(informado, codigo_totp(segredo, atual + p).encode())
                for p in PASSOS_ACEITOS
            ):
                self.erros.append(time())
                _erros_totais.append(time())
                raise ErroAcesso(
                    "Código incorreto ou expirado. Tentativas restantes: "
                    f"{MAX_ERROS_SESSAO - len(self.erros)}."
                )
        self.erros.clear()
        self.liberado_ate = time() + VALIDADE


if __name__ == "__main__":
    print(gerar_segredo())
