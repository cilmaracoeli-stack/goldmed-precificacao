"""Propostas de venda: proposta direta, licitação e licitação com ICMS exonerado.

Cada linha é calculada como na NF-e do novo modelo (IBS/CBS): valor do produto (preço sem CBS),
ICMS destacado, DIFAL, base da CBS (sem ICMS e DIFAL), CBS, IBS, ST e total da linha.
"""
from datetime import date, timedelta

from . import banco, clientes, motor, skus

TIPOS = {
    "direta": "Proposta direta",
    "licitacao": "Licitação",
    "licitacao_exon": "Licitação com ICMS exonerado (MG)",
}

EMPRESA_PADRAO = {
    "razao_social": "GOLDMED IMPORTAÇÃO DE PRODUTOS HOSPITALARES LTDA",
    "cnpj": "28.215.470/0001-91",
    "ie": "003.006.937.00-44",
    "endereco": "Avenida Barão Homem de Melo, nº 4.444, Bloco II – Sala 601, Bairro Estoril, Belo Horizonte – MG, CEP 30.494-270",
    "telefone": "+55 (31) 98410-4805",
    "email": "comercial@goldmedimport.com.br",
    "banco": "Banco do Brasil 001 · Agência 1614-4 · Conta corrente 16106-3 · Belo Horizonte – MG",
    "pix": "CNPJ 28.215.470/0001-91",
    "assinante": "Cilmara Lage",
    "cargo": "Diretora Comercial",
    "documento_assinante": "",   # CPF/RG: preenchido na tela (não fica no GitHub)
    "cidade": "Belo Horizonte",
}

CONDICOES_PADRAO = {
    "pagamento": "30 (trinta) dias após a emissão da nota fiscal.",
    "entrega": "15 (quinze) dias úteis após a confirmação do pedido.",
    "validade": "60 (sessenta) dias.",
    "observacoes": "Não fracionamos nossas embalagens.",
}

# distribuidor (Revenda Atacadista), Cilmara 11/12: prazo até 60 dias com análise de crédito, parcela mínima R$ 1.000
CONDICOES_DISTRIBUIDOR = {
    "pagamento": "Prazo de até 60 (sessenta) dias, mediante análise de crédito. Parcela não inferior a R$ 1.000,00.",
}


def assinatura(P, dados, emp):
    """Quem assina a proposta: o representante/vendedor escolhido (Cilmara 11/12) ou, sem ele, o assinante da empresa."""
    nome = (dados.get("vendedor_nome") or "").strip()
    ass = (emp.get("assinante") or "").lower().split()
    if not nome or (ass and all(w in nome.lower().split() for w in ass)):  # "Cilmara Coeli Moraes Lage" = assinante
        return {"nome": emp.get("assinante"), "cargo": emp.get("cargo"), "documento": emp.get("documento_assinante")}
    pf = perfil_do_vendedor(P, nome)
    cargo = next((x["nome"] for x in P["comissoes"]["perfis"] if x["id"] == pf), "") if pf else ""
    if not cargo:  # fora dos perfis: usa o perfil de comissão escolhido na proposta
        cargo = next((x["nome"] for x in P["comissoes"]["perfis"] if x["id"] == dados.get("vendedor")), "Comercial")
    return {"nome": nome, "cargo": cargo, "documento": ""}


def empresa():
    e = dict(EMPRESA_PADRAO)
    e.update(banco.ler_config("empresa_proposta") or {})
    return e


def salvar_empresa(d):
    e = {k: str(d.get(k) or "").strip() for k in EMPRESA_PADRAO}
    banco.gravar_config("empresa_proposta", e)
    return empresa()


def item_do_produto(p):
    base = {"codigo": p["codigo"], "enquadramento": p.get("enquadramento") or "geral", "icms_isento": skus.isento_icms(p),
            "origem_importada": skus.origem_importada(p),
            "st_sujeito": bool(p.get("st_sujeito")), "mva": p.get("mva")}
    if p["canal"] == "importado":
        return {**base, "canal": "importado", "fob_usd": p.get("fob_usd")}
    return {**base, "canal": "nacional", "nf_valor": p.get("nf_valor"),
            "aliq_icms_compra": p.get("aliq_icms_compra") if p.get("aliq_icms_compra") is not None else 0.18,
            "fornecedor": p.get("fornecedor"), "st": p.get("st"), "ipi": p.get("ipi")}


