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
    "cst": ("cst", "cst icms", "sit trib", "situacao tributaria"),
}
ORDEM_SEM_CABECALHO = ["sku", "codigo_fornecedor", "descricao", "ncm", "un", "preco", "icms", "ipi", "cclass"]


def _norm(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9/%.\- ]", " ", t)).strip()


def _coluna(cab):
    c = _norm(cab).replace("%", "").strip()
    # ordem importa: "icms st" antes de "icms"; "cod goldmed" antes de "cod"
    for k in ("cclass", "cst", "st", "ipi", "icms", "ncm", "sku", "descricao", "un", "preco", "codigo_fornecedor"):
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


def _alnum(t):
    return re.sub(r"[^A-Z0-9]", "", _norm(t).upper())


def _alnum_esp(t):
    return re.sub(r"[^A-Z0-9 ]", " ", _norm(t).upper())


def _numeros(t):
    """Números da descrição (medidas, volumes): '5,0 x 7,5 cm' -> {'5', '7.5'}."""
    out = set()
    for n in re.findall(r"\d+(?:[.,]\d+)?", str(t or "")):
        v = float(n.replace(",", "."))
        out.add(f"{v:g}")
    return out


def _achar(prods, forn, d):
    """SKU informado > código do fornecedor > código no início da descrição do SKU > descrição igual > descrição parecida
    (sempre dentro do mesmo fornecedor). A pessoa pode trocar o SKU na prévia."""
    import difflib
    sku = re.sub(r"\s", "", str(d.get("sku") or ""))
    if sku:
        p = prods.get(sku)
        return (p, "SKU informado") if p else (None, "SKU novo")
    nf = _norm(forn)
    do_forn = [p for p in prods.values() if _norm(p.get("fornecedor")) == nf and not p.get("fora_da_lista")]
    cf = _alnum(d.get("codigo_fornecedor"))
    if cf:
        for p in do_forn:
            if _alnum(p.get("codigo_fornecedor")) == cf:
                return p, "código do fornecedor"
        if len(cf) >= 4:
            for p in do_forn:
                if _alnum(re.split(r"\s+-\s+|\s", _norm(p.get("descricao")) or "")[0]) == cf:
                    return p, "código do fornecedor na descrição do SKU"
    ds = _norm(d.get("descricao"))
    if ds:
        for p in do_forn:
            if _norm(p.get("descricao")) == ds:
                return p, "descrição"
        a = _alnum(ds)
        for p in do_forn:
            if len(a) >= 8 and _alnum(p.get("descricao")).startswith(a):
                return p, "descrição igual no início"
        pal = {w for w in re.findall(r"[A-Z0-9]{3,}", _alnum_esp(ds)) if w not in ("COM", "PARA", "SEM", "DAS", "DOS")}
        cont = [p for p in do_forn if pal and pal <= set(re.findall(r"[A-Z0-9]{3,}", _alnum_esp(p.get("descricao"))))]
        if len(cont) == 1:
            return cont[0], "todas as palavras da descrição · confira"
        na = _numeros(d.get("descricao"))  # do texto original: "5X5,7" precisa virar 5 e 5,7
        nota = []
        for p in do_forn:
            if not na <= _numeros(p.get("descricao")):  # medidas e quantidades precisam bater (7,5x10 ≠ 10x15)
                continue
            nota.append((difflib.SequenceMatcher(None, a, _alnum(p.get("descricao"))).ratio() + (0.02 if p.get("nf_valor") else 0), p))
        nota.sort(key=lambda x: -x[0])
        if nota and nota[0][0] >= 0.6 and (len(nota) == 1 or nota[0][0] - nota[1][0] >= 0.05):
            return nota[0][1], f"descrição parecida ({min(nota[0][0], 1):.0%}) · confira"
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


def fornecedor_pelos_skus(prods, itens):
    """Fornecedor do cadastro dos SKUs colados, se todos forem do mesmo."""
    achados = {str(prods[str(d.get("sku")).strip()].get("fornecedor") or "").strip()
               for d in itens if str(d.get("sku") or "").strip() in prods}
    achados.discard("")
    return achados.pop() if len(achados) == 1 else None


