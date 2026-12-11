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
    c.execute("""CREATE TABLE IF NOT EXISTS produtos (
        codigo TEXT PRIMARY KEY, dados TEXT NOT NULL, fonte TEXT, atualizado_em TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS margens_sku (
        codigo TEXT NOT NULL, cliente TEXT NOT NULL, mc_min REAL, mc REAL, mc_max REAL,
        autor TEXT, nota TEXT, atualizado_em TEXT, PRIMARY KEY (codigo, cliente))""")
    c.execute("""CREATE TABLE IF NOT EXISTS margens_sku_hist (
        id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT, dados TEXT, autor TEXT, nota TEXT, criado_em TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS clientes (
        cnpj TEXT PRIMARY KEY, dados TEXT NOT NULL, fonte TEXT, atualizado_em TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS clientes_hist (
        id INTEGER PRIMARY KEY AUTOINCREMENT, cnpj TEXT, dados TEXT, autor TEXT, nota TEXT, criado_em TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS importacoes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT, criado_em TEXT, autor TEXT, resumo TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS propostas (
        id INTEGER PRIMARY KEY AUTOINCREMENT, numero TEXT, tipo TEXT, cliente TEXT, total REAL, situacao TEXT,
        autor TEXT, criado_em TEXT, atualizado_em TEXT, dados TEXT NOT NULL)""")
    if "pedido_fluxis" not in [r[1] for r in c.execute("PRAGMA table_info(propostas)")]:
        c.execute("ALTER TABLE propostas ADD COLUMN pedido_fluxis TEXT")
    c.execute("""CREATE TABLE IF NOT EXISTS config (chave TEXT PRIMARY KEY, dados TEXT NOT NULL, atualizado_em TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS produtos_hist (
        id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT, antes TEXT, depois TEXT, autor TEXT, nota TEXT, origem TEXT, criado_em TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS propostas_fornecedor (
        id INTEGER PRIMARY KEY AUTOINCREMENT, fornecedor TEXT, numero TEXT, data TEXT, dados TEXT NOT NULL, autor TEXT, criado_em TEXT)""")
    return c


def salvar_proposta(dados, autor):
    """Grava a proposta (nova ou alteração) e devolve id e número (AAAA-NNNN)."""
    agora = datetime.now().isoformat(timespec="seconds")
    with _con() as c:
        pid = dados.get("id")
        if pid and c.execute("SELECT 1 FROM propostas WHERE id=?", (pid,)).fetchone():
            numero = c.execute("SELECT numero FROM propostas WHERE id=?", (pid,)).fetchone()[0]
            dados["numero"] = numero
            c.execute("UPDATE propostas SET tipo=?, cliente=?, total=?, situacao=?, autor=?, atualizado_em=?, dados=?, pedido_fluxis=? WHERE id=?",
                      (dados.get("tipo"), dados.get("cliente_nome"), dados.get("total"), dados.get("situacao") or "rascunho", autor, agora,
                       json.dumps(dados, ensure_ascii=False), dados.get("pedido_fluxis") or None, pid))
        else:
            ano = agora[:4]
            n = c.execute("SELECT COUNT(*) FROM propostas WHERE numero LIKE ?", (ano + "-%",)).fetchone()[0] + 1
            numero = f"{ano}-{n:04d}"
            dados["numero"] = numero
            cur = c.execute("INSERT INTO propostas (numero, tipo, cliente, total, situacao, autor, criado_em, atualizado_em, dados) VALUES (?,?,?,?,?,?,?,?,?)",
                            (numero, dados.get("tipo"), dados.get("cliente_nome"), dados.get("total"), dados.get("situacao") or "rascunho", autor, agora, agora,
                             json.dumps(dados, ensure_ascii=False)))
            pid = cur.lastrowid
            dados["id"] = pid
            c.execute("UPDATE propostas SET dados=?, pedido_fluxis=? WHERE id=?", (json.dumps(dados, ensure_ascii=False), dados.get("pedido_fluxis") or None, pid))
    return pid, numero


