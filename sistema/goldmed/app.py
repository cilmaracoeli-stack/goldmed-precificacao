"""Aplicação web interna (rodar no servidor da GoldMed; não publicar na internet)."""
import os
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from datetime import date

from . import acesso, ajuda, banco, cambio, clientes, compras, fornecedores, motor, propostas, skus
from .padroes import VALIDAR, completar, padroes

AQUI = os.path.dirname(__file__)
app = FastAPI(title="GoldMed · Precificação Lucro Real com CBS")
app.mount("/static", StaticFiles(directory=os.path.join(AQUI, "static")), name="static")
tpl = Jinja2Templates(directory=os.path.join(AQUI, "templates"))
tpl.env.globals["perfil_de"] = lambda request: acesso.perfil_do_cookie(request.cookies.get(acesso.COOKIE))
tpl.env.globals["perfis_acesso"] = acesso.PERFIS
tpl.env.globals["perfil_com_senha"] = bool(acesso.SENHA)


@app.middleware("http")
async def _controle_de_acesso(request: Request, call_next):
    perfil = acesso.perfil_do_cookie(request.cookies.get(acesso.COOKIE))
    if perfil == "comercial" and acesso.restrito(request.url.path, request.method):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"erro": "O perfil Comercial não tem acesso a Parâmetros e Margem por SKU."}, status_code=403)
        return HTMLResponse('<!doctype html><meta charset="utf-8"><title>Acesso restrito</title><link rel="stylesheet" href="/static/app.css">'
                            '<body style="font-family:Arial;max-width:640px;margin:60px auto;color:#222"><h2 style="color:#ED3237">Acesso restrito</h2>'
                            '<p>O perfil <b>Comercial</b> não tem acesso às telas <b>Parâmetros</b> e <b>Margem por SKU</b>. '
                            'Se você é da Diretoria ou do Fiscal, troque o perfil no canto superior direito (pede a senha).</p>'
                            '<p><a href="/inicio">Voltar ao início</a> · <a href="/tabela-precos">Tabela de preços</a> · <a href="/propostas">Propostas de venda</a></p></body>', status_code=403)
    return await call_next(request)


@app.post("/api/perfil")
async def api_perfil(request: Request):
    c = await request.json()
    p = c.get("perfil")
    if p not in acesso.PERFIS:
        return JSONResponse({"erro": "Perfil desconhecido."}, status_code=400)
    if p != "comercial" and acesso.SENHA and c.get("senha") != acesso.SENHA:
        return JSONResponse({"erro": "Senha incorreta para o perfil " + acesso.PERFIS[p] + "."}, status_code=403)
    r = JSONResponse({"perfil": p})
    r.set_cookie(acesso.COOKIE, acesso.assinar(p), max_age=60 * 60 * 24 * 30, httponly=True, samesite="lax")
    return r


ESTADO_PTAX = {"tentativa": None, "erro": None}


def _ptax(P, forcar=False):
    """Põe em P a última média PTAX; consulta o Banco Central no máximo uma vez por dia (ou quando forçado)."""
    c = P["compra"]
    ult = banco.ultima_cotacao()
    hoje = date.today().isoformat()
    precisa = forcar or not ult or ult.get("consultado_em") != hoje or ult.get("dias") != int(c.get("cambio_dias", 30))
    if c.get("cambio_modo") == "auto" and precisa and (forcar or ESTADO_PTAX["tentativa"] != hoje):
        ESTADO_PTAX["tentativa"] = hoje
        try:
            ult = cambio.buscar_ptax(c.get("cambio_dias", 30))
            banco.salvar_cotacao(ult)
            ESTADO_PTAX["erro"] = None
        except Exception as e:  # sem internet ou serviço fora do ar: segue com a última cotação ou o valor manual
            ESTADO_PTAX["erro"] = f"Não foi possível consultar o Banco Central ({type(e).__name__}). Usando a última cotação salva ou o valor manual."
    c["ptax"] = ult
    return P