def pedido_minimo(P, uf, cliente=None):
    """Pedido mínimo com frete incluso: o da UF; para distribuidor (Revenda Atacadista) é o valor do frete CIF (R$ 5.000)."""
    if cliente == "rev_atac":
        return float(P["venda"].get("cif_distribuidor") or 5000)
    pm = P["venda"].get("pedido_minimo") or {}
    return pm.get("MG" if uf == "MG" else ("SE" if uf in ("SP", "RJ", "ES", "DF") else "Outras"))


def lista_vendedores(P):
    """Todos os vendedores para o campo "Vendedor responsável" (Cilmara 11/12: na Diretoria, qualquer vendedor):
    nomes dos perfis de comissão (Parâmetros > "Quem está neste perfil"), vendedores do cadastro de clientes do Fluxis
    e nomes já usados em propostas. Quem não está em perfil nenhum fica com o perfil de comissão escolhido na tela."""
    out, vistos = [], set()
    def add(nome, perfil, perfil_nome, origem):
        k = nome.strip().lower()
        if k and k not in vistos:
            vistos.add(k)
            out.append({"nome": nome.strip(), "perfil": perfil, "perfil_nome": perfil_nome, "origem": origem})
    for pf in P["comissoes"]["perfis"]:
        for n in (pf.get("membros") or "").split(","):
            add(n, pf["id"], pf["nome"], "perfil")
    try:
        for n in sorted(banco.vendedores_clientes(), key=lambda x: x.lower()):
            if not perfil_do_vendedor(P, n):  # quem já está num perfil aparece pelo nome do perfil (ex.: "Evandro Hintz" = "Evandro")
                add(n, None, "", "fluxis")
        for n in banco.vendedores_propostas():
            add(n, perfil_do_vendedor(P, n), "", "proposta")
    except Exception:  # banco sem as tabelas (primeira carga)
        pass
    return out


def perfil_do_vendedor(P, nome):
    """Perfil de comissão pelo nome (lista "Quem está neste perfil"); aceita o nome completo do Fluxis
    (ex.: "Evandro Hintz" casa com "Evandro"; "HOSMED DISTRIBUIDORA LTDA" com "Hosmed"). None se não achar."""
    n = " ".join((nome or "").lower().split())
    if not n:
        return None
    for pf in P["comissoes"]["perfis"]:
        for m in (pf.get("membros") or "").split(","):
            m = " ".join(m.lower().split())
            if m and (n == m or n.startswith(m + " ")):
                return pf["id"]
    return None


def frete_da_proposta(P, venda, mercadoria, pm):
    """Modalidade de frete da proposta.
    Distribuidor (Revenda Atacadista): CIF só quando a mercadoria sem CBS passa de venda.cif_distribuidor (R$ 5.000); até ele, FOB.
    Demais tipos: regra atual (pedido mínimo da UF com frete incluso)."""
    if venda.get("cliente") == "rev_atac":
        lim = float(P["venda"].get("cif_distribuidor") or 5000)
        cif = mercadoria > lim
        return {"distribuidor": True, "limite": lim, "modalidade": "CIF" if cif else "FOB",
                "texto": (f"Frete CIF (por conta da GoldMed): pedido acima de R$ {motor._brl(lim)} em mercadoria, sem a CBS."
                          if cif else f"Frete FOB (por conta do cliente). Frete CIF para pedidos acima de R$ {motor._brl(lim)} em mercadoria, sem a CBS.")}
    return {"distribuidor": False, "limite": pm, "modalidade": "CIF", "texto": None}