def listar_propostas(limite=200, q=""):
    q = f"%{(q or '').strip()}%"
    with _con() as c:
        rs = c.execute("SELECT id, numero, tipo, cliente, total, situacao, autor, criado_em, atualizado_em, pedido_fluxis, "
                       "IFNULL(json_extract(dados, '$.vendedor_nome'), '') FROM propostas "
                       "WHERE numero LIKE ? OR cliente LIKE ? OR IFNULL(pedido_fluxis,'') LIKE ? OR IFNULL(json_extract(dados, '$.vendedor_nome'), '') LIKE ? "
                       "ORDER BY id DESC LIMIT ?", (q, q, q, q, limite)).fetchall()
    return [dict(zip(("id", "numero", "tipo", "cliente", "total", "situacao", "autor", "criado_em", "atualizado_em", "pedido_fluxis", "vendedor_nome"), r)) for r in rs]


def vendedores_clientes():
    """Vendedores do cadastro de clientes do Fluxis (campo Vendedor), com o número de clientes de cada um."""
    with _con() as c:
        rs = c.execute("SELECT TRIM(json_extract(dados, '$.vendedor')), COUNT(*) FROM clientes "
                       "WHERE IFNULL(TRIM(json_extract(dados, '$.vendedor')), '') <> '' GROUP BY 1").fetchall()
    return dict(rs)


def vendedores_propostas():
    """Nomes de vendedores já usados em propostas (sugestões do campo)."""
    with _con() as c:
        rs = c.execute("SELECT DISTINCT json_extract(dados, '$.vendedor_nome') FROM propostas WHERE IFNULL(json_extract(dados, '$.vendedor_nome'), '') <> ''").fetchall()
    return sorted(r[0] for r in rs)


def proposta_do_pedido(pedido):
    with _con() as c:
        r = c.execute("SELECT id, numero FROM propostas WHERE pedido_fluxis=?", (pedido,)).fetchone()
    return {"id": r[0], "numero": r[1]} if r else None


def obter_proposta(pid):
    with _con() as c:
        r = c.execute("SELECT dados, criado_em, atualizado_em, autor FROM propostas WHERE id=?", (pid,)).fetchone()
    if not r:
        return None
    d = json.loads(r[0])
    d.update(criado_em=r[1], atualizado_em=r[2], autor=r[3])
    return d


def ler_config(chave):
    with _con() as c:
        r = c.execute("SELECT dados FROM config WHERE chave=?", (chave,)).fetchone()
    return json.loads(r[0]) if r else None


def gravar_config(chave, dados):
    with _con() as c:
        c.execute("INSERT OR REPLACE INTO config (chave, dados, atualizado_em) VALUES (?,?,?)",
                  (chave, json.dumps(dados, ensure_ascii=False), datetime.now().isoformat(timespec="seconds")))


def registrar_importacao(tipo, autor, resumo):
    with _con() as c:
        c.execute("INSERT INTO importacoes (tipo, criado_em, autor, resumo) VALUES (?,?,?,?)",
                  (tipo, datetime.now().isoformat(timespec="seconds"), autor, json.dumps(resumo, ensure_ascii=False)))


def ultima_importacao(tipo):
    with _con() as c:
        r = c.execute("SELECT criado_em, autor, resumo FROM importacoes WHERE tipo=? ORDER BY id DESC LIMIT 1", (tipo,)).fetchone()
    return {"em": r[0], "autor": r[1], "resumo": json.loads(r[2] or "{}")} if r else None


def gravar_clientes(lista, fonte):
    """Inclui só CNPJs novos: o que o vendedor já conferiu no cadastro não é sobrescrito pela carga."""
    agora = datetime.now().isoformat(timespec="seconds")
    n = 0
    with _con() as c:
        for p in lista:
            if c.execute("SELECT 1 FROM clientes WHERE cnpj=?", (p["cnpj"],)).fetchone() is None:
                c.execute("INSERT INTO clientes (cnpj, dados, fonte, atualizado_em) VALUES (?,?,?,?)",
                          (p["cnpj"], json.dumps(p, ensure_ascii=False), fonte, agora))
                n += 1
    return n


