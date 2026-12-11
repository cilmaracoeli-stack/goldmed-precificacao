"""Propostas de fornecedores (Cilmara 11/12/2026).

A proposta ou cotação recebida do fornecedor alimenta o cadastro de produtos:
- item já cadastrado: atualiza custo (valor na NF, ICMS, IPI, ST) e, quando a tributação nova já está validada, o enquadramento da CBS;
- item novo: cadastra o SKU (código do Fluxis ou provisório).
Nada é gravado antes de a pessoa ver o "antes × depois" e confirmar.
"""
import re
import unicodedata

from . import banco, motor, propostas, skus

# cClassTrib do IBS/CBS já validados nas notas dos fornecedores (NF-e Fernandes 2085475 e Vuelo 28832, 10–11/12/2026)
CCLASS_VALIDADOS = {
    "000001": ("geral", "Tributação integral (alíquota cheia da CBS)"),
    "200030": ("anexo_iv", "Dispositivos médicos do Anexo IV (redução de 60%)"),
}

COLUNAS = {  # chave: palavras do cabeçalho que indicam a coluna
    "sku": ("sku", "cod goldmed", "codigo goldmed", "cod. goldmed", "fluxis"),
    "codigo_fornecedor": ("codigo", "cod", "ref", "referencia", "item"),
    "descricao": ("descri", "produto", "nome"),
    "ncm": ("ncm",),
    "un": ("un", "unid", "embal"),
    "preco": ("preco", "valor unit", "vl unit", "unitario", "valor", "custo"),
    "icms": ("icms", "aliq icms"),
    "ipi": ("ipi",),
    "st": ("st", "icms st", "icms-st", "substituicao"),
    "cclass": ("cclass", "classtrib", "class trib", "cst ibs", "cst cbs", "cst ibs/cbs"),
}
ORDEM_SEM_CABECALHO = ["sku", "codigo_fornecedor", "descricao", "ncm", "un", "preco", "icms", "ipi", "cclass"]


def _norm(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9/%.\- ]", " ", t)).strip()


def _coluna(cab):
    c = _norm(cab).replace("%", "").strip()
    # ordem importa: "icms st" antes de "icms"; "cod goldmed" antes de "cod"
    for k in ("cclass", "st", "ipi", "icms", "ncm", "sku", "descricao", "un", "preco", "codigo_fornecedor"):
        for w in COLUNAS[k]:
            if k == "st" and not (c in ("st", "icms st", "icms-st", "valor st", "st r$") or "substitu" in c):
                continue
            if k == "un" and c not in ("un", "unid", "unidade", "und", "embalagem", "emb"):
                continue
            if k == "sku" and c in ("cod", "codigo"):
                continue
            if c == w or c.startswith(w + " ") or (len(w) > 3 and w in c):
                return k
    return None


def ler_tabela(linhas):
    """linhas: lista de listas (células). Detecta o cabeçalho; sem cabeçalho usa ORDEM_SEM_CABECALHO."""
    linhas = [[str(x if x is not None else "").strip() for x in l] for l in linhas if any(str(x or "").strip() for x in l)]
    if not linhas:
        return []
    mapa, inicio = None, 0
    for i, l in enumerate(linhas[:10]):
        m = {j: _coluna(x) for j, x in enumerate(l)}
        m = {j: k for j, k in m.items() if k}
        if "preco" in m.values() and ("descricao" in m.values() or "codigo_fornecedor" in m.values() or "sku" in m.values()):
            vistos, mapa = set(), {}
            for j, k in m.items():
                if k not in vistos:
                    mapa[j] = k; vistos.add(k)
            inicio = i + 1
            break
    if mapa is None:
        mapa = {j: k for j, k in enumerate(ORDEM_SEM_CABECALHO)}
    out = []
    for l in linhas[inicio:]:
        d = {k: (l[j] if j < len(l) else "") for j, k in mapa.items()}
        if not (d.get("descricao") or d.get("codigo_fornecedor") or d.get("sku")):
            continue
        out.append(d)
    return out


def ler_texto(texto):
    """Texto colado do Excel (tabulação) ou CSV com ponto e vírgula."""
    linhas = []
    for l in (texto or "").splitlines():
        sep = "\t" if "\t" in l else ";"
        linhas.append(l.split(sep))
    return ler_tabela(linhas)


def ler_xlsx(bruto):
    import io
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(bruto), data_only=True, read_only=True)
    ws = wb.worksheets[0]
    return ler_tabela([list(r) for r in ws.iter_rows(values_only=True)])


