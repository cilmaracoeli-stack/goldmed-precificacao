"""Motor de composição do preço — Lucro Real com CBS.

Preço sem CBS (P) = (custo − ST da compra) / (1 − Σ percentuais) + repasse da ST
Σ percentuais = ICMS efetivo (+DIFAL) × fator da base do ICMS + IRPJ + CSLL
                + comissão + frete + custo financeiro + prêmio CAPAG + outras despesas + margem
CBS é calculada por fora; o cliente paga P + CBS (+ IBS) + ST (quando houver).

Bases, como na NF-e do novo modelo (LC 214, art. 12, § 2º, V; NF-e Vuelo 28832):
  base da CBS  = P − ICMS destacado − DIFAL          (ICMS fora da base da CBS de 2026 a 2032)
  base do ICMS = P + CBS (+ IBS)                     (CBS na base do ICMS a partir de 2027, orientação contábil)
As duas dependem uma da outra; resolvendo:  base CBS = P × (1 − t) / (1 + t × r),
com t = ICMS destacado + DIFAL e r = CBS (+ IBS).
"""

def anexo(P, enquadramento):
    for a in P.get("anexos", []):
        if a["id"] == enquadramento:
            return a
    raise ValueError(f"Enquadramento desconhecido: {enquadramento}")


def _uf(P, sigla):
    for u in P["ufs"]:
        if u["uf"] == sigla:
            return u
    raise ValueError(f"UF desconhecida: {sigla}")


def _por_id(lista, chave, valor):
    for x in lista:
        if x[chave] == valor:
            return x
    raise ValueError(f"{chave} desconhecido: {valor}")


def difal_pct(aliq_dest, inter, base_dupla):
    if base_dupla:
        return max(0.0, (1 - inter) * aliq_dest / (1 - aliq_dest) - inter)
    return max(0.0, aliq_dest - inter)


def frete_pct(P, sigla):
    u = _uf(P, sigla)
    reg = "MG" if sigla == "MG" else u["reg"]
    return P["venda"]["frete_regiao"].get(reg, 0.0)


def aliquota_cbs(P, enquadramento, perfil):
    """Alíquota de CBS da venda e a memória de como foi obtida."""
    f = P["federais"]
    a = anexo(P, enquadramento)
    base = f["cbs"]
    passos = [("Alíquota de referência", base)]
    if a["zero_publico"] and perfil.get("anexo_xii_zero"):
        passos.append((f"{a['nome'].split(' · ')[0]}: zero para órgão público/CEBAS ({a['lei']})", -base))
        base = 0.0
    elif a["reducao"]:
        passos.append((f"{a['nome'].split(' · ')[0]}: redução de {a['reducao']*100:.0f}% ({a['lei']})".replace(".", ","), -base * a["reducao"]))
        base = base * (1 - a["reducao"])
    if perfil["redutor_gov"] and base > 0:
        r = f["redutor_compras_gov"]
        ref = base if f["redutor_cumulativo"] else f["cbs"]
        desc = min(base, ref * r)
        passos.append(("Redutor de compras governamentais", -desc))
        base = base - desc
    return base, passos


def tributos_nota(P, preco, cbs, icms_dest, difal):
    """Tributos da linha da nota para um preço sem CBS (valor do produto na NF), como no novo modelo de NF-e.

    Retorna base e valor de ICMS, DIFAL, CBS e IBS. 'icms_dest' é a alíquota destacada (não a efetiva)."""
    f = P["federais"]
    ibs = f["ibs_teste"] if f["ibs_no_preco"] else 0.0
    r = cbs + ibs
    t = icms_dest + difal
    k = 1.0 if f["cbs_na_base_icms"] else 0.0
    if f.get("icms_fora_base_cbs", True):
        base_cbs = preco * (1 - t) / (1 + k * t * r)
    else:
        base_cbs = preco
    cbs_rs, ibs_rs = base_cbs * cbs, base_cbs * ibs
    base_icms = preco + k * (cbs_rs + ibs_rs)
    return {"base_icms": base_icms, "icms_rs": base_icms * icms_dest, "difal_rs": base_icms * difal,
            "base_cbs": base_cbs, "cbs_rs": cbs_rs, "ibs_rs": ibs_rs,
            "fator_base_icms": base_icms / preco if preco else 1.0}


