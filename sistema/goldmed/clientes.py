"""Cadastro de clientes por CNPJ e médias praticadas em 2026.

Os dados de clientes ficam só no servidor da GoldMed (pasta dados/, fora do GitHub):
- dados/clientes_base.json: carga inicial a partir da listagem de entidades jurídicas do Fluxis, com a análise da base
- dados/vendas_2026.json: vendas de 2026 por SKU e CNPJ (notas para CPF somadas como "PF", sem identificar a pessoa)

Pessoa física não é cadastrada: uma regra única por UF de destino.
"""
import json
import os
import re
from datetime import date

from . import banco
from .fornecedores import cnpj_valido, formata_cnpj, so_digitos

PASTA = os.path.join(os.path.dirname(__file__), "..", "dados")
BASE_LOCAL = os.environ.get("GOLDMED_CLIENTES", os.path.join(PASTA, "clientes_base.json"))
VENDAS_LOCAL = os.environ.get("GOLDMED_VENDAS", os.path.join(PASTA, "vendas_2026.json"))

# Regime tributário do cliente (Cilmara 11/12): o Simples tem duas opções desde a reforma (LC 214, art. 41 e LC 123 alterada):
#  - "sim": Simples Nacional (IBS/CBS pagos dentro do DAS) -> NÃO toma crédito integral; custo dele = total com CBS
#  - "sim_regular": Simples com opção pelo regime regular do IBS/CBS -> toma crédito integral; custo dele = preço sem CBS
REGIMES = ("mei", "sim", "sim_regular", "nao", "provavel", "nao_verificado")
SIMPLES_SEM_CREDITO = ("mei", "sim")          # custo para o cliente = total com CBS
REGIME_COM_CREDITO = ("nao", "sim_regular")    # custo para o cliente = preço sem CBS
SIMPLES_TODOS = ("mei", "sim", "sim_regular")
ROTULO_REGIME = {"mei": "MEI (Simples)", "sim": "Simples Nacional", "sim_regular": "Simples com regime regular de IBS/CBS",
                 "nao": "Regime normal (Real ou Presumido)", "provavel": "Simples provável (conferir)", "nao_verificado": "Não conferido"}


def texto_regime(v):
    """Explica ao vendedor o efeito do regime do cliente no custo dele (crédito da CBS)."""
    if v in SIMPLES_SEM_CREDITO:
        return ("Optante pelo Simples Nacional (IBS/CBS pagos dentro do DAS): não toma o crédito integral da CBS da nossa nota; "
                "o custo para ele é o total com CBS.")
    if v == "sim_regular":
        return ("Simples com regime regular de IBS/CBS: recolhe IBS/CBS fora do DAS e toma o crédito integral da CBS da nossa nota, "
                "como uma empresa do regime normal; o custo para ele é o preço sem CBS.")
    if v == "nao":
        return "Regime normal (Lucro Real ou Presumido): toma crédito da CBS; o custo para ele é o preço sem CBS."
    return ("Regime tributário não conferido: use o botão de conferência do Simples Nacional e veja também as linhas "
            "\"Regime Regular do IBS\" e \"Regime Regular da CBS\".")


LINK_SIMPLES = "https://www8.receita.fazenda.gov.br/simplesnacional/aplicacoes.aspx?id=21"
LINK_CEBAS = "https://siscebas.saude.gov.br/siscebas/consulta-publica-por-cnpj"
LINK_SEF_MG = "https://www.fazenda.mg.gov.br/governo/contadoria_geral/relacao_orgaos_entidades_cnpj/"
LINK_CNPJ = "https://solucoes.receita.fazenda.gov.br/servicos/cnpjreva/cnpjreva_solicitacao.asp"
CONSULTA_ONLINE = "https://brasilapi.com.br/api/cnpj/v1/{cnpj}"

TIPOS_VALIDOS = ("rev_var", "rev_atac", "clinica", "hospital", "licitacao")

