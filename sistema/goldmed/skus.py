"""Produtos (SKUs) e margem de contribuição diferenciada por SKU e tipo de cliente.

Cada SKU pode ter, para cada tipo de cliente, margem mínima, margem da tabela e margem máxima.
Campo vazio = vale a margem do tipo de cliente (Parâmetros › Tipos de cliente).
"""
import json
import os

from . import banco

BASE = os.path.join(os.path.dirname(__file__), "produtos_teste.json")
# cadastro completo de SKUs: arquivo local do servidor (fica fora do GitHub, tem custos)
BASE_LOCAL = os.environ.get("GOLDMED_PRODUTOS", os.path.join(os.path.dirname(__file__), "..", "dados", "produtos_base.json"))


# Registro ANVISA dos produtos importados pela própria GoldMed Import: raiz 816060900 (Cilmara, 11/12/2026).
# Esses produtos seguem o regime especial de ICMS da importação direta (parametrização fiscal).
RAIZ_ANVISA_GOLDMED = "816060900"


def anvisa_da_descricao(texto):
    """Acha o registro ANVISA da GoldMed escrito na descrição (aceita pontos, espaços e o zero a mais digitado)."""
    import re
    m = re.search(r"816060\d{4,6}", re.sub(r"(?<=\d)[\s.](?=\d)", "", str(texto or "")))
    if not m:
        return None
    d = re.sub(r"\D", "", m.group(0))
    if len(d) == 12:
        d = d.replace("8160600", "816060", 1) if d.startswith("8160600") else d[:9] + d[-2:]
    return d if len(d) == 11 else None


def marcar_goldmed(p):
    """Registro com raiz 816060900 = importado direto GoldMed (regime especial), mesmo que o cadastro diga outra coisa."""
    a = p.get("anvisa") or anvisa_da_descricao(p.get("descricao"))
    if a and not p.get("anvisa"):
        p["anvisa"], p["anvisa_origem"] = a, "descrição do SKU"
    if a and a.startswith(RAIZ_ANVISA_GOLDMED):
        p["anvisa_goldmed"] = True
        if p.get("canal") != "importado":
            p["canal_origem"], p["canal"] = p.get("canal"), "importado"
            p["obs_canal"] = "Reclassificado para importado direto: registro ANVISA da GoldMed (raiz 816060900)."
            p.setdefault("fob_usd", None)
            p["sem_custo"] = not p.get("fob_usd")
        p["regime_especial"] = True
    return p


def semear():
    n = 0
    with open(BASE, encoding="utf-8") as f:
        n += banco.gravar_produtos(json.load(f), "SKUs de teste pedidos pela Cilmara (11/12/2026)")
    if os.path.exists(BASE_LOCAL):
        with open(BASE_LOCAL, encoding="utf-8") as f:
            # o arquivo da base é a referência do cadastro: inclui novos e atualiza os existentes
            n += banco.atualizar_produtos(json.load(f), "cadastro de SKUs da base GoldMed")
    return n


def importar_json(lista):
    if not isinstance(lista, list) or not all(isinstance(p, dict) and p.get("codigo") for p in lista):
        raise ValueError("Arquivo de produtos inválido.")
    return banco.gravar_produtos(lista, "importação de cadastro de SKUs")


def ler_fluxis(texto):
    """SKUs das NF-e de entrada do FLUXIS (só compras de mercadorias). Importado direto = CFOP 3.xxx."""
    import re
    from html import unescape
    H, achados = None, {}
    for r in re.findall(r"<Row[^>]*>(.*?)</Row>", texto, re.S):
        cel, i = {}, 0
        for attrs, corpo in re.findall(r"<Cell([^>]*)>(.*?)</Cell>", r, re.S):
            m = re.search(r'ss:Index="(\d+)"', attrs)
            if m:
                i = int(m.group(1)) - 1
            cel[i] = unescape(re.sub(r"<[^>]+>", "", corpo)).strip()
            i += 1
        if cel.get(0) == "#" and cel.get(1) == "#Ent":
            H = {v: k for k, v in cel.items()}
            continue
        if not H or "#Prod." not in H:
            continue
        g = lambda k: cel.get(H.get(k, -1), "")
        if g("Utilização") != "Compra Mercadorias" or not g("#Prod."):
            continue
        cod, dt = g("#Prod."), g("Dt Emissão")[:10]
        if cod in achados and achados[cod]["_dt"] >= dt:
            continue
        imp = g("CFOP").replace(".", "").startswith("3")
        num = lambda k: float(g(k).replace(",", ".") or 0) if re.match(r"^-?[\d.,]+$", g(k) or "") else 0.0
        p = {"codigo": cod, "descricao": g("Nome"), "canal": "importado" if imp else "nacional", "ncm": re.sub(r"\D", "", g("NCM")),
             "un": g("UN"), "fornecedor": g("Entidade"), "grupo": g("Entidade"), "_dt": dt, "ultima_compra": dt}
        if imp:
            p.update(fob_usd=None, sem_custo=True)
        else:
            pr = num("Preço"); al = num("% ICMS")
            p.update(nf_valor=pr or None, aliq_icms_compra=(al / 100 if al > 1 else al) if al else 0.0, sem_custo=not pr)
        achados[cod] = p
    for p in achados.values():
        p.pop("_dt", None)
        marcar_goldmed(p)
    return list(achados.values())