def destinatario(P, c):
    """Monta a venda (UF, destinatário, tipo de cliente) a partir do cabeçalho da proposta."""
    tipo_prop = c.get("tipo") or "direta"
    avisos, cli = [], None
    if c.get("cnpj"):
        cli = clientes.obter(c["cnpj"])
        if not cli:
            raise ValueError("CNPJ não cadastrado: cadastre o cliente em Clientes e CNPJ ou na Tabela de preços.")
        venda, avisos = clientes.venda_do_cliente(cli, P)
    elif c.get("modo") == "pf":
        venda = {"uf": c.get("uf") or "MG", "perfil": "pf", "cliente": "pf"}
    else:
        tipo = c.get("tipo_cliente") or ("licitacao" if tipo_prop != "direta" else "hospital")
        perfil = {"rev_var": "pj_rev", "rev_atac": "pj_rev", "licitacao": "orgao", "pf": "pf"}.get(tipo, "pj_cf")
        venda = {"uf": c.get("uf") or "MG", "perfil": perfil, "cliente": tipo}
    if tipo_prop in ("licitacao", "licitacao_exon"):
        venda["cliente"] = "licitacao"
        if venda["perfil"] in ("pj_rev", "pf"):
            venda["perfil"] = "pj_cf"
    if tipo_prop == "licitacao_exon":
        if venda["uf"] != "MG":
            raise ValueError("Licitação com ICMS exonerado só vale para órgão de MG (Item 114, Parte 1, Anexo X do RICMS/MG).")
        venda.setdefault("ajustes_perfil", {})["exonerado"] = True
        if cli and not cli.get("orgao_estadual_mg"):
            avisos.append("Este CNPJ não está marcado como órgão estadual de MG: a isenção vale só para a administração estadual direta, autarquias e fundações estaduais de MG (não municípios). Confira na relação da SEF/MG.")
    elif venda["perfil"] == "pj_exon" and tipo_prop == "direta":
        avisos.append("Cliente marcado com ICMS exonerado: a proposta mostra o preço com ICMS, o desconto do ICMS e o preço sem ICMS.")
    venda["vendedor"] = perfil_do_vendedor(P, c.get("vendedor_nome")) or c.get("vendedor") or None
    venda["capag"] = c.get("capag") or "A"
    return venda, avisos, cli


def _preco_para_margem(P, item, venda, preco_alvo):
    """Acha a margem que leva ao preço digitado (o preço cresce com a margem)."""
    lo, hi = -2.0, 0.95
    d = None
    for _ in range(60):
        m = (lo + hi) / 2
        try:
            d = motor.compor(P, item, {**venda, "margem": m})
        except ValueError:
            hi = m
            continue
        if d["preco_sem_cbs"] > preco_alvo:
            hi = m
        else:
            lo = m
    return motor.compor(P, item, {**venda, "margem": lo})