def previa(P, fornecedor, itens):
    """Antes × depois de cada item da proposta, sem gravar nada."""
    if not itens:
        raise ValueError("Nenhum item na proposta. Cole as linhas da planilha do fornecedor ou envie o arquivo.")
    prods = {p["codigo"]: p for p in banco.listar_produtos()}
    inferido = None
    if not (fornecedor or "").strip():
        fornecedor = inferido = fornecedor_pelos_skus(prods, itens)
        if not fornecedor:
            raise ValueError("Falta o FORNECEDOR: escolha na caixa \"Fornecedor\" (digite parte do nome) e clique em Conferir de novo. "
                             "O sistema só preenche sozinho quando lê o CNPJ no PDF ou quando os SKUs colados já são do mesmo fornecedor no cadastro.")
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
        if ccl and trib_validada:  # cClassTrib não validado fica só como divergência, não vai ao cadastro
            campos["cclass_trib"] = ccl
        cst = re.sub(r"\D", "", str(d.get("cst") or ""))
        if len(cst) >= 2 and cst[-2:] in ("40", "41") and not (p is not None and skus.isento_icms(p)):
            campos["icms_isento"] = True
            avisos.append(f"CST {cst}: compra isenta de ICMS (em geral Convênio ICMS 01/99, que vale em todo o país). "
                          "O item passa a ser vendido sem ICMS, sem DIFAL e sem ST.")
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
            mud = [k for k in ("nf_valor", "aliq_icms_compra", "ipi", "st", "ncm", "un", "enquadramento", "icms_isento") if k in mud]
        conferir = bool(como and "confira" in como)
        if p is not None and preco and p.get("nf_valor"):
            r = preco / p["nf_valor"]
            # caixa com N × unidade: "CX/100", "C/100", "CAIXA COM 10" na descrição do fornecedor ou do SKU
            emb = [int(x) for x in re.findall(r"(?:CX|C|CAIXA COM|CX C)\s*/?\s*(\d{1,4})\b", f"{d.get('descricao') or ''} {p.get('descricao') or ''}".upper())]
            n = next((e for e in emb if e > 1 and 0.67 <= r / e <= 1.5), None)
            if n and str(p.get("un") or "").upper().startswith("UN") and str(d.get("un") or "").upper() not in ("UN", "UND", "UNID", ""):
                avisos.append(f"Preço convertido da embalagem para a unidade do cadastro: R$ {motor._brl(preco)} por {d.get('un')} ÷ {n} = R$ {motor._brl(preco / n)} por {p.get('un')}.")
                preco = preco / n
                campos["nf_valor"] = preco
                if ipi is not None:
                    campos["ipi"] = round(preco * ipi, 4)
                try:
                    limpos = skus.limpar_campos({k: v for k, v in campos.items() if v is not None}, set(anexos))
                except ValueError as e:
                    erros.append(str(e))
                depois = {**p, **limpos}
                if depois.get("aliq_icms_compra") is not None and depois["aliq_icms_compra"] > 1:
                    depois["aliq_icms_compra"] /= 100
                depois["sem_custo"] = depois.get("nf_valor") in (None, 0)
                mud = [k for k in limpos if p.get(k) != limpos[k] and not (vazio(p.get(k)) and vazio(limpos[k]))]
                r = 1.0
            if r > 3 or r < 1 / 3:
                conferir = True
                avisos.append(f"Unidade diferente? O cadastro está em {p.get('un') or 'un'} a R$ {motor._brl(p['nf_valor'])} e a proposta em "
                              f"{d.get('un') or 'un'} a R$ {motor._brl(preco)}. Confira a embalagem antes de aplicar.")
        divs = []
        if p is not None:
            def _div(rot, cad, forn):
                divs.append({"campo": rot, "cadastro": cad, "fornecedor": forn})
            if d.get("ncm") and re.sub(r"\D", "", str(p.get("ncm") or "")) != re.sub(r"\D", "", str(d["ncm"])):
                _div("NCM", p.get("ncm") or "—", d["ncm"])
            ic_f = (icms / 100 if icms is not None and icms > 1 else icms)
            if ic_f is not None and p.get("aliq_icms_compra") is not None and abs(float(p["aliq_icms_compra"]) - ic_f) > 0.0015:
                _div("ICMS na compra", f"{float(p['aliq_icms_compra']) * 100:.1f}%".replace(".", ","), f"{ic_f * 100:.1f}%".replace(".", ","))
            if enq and (p.get("enquadramento") or "geral") != enq:
                _div("Enquadramento CBS", anexos.get(p.get("enquadramento") or "geral", p.get("enquadramento") or "geral"), f"{anexos.get(enq, enq)} (cClassTrib {ccl})")
            elif ccl and not trib_validada:
                _div("cClassTrib", p.get("cclass_trib") or "—", f"{ccl} (não validado: conferir com a contabilidade)")
            cst = re.sub(r"\D", "", str(d.get("cst") or ""))
            if len(cst) >= 2:
                isento_f = cst[-2:] in ("40", "41")
                if isento_f != bool(skus.isento_icms(p)):
                    _div("Isenção de ICMS", "isento" if skus.isento_icms(p) else "tributado", f"{'isento' if isento_f else 'tributado'} (CST {cst})")
            if divs:
                conferir = True
        fa = str((p or {}).get("fornecedor") or "").strip()
        if p is not None and fa and _norm(fa) != _norm(fornecedor):
            conferir = True
            avisos.append(f"Este SKU está cadastrado com outro fornecedor ({fa}). Se aplicar, o fornecedor do SKU passa a ser "
                          f"{fornecedor}. Confira o SKU ou o fornecedor da proposta.")
        status = "erro" if erros else ("novo" if p is None else ("atualiza" if mud else "igual"))
        ref_a, ref_d = _preco_ref(P, p) if p else None, (_preco_ref(P, depois) if not erros else None)
        out.append({
            "n": i + 1, "entrada": d, "status": status, "como": como, "conferir": conferir, "sku": (p or {}).get("codigo") or re.sub(r"\s", "", str(d.get("sku") or "")),
            "descricao": (p or {}).get("descricao") or d.get("descricao"), "erros": erros, "avisos": avisos, "divergencias": divs,
            "mudancas": [{"campo": k, "rotulo": skus.CAMPOS_CADASTRO.get(k, k), "antes": (p or {}).get(k), "depois": limpos[k]} for k in mud],
            "campos": limpos, "enquadramento_proposto": enq, "enquadramento_texto": enq_txt, "trib_validada": trib_validada,
            "enquadramento_atual": (p or {}).get("enquadramento") or ("geral" if p else None),
            "ref_antes": ref_a, "ref_depois": ref_d,
        })
    return {"linhas": out, "fornecedor": fornecedor, "fornecedor_inferido": inferido,
            "resumo": {**{s: sum(1 for l in out if l["status"] == s) for s in ("novo", "atualiza", "igual", "erro")},
                       "divergencias": sum(1 for l in out if l["divergencias"])}}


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