# Natureza jurídica (tabela da Receita): 1xxx = administração pública
NAT_REDUTOR = {"1015", "1023", "1031", "1040", "1058", "1066", "1074", "1082", "1104", "1112", "1120", "1139", "1147",
               "1155", "1163", "1171", "1180", "1210", "1236", "1244", "1287", "1295", "1309", "1317", "1325", "1333", "1341"}
NAT_CONFERIR = {"1228", "1252", "1260", "1279", "2011", "2038"}  # consórcio/fundação pública de direito privado, empresa pública, economia mista


LISTA_CEBAS_LOCAL = os.environ.get("GOLDMED_CEBAS", os.path.join(PASTA, "lista_cebas.xls"))


def semear():
    n = 0
    if os.path.exists(BASE_LOCAL):
        with open(BASE_LOCAL, encoding="utf-8") as f:
            n = banco.gravar_clientes(json.load(f), "carga da listagem de entidades do Fluxis")
    # lista oficial do CEBAS-Saúde colocada na pasta dados/: aplica uma vez por versão do arquivo
    if os.path.exists(LISTA_CEBAS_LOCAL):
        marca = LISTA_CEBAS_LOCAL + ".aplicado"
        mt = str(os.path.getmtime(LISTA_CEBAS_LOCAL))
        ja = open(marca).read().strip() if os.path.exists(marca) else ""
        if ja != f"{banco.CAMINHO}|{mt}":
            try:
                with open(LISTA_CEBAS_LOCAL, "rb") as f:
                    aplicar_lista_cebas(f.read(), "sistema (lista CEBAS da pasta dados)")
                with open(marca, "w") as f:
                    f.write(f"{banco.CAMINHO}|{mt}")
            except Exception as e:  # nunca derrubar o servidor por causa da lista: o alerta de "lista não importada" continua aparecendo
                import logging
                logging.getLogger("goldmed").warning("Lista CEBAS não aplicada (%s). Rode: pip install -r requirements.txt", e)
    return n


_VENDAS = {"arq": None, "mtime": None, "itens": []}


def vendas():
    """Vendas de 2026 (lidas do arquivo local; recarrega se o arquivo mudar)."""
    if not os.path.exists(VENDAS_LOCAL):
        return []
    mt = os.path.getmtime(VENDAS_LOCAL)
    if _VENDAS["arq"] != VENDAS_LOCAL or _VENDAS["mtime"] != mt:
        with open(VENDAS_LOCAL, encoding="utf-8") as f:
            d = json.load(f)
        _VENDAS.update(arq=VENDAS_LOCAL, mtime=mt, itens=d.get("itens", d) if isinstance(d, dict) else d)
    return _VENDAS["itens"]


def listar(q="", limite=50):
    cs = banco.listar_clientes()
    q = (q or "").strip().upper()
    if q:
        dq = so_digitos(q)
        cs = [c for c in cs if (dq and len(dq) >= 4 and dq in c["cnpj"]) or q in (c.get("razao_social", "") + " " + c.get("fantasia", "") + " " + c.get("cidade", "")).upper()]
    cs.sort(key=lambda c: (-(c.get("compras_2026") or 0), c.get("razao_social", "")))
    return [resumo(c) for c in cs[:limite]], len(cs)


def resumo(c):
    return {k: c.get(k) for k in ("cnpj", "razao_social", "fantasia", "uf", "cidade", "tipo_cliente", "orgao_publico", "redutor_gov",
                                  "cebas", "cebas_provavel", "cebas_conferido", "cebas_situacao", "simples", "simples_confirmado", "contribuinte", "isento_icms", "orgao_estadual_mg", "compras_2026")} | {"cnpj_fmt": formata_cnpj(c["cnpj"]), "vendedor_fluxis": c.get("vendedor") or ""}


def obter(cnpj):
    c = banco.obter_cliente(so_digitos(cnpj))
    if c:
        c["cnpj_fmt"] = formata_cnpj(c["cnpj"])
        c["historico"] = banco.historico_cliente(c["cnpj"])
    return c


