"""Conexão com o banco. Padrão: SQLite local; defina DATABASE_URL para PostgreSQL."""
import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from .models import Base

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./precificacao.db")
# Provedores (Render, Railway, Heroku) entregam postgres:// ou postgresql://; usamos o driver psycopg 3.
for _prefixo in ("postgres://", "postgresql://"):
    if DATABASE_URL.startswith(_prefixo):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len(_prefixo):]
_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_args, future=True)

if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _fk(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def init_db(eng=None):
    eng = eng or engine
    Base.metadata.create_all(eng)
    _acrescentar_colunas(eng)


def _acrescentar_colunas(eng):
    """Migração simples: cria colunas novas em bancos já existentes (sem apagar dados)."""
    from sqlalchemy import inspect, text
    insp = inspect(eng)
    with eng.begin() as con:
        for tabela in Base.metadata.sorted_tables:
            if not insp.has_table(tabela.name):
                continue
            existentes = {c["name"] for c in insp.get_columns(tabela.name)}
            for col in tabela.columns:
                if col.name in existentes:
                    continue
                tipo = col.type.compile(dialect=eng.dialect)
                padrao = col.default.arg if col.default is not None and not callable(col.default.arg) else None
                sufixo = ""
                if isinstance(padrao, str):
                    sufixo = " DEFAULT '" + padrao.replace("'", "''") + "'"
                elif isinstance(padrao, bool):
                    sufixo = f" DEFAULT {int(padrao)}"
                elif isinstance(padrao, (int, float)):
                    sufixo = f" DEFAULT {padrao}"
                con.execute(text(f'ALTER TABLE {tabela.name} ADD COLUMN "{col.name}" {tipo}{sufixo}'))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