# ---------------- leitura de PDF de proposta / pedido / cotação do fornecedor (Cilmara 11/12) ----------------
# Modelos testados: Cirúrgica Fernandes (Proposta de Venda), Vuelo (Pedido), Helianto (Cotação de Vendas SAP).
UNIDADES = {"UN", "UND", "UNID", "CX", "CAIXA", "PT", "PCT", "PACOTE", "PC", "PCS", "FR", "FRASCO", "KIT", "RL", "ROLO", "GL", "GALAO",
            "SC", "SACO", "TB", "TUBO", "BL", "BLISTER", "EMB", "AMP", "ENV", "ENVELOPE", "LT", "LATA", "PAR", "JG", "BD", "DZ"}
RODAPE = ("total", "valor liquido", "valor líquido", "representante", "peso", "subtotal", "observa", "condi", "frete", "tipo de frete", "(=)")
GOLDMED_CNPJ = "28215470"


def _br(t):
    """Número no formato brasileiro (1.400,00 / 10,50000 / 100 / 0.00). None se não for número."""
    t = t.strip().replace("R$", "")
    if not re.fullmatch(r"-?[\d.,]+", t) or not re.search(r"\d", t):
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1 or re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def _linhas_pdf(bruto):
    """Palavras do PDF agrupadas em linhas (com posição x de cada palavra)."""
    import io
    import pdfplumber
    out = []
    with pdfplumber.open(io.BytesIO(bruto)) as pdf:
        for pg in pdf.pages:
            ws = sorted(pg.extract_words(), key=lambda w: (round(w["top"]), w["x0"]))
            atual, topo = [], None
            for w in ws:
                if topo is not None and abs(w["top"] - topo) > 3:
                    out.append(sorted(atual, key=lambda x: x["x0"])); atual = []
                if not atual:
                    topo = w["top"]
                atual.append(w)
            if atual:
                out.append(sorted(atual, key=lambda x: x["x0"]))
    return out