MIGRACOES = [
    # (id, função que altera os dados, nota do histórico)
    ("cambio_acrescimo_10", lambda d: d["compra"].__setitem__("cambio_acrescimo", 0.10),
     "Acréscimo sobre a média do dólar corrigido de 22% para 10% (decisão da Cilmara, 10/12/2026)"),
    ("fator_composto", lambda d: d["compra"].update({"fator_modo": "soma", "fator_cambio_logistica": 0.22, "fator_cbs": 0.104, "fator_operacional": 0.20}),
     "Fator de importação passa a ser composto: 22% câmbio/logística + 10,40% CBS + 20% custos operacionais (decisão da Cilmara, 10/12/2026)"),
    ("cbs_10_40", lambda d: d["federais"].__setitem__("cbs", 0.104),
     "Alíquota da CBS 2027 passa a 10,40%, referência do Senado (validada pela Cilmara, 11/12/2026)"),
    ("fornecedores_cnpj", lambda d: fornecedores.vincular_frete(d),
     "Tabela de frete de compra vinculada à razão social e ao CNPJ de cada fornecedor (pedido da Cilmara, 10/12/2026)"),
]


def _migrar(v):
    """Aplica uma única vez as correções de premissas, gravando nova versão no histórico."""
    feitas = v["dados"].setdefault("_migracoes", [])
    novas = [(i, f, n) for (i, f, n) in MIGRACOES if i not in feitas]
    if not novas:
        return v
    dados = v["dados"]
    for i, f, n in novas:
        if i == "fornecedores_cnpj" and all(x.get("chave") for x in dados.get("compra", {}).get("fornecedores_frete", [])):
            feitas.append(i)  # tabela já ligada aos CNPJs
            continue
        if i == "cbs_10_40" and abs(dados.get("federais", {}).get("cbs", 0.104) - 0.1135) > 1e-9:
            feitas.append(i)  # alíquota já diferente de 11,35%: mantém o que foi salvo
            continue
        if i == "cambio_acrescimo_10" and dados.get("compra", {}).get("cambio_acrescimo", 0.10) != 0.22:
            feitas.append(i)  # valor já diferente de 22%: nada a corrigir
            continue
        f(dados)
        feitas.append(i)
        banco.salvar(dados, "sistema", n)
    return banco.atual()


SEMEADO = {"ok": False}


def _vigente():
    if not SEMEADO["ok"] or banco.CAMINHO != SEMEADO.get("db"):
        fornecedores.semear()
        skus.semear()
        clientes.semear()
        SEMEADO.update(ok=True, db=banco.CAMINHO)
    v = banco.atual()
    if v is None:
        inicial = padroes()
        inicial["_migracoes"] = [m[0] for m in MIGRACOES]  # padrões já estão corrigidos
        banco.salvar(inicial, "sistema", "Parâmetros iniciais (padrões informados em dez/2026)")
        v = banco.atual()
    completar(v["dados"])
    v = _migrar(v)
    completar(v["dados"])
    _ptax(v["dados"])
    return v


