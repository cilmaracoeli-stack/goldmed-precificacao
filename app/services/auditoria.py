"""Trilha de auditoria: quem alterou o quê, quando, e o conteúdo antes/depois."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import inspect

from ..models import Auditoria


def _valor(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    return v


def snapshot(obj) -> dict:
    return {c.key: _valor(getattr(obj, c.key)) for c in inspect(obj).mapper.column_attrs}


def registrar(db, usuario: str, entidade: str, entidade_id, acao: str, antes=None, depois=None):
    db.add(Auditoria(usuario=usuario, entidade=entidade, entidade_id=entidade_id, acao=acao,
                     antes=antes, depois=depois))
