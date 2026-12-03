"""Frete por UF da "Análise de frete por estado" (Analise_Frete_Estado.xlsx, 186 cotações, dez/2026).

Substitui os percentuais regionais da tabela v10 (SE 3%, S 3,5%, CO 4%, NE 4,5%, N 5,5%) por:
MG 6%; SP, RJ e ES 4,5%; Sul 4%; Centro-Oeste 5,5%; Nordeste 6%; Norte 10%.

Aplica uma única vez (fica registrado na trilha de auditoria). Só altera linhas que ainda estão com o valor
de exemplo, zero ou o valor regional da v10: frete editado manualmente no cadastro é preservado.
Os percentuais vêm de cotações (não de frete pago) e seguem como premissa a confirmar. O frete fixo por
remessa abaixo de um pedido mínimo fica para quando os mínimos forem validados.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Auditoria, FreteRegiao
from .auditoria import registrar
from .premissas_v10 import FRETE_REGIAO as FRETE_V10, NOME_REGIAO, REGIAO_UF

MARCA = "frete_analise_estado_2026_12"
ORIGEM = "Análise de frete por estado (Analise_Frete_Estado.xlsx, 186 cotações, 03/12/2026)"

FRETE_REGIAO = {"MG": "6", "SE": "4.5", "S": "4", "CO": "5.5", "NE": "6", "N": "10"}


def regiao_da_uf(uf: str) -> str | None:
    return next((k for k, ufs in REGIAO_UF.items() if uf in ufs), None)


def frete_uf(uf: str) -> Decimal | None:
    if uf == "MG":
        return Decimal(FRETE_REGIAO["MG"])
    reg = regiao_da_uf(uf)
    return Decimal(FRETE_REGIAO[reg]) if reg else None


def ja_aplicado(db: Session) -> bool:
    return db.scalar(select(Auditoria.id).where(Auditoria.acao == MARCA)) is not None


def aplicar(db: Session, usuario: str = "premissas-frete") -> bool:
    if ja_aplicado(db):
        return False
    alteradas, preservadas = [], []
    for f in db.scalars(select(FreteRegiao)).all():
        reg, novo = regiao_da_uf(f.uf), frete_uf(f.uf)
        if novo is None:
            continue
        atual = Decimal(str(f.frete_pct or 0))
        if f.exemplo or atual == 0 or atual == Decimal(FRETE_V10[reg]):
            f.frete_pct, f.regiao, f.exemplo = novo, NOME_REGIAO[reg], False
            alteradas.append(f.uf)
        elif atual != novo:
            preservadas.append(f"{f.uf} ({atual}%)")
    registrar(db, usuario, "premissas", None, MARCA,
              depois={"origem": ORIGEM, "frete_pct": FRETE_REGIAO, "ufs_alteradas": alteradas,
                      "ufs_preservadas_por_edicao_manual": preservadas})
    db.commit()
    return True
