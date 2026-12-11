"""Aplicação web interna (rodar no servidor da GoldMed; não publicar na internet)."""
import os
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from datetime import date

from . import ajuda, banco, cambio, fornecedores, motor, skus
from .padroes import VALIDAR, completar, padroes

AQUI = os.path.dirname(__file__)
app = FastAPI(title="GoldMed · Precificação Lucro Real com CBS")
app.mount("/static", StaticFiles(directory=os.path.join(AQUI, "static")), name="static")
tpl = Jinja2Templates(directory=os.path.join(AQUI, "templates"))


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
        "n_versoes": len(banco.historico(1000)),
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