def listar_clientes():
    with _con() as c:
        rs = c.execute("SELECT dados FROM clientes").fetchall()
    return [json.loads(r[0]) for r in rs]


def obter_cliente(cnpj):
    with _con() as c:
        r = c.execute("SELECT dados FROM clientes WHERE cnpj=?", (cnpj,)).fetchone()
    return json.loads(r[0]) if r else None


def salvar_cliente(dados, autor, nota):
    agora = datetime.now().isoformat(timespec="seconds")
    with _con() as c:
        c.execute("INSERT OR REPLACE INTO clientes (cnpj, dados, fonte, atualizado_em) VALUES (?,?,?,?)",
                  (dados["cnpj"], json.dumps(dados, ensure_ascii=False), "cadastro", agora))
        c.execute("INSERT INTO clientes_hist (cnpj, dados, autor, nota, criado_em) VALUES (?,?,?,?,?)",
                  (dados["cnpj"], json.dumps(dados, ensure_ascii=False), autor, nota, agora))


def historico_cliente(cnpj, limite=10):
    with _con() as c:
        rs = c.execute("SELECT autor, nota, criado_em FROM clientes_hist WHERE cnpj=? ORDER BY id DESC LIMIT ?", (cnpj, limite)).fetchall()
    return [{"autor": a, "nota": n, "criado_em": e} for a, n, e in rs]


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


def gravar_produtos(lista, fonte):
    agora = datetime.now().isoformat(timespec="seconds")
    n = 0
    with _con() as c:
        for p in lista:
            if c.execute("SELECT 1 FROM produtos WHERE codigo=?", (p["codigo"],)).fetchone() is None:
                c.execute("INSERT INTO produtos (codigo, dados, fonte, atualizado_em) VALUES (?,?,?,?)",
                          (p["codigo"], json.dumps(p, ensure_ascii=False), fonte, agora))
                n += 1
    return n


def atualizar_produtos(lista, fonte):
    """Inclui SKUs novos e completa/atualiza os já cadastrados com os campos do arquivo (ex.: vínculo à tabela de importados)."""
    agora = datetime.now().isoformat(timespec="seconds")
    n = 0
    with _con() as c:
        for p in lista:
            r = c.execute("SELECT dados FROM produtos WHERE codigo=?", (p["codigo"],)).fetchone()
            if r is None:
                c.execute("INSERT INTO produtos (codigo, dados, fonte, atualizado_em) VALUES (?,?,?,?)",
                          (p["codigo"], json.dumps(p, ensure_ascii=False), fonte, agora))
                n += 1
                continue
            antigo = json.loads(r[0])
            # campos alterados na tela (cadastro do produto ou proposta de fornecedor) não voltam ao valor do arquivo da base
            prot = set(antigo.get("_editados") or [])
            novo = {**antigo, **{k: v for k, v in p.items() if k not in prot}}
            if novo != antigo:
                c.execute("UPDATE produtos SET dados=?, fonte=?, atualizado_em=? WHERE codigo=?",
                          (json.dumps(novo, ensure_ascii=False), fonte, agora, p["codigo"]))
                n += 1
    return n


def obter_produto(codigo):
    with _con() as c:
        r = c.execute("SELECT dados FROM produtos WHERE codigo=?", (codigo,)).fetchone()
    return json.loads(r[0]) if r else None


def salvar_produto(p, antes, autor, nota="", origem="cadastro"):
    """Grava o produto (novo ou alterado) e o histórico com antes e depois."""
    agora = datetime.now().isoformat(timespec="seconds")
    with _con() as c:
        if c.execute("SELECT 1 FROM produtos WHERE codigo=?", (p["codigo"],)).fetchone():
            c.execute("UPDATE produtos SET dados=?, fonte=?, atualizado_em=? WHERE codigo=?", (json.dumps(p, ensure_ascii=False), origem, agora, p["codigo"]))
        else:
            c.execute("INSERT INTO produtos (codigo, dados, fonte, atualizado_em) VALUES (?,?,?,?)", (p["codigo"], json.dumps(p, ensure_ascii=False), origem, agora))
        c.execute("INSERT INTO produtos_hist (codigo, antes, depois, autor, nota, origem, criado_em) VALUES (?,?,?,?,?,?,?)",
                  (p["codigo"], json.dumps(antes, ensure_ascii=False) if antes else None, json.dumps(p, ensure_ascii=False), autor, nota, origem, agora))