def estatisticas():
    cs = banco.listar_clientes()
    return {
        "total": len(cs),
        "orgao_provavel": sum(1 for c in cs if c.get("orgao_publico") == "provavel"),
        "orgao_conferir": sum(1 for c in cs if c.get("orgao_publico") == "conferir"),
        "redutor": sum(1 for c in cs if c.get("redutor_gov")),
        "cebas_provavel": sum(1 for c in cs if c.get("cebas_provavel") and not c.get("cebas") and not c.get("cebas_conferido")),
        "cebas": sum(1 for c in cs if c.get("cebas")),
        "simples": sum(1 for c in cs if c.get("simples") in SIMPLES_TODOS),
        "simples_regular": sum(1 for c in cs if c.get("simples") == "sim_regular"),
        "isento": sum(1 for c in cs if c.get("isento_icms")),
        "simples_provavel": sum(1 for c in cs if c.get("simples") == "provavel"),
        "a_classificar": sum(1 for c in cs if not c.get("tipo_cliente")),
        "compraram_2026": sum(1 for c in cs if (c.get("compras_2026") or 0) > 0),
    }


CAMPOS_EDITAVEIS = {"cebas_conferido", "orgao_conferido", "isento_conferido", "tipo_cliente", "uf", "contribuinte", "isento_icms", "redutor_gov", "cebas", "simples", "simples_confirmado",
                    "orgao_publico", "razao_social", "fantasia", "cidade", "ie", "obs", "natureza_juridica"}


def _limpa(d):
    out = {}
    for k, v in d.items():
        if k not in CAMPOS_EDITAVEIS:
            continue
        if k in ("contribuinte", "isento_icms", "redutor_gov", "cebas", "simples_confirmado", "cebas_conferido", "orgao_conferido", "isento_conferido"):
            v = bool(v)
        if k == "tipo_cliente" and v not in TIPOS_VALIDOS:
            v = None
        if k == "uf":
            v = str(v or "").upper()[:2]
        if k == "simples" and v not in REGIMES:
            v = "nao_verificado"
        if k == "orgao_publico" and v not in ("provavel", "sim", "conferir", "nao"):
            v = "nao"
        out[k] = v if not isinstance(v, str) else v.strip()
    return out


def salvar(cnpj, d, autor, nota=""):
    c = banco.obter_cliente(so_digitos(cnpj))
    if not c:
        raise ValueError("CNPJ não cadastrado.")
    if not (autor or "").strip():
        raise ValueError("Escreva seu nome: o histórico do cliente mostra quem alterou.")
    novo = {**c, **_limpa(d), "conferido_por": autor.strip(), "conferido_em": date.today().isoformat()}
    if novo.get("isento_icms") and novo.get("uf") != "MG":
        novo["isento_icms"] = False
    banco.salvar_cliente(novo, autor.strip(), nota or "cadastro conferido")
    return obter(cnpj)


def cadastrar(d, autor):
    cnpj = so_digitos(d.get("cnpj"))
    if len(cnpj) != 14 or not cnpj_valido(cnpj):
        raise ValueError("CNPJ inválido: confira os 14 números.")
    if banco.obter_cliente(cnpj):
        raise ValueError(f"O CNPJ {formata_cnpj(cnpj)} já está cadastrado.")
    if not (d.get("razao_social") or "").strip() or not (d.get("uf") or "").strip():
        raise ValueError("Informe a razão social e a UF.")
    if not (autor or "").strip():
        raise ValueError("Escreva seu nome: o histórico do cliente mostra quem cadastrou.")
    c = {"cnpj": cnpj, "razao_social": "", "fantasia": "", "uf": "", "cidade": "", "ie": "", "contribuinte": False, "isento_icms": False,
         "tipo_cliente": None, "tipo_origem": "cadastro manual", "orgao_publico": "nao", "redutor_gov": False, "cebas": False,
         "cebas_provavel": False, "simples": "nao_verificado", "simples_confirmado": False, "compras_2026": 0.0, "fonte": "cadastro manual"}
    c.update(_limpa(d))
    banco.salvar_cliente(c, autor.strip(), "novo CNPJ cadastrado")
    return obter(cnpj)


