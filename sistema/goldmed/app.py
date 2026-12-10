"""Aplicação web interna (rodar no servidor da GoldMed; não publicar na internet)."""
import os
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import ajuda, banco, motor
from .padroes import VALIDAR, completar, padroes

AQUI = os.path.dirname(__file__)
app = FastAPI(title="GoldMed · Precificação Lucro Real com CBS")
app.mount("/static", StaticFiles(directory=os.path.join(AQUI, "static")), name="static")
tpl = Jinja2Templates(directory=os.path.join(AQUI, "templates"))


def _vigente():
    v = banco.atual()
    if v is None:
        banco.salvar(padroes(), "sistema", "Parâmetros iniciais (padrões informados em dez/2026)")
        v = banco.atual()
    completar(v["dados"])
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
    "federais.cbs": "Alíquota da CBS 2027 (11,35% em uso × 10,4% do Senado)",
    "federais.redutor_compras_gov": "Redutor de compras governamentais 2027",
    "anexos": "Reduções da CBS por anexo da LC 214 (Anexo IV: 60%, e zero para órgão público e CEBAS)",
    "federais.cbs_na_base_icms": "CBS na base do ICMS e do DIFAL",
    "federais.irpj": "IRPJ 1,2% sobre a receita no Lucro Real",
    "federais.csll": "CSLL 1,0% sobre a receita no Lucro Real",
    "icms.mva_padrao_mg": "MVA padrão de 65,83% (MVA por NCM)",
}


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
        "pagina": "inicio", "v": v, "P": P, "cenarios": cenarios, "historico": hist,
        "pendencias": [ROTULOS_VALIDAR[k] for k in sorted(VALIDAR) if k in ROTULOS_VALIDAR],
        "n_versoes": len(banco.historico(1000)),
    })


@app.get("/parametros", response_class=HTMLResponse)
def tela_parametros(request: Request):
    v = _vigente()
    return tpl.TemplateResponse(request, "parametros.html", {
        "pagina": "parametros", "v": v, "P": v["dados"], "padroes": padroes(), "validar": VALIDAR,
        "historico": banco.historico(), 
        "textos": ajuda.CAMPOS, "abas_ajuda": ajuda.ABAS, "colunas": ajuda.COLUNAS,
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


@app.post("/api/compor")
async def api_compor(request: Request):
    corpo = await request.json()
    P = completar(corpo.get("dados") or _vigente()["dados"])
    try:
        return motor.compor(P, corpo["item"], corpo["venda"])
    except (ValueError, KeyError) as e:
        return JSONResponse({"erro": str(e)}, status_code=422)