def cambio_efetivo(P):
    """Câmbio usado no custo do importado e a explicação de onde veio."""
    c = P["compra"]
    pt = c.get("ptax")
    if c.get("cambio_modo", "manual") == "auto" and pt and pt.get("media"):
        v = pt["media"] * (1 + c["cambio_acrescimo"])
        return v, f"média PTAX venda de {pt['dias']} dias (R$ {pt['media']:.4f}".replace(".", ",") + f") + {c['cambio_acrescimo']*100:.0f}%"
    if c.get("cambio_modo") == "auto":
        return c["cambio"], "Valor manual (cotação do Banco Central indisponível)"
    return c["cambio"], "Valor manual"


FATOR_PARTES = [
    ("fator_cambio_logistica", "Câmbio, juros e hedge, fretes e despesas aduaneiras"),
    ("fator_cbs", "CBS da importação"),
    ("fator_operacional", "Custos operacionais da empresa"),
]


def fator_importacao(P, modo=None):
    """Fator de importação composto pelos três percentuais (somados ou multiplicados)."""
    c = P["compra"]
    if "fator_cambio_logistica" not in c:
        return c["fator_importacao"]
    modo = modo or c.get("fator_modo", "soma")
    ps = [c[k] for k, _ in FATOR_PARTES]
    if modo == "multiplica":
        f = 1.0
        for x in ps:
            f *= (1 + x)
        return f
    return 1 + sum(ps)


def cambios(P):
    """Os dois câmbios lado a lado: automático (PTAX + acréscimo) e manual (reserva), e qual está em uso."""
    c = P["compra"]
    pt = c.get("ptax")
    auto = pt["media"] * (1 + c["cambio_acrescimo"]) if pt and pt.get("media") else None
    em_uso = "auto" if (c.get("cambio_modo", "manual") == "auto" and auto) else "manual"
    return {"auto": auto, "manual": c["cambio"], "em_uso": em_uso, "ptax": pt}


def frete_fornecedor(P, nome):
    """Percentual de frete da compra nacional e a regra aplicada. 'nome' pode ser o CNPJ, a razão social ou o apelido."""
    c = P["compra"]
    alvo = str(nome or "").strip().upper()
    digitos = "".join(ch for ch in alvo if ch.isdigit())
    for f in c.get("fornecedores_frete", []):
        if alvo and (alvo in (str(f.get("nome", "")).upper(), str(f.get("apelido", "")).upper())
                     or (len(digitos) == 14 and digitos == f.get("chave"))):
            if f["regra"] == "embutido":
                return 0.0, "frete embutido no preço do fornecedor"
            if f["regra"] == "media_se":
                v = P["venda"]["frete_regiao"].get("SE", 0.0)
                return v, "frete médio GoldMed para o Sudeste"
            return f.get("pct", 0.0), "frete do fornecedor"
    return c["frete_compra_nacional"], "frete padrão"