def _cabecalho(linha):
    t = _norm(" ".join(w["text"] for w in linha))
    return ("codigo" in t or "cod" in t.split()) and ("unit" in t or "vlr. unit" in t or "unitario" in t)


def _col(cab, *nomes):
    """Faixa x da coluna do cabeçalho cujo rótulo começa com um dos nomes."""
    for w in cab:
        n = _norm(w["text"]).replace("%", "")
        if any(n == x or n.startswith(x) for x in nomes):
            return (w["x0"], w["x1"])
    return None


def _na_coluna(linha, faixa, folga=12):
    if not faixa:
        return None
    for w in linha:
        c = (w["x0"] + w["x1"]) / 2
        if faixa[0] - folga <= c <= faixa[1] + folga:
            return w["text"]
    return None


def _item_da_linha(linha, cab):
    toks = [w["text"] for w in linha]
    nums = [(i, _br(t)) for i, t in enumerate(toks)]
    nums = [(i, v) for i, v in nums if v is not None and v > 0]
    melhor = None
    for it, t in nums:  # quantidade × unitário = total
        for iq, q in nums:
            for iu, u in nums:
                if len({it, iq, iu}) < 3 or not (it > iu):
                    continue
                if abs(q * u - t) <= max(0.02, t * 0.002):
                    cand = (t, -abs(iu - it), iq, iu, it, q, u)
                    if melhor is None or cand > melhor:
                        melhor = cand
    if not melhor:
        return None
    _, _, iq, iu, it, q, u = melhor
    tem_n = _norm(cab[0]["text"]).startswith("n") if cab else False
    i0 = 1 if (tem_n and re.fullmatch(r"\d{1,4}", toks[0]) and len(toks) > 1) else 0
    codigo = toks[i0]
    usados = {iq, iu, it}
    iun = next((j for j in (iq - 1, iq + 1) if 0 <= j < len(toks) and toks[j].upper().strip(".") in UNIDADES and j not in usados), None)
    desc = []
    for j in range(i0 + 1, len(toks)):
        if j in usados or toks[j] == "R$" or j == iun:
            if desc:
                break
            continue
        desc.append(toks[j])
    d = {"codigo_fornecedor": codigo, "descricao": " ".join(desc), "un": toks[iun] if iun is not None else "", "qtd": q, "preco": u}
    icms = _na_coluna(linha, _col(cab, "icms", "icm", "aliq icms"))
    ipi = _na_coluna(linha, _col(cab, "ipi"))
    if icms is not None and _br(icms) is not None:
        d["icms"] = _br(icms)
    vlr_ipi = _col(cab, "vlr. ipi", "vl. ipi")
    if ipi is not None:
        v = _br(ipi) if ipi != "-" else 0.0
        hdr = next((w for w in cab if _norm(w["text"]).replace("%", "").startswith("ipi")), None)
        prev = cab[cab.index(hdr) - 1]["text"] if hdr and cab.index(hdr) > 0 else ""
        if v is not None:
            d["ipi"] = (v / (q * u) * 100 if q * u else 0) if _norm(prev).startswith("vl") else v
    ccl = _na_coluna(linha, _col(cab, "cclass", "classtrib"))
    if ccl and re.fullmatch(r"\d{6}", ccl):
        d["cclass"] = ccl
    m = re.search(r"\b(\d{4}\.?\d{2}\.?\d{2})\b", " ".join(toks))
    if m:
        d["ncm"] = re.sub(r"\D", "", m.group(1))
    return d


