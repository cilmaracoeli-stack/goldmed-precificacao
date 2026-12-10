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
    c.execute("""CREATE TABLE IF NOT EXISTS fornecedores (
        chave TEXT PRIMARY KEY, cnpj TEXT, razao_social TEXT NOT NULL, apelido TEXT, cidade TEXT, uf TEXT,
        origem TEXT, ultima_compra TEXT, fonte TEXT, atualizado_em TEXT)""")
    return c


CAMPOS_FORN = ("chave", "cnpj", "razao_social", "apelido", "cidade", "uf", "origem", "ultima_compra")


def gravar_fornecedores(lista, fonte, sobrescrever=False):
    """Grava fornecedores. Devolve quantos entraram como novos e quantos tiveram a última compra atualizada."""
    novos = atualizados = 0
    agora = datetime.now().isoformat(timespec="seconds")
    with _con() as c:
        for f in lista:
            r = c.execute("SELECT ultima_compra FROM fornecedores WHERE chave=?", (f["chave"],)).fetchone()
            vals = [f.get(k, "") for k in CAMPOS_FORN]
            if r is None:
                c.execute(f"INSERT INTO fornecedores ({','.join(CAMPOS_FORN)}, fonte, atualizado_em) VALUES ({','.join('?'*len(CAMPOS_FORN))},?,?)", vals + [fonte, agora])
                novos += 1
            elif sobrescrever:
                c.execute("UPDATE fornecedores SET cnpj=?, razao_social=?, apelido=?, cidade=?, uf=?, fonte=?, atualizado_em=? WHERE chave=?",
                          (f["cnpj"], f["razao_social"], f.get("apelido", ""), f.get("cidade", ""), f.get("uf", ""), fonte, agora, f["chave"]))
                atualizados += 1
            elif (f.get("ultima_compra") or "") > (r[0] or ""):
                c.execute("UPDATE fornecedores SET ultima_compra=?, atualizado_em=? WHERE chave=?", (f["ultima_compra"], agora, f["chave"]))
                atualizados += 1
    return {"novos": novos, "atualizados": atualizados}


def listar_fornecedores():
    with _con() as c:
        rs = c.execute(f"SELECT {','.join(CAMPOS_FORN)}, fonte FROM fornecedores ORDER BY razao_social").fetchall()
    return [dict(zip(CAMPOS_FORN + ("fonte",), r)) for r in rs]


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