CENARIOS = [
    ("Importado · Hospitalar · MG", {"canal": "importado", "fob_usd": 10, "enquadramento": "geral"}, {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"}),
    ("Importado · Revenda varejista · MG", {"canal": "importado", "fob_usd": 10, "enquadramento": "geral"}, {"uf": "MG", "perfil": "pj_rev", "cliente": "rev_var"}),
    ("Importado · Clínica · SP (DIFAL)", {"canal": "importado", "fob_usd": 10, "enquadramento": "geral"}, {"uf": "SP", "perfil": "pj_cf", "cliente": "clinica"}),
    ("Importado · Licitação CAPAG B · órgão MG (redutor)", {"canal": "importado", "fob_usd": 10, "enquadramento": "geral"}, {"uf": "MG", "perfil": "orgao", "cliente": "licitacao", "capag": "B"}),
    ("Importado · Hospital CEBAS · MG", {"canal": "importado", "fob_usd": 10, "enquadramento": "geral"}, {"uf": "MG", "perfil": "cebas", "cliente": "hospital"}),
    ("Nacional Anexo IV · Hospitalar · MG", {"canal": "nacional", "nf_valor": 100, "aliq_icms_compra": 0.18, "enquadramento": "anexo_iv"}, {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"}),
    ("Nacional Anexo IV · Hospital CEBAS · MG", {"canal": "nacional", "nf_valor": 100, "aliq_icms_compra": 0.18, "enquadramento": "anexo_iv"}, {"uf": "MG", "perfil": "cebas", "cliente": "hospital"}),
    ("Nacional · Revenda atacadista · BA", {"canal": "nacional", "nf_valor": 100, "aliq_icms_compra": 0.12}, {"uf": "BA", "perfil": "pj_rev", "cliente": "rev_atac"}),
]

ROTULOS_VALIDAR = {
    "fcp_al_rj": "FCP: confirmar com o Matheus se nossas NCMs têm incidência em Alagoas (hoje 1%) e no RJ (hoje 2%)",
    "clientes": "Tipos de cliente, margens e CAPAG (validar com a Teresinha)",
    "margens_sku": "Margens de contribuição diferenciadas por SKU: definir em conjunto com a Teresinha (até lá valem as margens do tipo de cliente)",
    "federais.irpj_csll_no_preco": "IRPJ 1,2% e CSLL 1,0% no preço: sem previsão de lucro real em 2027, tirar dá competitividade, mas exige comprovar o prejuízo (validar com a Teresinha)",
}
VALIDADAS = [
    "Reduções da CBS por anexo da LC 214 (Anexo IV: 60%, e zero para órgão público e CEBAS)",
    "Alíquota da CBS 2027: 10,40% (referência do Senado)",
    "CBS na base do ICMS e do DIFAL",
    "Membracel isento de ICMS em todo o território nacional (Convênio ICMS 01/99), confirmado pela Cilmara",
    "Regime especial: sai da base da CBS o ICMS destacado (18% em MG, 4% fora), não o efetivo de 14%",
    "ICMS e DIFAL fora da base da CBS (LC 214, art. 12, § 2º, V; conferido na NF-e da Vuelo)",
    "Redutor de compras governamentais 2027",
    "MVA padrão de 65,83% (MVA por NCM)",
]


@app.get("/")
def raiz():
    return RedirectResponse("/inicio")


@app.get("/inicio", response_class=HTMLResponse)
def tela_inicio(request: Request):
    v = _vigente()
    P = v["dados"]
    cenarios = []
    for nome, item, venda in CENARIOS:
        try:
            cenarios.append((nome, item["canal"], motor.compor(P, item, venda)))
        except ValueError:
            pass
    hist = banco.historico(8)
    return tpl.TemplateResponse(request, "inicio.html", {
        "pagina": "inicio", "v": v, "P": P, "cambio_atual": motor.cambio_efetivo(P), "cambios": motor.cambios(P), "fator": motor.fator_importacao(P), "cenarios": cenarios, "historico": hist,
        "pendencias": [(k, ROTULOS_VALIDAR[k]) for k in sorted(VALIDAR) if k in ROTULOS_VALIDAR], "validadas": VALIDADAS,
        "n_versoes": len(banco.historico(1000)), "alerta_cebas": clientes.alerta_lista_cebas(),
    })


def _exemplos(P):
    """Exemplos numéricos da aba Fórmulas, calculados com os parâmetros salvos."""
    ex = {}
    casos = {
        "nac": ({"canal": "nacional", "nf_valor": 100, "aliq_icms_compra": 0.12, "fornecedor": "61418042000131", "ipi": 0, "st_guia": 0},
                {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"}, "Nacional da Cirúrgica Fernandes (SP), NF R$ 100, ICMS de compra 12%, venda para hospital em MG"),
        "imp": ({"canal": "importado", "fob_usd": 10, "enquadramento": "geral"},
                {"uf": "SP", "perfil": "pj_cf", "cliente": "clinica"}, "Importado direto, FOB US$ 10, venda para clínica em SP (com DIFAL)"),
    }
    for k, (item, venda, rot) in casos.items():
        try:
            ex[k] = {**motor.compor(P, item, venda), "rotulo": rot}
        except Exception as e:  # nunca derruba a tela
            ex[k] = {"erro": str(e), "rotulo": rot}
    return ex


@app.get("/parametros", response_class=HTMLResponse)
def tela_parametros(request: Request):
    v = _vigente()
    return tpl.TemplateResponse(request, "parametros.html", {
        "pagina": "parametros", "v": v, "P": v["dados"], "padroes": padroes(), "validar": VALIDAR,
        "historico": banco.historico(), 
        "fator_soma": motor.fator_importacao(v["dados"], "soma"), "fornecedores": fornecedores.listar(), "ex": _exemplos(v["dados"]),
        "cambio_atual": motor.cambio_efetivo(v["dados"]), "cambios": motor.cambios(v["dados"]), "erro_ptax": ESTADO_PTAX["erro"],
        "textos": ajuda.CAMPOS, "abas_ajuda": ajuda.ABAS, "colunas": ajuda.COLUNAS, "colunas_frete": ajuda.COLUNAS_FRETE,
    })


@app.get("/api/parametros")
def api_parametros():
    return _vigente()


@app.get("/api/parametros/{vid}")
def api_versao(vid: int):
    v = banco.obter(vid)
    if not v:
        raise HTTPException(404, "Versão não encontrada")
    return v


@app.post("/api/parametros")
async def api_salvar(request: Request):
    corpo = await request.json()
    dados = corpo.get("dados")
    if not isinstance(dados, dict) or "federais" not in dados:
        raise HTTPException(400, "Parâmetros inválidos")
    vid = banco.salvar(dados, corpo.get("autor", ""), corpo.get("nota", ""))
    return {"id": vid}


@app.post("/api/cambio/atualizar")
async def api_cambio(request: Request):
    P = _vigente()["dados"]
    _ptax(P, forcar=True)
    if ESTADO_PTAX["erro"]:
        return JSONResponse({"erro": ESTADO_PTAX["erro"]}, status_code=503)
    valor, origem = motor.cambio_efetivo(P)
    return {"ptax": P["compra"]["ptax"], "cambio": valor, "origem": origem}


@app.get("/api/fornecedores")
def api_fornecedores():
    return fornecedores.listar()


@app.post("/api/fornecedores")
async def api_fornecedor_novo(request: Request):
    try:
        f = fornecedores.cadastrar(await request.json())
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)
    return {"fornecedor": f, "lista": fornecedores.listar()}


@app.post("/api/fornecedores/importar")
async def api_fornecedores_importar(request: Request):
    """Recebe o arquivo do FLUXIS no corpo da requisição. Só razão social, CNPJ, cidade e UF de PJ são gravados."""
    bruto = await request.body()
    try:
        r = fornecedores.importar_fluxis(bruto.decode("utf-8", errors="ignore"))
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)
    return {**r, "lista": fornecedores.listar()}


SENHA_MARGENS = os.environ.get("GOLDMED_SENHA_MARGENS", "")


@app.get("/margens-sku", response_class=HTMLResponse)
def tela_margens_sku(request: Request):
    v = _vigente()
    return tpl.TemplateResponse(request, "margens_sku.html", {
        "pagina": "margens_sku", "v": v, "P": v["dados"], "produtos": skus.listar(), "pede_senha": bool(SENHA_MARGENS), "fornecedores": fornecedores.listar(),
        "textos": ajuda.CAMPOS, "validar": set(),
    })


@app.get("/api/skus")
def api_skus():
    return skus.listar()


@app.post("/api/skus/importar")
async def api_skus_importar(request: Request):
    """Recebe o relatório de NF-e de entrada do FLUXIS (.xls) ou o cadastro de SKUs (.json). Só inclui SKUs novos."""
    bruto = (await request.body()).decode("utf-8", errors="ignore")
    try:
        if bruto.lstrip().startswith("["):
            import json as _j
            n = skus.importar_json(_j.loads(bruto)); forn = None
        else:
            n = skus.importar_fluxis(bruto)
            try:
                forn = fornecedores.importar_fluxis(bruto)
            except ValueError:
                forn = None
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)
    return {"novos": n, "fornecedores": forn, "produtos": skus.listar()}


@app.post("/api/skus")
async def api_sku_novo(request: Request):
    corpo = await request.json()
    if corpo.get("perfil") != "diretoria":
        return JSONResponse({"erro": "Só o perfil Diretoria pode cadastrar SKUs."}, status_code=403)
    try:
        p = skus.cadastrar(corpo)
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)
    return {"produto": p, "produtos": skus.listar()}


def _diretoria(request):
    return acesso.perfil_do_cookie(request.cookies.get(acesso.COOKIE)) == "diretoria"


@app.get("/api/skus/{codigo}/cadastro")
def api_sku_cadastro_hist(codigo: str):
    return {"produto": banco.obter_produto(codigo), "historico": banco.historico_produto(codigo), "campos": skus.CAMPOS_CADASTRO}


@app.post("/api/skus/{codigo}/cadastro")
async def api_sku_cadastro(codigo: str, request: Request):
    """Altera o cadastro do produto (custo, NCM, ICMS, CBS, origem…). Só perfil Diretoria (Cilmara 11/12)."""
    if not _diretoria(request):
        return JSONResponse({"erro": "Só o perfil Diretoria pode alterar o cadastro do produto."}, status_code=403)
    P = _vigente()["dados"]
    c = await request.json()
    try:
        p, mud = skus.editar(codigo, c.get("campos") or {}, c.get("autor") or "", c.get("nota") or "", "cadastro do produto", {a["id"] for a in P["anexos"]})
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)
    return {"produto": p, "alterados": mud, "produtos": skus.listar()}


# ---------------- Propostas de fornecedores ----------------
@app.get("/propostas-fornecedores", response_class=HTMLResponse)
def tela_compras(request: Request):
    v = _vigente()
    return tpl.TemplateResponse(request, "propostas_fornecedores.html", {
        "pagina": "compras", "v": v, "P": v["dados"], "fornecedores": fornecedores.listar(), "cclass": compras.CCLASS_VALIDADOS,
        "textos": ajuda.CAMPOS, "validar": set()})


@app.post("/api/compras/ler")
async def api_compras_ler(request: Request):
    """Lê a planilha do fornecedor: texto colado (Excel/CSV) ou arquivo .xlsx."""
    bruto = await request.body()
    meta = {}
    try:
        cab = bruto[:600].lstrip(b"\xef\xbb\xbf \r\n\t")
        if bruto[:5] == b"%PDF-" or cab.startswith(b"<"):
            meta = compras.ler_pdf(bruto) if bruto[:5] == b"%PDF-" else compras.ler_xml(bruto)
            itens = meta.pop("itens")
            cnpj = meta.get("cnpj_fornecedor")
            f = next((x for x in fornecedores.listar() if cnpj and "".join(ch for ch in str(x.get("cnpj") or "") if ch.isdigit()) == cnpj), None)
            meta["fornecedor"] = f["razao_social"] if f else None
        else:
            itens = compras.ler_xlsx(bruto) if bruto[:2] == b"PK" else compras.ler_texto(bruto.decode("utf-8", errors="ignore"))
    except Exception as e:  # arquivo ilegível
        return JSONResponse({"erro": f"Não foi possível ler o arquivo: {e}"}, status_code=400)
    if not itens:
        return JSONResponse({"erro": "Nenhum item encontrado. No PDF, a tabela de itens precisa ter código, quantidade, valor unitário e valor total; "
                                     "na planilha, ao menos descrição (ou código) e preço."}, status_code=400)
    return {"itens": itens, **meta}


@app.post("/api/compras/previa")
async def api_compras_previa(request: Request):
    P = _vigente()["dados"]
    c = await request.json()
    try:
        return compras.previa(P, c.get("fornecedor"), c.get("itens") or [])
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)