def interpretar_consulta(j):
    """Converte a resposta da consulta pública de CNPJ (dados da Receita) em sugestões para o cadastro."""
    nat = so_digitos(str(j.get("codigo_natureza_juridica") or ""))
    s = {"razao_social": j.get("razao_social") or "", "fantasia": j.get("nome_fantasia") or "", "uf": j.get("uf") or "",
         "cidade": (j.get("municipio") or "").title(), "natureza_juridica": f"{nat} - {j.get('natureza_juridica') or ''}".strip(" -"),
         "situacao": j.get("descricao_situacao_cadastral") or ""}
    if j.get("opcao_pelo_mei"):
        s["simples"] = "mei"
    elif j.get("opcao_pelo_simples"):
        # a consulta pública não informa a opção pelo regime regular do IBS/CBS: fica "Simples" até o vendedor conferir na Receita
        s["simples"] = "sim"
    elif j.get("opcao_pelo_simples") is False:
        s["simples"] = "nao"
    if nat in NAT_REDUTOR:
        s.update(orgao_publico="sim", redutor_gov=True, tipo_cliente="licitacao")
    elif nat in NAT_CONFERIR or nat.startswith("1"):
        s.update(orgao_publico="conferir")
    return s


def consultar_online(cnpj, buscar=None):
    """Consulta pública do CNPJ (dados abertos da Receita), feita pelo servidor da GoldMed só quando o vendedor clica."""
    cnpj = so_digitos(cnpj)
    if buscar is None:
        import urllib.request
        def buscar(url):
            req = urllib.request.Request(url, headers={"User-Agent": "goldmed-precificacao"})
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read().decode("utf-8"))
    return interpretar_consulta(buscar(CONSULTA_ONLINE.format(cnpj=cnpj)))


def venda_do_cliente(c, P):
    """Monta o destinatário da simulação a partir do cadastro do cliente."""
    uf = c.get("uf") or "MG"
    tipo = c.get("tipo_cliente") or "hospital"
    avisos = [] if c.get("tipo_cliente") else ["Tipo de cliente não classificado: usando Hospitalar. Corrija no cadastro."]
    # alertas de cotação (Cilmara 11/12): o vendedor confirma regime e CEBAS antes de fechar
    if not c.get("simples_confirmado"):
        avisos.append("Regime tributário (Simples Nacional) ainda não confirmado pelo vendedor: confira no site da Receita antes de enviar a cotação.")
    dv = vencimento_cebas(c) if c.get("cebas") else None
    if dv is not None and dv < 0:
        avisos.append("CEBAS com vigência vencida pela última lista importada: confira a renovação no SISCEBAS antes de aplicar a CBS zero.")
    elif dv is not None and dv <= CEBAS_DIAS_VENCIMENTO:
        avisos.append(f"CEBAS vence em {dv} dias: confira a renovação no SISCEBAS.")
    if c.get("cebas_provavel") and not c.get("cebas") and not c.get("cebas_conferido"):
        avisos.append("Possível entidade CEBAS ainda não conferida: confira no SISCEBAS. Se tiver certificado válido, a CBS é zero nos produtos dos anexos.")
    if c.get("orgao_publico") in ("conferir", "provavel") and not c.get("orgao_conferido"):
        avisos.append("Órgão público ainda não confirmado pelo vendedor: confira a natureza jurídica (redutor de compras governamentais).")
    if uf == "MG" and c.get("orgao_estadual_mg") and not c.get("isento_conferido"):
        avisos.append("Órgão estadual de MG: isenção do ICMS (Item 114, Parte 1, Anexo X do RICMS/MG) marcada pela análise. Confira o CNPJ na relação da SEF/MG.")
    revenda = tipo in ("rev_var", "rev_atac")
    if revenda and c.get("contribuinte", True):
        perfil = "pj_rev"
    elif uf == "MG" and c.get("isento_icms"):
        perfil = "pj_exon"
    else:
        perfil = "pj_cf"
    aj = {}
    if c.get("redutor_gov"):
        aj.update(redutor_gov=True, anexo_xii_zero=True)
    elif c.get("orgao_publico") in ("sim", "provavel"):
        aj.update(anexo_xii_zero=True)
    if c.get("cebas"):
        aj.update(anexo_xii_zero=True)
    return {"uf": uf, "perfil": perfil, "cliente": tipo, "ajustes_perfil": aj}, avisos