def importar_fluxis(texto):
    lidos = ler_fluxis(texto)
    if not lidos:
        raise ValueError("Nenhum produto encontrado. Use o relatório 'Analítico de NFe' do FLUXIS, tipo de nota Entrada, exportado em Excel.")
    return banco.gravar_produtos(lidos, "importação FLUXIS (NF-e de entrada)")


def cadastrar(d):
    cod = str(d.get("codigo") or "").strip()
    desc = str(d.get("descricao") or "").strip()
    if not cod or len(desc) < 3:
        raise ValueError("Informe o código do SKU (igual ao Fluxis) e a descrição.")
    if any(p["codigo"] == cod for p in banco.listar_produtos()):
        raise ValueError(f"O SKU {cod} já está cadastrado.")
    canal = "importado" if d.get("canal") == "importado" else "nacional"
    num = lambda k: float(d[k]) if d.get(k) not in (None, "") else None
    p = {"codigo": cod, "descricao": desc, "canal": canal, "ncm": str(d.get("ncm") or ""), "un": d.get("un") or "",
         "fornecedor": d.get("fornecedor") or "", "grupo": d.get("grupo") or d.get("fornecedor") or ""}
    if canal == "importado":
        p.update(fob_usd=num("fob_usd"), fob_estimado=False)
    else:
        p.update(nf_valor=num("nf_valor"), aliq_icms_compra=num("aliq_icms_compra") or 0.0)
    if d.get("anvisa"):
        import re
        p["anvisa"], p["anvisa_origem"] = re.sub(r"\D", "", str(d["anvisa"])), "cadastro manual"
    p["sem_custo"] = (p.get("fob_usd") if canal == "importado" else p.get("nf_valor")) in (None, 0)
    marcar_goldmed(p)
    banco.gravar_produtos([p], "cadastro manual")
    return p


def isento_icms(p):
    """Isenção de ICMS em todo o território nacional (Convênio ICMS 01/99): Membracel (confirmado pela Cilmara, 11/12/2026)."""
    return bool(p.get("icms_isento")) or "MEMBRACEL" in str(p.get("descricao") or "").upper()


def origem_importada(p):
    """Importado por terceiros (Cilmara 11/12, SKU 1995 Missner): produto nacional comprado com ICMS interestadual de 4%
    (Res. Senado 13/2012, só para mercadoria importada) -> na venda para fora de MG a GoldMed também destaca 4%.
    Marcação manual "origem_importada" (True/False) prevalece; sem ela, vale o ICMS da compra entre 2,5% e 4,5%."""
    if p.get("origem_importada") is not None:
        return bool(p["origem_importada"])
    if p.get("canal") != "nacional":
        return False
    a = p.get("aliq_icms_compra")
    return a is not None and 0.025 <= float(a) <= 0.045


def listar():
    margens = banco.margens_sku()
    # fora_da_lista: produtos retirados da lista a pedido (ex.: itens Kwality sem ANVISA, 11/12/2026)
    ps = sorted((p for p in banco.listar_produtos() if not p.get("fora_da_lista")), key=lambda p: (p.get("canal") != "importado", p.get("grupo") or "", bool(p.get("sem_sku")), p["descricao"]))
    for p in ps:
        p["margens"] = margens.get(p["codigo"], {})
        p["icms_isento"] = isento_icms(p)
        p["origem_importada"] = origem_importada(p)
    return ps


def _pct(v):
    if v in (None, ""):
        return None
    v = float(v)
    if not 0 <= v < 0.9:
        raise ValueError("As margens devem ficar entre 0% e 90%.")
    return v


def validar(linhas, P, canal="importado"):
    """Confere mínima ≤ tabela ≤ máxima (usando o padrão do tipo quando o campo está vazio)."""
    tipos = {c["id"]: c for c in P["clientes"]}
    limpo = {}
    for cli, v in (linhas or {}).items():
        if cli not in tipos:
            raise ValueError(f"Tipo de cliente desconhecido: {cli}")
        x = {k: _pct(v.get(k)) for k in ("mc_min", "mc", "mc_max")}
        t = tipos[cli]
        suf = "imp" if canal == "importado" else "nac"
        mn = x["mc_min"] if x["mc_min"] is not None else t.get("mc_min_" + suf, 0)
        md = x["mc"] if x["mc"] is not None else t["mc_" + suf]
        if mn > md + 1e-12:
            raise ValueError(f"{t['nome']}: a margem mínima não pode ser maior que a margem da tabela.")
        if x["mc_max"] is not None and x["mc_max"] < md - 1e-12:
            raise ValueError(f"{t['nome']}: a margem máxima não pode ser menor que a margem da tabela.")
        limpo[cli] = x
    return limpo