@app.post("/api/compras/aplicar")
async def api_compras_aplicar(request: Request):
    if not _diretoria(request):
        return JSONResponse({"erro": "Só o perfil Diretoria pode gravar a proposta no cadastro de produtos."}, status_code=403)
    P = _vigente()["dados"]
    c = await request.json()
    try:
        r = compras.aplicar(P, c.get("cab") or {}, c.get("escolhas") or [], c.get("autor") or "")
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)
    return {**r, "lista": banco.listar_propostas_fornecedor()}


@app.get("/api/compras")
def api_compras_lista():
    return banco.listar_propostas_fornecedor()


@app.get("/api/skus/{codigo}/historico")
def api_sku_hist(codigo: str):
    return banco.historico_margens_sku(codigo)


@app.post("/api/skus/{codigo}/margens")
async def api_sku_margens(codigo: str, request: Request):
    """Grava as margens do SKU. Permissão: perfil Diretoria e, se o servidor tiver senha configurada, a senha."""
    corpo = await request.json()
    if corpo.get("perfil") != "diretoria":
        return JSONResponse({"erro": "Só o perfil Diretoria pode alterar margens por SKU."}, status_code=403)
    if SENHA_MARGENS and corpo.get("senha") != SENHA_MARGENS:
        return JSONResponse({"erro": "Senha de alteração de margens incorreta."}, status_code=403)
    autor = (corpo.get("autor") or "").strip()
    if not autor:
        return JSONResponse({"erro": "Escreva seu nome antes de salvar, para o histórico mostrar quem alterou."}, status_code=400)
    prod = next((p for p in banco.listar_produtos() if p["codigo"] == codigo), None)
    if not prod:
        return JSONResponse({"erro": "SKU não encontrado."}, status_code=404)
    destinos = corpo.get("aplicar_em") or [codigo]
    try:
        linhas = skus.validar(corpo.get("linhas"), _vigente()["dados"], prod.get("canal", "importado"))
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)
    validos = {p["codigo"] for p in banco.listar_produtos()}
    for cod in destinos:
        if cod in validos:
            banco.salvar_margens_sku(cod, linhas, autor, corpo.get("nota") or ("copiado do SKU " + codigo if cod != codigo else ""))
    return {"ok": True, "gravados": [c for c in destinos if c in validos], "produtos": skus.listar()}