def medias(tipo_por_cnpj, cnpj=None):
    """Preço médio praticado em 2026 por SKU: {codigo: {tipo: (média, quantidade, notas)}} e, se pedido, do próprio CNPJ."""
    agg, cli = {}, {}
    for v in vendas():
        t = "pf" if v["cliente"] == "PF" else tipo_por_cnpj.get(v["cliente"])
        if t:
            a = agg.setdefault(v["codigo"], {}).setdefault(t, [0.0, 0.0, 0])
            a[0] += v["v"]; a[1] += v["q"]; a[2] += v["n"]
        if cnpj and v["cliente"] == cnpj:
            b = cli.setdefault(v["codigo"], [0.0, 0.0, 0, ""])
            b[0] += v["v"]; b[1] += v["q"]; b[2] += v["n"]; b[3] = max(b[3], v.get("ult") or "")
    por_tipo = {cod: {t: {"media": x[0] / x[1], "qtd": x[1], "notas": x[2]} for t, x in d.items() if x[1]} for cod, d in agg.items()}
    do_cliente = {cod: {"media": x[0] / x[1], "qtd": x[1], "notas": x[2], "ultima": x[3]} for cod, x in cli.items() if x[1]}
    return por_tipo, do_cliente


def tipo_por_cnpj():
    return {c["cnpj"]: c.get("tipo_cliente") for c in banco.listar_clientes()}


def ler_relacao_sef(conteudo, nome=""):
    """Relação de órgãos e entidades do Estado de MG (SEF/MG, Contadoria-Geral): [(cnpj, texto da linha)].

    Aceita Excel (.xlsx/.xls), CSV ou texto: procura o CNPJ em cada linha e guarda o texto (natureza/classificação)."""
    import io
    linhas = []
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
        for ws in wb.worksheets:
            for r in ws.iter_rows(values_only=True):
                linhas.append(" | ".join(str(x) for x in r if x is not None))
    except Exception:
        try:
            import xlrd
            wb = xlrd.open_workbook(file_contents=conteudo)
            for sh in wb.sheets():
                for i in range(sh.nrows):
                    linhas.append(" | ".join(str(x) for x in sh.row_values(i) if x not in ("", None)))
        except Exception:
            texto = conteudo.decode("utf-8", errors="ignore") if isinstance(conteudo, bytes) else conteudo
            linhas = re.split(r"</tr>|\r?\n", texto)
    out = []
    for l in linhas:
        for m in re.finditer(r"\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}", l):
            d = so_digitos(m.group(0))
            if len(d) == 14:
                out.append((d, re.sub(r"<[^>]+>", " ", l).strip()))
    return out


def aplicar_relacao_sef(conteudo, autor):
    """Marca a isenção do Item 114 nos clientes de MG que estão na relação oficial (adm. direta, autarquia, fundação)."""
    if not (autor or "").strip():
        raise ValueError("Escreva seu nome: o histórico do cliente mostra quem alterou.")
    rel = ler_relacao_sef(conteudo)
    if not rel:
        raise ValueError("Não encontrei CNPJs no arquivo. Baixe a relação da SEF/MG em Excel ou CSV.")
    por_cnpj = {d: t for d, t in rel}
    por_raiz = {}
    for d, t in rel:
        por_raiz.setdefault(d[:8], t)
    marcados, conferir = 0, 0
    for c in banco.listar_clientes():
        if c.get("uf") != "MG":
            continue
        t = por_cnpj.get(c["cnpj"]) or por_raiz.get(c["cnpj"][:8])
        if not t:
            continue
        tu = t.upper()
        empresa = re.search(r"EMPRESA|ECONOMIA MISTA|SOCIEDADE AN", tu)
        novo = {**c, "orgao_estadual_mg": True, "orgao_publico": "sim", "relacao_sef": t[:200]}
        if empresa:
            novo.update(isento_icms=False, orgao_publico="conferir")
            conferir += 1
        else:
            novo.update(isento_icms=True, isento_conferido=True, orgao_conferido=True, redutor_gov=True, tipo_cliente="licitacao",
                        isento_origem="relação de órgãos e entidades da SEF/MG (Item 114, Parte 1, Anexo X do RICMS/MG)")
            marcados += 1
        banco.salvar_cliente(novo, autor.strip(), "relação de órgãos e entidades da SEF/MG importada")
    return {"cnpjs_na_relacao": len(por_cnpj), "marcados": marcados, "empresas_conferir": conferir}