def _brl(v):
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def custo_compra(P, item, enquadramento="geral"):
    """Composição do preço de compra. Retorna dict com linhas e custo."""
    c = P["compra"]
    linhas = []
    if item["canal"] == "importado":
        fob = float(item.get("fob_usd") or 0)
        cambio, origem = cambio_efetivo(P)
        fator = fator_importacao(P)
        custo = fob * cambio * fator
        linhas += [
            ("FOB (US$)", fob, "usd"),
            (f"Câmbio · {origem}", cambio, "num"),
            *[(f"  {n} ({c[k]*100:.2f}%)".replace(".", ","), fob * cambio * c[k], "brl") for k, n in FATOR_PARTES if k in c and c.get("fator_modo", "soma") == "soma"],
            (f"Fator de importação ({'soma' if c.get('fator_modo', 'soma') == 'soma' else 'multiplicação'} dos percentuais)", fator, "num"),
            ("Custo de entrada", custo, "brl"),
        ]
        cs = cambios(P)
        outro = "manual" if cs["em_uso"] == "auto" else "auto"
        alternativa = None
        if cs[outro]:
            alternativa = {"tipo": outro, "cambio": cs[outro], "custo": fob * cs[outro] * fator}
        return {"custo": custo, "st": 0.0, "credito_cbs": 0.0, "linhas": linhas, "alternativa": alternativa,
                "nota": "CBS e ICMS da importação: crédito só contábil, não reduz o custo (regime especial, sem ICMS na entrada)."}
    nf = float(item.get("nf_valor") or 0)
    ipi = float(item.get("ipi") or 0) if c["ipi_no_custo"] else 0.0
    st = float(item.get("st_guia") if item.get("st_guia") not in (None, "") else (item.get("st_compra") or 0))
    aliq = item.get("aliq_icms_compra")
    aliq = float(aliq) if aliq not in (None, "") else P["icms"]["credito_compra_mg"]
    cred_icms = nf * aliq
    fpct, fregra = frete_fornecedor(P, item.get("fornecedor"))
    frete = nf * fpct
    custo = nf + ipi + frete - cred_icms
    if item.get("cbs_compra_pct") not in (None, ""):
        cbs_compra = float(item["cbs_compra_pct"])
    else:
        red = anexo(P, enquadramento)["reducao"] if P.get("anexos") else 0.0
        cbs_compra = P["federais"]["cbs"] * (1 - red)
    base_cbs_compra = nf - cred_icms if P["federais"].get("icms_fora_base_cbs", True) else nf  # ICMS fora da base (LC 214, art. 12, § 2º, V)
    cred_cbs = base_cbs_compra * cbs_compra if P["federais"]["credito_cbs_nacional"] else 0.0
    linhas += [
        ("Valor dos produtos na NF (sem CBS)", nf, "brl"),
        ("IPI", ipi, "brl"),
        (f"Frete de compra ({fpct*100:.1f}% · {fregra})".replace(".", ","), frete, "brl"),
        (f"(−) Crédito de ICMS ({aliq*100:.1f}%)".replace(".", ","), -cred_icms, "brl"),
        ("Custo real de aquisição", custo, "brl"),
    ]
    nota = "CBS destacada na compra (R$ " + _brl(cred_cbs) + ") vira crédito e abate a CBS da venda; não entra no custo."
    if st:
        nota += " ICMS-ST pago por guia avulsa (R$ " + _brl(st) + "): fica fora do custo e entra no preço só nas vendas dentro de MG."
    return {"custo": custo, "st": st, "credito_cbs": cred_cbs, "linhas": linhas, "nota": nota}