def historico_produto(codigo):
    with _con() as c:
        rs = c.execute("SELECT antes, depois, autor, nota, origem, criado_em FROM produtos_hist WHERE codigo=? ORDER BY id DESC LIMIT 50", (codigo,)).fetchall()
    return [{"antes": json.loads(a) if a else None, "depois": json.loads(d), "autor": au, "nota": n, "origem": o, "criado_em": em} for a, d, au, n, o, em in rs]


def salvar_proposta_fornecedor(dados, autor):
    agora = datetime.now().isoformat(timespec="seconds")
    with _con() as c:
        cur = c.execute("INSERT INTO propostas_fornecedor (fornecedor, numero, data, dados, autor, criado_em) VALUES (?,?,?,?,?,?)",
                        (dados.get("fornecedor"), dados.get("numero"), dados.get("data"), json.dumps(dados, ensure_ascii=False), autor, agora))
        return cur.lastrowid


def listar_propostas_fornecedor(limite=100):
    with _con() as c:
        rs = c.execute("SELECT id, fornecedor, numero, data, autor, criado_em, dados FROM propostas_fornecedor ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
    out = []
    for i, f, n, d, a, em, dd in rs:
        x = json.loads(dd)
        out.append({"id": i, "fornecedor": f, "numero": n, "data": d, "autor": a, "criado_em": em,
                    "itens": len(x.get("itens") or []), "novos": x.get("novos", 0), "atualizados": x.get("atualizados", 0)})
    return out


def listar_produtos():
    with _con() as c:
        rs = c.execute("SELECT dados FROM produtos").fetchall()
    return [json.loads(r[0]) for r in rs]


def margens_sku(codigo=None):
    """{codigo: {cliente: {mc_min, mc, mc_max, autor, atualizado_em}}}"""
    q = "SELECT codigo, cliente, mc_min, mc, mc_max, autor, atualizado_em FROM margens_sku"
    with _con() as c:
        rs = c.execute(q + (" WHERE codigo=?" if codigo else ""), ((codigo,) if codigo else ())).fetchall()
    out = {}
    for cod, cli, a, b, d, autor, em in rs:
        out.setdefault(cod, {})[cli] = {"mc_min": a, "mc": b, "mc_max": d, "autor": autor, "atualizado_em": em}
    return out


def salvar_margens_sku(codigo, linhas, autor, nota):
    agora = datetime.now().isoformat(timespec="seconds")
    with _con() as c:
        c.execute("DELETE FROM margens_sku WHERE codigo=?", (codigo,))
        for cli, v in linhas.items():
            if any(v.get(k) is not None for k in ("mc_min", "mc", "mc_max")):
                c.execute("INSERT INTO margens_sku (codigo, cliente, mc_min, mc, mc_max, autor, nota, atualizado_em) VALUES (?,?,?,?,?,?,?,?)",
                          (codigo, cli, v.get("mc_min"), v.get("mc"), v.get("mc_max"), autor, nota, agora))
        c.execute("INSERT INTO margens_sku_hist (codigo, dados, autor, nota, criado_em) VALUES (?,?,?,?,?)",
                  (codigo, json.dumps(linhas), autor, nota, agora))


def historico_margens_sku(codigo, limite=10):
    with _con() as c:
        rs = c.execute("SELECT criado_em, autor, nota FROM margens_sku_hist WHERE codigo=? ORDER BY id DESC LIMIT ?", (codigo, limite)).fetchall()
    return [{"criado_em": r[0], "autor": r[1], "nota": r[2]} for r in rs]