def ler_lista_cebas(conteudo):
    """Lista de entidades do CEBAS-Saúde (SISCEBAS, 'Lista Entidade Situação Atual'): {cnpj: {...}}."""
    linhas = []
    try:
        import xlrd
        wb = xlrd.open_workbook(file_contents=conteudo, ignore_workbook_corruption=True)
        sh = wb.sheets()[0]
        linhas = [[str(x).strip() for x in sh.row_values(i)] for i in range(sh.nrows)]
    except Exception:
        try:
            import io
            import openpyxl
            ws = openpyxl.load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True).worksheets[0]
            linhas = [[str(x).strip() if x is not None else "" for x in r] for r in ws.iter_rows(values_only=True)]
        except Exception:
            import csv
            texto = conteudo.decode("utf-8-sig", errors="ignore")
            linhas = list(csv.reader(texto.splitlines(), delimiter=";" if texto.count(";") > texto.count(",") else ","))
    cab = None
    out = {}
    for l in linhas:
        u = [x.upper() for x in l]
        if cab is None:
            if any("CNPJ" in x for x in u) and "CEBAS" in u:
                cab = {x: i for i, x in enumerate(u)}
            continue
        g = lambda k: l[cab[k]] if k in cab and cab[k] < len(l) else ""
        d = so_digitos(g("CNPJ REQUERENTE") or next((l[i] for x, i in cab.items() if "CNPJ" in x), ""))
        if len(d) != 14:
            continue
        reg = {"cnpj": d, "nome": g("NOME"), "cebas": g("CEBAS").upper() == "SIM", "situacao": g("SITUAÇÃO ATUAL"), "vigencia_fim": g("DATA FINAL DA VIGÊNCIA"),
               "portaria": g("NÚMERO DA PORTARIA").replace(".0", ""), "modalidade": g("CONDIÇÃO DE BENEFICÊNCIA"), "atualizado": g("DATA ATUALIZAÇÃO")}
        # uma entidade pode ter vários protocolos: vale o que dá CEBAS vigente; senão, o mais recente da lista
        if d not in out or (reg["cebas"] and not out[d]["cebas"]):
            out[d] = reg
    return out


