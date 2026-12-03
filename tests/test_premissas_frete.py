"""Frete por UF da análise de cotações substitui o frete regional da v10, preservando edições manuais."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app import models as m
from app.db import SessionLocal
from app.services import premissas_frete as pf


def _frete(db, uf):
    return Decimal(str(db.scalar(select(m.FreteRegiao).where(m.FreteRegiao.uf == uf)).frete_pct))


def test_frete_por_uf_aplicado_uma_vez(app):
    with SessionLocal() as db:
        assert pf.ja_aplicado(db) and pf.aplicar(db) is False
        esperado = {"MG": "6", "SP": "4.5", "RJ": "4.5", "ES": "4.5", "PR": "4", "RS": "4", "GO": "5.5",
                    "DF": "5.5", "BA": "6", "PE": "6", "AM": "10", "PA": "10"}
        for uf, pct in esperado.items():
            assert _frete(db, uf) == Decimal(pct), uf


def test_preserva_frete_editado(app):
    with SessionLocal() as db:
        db.query(m.Auditoria).filter(m.Auditoria.acao == pf.MARCA).delete()
        sc = db.scalar(select(m.FreteRegiao).where(m.FreteRegiao.uf == "SC"))
        to = db.scalar(select(m.FreteRegiao).where(m.FreteRegiao.uf == "TO"))
        sc.frete_pct, to.frete_pct = Decimal("7.25"), Decimal("5.5")  # SC editado; TO ainda no valor da v10
        db.commit()
        assert pf.aplicar(db) is True
        assert _frete(db, "SC") == Decimal("7.25") and _frete(db, "TO") == Decimal("10")
        sc.frete_pct = Decimal("4")
        db.commit()