def calcular_linha(P, venda, entrada, margens):
    cod = str(entrada.get("codigo") or "").strip()
    prod = next((p for p in banco.listar_produtos() if p["codigo"] == cod), None) if cod else None
    qtd = float(entrada.get("qtd") or 0)
    lin = {"codigo": cod, "qtd": qtd, "descricao_edital": entrada.get("descricao_edital") or "", "marca": entrada.get("marca") or "",
           "un": entrada.get("un") or (prod or {}).get("un") or "", "preco_digitado": entrada.get("preco")}
    if not prod:
        lin["erro"] = "SKU não encontrado no cadastro." if cod else "Escolha o produto."
        return lin
    if prod.get("obsoleto"):
        lin["erro"] = "Item obsoleto (inativo): não entra em propostas. A Diretoria pode reativar no cadastro do produto, em Margem por SKU."
        return lin
    lin.update(descricao=prod["descricao"], anvisa=prod.get("anvisa"), ncm=prod.get("ncm"), canal=prod["canal"], enquadramento=prod.get("enquadramento") or "geral")
    if not lin["marca"]:
        lin["marca"] = "Pharmaplast" if prod.get("anvisa_goldmed") else (prod.get("grupo") or prod.get("fornecedor") or "")
    if prod.get("sem_custo"):
        lin["erro"] = "Produto sem custo cadastrado: informe o custo na tela Margem por SKU."
        return lin
    item = item_do_produto(prod)
    v = {**venda, "margem_sku": (margens.get(cod) or {}).get(venda["cliente"])}
    try:
        tab = motor.compor(P, item, v)
        preco = entrada.get("preco")
        preco = float(preco) if preco not in (None, "") else None
        d = _preco_para_margem(P, item, v, preco) if preco and abs(preco - tab["preco_sem_cbs"]) > 0.005 else tab
    except ValueError as e:
        lin["erro"] = str(e)
        return lin
    p = preco if preco else d["preco_sem_cbs"]
    t = motor.tributos_nota(P, p, d["cbs_pct"], d["icms_destacado_pct"], d["difal_pct"])
    st = d["st_venda"] / d["preco_sem_cbs"] * p if d["preco_sem_cbs"] else 0.0
    exon = None
    if d["exonerado"]:
        com = p / (1 - P["icms"]["mg_destaca"])
        exon = {"com_icms": com, "desonerado": com - p, "pct": P["icms"]["mg_destaca"]}
    tb = tab["tabela"]
    lin.update(
        preco=p, preco_tabela=tb["preco_tabela"], preco_minimo=tb["preco_minimo"], mc_tabela=tb["mc_padrao"], mc_minima=tb["mc_min"],
        mc_aplicada=(d["margem_rs"] / (p - d["st_compra_repasse"])) if p else None, margem_rs=d["margem_rs"] / d["preco_sem_cbs"] * p if d["preco_sem_cbs"] else 0,
        abaixo_minimo=p < tb["preco_minimo"] - 0.005, desconto=1 - p / tb["preco_tabela"] if tb["preco_tabela"] else 0,
        regra_icms=d["regra_icms"], icms_pct=d["icms_destacado_pct"], icms_ef_pct=d["icms_efetivo_pct"], difal_pct=d["difal_pct"],
        base_icms=t["base_icms"], icms_rs=t["icms_rs"], difal_rs=t["difal_rs"], base_cbs=t["base_cbs"], cbs_pct=d["cbs_pct"],
        cbs_rs=t["cbs_rs"], ibs_rs=t["ibs_rs"], st_rs=st, total_un=p + t["cbs_rs"] + t["ibs_rs"] + st, exon=exon,
        cbs_passos=d["cbs_passos"], avisos=d["avisos"], custo=d["compra"]["custo"],
    )
    if lin["abaixo_minimo"]:
        m = lin["mc_aplicada"] or 0
        pc = lambda x: f"{x * 100:.1f}%".replace(".", ",")
        lin["motivo_bloqueio"] = (
            f"Preço R$ {motor._brl(p)} abaixo do mínimo de R$ {motor._brl(tb['preco_minimo'])} para este cliente "
            f"(margem mínima {pc(tb['mc_min'])}). Com este preço a margem fica em {pc(m)}"
            + (", ou seja, a venda não cobre o custo e os impostos." if m < 0 else ".")
            + f" Suba o preço para pelo menos R$ {motor._brl(tb['preco_minimo'])} ou clique em \"voltar\" para usar o preço de tabela.")
    q = qtd or 0
    lin["tot"] = {k: lin[k] * q for k in ("preco", "icms_rs", "difal_rs", "base_cbs", "cbs_rs", "ibs_rs", "st_rs", "total_un", "margem_rs")}
    lin["tot"]["custo"] = d["compra"]["custo"] * q
    if exon:
        lin["tot"]["com_icms"] = exon["com_icms"] * q
        lin["tot"]["desonerado"] = exon["desonerado"] * q
    return lin