@app.post("/api/compor")
async def api_compor(request: Request):
    corpo = await request.json()
    venda = corpo.get("venda") or {}
    item = corpo.get("item") or {}
    if item.get("codigo") and "margem_sku" not in venda:
        venda["margem_sku"] = skus.margem_para(item["codigo"], venda.get("cliente"))
    P = _ptax(completar(corpo.get("dados") or _vigente()["dados"]))
    try:
        return motor.compor(P, corpo["item"], corpo["venda"])
    except (ValueError, KeyError) as e:
        return JSONResponse({"erro": str(e)}, status_code=422)


# ---------------- Clientes (CNPJ) e tabela de preços ----------------
def _ctx_cli(P):
    return {"tipos": [c for c in P["clientes"] if c["id"] in clientes.TIPOS_VALIDOS],
            "links": {"simples": clientes.LINK_SIMPLES, "cebas": clientes.LINK_CEBAS, "cnpj": clientes.LINK_CNPJ, "sef": clientes.LINK_SEF_MG}}


@app.post("/api/clientes/lista-cebas")
async def api_lista_cebas(request: Request):
    _vigente()
    bruto = await request.body()
    try:
        from urllib.parse import unquote
        return clientes.aplicar_lista_cebas(bruto, unquote(request.headers.get("x-autor", "")))
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)


