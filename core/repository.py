"""Leitura, validação e escrita dos cenários JSON."""

from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path

from core.f4p_engine import Cartao, Cenario, validar_cenario

PASTA_PADRAO = Path(__file__).resolve().parent.parent / "scenarios"


class ErroCenario(Exception):
    """Problema ao ler, validar ou gravar um cenário; a mensagem é exibível na interface."""


def _escrever(caminho: Path, conteudo: str) -> None:
    """Grava em arquivo temporário e troca, para nunca deixar um JSON pela metade."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(".tmp")
    temporario.write_text(conteudo, encoding="utf-8")
    os.replace(temporario, caminho)


class Repositorio:
    """Cenários em `pasta/*.json`; as versões de reset ficam em `pasta/originais/`."""

    # shortcut: sem trava entre gravações simultâneas, trocar por banco se houver vários editores.

    def __init__(self, pasta: Path = PASTA_PADRAO) -> None:
        self.pasta = pasta
        self.originais = pasta / "originais"

    def listar(self) -> list[str]:
        """Ids dos cenários (nome do arquivo sem extensão)."""
        return sorted(p.stem for p in self.pasta.glob("*.json"))

    def carregar(self, id_cenario: str) -> Cenario:
        """Lê e valida um cenário."""
        return self._ler(self.pasta / f"{id_cenario}.json")

    def salvar(self, id_cenario: str, dados: Cenario) -> None:
        """Valida e grava; na primeira alteração, guarda a versão anterior para o reset."""
        self._validar(dados, id_cenario)
        destino = self.pasta / f"{id_cenario}.json"
        original = self.originais / destino.name
        if destino.exists() and not original.exists():
            _escrever(original, destino.read_text(encoding="utf-8"))
        _escrever(destino, json.dumps(dados, ensure_ascii=False, indent=2) + "\n")

    def adicionar_cartao(self, id_cenario: str, cartao: Cartao, nova_pessoa: bool = True) -> int:
        """Acrescenta um cartão, atualiza os respondentes e devolve o id gerado."""
        dados = self.carregar(id_cenario)
        novo_id = max((c["id"] for c in dados["cartoes_f4p"]), default=0) + 1
        dados["cartoes_f4p"].append({"id": novo_id, **cartao})
        if nova_pessoa:
            meta = dados["metadados_pesquisa"]
            meta["pessoas_responderam"] += 1
            # Quem responde sem convite prévio passa a contar como convidado.
            meta["pessoas_convidadas"] = max(meta["pessoas_convidadas"], meta["pessoas_responderam"])
        self.salvar(id_cenario, dados)
        return novo_id

    def duplicar(self, id_cenario: str, novo_nome: str) -> str:
        """Cria uma cópia com outro nome e devolve o id dela."""
        ascii_ = unicodedata.normalize("NFKD", novo_nome).encode("ascii", "ignore").decode()
        novo_id = re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-")[:80]
        if not novo_id:
            raise ErroCenario("Informe um nome com letras ou números para a cópia.")
        if (self.pasta / f"{novo_id}.json").exists():
            raise ErroCenario(f"Já existe um cenário chamado “{novo_id}”.")
        dados = self.carregar(id_cenario)
        dados["cenario"] = novo_nome.strip()
        self.salvar(novo_id, dados)
        # O reset da cópia volta ao momento da duplicação.
        _escrever(
            self.originais / f"{novo_id}.json",
            (self.pasta / f"{novo_id}.json").read_text(encoding="utf-8"),
        )
        return novo_id

    def pode_resetar(self, id_cenario: str) -> bool:
        """Indica se há versão original guardada."""
        return (self.originais / f"{id_cenario}.json").exists()

    def resetar(self, id_cenario: str) -> None:
        """Volta o cenário à versão original, descartando as alterações."""
        if not self.pode_resetar(id_cenario):
            raise ErroCenario("Este cenário ainda não foi alterado; não há o que resetar.")
        original = self.originais / f"{id_cenario}.json"
        self._ler(original)
        _escrever(self.pasta / original.name, original.read_text(encoding="utf-8"))

    def _ler(self, caminho: Path) -> Cenario:
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise ErroCenario(f"Cenário não encontrado: {caminho.name}") from None
        except (OSError, ValueError) as erro:
            raise ErroCenario(f"Não foi possível ler {caminho.name}: {erro}") from erro
        self._validar(dados, caminho.name)
        return dados

    @staticmethod
    def _validar(dados: object, nome: str) -> None:
        if erros := validar_cenario(dados):
            raise ErroCenario(f"{nome} é inválido:\n\n- " + "\n- ".join(erros))
