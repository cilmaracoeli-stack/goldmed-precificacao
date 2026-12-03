"""Importação pela linha de comando.

Exemplos:
    python -m app.importar tabela "Tabela de preço Dinâmica - 2025.xlsx" [--fator 1.56 | --fator-da-planilha]
    python -m app.importar notas nfeAnaliticoPorPeriodo.xls [--custos-nacionais] [--sem-criar-produtos]
    python -m app.importar custos-nacionais [--sobrescrever]

Usa o mesmo banco do app (variável DATABASE_URL; padrão ./precificacao.db).
"""
from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path

from .db import SessionLocal, init_db
from .services import importar as imp


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m app.importar", description="Importa dados reais para o app.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tabela", help="Tabela de preço dinâmica (.xlsx)")
    t.add_argument("arquivo")
    t.add_argument("--fator", default="1.56", help="Fator de custo Brasil aplicado ao FOB (padrão 1.56)")
    t.add_argument("--fator-da-planilha", action="store_true", help="Usar o fator DI de cada bloco da planilha")
    t.add_argument("--fornecedor", default="", help="Nome do fornecedor (padrão: nome da aba)")
    n = sub.add_parser("notas", help="Relatório analítico de NF-e do FLUXIS (.xls)")
    n.add_argument("arquivo")
    n.add_argument("--custos-nacionais", action="store_true", help="Gerar custos nacionais pela última compra")
    n.add_argument("--sem-criar-produtos", action="store_true")
    c = sub.add_parser("custos-nacionais", help="Gerar custos nacionais pela última compra importada")
    c.add_argument("--sobrescrever", action="store_true")
    a = ap.parse_args(argv)

    init_db()
    with SessionLocal() as db:
        if a.cmd == "tabela":
            rel = imp.importar_tabela_dinamica(db, a.arquivo, Path(a.arquivo).name, "linha-de-comando",
                                               fator=None if a.fator_da_planilha else Decimal(a.fator),
                                               fornecedor=a.fornecedor)
        elif a.cmd == "notas":
            rel = imp.importar_notas(db, a.arquivo, Path(a.arquivo).name, "linha-de-comando",
                                     criar_produtos=not a.sem_criar_produtos)
            if a.custos_nacionais:
                r2 = imp.custos_nacionais_pela_ultima_compra(db, "linha-de-comando")
                rel.custos_gravados, rel.avisos = r2.custos_gravados, rel.avisos + r2.avisos
        else:
            rel = imp.custos_nacionais_pela_ultima_compra(db, "linha-de-comando", sobrescrever=a.sobrescrever)
    print(rel.resumo())
    for av in rel.avisos:
        print(" -", av)


if __name__ == "__main__":
    main()
