"""Controle de acesso à IA por código de 4 dígitos enviado ao responsável por e-mail.

O estado fica na memória do servidor: `Acesso` pertence a uma sessão, e o intervalo entre envios
vale para todas. Recarregar a página ou reiniciar o servidor exige um novo código, e cada
instância do servidor tem o seu próprio intervalo.
"""

from __future__ import annotations

import hmac
import logging
import os
import secrets
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from threading import Lock
from time import time

VALIDADE = 20 * 60
INTERVALO_ENVIO = 120
MAX_TENTATIVAS = 5
APROVADOR_PADRAO = "vieira.alcides@gmail.com"

_trava = Lock()
_ultimo_envio = 0.0


class ErroAcesso(Exception):
    """O código não pôde ser enviado ou validado; a mensagem pode ser exibida."""


def gerar_codigo() -> str:
    """Código aleatório de 4 dígitos, com zeros à esquerda."""
    return f"{secrets.randbelow(10000):04d}"


def envio_configurado() -> bool:
    """Informa se as credenciais do SMTP estão definidas."""
    return bool(os.environ.get("SMTP_USER") and os.environ.get("SMTP_APP_PASSWORD"))


def enviar_codigo(codigo: str) -> None:
    """Envia o código ao responsável pelo SMTP do Gmail."""
    usuario = os.environ["SMTP_USER"].strip()
    mensagem = EmailMessage()
    mensagem["Subject"] = "Simulador F4P: código de acesso à IA"
    mensagem["From"] = usuario
    mensagem["To"] = os.environ.get("AI_APPROVER_EMAIL") or APROVADOR_PADRAO
    mensagem.set_content(
        f"Alguém pediu acesso à avaliação por IA no Simulador F4P.\n\nCódigo: {codigo}\n\n"
        f"Vale por {VALIDADE // 60} minutos. Para autorizar, repasse o código a quem pediu. "
        "Se não reconhece o pedido, ignore este e-mail."
    )
    # O Google exibe a senha de app em blocos separados por espaço.
    senha = "".join(os.environ["SMTP_APP_PASSWORD"].split())
    # Sem o contexto, o smtplib não valida o certificado do servidor.
    contexto = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15, context=contexto) as servidor:
        # Sem login(): após uma recusa ele tenta outro método, o Gmail desconecta e a causa se perde.
        servidor.ehlo()
        servidor.user, servidor.password = usuario, senha
        servidor.auth("PLAIN", servidor.auth_plain)
        servidor.send_message(mensagem)


def _reservar_envio() -> None:
    """Aplica o intervalo entre envios, comum a todas as sessões."""
    global _ultimo_envio
    with _trava:
        espera = _ultimo_envio + INTERVALO_ENVIO - time()
        if espera > 0:
            raise ErroAcesso(
                f"Um código foi solicitado há pouco. Aguarde {int(espera) + 1} segundos."
            )
        _ultimo_envio = time()


@dataclass
class Acesso:
    """Código pendente e permissão de uso da IA de uma sessão."""

    codigo: str = field(default="", repr=False)
    codigo_expira: float = 0.0
    tentativas: int = 0
    liberado_ate: float = 0.0

    def segundos_restantes(self) -> int:
        """Segundos de uso da IA que ainda restam; zero se não autorizado."""
        return max(0, int(self.liberado_ate - time()))

    def liberado(self) -> bool:
        """Verdadeiro enquanto a permissão estiver no prazo."""
        return time() < self.liberado_ate

    def solicitar(self) -> None:
        """Gera e envia um novo código, que substitui o anterior."""
        if not envio_configurado():
            raise ErroAcesso("O envio de códigos por e-mail não está configurado neste servidor.")
        _reservar_envio()  # vale também se o envio falhar, para não insistir no SMTP
        codigo = gerar_codigo()
        try:
            enviar_codigo(codigo)
        except (OSError, ValueError) as erro:  # SMTPException é um OSError
            logging.getLogger(__name__).warning("Falha no SMTP: %s", type(erro).__name__)
            motivo = "Não foi possível enviar o e-mail."
            if isinstance(erro, (smtplib.SMTPAuthenticationError, UnicodeError)):
                motivo = (
                    "O Gmail recusou o login. Confira SMTP_USER e SMTP_APP_PASSWORD, que deve ser "
                    "uma senha de app de 16 letras, não a senha da conta."
                )
            raise ErroAcesso(f"{motivo} Tente de novo em 2 minutos.") from erro
        self.codigo, self.codigo_expira, self.tentativas = codigo, time() + VALIDADE, 0

    def validar(self, digitado: str) -> None:
        """Libera a IA se o código conferir; o código só serve uma vez."""
        if not self.codigo:
            raise ErroAcesso("Solicite um código de acesso primeiro.")
        if time() >= self.codigo_expira:
            self.codigo = ""
            raise ErroAcesso("O código expirou. Solicite outro.")
        if not hmac.compare_digest(digitado.strip().encode(), self.codigo.encode()):
            self.tentativas += 1
            restam = MAX_TENTATIVAS - self.tentativas
            if restam <= 0:
                self.codigo = ""
                raise ErroAcesso("Código bloqueado após 5 tentativas inválidas. Solicite outro.")
            raise ErroAcesso(f"Código incorreto. Tentativas restantes: {restam}.")
        self.codigo = ""
        self.liberado_ate = time() + VALIDADE