@app.post("/api/clientes/relacao-sef")
async def api_relacao_sef(request: Request):
    _vigente()
    bruto = await request.body()
    try:
        from urllib.parse import unquote
        return clientes.aplicar_relacao_sef(bruto, unquote(request.headers.get("x-autor", "")))
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)


@app.get("/clientes", response_class=HTMLResponse)
def tela_clientes(request: Request):
    v = _vigente()
    return tpl.TemplateResponse(request, "clientes.html", {"pagina": "clientes", "v": v, "P": v["dados"], "est": clientes.estatisticas(), "alerta_cebas": clientes.alerta_lista_cebas(),
                                                          "textos": ajuda.CAMPOS, "validar": set(), **_ctx_cli(v["dados"])})


@app.get("/api/clientes")
def api_clientes(q: str = "", filtro: str = "", limite: int = 50):
    _vigente()
    lista, total = clientes.listar(q, 100000)
    f = {
        "orgao": lambda c: c["orgao_publico"] in ("provavel", "sim"),
        "conferir": lambda c: c["orgao_publico"] == "conferir",
        "redutor": lambda c: c["redutor_gov"],
        "cebas": lambda c: c["cebas_provavel"] and not c["cebas"] and not c.get("cebas_conferido"),
        "cebas_ok": lambda c: c["cebas"],
        "simples": lambda c: c["simples"] in clientes.SIMPLES_TODOS + ("provavel",),
        "isento": lambda c: c["isento_icms"],
        "sem_tipo": lambda c: not c["tipo_cliente"],
        "compraram": lambda c: (c["compras_2026"] or 0) > 0,
    }.get(filtro)
    if f:
        lista = [c for c in lista if f(c)]
    return {"total": len(lista), "itens": lista[:max(1, min(limite, 500))]}


@app.get("/api/clientes/{cnpj}")
def api_cliente(cnpj: str):
    _vigente()
    c = clientes.obter(cnpj)
    if not c:
        return JSONResponse({"erro": "CNPJ não cadastrado."}, status_code=404)
    return c


@app.post("/api/clientes")
async def api_cliente_novo(request: Request):
    _vigente()
    d = await request.json()
    try:
        return clientes.cadastrar(d, d.get("autor", ""))
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)


@app.post("/api/clientes/{cnpj}")
async def api_cliente_salvar(cnpj: str, request: Request):
    _vigente()
    d = await request.json()
    try:
        return clientes.salvar(cnpj, d, d.get("autor", ""), d.get("nota", ""))
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)


@app.get("/api/clientes/{cnpj}/consulta-online")
def api_cliente_consulta(cnpj: str):
    try:
        return clientes.consultar_online(cnpj)
    except Exception:
        return JSONResponse({"erro": "Não foi possível consultar agora (sem internet no servidor ou serviço fora do ar). Use os botões de conferência nos sites oficiais."}, status_code=502)


def _item_do_produto(p):
    return propostas.item_do_produto(p)