def aplicar_lista_cebas(conteudo, autor):
    """Troca o 'provável' pela situação real do CEBAS-Saúde nos clientes da base."""
    if not (autor or "").strip():
        raise ValueError("Escreva seu nome: o histórico do cliente mostra quem alterou.")
    lista = ler_lista_cebas(conteudo)
    if not lista:
        try:
            import xlrd  # noqa: F401
        except ImportError:
            raise ValueError("Falta o leitor de Excel no servidor: rode 'pip install -r requirements.txt' e reinicie.")
        raise ValueError("Não encontrei a lista. Use o arquivo 'Lista Entidade Situação Atual' do SISCEBAS (colunas CNPJ REQUERENTE e CEBAS).")
    raiz = {}
    for d, r in lista.items():
        if d[:8] not in raiz or (r["cebas"] and not raiz[d[:8]]["cebas"]):
            raiz[d[:8]] = r
    com, sem, nao_listados = 0, 0, 0
    for c in banco.listar_clientes():
        r = lista.get(c["cnpj"]) or raiz.get(c["cnpj"][:8])
        if not r:
            if c.get("cebas_provavel") and not c.get("cebas"):
                nao_listados += 1
            continue
        txt = f"{r['situacao']}" + (f" · vigência até {r['vigencia_fim']}" if r["vigencia_fim"] and r["vigencia_fim"] != "-" else "") + (f" · portaria {r['portaria']}" if r["portaria"] not in ("", "-") else "")
        novo = {**c, "cebas": r["cebas"], "cebas_conferido": True, "cebas_provavel": r["cebas"] or c.get("cebas_provavel", False),
                "cebas_situacao": txt, "cebas_fonte": f"lista SISCEBAS (situação atual em {r['atualizado'] or 'data não informada'})"}
        com += 1 if r["cebas"] else 0
        sem += 0 if r["cebas"] else 1
        if novo != c:
            banco.salvar_cliente(novo, autor.strip(), "CEBAS: " + ("certificado vigente" if r["cebas"] else "sem certificado vigente") + " (lista SISCEBAS)")
    datas = sorted({r["atualizado"] for r in lista.values() if r.get("atualizado")})
    res = {"entidades_na_lista": len(lista), "com_cebas": com, "sem_cebas_vigente": sem, "provaveis_fora_da_lista": nao_listados,
           "data_da_lista": datas[-1] if datas else ""}
    banco.registrar_importacao("cebas", autor.strip(), res)
    return res


# A consulta pública do SISCEBAS é gerada na hora (coluna DATA ATUALIZAÇÃO = dia da extração) e as decisões saem
# no Diário Oficial ao longo do mês; as vigências vencem, em geral, em 31/12. Por isso: reimportar todo mês e
# sempre que um certificado de cliente estiver para vencer.
CEBAS_DIAS_ATUALIZAR = 30
CEBAS_DIAS_VENCIMENTO = 60


def _data_br(t):
    try:
        d, m, a = (int(x) for x in str(t).split("/")[:3])
        return date(a, m, d)
    except Exception:
        return None


def vencimento_cebas(c, hoje=None):
    """Dias até o fim da vigência do CEBAS do cliente (negativo = vencido), pela situação importada."""
    m = re.search(r"vigência até (\d{2}/\d{2}/\d{4})", c.get("cebas_situacao") or "")
    d = _data_br(m.group(1)) if m else None
    return (d - (hoje or date.today())).days if d else None


def alerta_lista_cebas(hoje=None):
    """Alerta para reimportar a lista do SISCEBAS: a cada 30 dias e quando algum CEBAS de cliente vence em até 60 dias."""
    hoje = hoje or date.today()
    ult = banco.ultima_importacao("cebas")
    alertas = []
    if not ult:
        alertas.append("Lista do CEBAS-Saúde (SISCEBAS) ainda não importada.")
        dias = None
    else:
        dias = (hoje - date.fromisoformat(ult["em"][:10])).days
        if dias >= CEBAS_DIAS_ATUALIZAR:
            alertas.append(f"Lista do CEBAS-Saúde importada há {dias} dias: baixe a lista nova no SISCEBAS e importe em Clientes e CNPJ (atualizar todo mês).")
    venc = [c for c in banco.listar_clientes() if c.get("cebas") and (vencimento_cebas(c, hoje) is not None) and vencimento_cebas(c, hoje) <= CEBAS_DIAS_VENCIMENTO]
    vencidos = [c for c in venc if vencimento_cebas(c, hoje) < 0]
    if venc:
        alertas.append(f"{len(venc)} cliente(s) com CEBAS vencendo em até {CEBAS_DIAS_VENCIMENTO} dias"
                       + (f" ({len(vencidos)} já vencido(s) pela última lista)" if vencidos else "")
                       + ": importe a lista atualizada do SISCEBAS para confirmar a renovação.")
    return {"ultima": ult, "dias": dias, "alertas": alertas, "vencendo": len(venc), "vencidos": len(vencidos)}