def calcular(P, c):
    venda, avisos, cli = destinatario(P, c)
    margens = banco.margens_sku()
    linhas = [calcular_linha(P, venda, e, margens) for e in (c.get("itens") or [])]
    ok = [l for l in linhas if "erro" not in l]
    soma = {k: sum(l["tot"][k] for l in ok) for k in ("preco", "icms_rs", "difal_rs", "base_cbs", "cbs_rs", "ibs_rs", "st_rs", "total_un", "margem_rs", "custo")}
    if any(l.get("exon") for l in ok):
        soma["com_icms"] = sum(l["tot"].get("com_icms", 0) for l in ok)
        soma["desonerado"] = sum(l["tot"].get("desonerado", 0) for l in ok)
    soma["mc_pct"] = soma["margem_rs"] / soma["preco"] if soma["preco"] else None
    pm = pedido_minimo(P, venda["uf"], venda.get("cliente"))
    frete = frete_da_proposta(P, venda, soma["preco"] if ok else 0.0, pm)
    if frete["distribuidor"]:
        if ok and frete["modalidade"] == "FOB":
            falta = frete["limite"] - soma["preco"]
            avisos.append(f"Distribuidor: frete CIF só acima de R$ {motor._brl(frete['limite'])} em mercadoria sem CBS. "
                          f"Esta proposta tem R$ {motor._brl(soma['preco'])}, então sai com frete FOB (por conta do cliente). "
                          f"Faltam R$ {motor._brl(falta + 0.01)} para o frete CIF.")
    elif pm and ok and soma["total_un"] < pm:
        avisos.append(f"Total abaixo do pedido mínimo da UF ({motor._brl(pm)}): avise o cliente ou inclua o custo de frete.")
    abaixo = [l["codigo"] for l in ok if l["abaixo_minimo"]]
    bloqueio = None
    if abaixo:
        bloqueio = ("Proposta bloqueada: " + ("o item " if len(abaixo) == 1 else "os itens ") + ", ".join(abaixo)
                    + (" está" if len(abaixo) == 1 else " estão") + " com preço abaixo do mínimo (linha em vermelho). "
                    "Enquanto isso, a proposta só pode ser salva como rascunho: não pode ser enviada, marcada como ganha nem impressa.")
    if c.get("tipo") in ("licitacao", "licitacao_exon") and not (c.get("processo") or "").strip():
        avisos.append("Informe o número do processo / pregão / dispensa: ele aparece no texto da proposta.")
    nomes = {x["id"]: x["nome"] for x in P["perfis"]}
    tipos = {x["id"]: x["nome"] for x in P["clientes"]}
    return {"venda": venda, "perfil_nome": nomes.get(venda["perfil"], venda["perfil"]), "tipo_nome": tipos.get(venda["cliente"], venda["cliente"]),
            "cliente": clientes.resumo(cli) if cli else None, "linhas": linhas, "totais": soma, "avisos": avisos, "bloqueio": bloqueio, "pedido_minimo": pm,
            "frete_pct": motor.frete_pct(P, venda["uf"]), "frete": frete}


def salvar(P, c, autor, perfil="diretoria"):
    if not (autor or "").strip():
        raise ValueError("Escreva seu nome antes de salvar, para o histórico mostrar quem fez a proposta.")
    if perfil == "comercial":
        c = {**c, "vendedor_nome": autor.strip()}  # usuário comercial: a proposta é sempre do próprio vendedor
    if not (c.get("vendedor_nome") or "").strip():
        raise ValueError("Informe o vendedor responsável pela proposta (campo \"Vendedor responsável\").")
    r = calcular(P, c)
    if r["bloqueio"] and (c.get("situacao") or "rascunho") != "rascunho":
        raise ValueError(r["bloqueio"])
    ped = "".join(ch for ch in str(c.get("pedido_fluxis") or "") if ch.isalnum() or ch in "-/")
    if c.get("situacao") == "ganha":
        if not ped:
            raise ValueError("Proposta ganha precisa do número do pedido de venda do Fluxis. Lance o pedido no Fluxis e informe o número no campo \"Pedido Fluxis\".")
        outra = banco.proposta_do_pedido(ped)
        if outra and outra["id"] != c.get("id"):
            raise ValueError(f"O pedido Fluxis {ped} já está vinculado à proposta {outra['numero']}. Confira o número.")
    c = {**c, "pedido_fluxis": ped or None}
    dados = {k: c.get(k) for k in ("id", "tipo", "cnpj", "modo", "uf", "tipo_cliente", "vendedor", "vendedor_nome", "capag", "processo", "orgao", "destinatario_texto",
                                   "condicoes", "itens", "situacao", "data", "pedido_fluxis", "pedido_fluxis_data")}
    dados["vendedor_nome"] = (dados.get("vendedor_nome") or "").strip()
    dados["cliente_nome"] = (r["cliente"] or {}).get("razao_social") or c.get("destinatario_texto") or "—"
    dados["total"] = r["totais"]["total_un"]
    dados["calculo"] = r
    dados["data"] = dados.get("data") or date.today().isoformat()
    return banco.salvar_proposta(dados, autor.strip())


def validade_ate(dados):
    txt = (dados.get("condicoes") or {}).get("validade") or ""
    n = "".join(ch for ch in txt.split("(")[0] if ch.isdigit())
    try:
        return (date.fromisoformat(dados.get("data") or date.today().isoformat()) + timedelta(days=int(n))).isoformat() if n else None
    except ValueError:
        return None