def _pct(v):
    v = skus._num(v)
    if v is None:
        return None
    return v / 100 if v > 1 else v


def _achar(prods, forn, d):
    """SKU informado > código do fornecedor (mesmo fornecedor) > descrição igual (mesmo fornecedor)."""
    sku = re.sub(r"\s", "", str(d.get("sku") or ""))
    if sku:
        p = prods.get(sku)
        return (p, "SKU") if p else (None, "SKU novo")
    nf = _norm(forn)
    do_forn = [p for p in prods.values() if _norm(p.get("fornecedor")) == nf]
    cf = _norm(d.get("codigo_fornecedor"))
    if cf:
        for p in do_forn:
            if _norm(p.get("codigo_fornecedor")) == cf:
                return p, "código do fornecedor"
    ds = _norm(d.get("descricao"))
    if ds:
        for p in do_forn:
            if _norm(p.get("descricao")) == ds:
                return p, "descrição"
    return None, None


def _preco_ref(P, prod):
    """Preço de tabela de referência: Hospitalar em MG e Distribuidor em SP."""
    if not prod or prod.get("sem_custo"):
        return None
    it = propostas.item_do_produto({**prod, "canal": prod.get("canal") or "nacional"})
    out = {}
    for k, venda in (("hosp_mg", {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital", "capag": "A"}),
                     ("dist_sp", {"uf": "SP", "perfil": "pj_rev", "cliente": "rev_atac", "capag": "A"})):
        try:
            out[k] = motor.compor(P, it, venda)["tabela"]["preco_tabela"]
        except (ValueError, KeyError, TypeError):
            out[k] = None
    return out


def previa(P, fornecedor, itens):
    """Antes × depois de cada item da proposta, sem gravar nada."""
    if not (fornecedor or "").strip():
        raise ValueError("Escolha o fornecedor da proposta.")
    if not itens:
        raise ValueError("Nenhum item na proposta. Cole as linhas da planilha do fornecedor ou envie o arquivo.")
    prods = {p["codigo"]: p for p in banco.listar_produtos()}
    anexos = {a["id"]: a["nome"] for a in P["anexos"]}
    out = []
    for i, d in enumerate(itens):
        p, como = _achar(prods, fornecedor, d)
        erros, avisos = [], []
        preco = skus._num(d.get("preco")) if str(d.get("preco") or "").strip() else None
        if preco is None:
            erros.append("Sem preço unitário.")
        icms = _pct(d.get("icms")); ipi = _pct(d.get("ipi")); st = skus._num(d.get("st")) if str(d.get("st") or "").strip() else None
        ccl = re.sub(r"\D", "", str(d.get("cclass") or ""))
        enq, enq_txt, trib_validada = None, "", False
        if ccl:
            if ccl in CCLASS_VALIDADOS:
                enq, enq_txt = CCLASS_VALIDADOS[ccl]; trib_validada = True
            else:
                avisos.append(f"cClassTrib {ccl} ainda não validado: escolha o enquadramento da CBS antes de aplicar.")
        campos = {"nf_valor": preco, "fornecedor": fornecedor}
        if icms is not None:
            campos["aliq_icms_compra"] = icms
        if ipi is not None and preco is not None:
            campos["ipi"] = round(preco * ipi, 4)
        if st is not None:
            campos["st"] = st
        if d.get("ncm"):
            campos["ncm"] = d["ncm"]
        if d.get("codigo_fornecedor"):
            campos["codigo_fornecedor"] = d["codigo_fornecedor"]
        if ccl:
            campos["cclass_trib"] = ccl
        if enq and trib_validada:
            campos["enquadramento"] = enq
        if p is None:
            campos.update(descricao=d.get("descricao") or "", un=d.get("un") or "", canal="nacional", grupo=fornecedor)
            if not d.get("ncm"):
                avisos.append("Item novo sem NCM: informe o NCM depois, no cadastro do produto.")
        if p is not None and p.get("canal") == "importado":
            erros.append(f"O SKU {p['codigo']} é importado direto (custo em FOB): a proposta de fornecedor nacional não altera esse item.")
        try:
            limpos = skus.limpar_campos({k: v for k, v in campos.items() if v is not None}, set(anexos))
        except ValueError as e:
            erros.append(str(e)); limpos = {}
        depois = {**(p or {"codigo": d.get("sku") or "", "enquadramento": "geral"}), **limpos}
        if depois.get("aliq_icms_compra") is not None and depois["aliq_icms_compra"] > 1:
            depois["aliq_icms_compra"] /= 100
        depois["sem_custo"] = depois.get("nf_valor") in (None, 0)
        vazio = lambda v: v in (None, "", 0, 0.0)
        mud = [k for k in limpos if (p or {}).get(k) != limpos[k] and not (vazio((p or {}).get(k)) and vazio(limpos[k]))]
        if p is None:  # item novo: mostra só o que importa para o preço
            mud = [k for k in ("nf_valor", "aliq_icms_compra", "ipi", "st", "ncm", "un", "enquadramento") if k in mud]
        status = "erro" if erros else ("novo" if p is None else ("atualiza" if mud else "igual"))
        ref_a, ref_d = _preco_ref(P, p) if p else None, (_preco_ref(P, depois) if not erros else None)
        out.append({
            "n": i + 1, "entrada": d, "status": status, "como": como, "sku": (p or {}).get("codigo") or re.sub(r"\s", "", str(d.get("sku") or "")),
            "descricao": (p or {}).get("descricao") or d.get("descricao"), "erros": erros, "avisos": avisos,
            "mudancas": [{"campo": k, "rotulo": skus.CAMPOS_CADASTRO.get(k, k), "antes": (p or {}).get(k), "depois": limpos[k]} for k in mud],
            "campos": limpos, "enquadramento_proposto": enq, "enquadramento_texto": enq_txt, "trib_validada": trib_validada,
            "enquadramento_atual": (p or {}).get("enquadramento") or ("geral" if p else None),
            "ref_antes": ref_a, "ref_depois": ref_d,
        })
    return {"linhas": out, "resumo": {s: sum(1 for l in out if l["status"] == s) for s in ("novo", "atualiza", "igual", "erro")}}


def aplicar(P, cab, escolhas, autor):
    """Grava só as linhas marcadas. escolhas: [{n, aplicar, sku (para item novo), enquadramento (opcional)}]."""
    if not (autor or "").strip():
        raise ValueError("Escreva seu nome antes de gravar, para o histórico mostrar quem alterou.")
    forn = cab.get("fornecedor") or ""
    prev = previa(P, forn, cab.get("itens") or [])
    por_n = {int(e["n"]): e for e in escolhas or []}
    anexos = {a["id"] for a in P["anexos"]}
    nota = f"Proposta do fornecedor {forn}" + (f" nº {cab['numero']}" if cab.get("numero") else "") + (f" de {cab['data']}" if cab.get("data") else "")
    novos = atualizados = 0
    gravados = []
    existentes = {p["codigo"] for p in banco.listar_produtos()}
    for l in prev["linhas"]:
        e = por_n.get(l["n"]) or {}
        if not e.get("aplicar") or l["status"] in ("erro", "igual") and not e.get("enquadramento"):
            continue
        campos = dict(l["campos"])
        if e.get("enquadramento"):
            if e["enquadramento"] not in anexos:
                raise ValueError(f"Linha {l['n']}: enquadramento desconhecido.")
            campos["enquadramento"] = e["enquadramento"]
        if l["status"] == "novo":
            sku = re.sub(r"\s", "", str(e.get("sku") or l["sku"] or ""))
            provisorio = False
            if not sku:
                base = re.sub(r"[^A-Za-z0-9]", "", str(l["entrada"].get("codigo_fornecedor") or l["n"]))[:12]
                sku, provisorio = f"NOVO-{base}", True
            if sku in existentes:
                raise ValueError(f"Linha {l['n']}: o SKU {sku} já existe no cadastro. Confira o código.")
            criar = {"sem_sku": True, "obs_lista": "SKU provisório: cadastre no Fluxis e troque o código."} if provisorio else {}
            p, _ = skus.editar(sku, campos, autor, nota, "proposta de fornecedor", anexos, criar=criar)
            existentes.add(sku); novos += 1
        elif l["status"] != "erro":
            p, mud = skus.editar(l["sku"], campos, autor, nota, "proposta de fornecedor", anexos)
            if not mud:
                continue
            atualizados += 1
        else:
            continue
        gravados.append(p["codigo"])
    dados = {**{k: cab.get(k) for k in ("fornecedor", "numero", "data", "validade", "obs")}, "itens": cab.get("itens") or [],
             "gravados": gravados, "novos": novos, "atualizados": atualizados}
    pid = banco.salvar_proposta_fornecedor(dados, autor.strip())
    return {"id": pid, "novos": novos, "atualizados": atualizados, "gravados": gravados}