def margem_para(codigo, cliente):
    if not codigo:
        return None
    return banco.margens_sku(codigo).get(codigo, {}).get(cliente)


# ---------------- edição do cadastro do produto (Cilmara 11/12: só perfil Diretoria) ----------------
CAMPOS_CADASTRO = {
    "descricao": "Descrição", "ncm": "NCM", "un": "Unidade", "fornecedor": "Fornecedor", "grupo": "Linha / grupo", "canal": "Canal",
    "fob_usd": "FOB US$", "nf_valor": "Valor na NF (R$)", "aliq_icms_compra": "ICMS na compra", "ipi": "IPI (R$/un)", "st": "ICMS-ST na compra (R$/un)",
    "enquadramento": "Enquadramento CBS", "cclass_trib": "cClassTrib", "origem_importada": "Importado por terceiros (ICMS 4% fora de MG)",
    "icms_isento": "Isento de ICMS", "st_sujeito": "Sujeito a ICMS-ST na venda", "mva": "MVA", "anvisa": "Registro ANVISA",
    "codigo_fornecedor": "Código no fornecedor",
    "obsoleto": "Obsoleto / inativo", "obsoleto_motivo": "Motivo da inativação",
}


def _num(v):
    if v in (None, ""):
        return None
    if isinstance(v, str):
        v = v.strip().replace("R$", "").replace(" ", "")
        if "," in v:
            v = v.replace(".", "").replace(",", ".")
    return float(v)


def limpar_campos(d, anexos_validos=None):
    """Valida e converte os campos editáveis do cadastro. Percentuais chegam como fração (0,04 = 4%)."""
    import re
    out = {}
    for k, v in d.items():
        if k not in CAMPOS_CADASTRO:
            continue
        if k in ("fob_usd", "nf_valor", "ipi", "st", "mva", "aliq_icms_compra"):
            v = _num(v)
            if v is not None and v < 0:
                raise ValueError(f"{CAMPOS_CADASTRO[k]} não pode ser negativo.")
            if k == "aliq_icms_compra" and v is not None and v > 0.3:
                raise ValueError("ICMS na compra: informe em fração ou percentual até 30% (ex.: 4 ou 12).")
        elif k in ("icms_isento", "st_sujeito", "obsoleto"):
            v = bool(v)
        elif k == "origem_importada":
            v = None if v in (None, "", "auto") else (v in (True, "sim", "true", 1, "1"))
        elif k == "canal":
            if v not in ("importado", "nacional"):
                raise ValueError("Canal deve ser importado ou nacional.")
        elif k == "ncm":
            v = re.sub(r"\D", "", str(v or ""))
            if v and len(v) != 8:
                raise ValueError("NCM deve ter 8 dígitos.")
        elif k == "enquadramento":
            if anexos_validos and v not in anexos_validos:
                raise ValueError(f"Enquadramento desconhecido: {v}")
        elif k == "anvisa":
            v = re.sub(r"\D", "", str(v or ""))
        else:
            v = str(v or "").strip()
        out[k] = v
    if "descricao" in out and len(out["descricao"]) < 3:
        raise ValueError("A descrição precisa ter pelo menos 3 letras.")
    return out


def editar(codigo, campos, autor, nota="", origem="cadastro do produto", anexos_validos=None, criar=None):
    """Altera (ou cria, com criar={canal, descricao...}) o cadastro do SKU. Os campos alterados ficam protegidos:
    a recarga do arquivo da base (produtos_base.json) não volta ao valor antigo."""
    if not (autor or "").strip():
        raise ValueError("Escreva seu nome antes de salvar, para o histórico mostrar quem alterou.")
    antes = banco.obter_produto(codigo)
    if antes is None and criar is None:
        raise ValueError(f"SKU {codigo} não encontrado.")
    novos = limpar_campos(campos, anexos_validos)
    p = dict(antes or {"codigo": codigo, "canal": "nacional", "enquadramento": "geral", **(criar or {})})
    mud = [k for k, v in novos.items() if p.get(k) != v]
    if antes is not None and not mud:
        return p, []
    p.update(novos)
    if p.get("aliq_icms_compra") is not None and p["aliq_icms_compra"] > 1:
        p["aliq_icms_compra"] = p["aliq_icms_compra"] / 100
    p["_editados"] = sorted(set(p.get("_editados") or []) | set(mud))
    p["sem_custo"] = (p.get("fob_usd") if p.get("canal") == "importado" else p.get("nf_valor")) in (None, 0)
    marcar_goldmed(p)
    banco.salvar_produto(p, antes, autor.strip(), nota, origem)
    return p, mud