PERFIL_DO_TIPO = {"rev_var": "pj_rev", "rev_atac": "pj_rev", "licitacao": "orgao", "pf": "pf"}


@app.get("/tabela-precos", response_class=HTMLResponse)
def tela_tabela(request: Request):
    v = _vigente()
    P = v["dados"]
    linhas = sorted({p.get("grupo") or "" for p in skus.listar()} - {""})
    return tpl.TemplateResponse(request, "tabela_precos.html", {"pagina": "tabela", "v": v, "P": P, "linhas": linhas, "ufs": [u["uf"] for u in P["ufs"]],
                                                               "textos": ajuda.CAMPOS, "validar": set(), **_ctx_cli(P)})


@app.post("/api/tabela")
async def api_tabela(request: Request):
    v = _vigente()
    P = v["dados"]
    c = await request.json()
    modo = c.get("modo") or "tipo"
    cli, avisos = None, []
    if modo == "cnpj":
        cli = clientes.obter(c.get("cnpj") or "")
        if not cli:
            return JSONResponse({"erro": "Escolha um CNPJ cadastrado (ou cadastre um novo)."}, status_code=400)
        venda, avisos = clientes.venda_do_cliente(cli, P)
    elif modo == "pf":
        venda = {"uf": c.get("uf") or "MG", "perfil": "pf", "cliente": "pf"}
    else:
        tipo = c.get("tipo") or "hospital"
        perfil = c.get("perfil") or PERFIL_DO_TIPO.get(tipo, "pj_cf")
        if perfil == "pj_exon" and (c.get("uf") or "MG") != "MG":
            perfil = "pj_cf"
        venda = {"uf": c.get("uf") or "MG", "perfil": perfil, "cliente": tipo}
    venda["vendedor"] = c.get("vendedor") or None
    venda["capag"] = c.get("capag") or "A"
    tipos = clientes.tipo_por_cnpj()
    med_tipo, med_cli = clientes.medias(tipos, cli["cnpj"] if cli else None)
    margens = banco.margens_sku()
    q = (c.get("q") or "").strip().upper()
    out = []
    for p in skus.listar():
        if p.get("obsoleto"):  # item obsoleto/inativo (Cilmara 11/12): fora da tabela e das propostas
            continue
        if c.get("canal") and p["canal"] != c["canal"]:
            continue
        if c.get("linha") and (p.get("grupo") or "") != c["linha"]:
            continue
        if q and q not in " ".join(str(p.get(k) or "") for k in ("codigo", "descricao", "anvisa", "codigo_fornecedor", "grupo")).upper():
            continue
        if c.get("so_vendidos") and p["codigo"] not in med_tipo:
            continue
        m = med_tipo.get(p["codigo"], {}).get(venda["cliente"])
        lin = {"codigo": p["codigo"], "sem_sku": bool(p.get("sem_sku")), "descricao": p["descricao"], "grupo": p.get("grupo"), "canal": p["canal"],
               "anvisa": p.get("anvisa"), "codigo_fornecedor": p.get("codigo_fornecedor") if p.get("canal") == "nacional" else None, "un": p.get("un"), "media_2026": m, "media_cliente": med_cli.get(p["codigo"]) if cli else None}
        if p.get("sem_custo"):
            lin["erro"] = "sem custo"
        else:
            try:
                d = motor.compor(P, _item_do_produto(p), {**venda, "margem_sku": (margens.get(p["codigo"]) or {}).get(venda["cliente"])})
                t = d["tabela"]
                lin.update(preco=t["preco_tabela"], cbs_pct=d["cbs_pct"], cbs=d["cbs_rs"], base_cbs=d["base_cbs"], st=d["st_venda"],
                           total=d["total_nota"], minimo=t["preco_minimo"],
                           icms=d["icms_destacado_pct"], difal=d["difal_pct"], regra=d["regra_icms"], mc=t["mc_padrao"], origem_mc=t["origem"],
                           exon=d["exonerado"])
            except (ValueError, KeyError) as e:
                lin["erro"] = str(e)
        out.append(lin)
    uf = venda["uf"]
    ctx = {"venda": {k: venda.get(k) for k in ("uf", "perfil", "cliente", "ajustes_perfil", "capag", "vendedor")}, "avisos": avisos,
           "perfil_nome": next((x["nome"] for x in P["perfis"] if x["id"] == venda["perfil"]), venda["perfil"]),
           "tipo_nome": next((x["nome"] for x in P["clientes"] if x["id"] == venda["cliente"]), venda["cliente"]),
           "frete_pct": motor.frete_pct(P, uf), "pedido_minimo": propostas.pedido_minimo(P, uf, venda.get("cliente")),
           "cliente": clientes.resumo(cli) if cli else None}
    if cli:
        ctx["cliente"]["simples_info"] = clientes.texto_regime(cli.get("simples"))
    return {"contexto": ctx, "linhas": out}