def ler_xml(bruto):
    """Itens de uma NF-e (XML do fornecedor): código, descrição, NCM, unidade, preço, CST e alíquota de ICMS, IPI, ST e cClassTrib."""
    import xml.etree.ElementTree as ET
    txt = bruto.decode("utf-8", errors="ignore") if isinstance(bruto, bytes) else bruto
    raiz = ET.fromstring(re.sub(r'\sxmlns(:\w+)?="[^"]+"', "", txt, count=0))
    inf = raiz.find(".//infNFe")
    if inf is None:
        raise ValueError("O XML não é de uma NF-e (falta o grupo infNFe).")
    g = lambda el, cam: (el.findtext(cam) or "").strip() if el is not None else ""
    num = lambda v: float(v) if v not in ("", None) else None
    itens = []
    for det in inf.findall("det"):
        pr, im = det.find("prod"), det.find("imposto")
        q = num(g(pr, "qCom")) or 0
        icms = next(iter(im.find("ICMS"))) if im is not None and im.find("ICMS") is not None and len(im.find("ICMS")) else None
        cst = (g(icms, "orig") + (g(icms, "CST") or g(icms, "CSOSN"))) if icms is not None else ""
        ipi_t = im.find("IPI/IPITrib") if im is not None else None
        vst = num(g(icms, "vICMSST"))
        d = {"codigo_fornecedor": g(pr, "cProd"), "descricao": g(pr, "xProd"), "ncm": g(pr, "NCM"), "un": g(pr, "uCom"),
             "qtd": q, "preco": num(g(pr, "vUnCom")), "cst": cst,
             "icms": num(g(icms, "pICMS")) / 100 if g(icms, "pICMS") else (0.0 if cst[-2:] in ("40", "41", "50") else None),
             "ipi": num(g(ipi_t, "pIPI")) / 100 if ipi_t is not None and g(ipi_t, "pIPI") else 0.0,
             "st": round(vst / q, 4) if vst and q else None,
             "cclass": g(im, "IBSCBS/cClassTrib"), "cst_ibscbs": g(im, "IBSCBS/CST")}
        itens.append(d)
    data = g(inf, "ide/dhEmi")[:10]
    return {"itens": itens, "cnpj_fornecedor": re.sub(r"\D", "", g(inf, "emit/CNPJ")), "numero": g(inf, "ide/nNF"),
            "data": data, "validade": None, "origem": "xml"}


def ler_pdf(bruto):
    """Itens e dados do cabeçalho de uma proposta/pedido/cotação em PDF."""
    linhas = _linhas_pdf(bruto)
    texto = "\n".join(" ".join(w["text"] for w in l) for l in linhas)
    itens, cab = [], None
    for l in linhas:
        txt = _norm(" ".join(w["text"] for w in l))
        if _cabecalho(l):
            cab = l
            continue
        if cab is None:
            continue
        it = _item_da_linha(l, cab)
        if it:
            itens.append(it)
            continue
        if not itens:
            continue
        if txt.startswith("ncm"):
            m = re.search(r"(\d{4}\.?\d{2}\.?\d{2})", txt)
            if m:
                itens[-1]["ncm"] = re.sub(r"\D", "", m.group(1))
            continue
        if any(txt.startswith(r) for r in RODAPE):
            cab = None  # fim da tabela de itens
            continue
        if not any(_br(w["text"]) for w in l) and len(txt) < 60:  # continuação da descrição
            itens[-1]["descricao"] = (itens[-1]["descricao"] + " " + " ".join(w["text"] for w in l)).strip()
    for it in itens:
        for k in ("preco", "icms", "ipi", "qtd"):
            if isinstance(it.get(k), float):
                it[k] = f"{it[k]:.6f}".rstrip("0").rstrip(".").replace(".", ",")
    # cabeçalho: fornecedor pelo CNPJ, número e validade
    cnpjs = [re.sub(r"\D", "", c) for c in re.findall(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", texto)]
    cnpj = next((c for c in cnpjs if not c.startswith(GOLDMED_CNPJ)), None)
    num = None
    for pad in (r"N[úu]mero\s+([A-Z]?\d[\w.\-/]*)", r"PEDIDO-?\s*([\d.]+)", r"N[ºo°]\.?\s*Doc\.?.*?\n\s*([\d.]+)", r"Proposta\s*n?[ºo°]?\s*([A-Z]?\d[\w.\-/]*)"):
        m = re.search(pad, texto, re.I | re.S)
        if m:
            num = m.group(1); break
    val = re.search(r"Validade.*?\n.*?(\d{2}/\d{2}/\d{4})(?!.*\d{2}/\d{2}/\d{4})", texto)
    return {"itens": itens, "cnpj_fornecedor": cnpj, "numero": num, "validade": val.group(1) if val else None}