def compor(P, item, venda):
    f, ic, vd = P["federais"], P["icms"], P["venda"]
    sigla = venda["uf"]
    mg = sigla == "MG"
    u = _uf(P, sigla)
    perfil = _por_id(P["perfis"], "id", venda["perfil"])
    # marcações do cadastro do cliente (CNPJ): redutor de compras governamentais, CEBAS, ICMS exonerado
    aj = {k: bool(v) for k, v in (venda.get("ajustes_perfil") or {}).items() if k in ("redutor_gov", "anexo_xii_zero", "exonerado")}
    if aj:
        perfil = {**perfil, **aj}
    cli = _por_id(P["clientes"], "id", venda["cliente"])
    cap = _por_id(P["capag"], "c", venda.get("capag") or "A")
    imp = item["canal"] == "importado"
    lic = cli["id"] == "licitacao"
    enq = item.get("enquadramento") or "geral"
    avisos = []

    if perfil["exonerado"] and not mg:
        raise ValueError("ICMS exonerado só se aplica a vendas dentro de MG.")
    if perfil["id"] == "pf_ie" and mg:
        raise ValueError("PF com IE só se aplica fora de MG.")

    compra = custo_compra(P, item, enq)
    custo = compra["custo"]
    if custo <= 0:
        raise ValueError("Informe o custo de compra.")

    # ---------- ICMS ----------
    aliq_dest = u["aliq"] + u["fcp"]
    # DIFAL (regra de 10/12): cobrado e incluído na nota da GoldMed para todo consumidor final fora de MG;
    # na venda para revenda não há DIFAL
    revenda = perfil["id"] == "pj_rev" or cli["revenda"]
    isento = bool(item.get("icms_isento"))
    difal = 0.0
    if isento or perfil["exonerado"]:
        icms_dest, icms_ef, regra = 0.0, 0.0, "Isento de ICMS (Conv. ICMS 01/99)" if isento else "Exonerado (MG)"
    elif mg:
        icms_dest = ic["mg_destaca"]
        icms_ef = ic["mg_efetivo"] if (imp and ic["regime_especial_importado"]) else icms_dest
        regra = "Interna MG"
    else:
        inter = ic["inter_importado_destaca"] if (imp or item.get("origem_importada")) else u["inter_nac"]
        icms_dest = inter
        if imp and ic["regime_especial_importado"]:
            icms_ef = inter if ic["inter_importado_preco"] == "destacado" else ic["inter_importado_efetivo"]
        else:
            icms_ef = inter
        if revenda or not ic["difal_consumidor_final"]:
            regra = "Interestadual para revenda (sem DIFAL)"
        else:
            difal = difal_pct(aliq_dest, inter, u["base_dupla"])
            regra = "Interestadual + DIFAL"

    # ---------- CBS ----------
    cbs, passos_cbs = aliquota_cbs(P, enq, perfil)
    # fator da base do ICMS (P + CBS, com a CBS calculada sem o ICMS na base): não depende de P
    fator_base_icms = tributos_nota(P, 1.0, cbs, icms_dest, difal)["fator_base_icms"]
    cbs_sobre_preco = tributos_nota(P, 1.0, cbs, icms_dest, difal)["cbs_rs"]  # CBS em % do preço sem CBS

    # ---------- percentuais sobre o preço sem CBS ----------
    irpj_csll = f.get("irpj_csll_no_preco", True)
    if not irpj_csll:
        avisos.append("IRPJ e CSLL fora do preço: se o prejuízo fiscal de 2027 não for comprovado, a margem cai em "
                      + f"{(f['irpj'] + f['csll']) * 100:.1f}% da receita.".replace(".", ","))
    cm = P["comissoes"]
    vend = _por_id(cm["perfis"], "id", venda.get("vendedor") or cm["padrao_tabela"])
    com_base = vend["comissao_licitacao"] if lic else vend["comissao"]
    if vd["comissao_sobre_cbs"]:
        com_base = com_base * (1 + cbs_sobre_preco)
    prazo = cap["prazo"] if lic else cli["prazo"]
    mc_padrao = cli["mc_imp"] if imp else cli["mc_nac"]
    mc_min = cli["mc_min_imp"] if imp else cli["mc_min_nac"]
    mc_max = None
    # margem diferenciada do SKU para este tipo de cliente (campo vazio = margem do tipo)
    sku = venda.get("margem_sku") or {}
    if sku.get("mc") is not None:
        mc_padrao = float(sku["mc"])
    if sku.get("mc_min") is not None:
        mc_min = float(sku["mc_min"])
    if sku.get("mc_max") is not None:
        mc_max = float(sku["mc_max"])
    origem_mc = "SKU" if any(sku.get(k) is not None for k in ("mc", "mc_min", "mc_max")) else "tipo de cliente"
    mc = venda.get("margem")
    mc = mc_padrao if mc in (None, "") else float(mc)

    def com_para(m):
        """Comissão reduzida na mesma proporção da redução da margem (nunca aumenta)."""
        if cm["reducao_proporcional"] and mc_padrao > 0 and m < mc_padrao:
            return com_base * max(m, 0) / mc_padrao
        return com_base

    com = com_para(mc)
    partes = [
        ("icms", "ICMS efetivo" + (" + DIFAL" if difal else "") + (" (base com CBS)" if f["cbs_na_base_icms"] and (icms_ef or difal) and cbs else ""), (icms_ef + difal) * fator_base_icms),
        ("irpj", "IRPJ" if irpj_csll else "IRPJ (fora do preço)", f["irpj"] if irpj_csll else 0.0),
        ("csll", "CSLL" if irpj_csll else "CSLL (fora do preço)", f["csll"] if irpj_csll else 0.0),
        ("com", f"Comissão · {vend['nome'].lower()}" + (" (licitação)" if lic else "") + (" reduzida com a margem" if com < com_base - 1e-12 else ""), com),
        ("frete", "Frete " + ("MG" if mg else u["reg"]) + (" + adicional do tipo de cliente" if cli["frete_ad"] else ""), frete_pct(P, sigla) + cli["frete_ad"]),
        ("fin", f"Custo financeiro ({prazo} dias)", prazo / 30 * vd["taxa_financeira_mes"]),
        ("risco", f"Prêmio de risco CAPAG {cap['c']}", cap["premio"] if lic else 0.0),
        ("outras", "Outras despesas variáveis", vd["outras_despesas"]),
        ("mc", "Margem de contribuição", mc),
    ]
    soma = sum(p[2] for p in partes)
    if soma >= 1:
        raise ValueError("A soma dos percentuais chega a 100% ou mais; reduza a margem ou as despesas.")
    imp_venda = partes[0][2] + partes[1][2] + partes[2][2]
    # ST da compra nacional paga por guia: só nas vendas dentro de MG, somada fora do divisor da margem
    # (a base da ST já considera a MVA); fora de MG a GoldMed pede a restituição
    st_rep = compra["st"] if (compra["st"] and mg and P["compra"]["st_nacional_so_mg"]) else 0.0
    if compra["st"] and not st_rep:
        avisos.append("ST paga por guia na compra não entra no preço fora de MG: a GoldMed pede a restituição.")
    preco = custo / (1 - soma) + st_rep

    # ---------- tabela, desconto máximo e comissão ----------
    fixos = soma - mc - com

    def preco_com(m):
        t = fixos + m + com_para(m)
        return custo / (1 - t) + st_rep if t < 1 else None

    preco_tab = preco_com(mc_padrao)
    preco_min = preco_com(min(mc_min, mc_padrao))
    desc_max = 1 - preco_min / preco_tab if preco_tab and preco_min else 0.0
    desc = 1 - preco / preco_tab if preco_tab else 0.0
    if mc_max is not None and mc > mc_max + 1e-9:
        avisos.append(f"Margem acima da máxima deste SKU para o tipo de cliente ({mc_max*100:.1f}%).".replace(".", ","))
    if mc < mc_min - 1e-9:
        avisos.append(f"Margem abaixo da mínima do tipo de cliente ({mc_min*100:.1f}%): o desconto passa do máximo permitido ({desc_max*100:.1f}%).".replace(".", ","))

    # ---------- por fora ----------
    nota_trib = tributos_nota(P, preco, cbs, icms_dest, difal)
    cbs_rs = nota_trib["cbs_rs"]
    ibs_rs = nota_trib["ibs_rs"]
    st_venda = 0.0
    # ST do importado direto: só itens sujeitos, destacada na nota para revenda e PF consumidor final (MG);
    # PJ consumidor final não paga
    pf = perfil["id"] == "pf" or cli["id"] == "pf"
    if mg and imp and not isento and item.get("st_sujeito") and (revenda or pf):
        mva = float(item.get("mva") if item.get("mva") not in (None, "") else ic["mva_padrao_mg"])
        st_venda = preco * ic["mg_destaca"] * mva
    elif mg and imp and item.get("st_sujeito") and not (revenda or pf):
        avisos.append("Item sujeito à ST, mas a venda é para PJ consumidor final: ST não é cobrada.")
    elif not mg and revenda and ic["st_revenda_fora_mg_cliente"]:
        avisos.append("ST de revenda fora de MG é emitida e paga pelo cliente.")
    cred_cbs = min(compra["credito_cbs"], cbs_rs) if not imp else 0.0
    cbs_recolher = cbs_rs - cred_cbs
    base_icms = nota_trib["base_icms"]
    if perfil["redutor_gov"]:
        avisos.append("Órgão público: confirmar retenção da CBS na fonte e redutor de compras governamentais com o contador.")

    return {
        "compra": compra,
        "regra_icms": regra,
        "icms_destacado_pct": icms_dest,
        "icms_destacado_rs": base_icms * icms_dest,
        "icms_efetivo_pct": icms_ef,
        "difal_pct": difal,
        "partes": [{"k": k, "nome": n, "pct": v, "rs": (preco - st_rep) * v} for (k, n, v) in partes],
        "soma_pct": soma,
        "st_compra_repasse": st_rep,
        "preco_sem_cbs": preco,
        "cbs_pct": cbs,
        "cbs_passos": passos_cbs,
        "cbs_rs": cbs_rs,
        "base_cbs": nota_trib["base_cbs"],
        "cbs_sobre_preco": cbs_sobre_preco,
        "base_icms": base_icms,
        "difal_rs": nota_trib["difal_rs"],
        "ibs_rs": ibs_rs,
        "credito_cbs_compra": cred_cbs,
        "cbs_a_recolher": cbs_recolher,
        "st_venda": st_venda,
        "total_nota": preco + cbs_rs + ibs_rs + st_venda,
        "markup": preco / custo,
        "margem_rs": (preco - st_rep) * mc,
        "exonerado": {"com_icms": preco / (1 - ic["mg_destaca"]), "desonerado": preco / (1 - ic["mg_destaca"]) * ic["mg_destaca"]} if perfil["exonerado"] else None,
        "comissao": {"perfil": vend["nome"], "base": com_base, "aplicada": com, "fator": com / com_base if com_base else 1.0},
        "tabela": {"mc_padrao": mc_padrao, "mc_min": mc_min, "mc_max": mc_max, "origem": origem_mc, "preco_tabela": preco_tab, "preco_minimo": preco_min,
                   "desconto_max": desc_max, "desconto": desc},
        "avisos": avisos,
    }