# ---------------- Propostas de venda ----------------
@app.get("/propostas", response_class=HTMLResponse)
def tela_propostas(request: Request):
    v = _vigente()
    P = v["dados"]
    return tpl.TemplateResponse(request, "propostas.html", {"pagina": "propostas", "v": v, "P": P, "ufs": [u["uf"] for u in P["ufs"]],
                                                           "tipos_proposta": propostas.TIPOS, "condicoes": propostas.CONDICOES_PADRAO,
                                                           "cond_distribuidor": propostas.CONDICOES_DISTRIBUIDOR,
                                                           "empresa": propostas.empresa(), "textos": ajuda.CAMPOS, "validar": set(),
                                                           "vendedores": propostas.lista_vendedores(P), **_ctx_cli(P)})


@app.post("/api/propostas/calcular")
async def api_proposta_calcular(request: Request):
    P = _vigente()["dados"]
    try:
        return propostas.calcular(P, await request.json())
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)


@app.get("/api/propostas")
def api_propostas(q: str = ""):
    _vigente()
    return banco.listar_propostas(q=q)


@app.get("/api/propostas/{pid}")
def api_proposta(pid: int):
    _vigente()
    d = banco.obter_proposta(pid)
    if not d:
        return JSONResponse({"erro": "Proposta não encontrada."}, status_code=404)
    return d


@app.post("/api/propostas")
async def api_proposta_salvar(request: Request):
    P = _vigente()["dados"]
    c = await request.json()
    try:
        pid, numero = propostas.salvar(P, c.get("proposta") or {}, c.get("autor") or "", acesso.perfil_do_cookie(request.cookies.get(acesso.COOKIE)))
    except ValueError as e:
        return JSONResponse({"erro": str(e)}, status_code=400)
    return {"id": pid, "numero": numero, "lista": banco.listar_propostas()}


@app.post("/api/empresa-proposta")
async def api_empresa(request: Request):
    _vigente()
    return propostas.salvar_empresa(await request.json())


@app.get("/propostas/{pid}/imprimir", response_class=HTMLResponse)
def tela_proposta_imprimir(request: Request, pid: int):
    P = _vigente()["dados"]
    d = banco.obter_proposta(pid)
    if not d:
        raise HTTPException(404, "Proposta não encontrada")
    r = d.get("calculo") or propostas.calcular(P, d)
    if r.get("bloqueio") or any(l.get("abaixo_minimo") for l in r.get("linhas", [])):
        motivos = [f"Item {i + 1} (SKU {l['codigo']}): {l.get('motivo_bloqueio') or 'preço abaixo do mínimo.'}" for i, l in enumerate(r["linhas"]) if l.get("abaixo_minimo")]
        return HTMLResponse('<!doctype html><meta charset="utf-8"><title>Proposta bloqueada</title><body style="font-family:Arial;max-width:760px;margin:40px auto;color:#222">'
                            f'<h2 style="color:#ED3237">Proposta {d.get("numero")} bloqueada para impressão</h2>'
                            '<p>Há item com preço abaixo do mínimo. Corrija o preço na tela Propostas de venda e salve de novo.</p><ul>'
                            + "".join(f"<li>{m}</li>" for m in motivos) + '</ul><p><a href="/propostas">Voltar para Propostas de venda</a></p></body>', status_code=409)
    # propostas salvas antes da regra do distribuidor: refaz o frete e o pedido mínimo pelo tipo de cliente gravado
    v = r.get("venda") or {}
    r["pedido_minimo"] = propostas.pedido_minimo(P, v.get("uf") or "MG", v.get("cliente"))
    r["frete"] = propostas.frete_da_proposta(P, v, (r.get("totais") or {}).get("preco") or 0.0, r["pedido_minimo"])
    return tpl.TemplateResponse(request, "proposta_imprimir.html", {"d": d, "r": r, "empresa": propostas.empresa(),
                                                                    "ass": propostas.assinatura(P, d, propostas.empresa()),
                                                                    "tipos": propostas.TIPOS, "validade_ate": propostas.validade_ate(d)})
