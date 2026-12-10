"""Armazenamento das versões de parâmetros (SQLite local no servidor da GoldMed)."""
import json
import os
import sqlite3
from datetime import datetime

CAMINHO = os.environ.get("GOLDMED_DB", os.path.join(os.path.dirname(__file__), "..", "dados", "goldmed.db"))


def _con():
    os.makedirs(os.path.dirname(os.path.abspath(CAMINHO)), exist_ok=True)
    c = sqlite3.connect(CAMINHO)
    c.execute("""CREATE TABLE IF NOT EXISTS parametros (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        criado_em TEXT NOT NULL, autor TEXT, nota TEXT, dados TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS cotacao (
        id INTEGER PRIMARY KEY AUTOINCREMENT, consultado_em TEXT NOT NULL, dados TEXT NOT NULL)""")
    return c


def salvar_cotacao(dados):
    with _con() as c:
        c.execute("INSERT INTO cotacao (consultado_em, dados) VALUES (?,?)", (dados["consultado_em"], json.dumps(dados)))


def ultima_cotacao():
    with _con() as c:
        r = c.execute("SELECT dados FROM cotacao ORDER BY id DESC LIMIT 1").fetchone()
    return json.loads(r[0]) if r else None


def salvar(dados, autor="", nota=""):
    with _con() as c:
        cur = c.execute("INSERT INTO parametros (criado_em, autor, nota, dados) VALUES (?,?,?,?)",
                        (datetime.now().isoformat(timespec="seconds"), autor, nota, json.dumps(dados, ensure_ascii=False)))
        return cur.lastrowid


def atual():
    with _con() as c:
        r = c.execute("SELECT id, criado_em, autor, nota, dados FROM parametros ORDER BY id DESC LIMIT 1").fetchone()
    return None if r is None else {"id": r[0], "criado_em": r[1], "autor": r[2], "nota": r[3], "dados": json.loads(r[4])}


def obter(vid):
    with _con() as c:
        r = c.execute("SELECT id, criado_em, autor, nota, dados FROM parametros WHERE id=?", (vid,)).fetchone()
    return None if r is None else {"id": r[0], "criado_em": r[1], "autor": r[2], "nota": r[3], "dados": json.loads(r[4])}


def historico(limite=20):
    with _con() as c:
        rs = c.execute("SELECT id, criado_em, autor, nota FROM parametros ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
    return [{"id": r[0], "criado_em": r[1], "autor": r[2], "nota": r[3]} for r in rs]
