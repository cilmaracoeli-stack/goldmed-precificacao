"""Aplicação web interna (rodar no servidor da GoldMed; não publicar na internet)."""
import os
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import banco, motor
from .padroes import VALIDAR, padroes

AQUI = os.path.dirname(__file__)
app = FastAPI(title="GoldMed · Precificação Lucro Real com CBS")
app.mount("/static", StaticFiles(directory=os.path.join(AQUI, "static")), name="static")
tpl = Jinja2Templates(directory=os.path.join(AQUI, "templates"))


def _vigente():
    v = banco.atual()
    if v is None:
        banco.salvar(padroes(), "sistema", "Parâmetros iniciais (padrões informados em dez/2026)")
        v = banco.atual()
    return v


@app.get("/")
def inicio():
    return RedirectResponse("/parametros")


@app.get("/parametros", response_class=HTMLResponse)
def tela_parametros(request: Request):
    v = _vigente()
    return tpl.TemplateResponse(request, "parametros.html", {
        "v": v, "P": v["dados"], "padroes": padroes(), "validar": VALIDAR,
        "historico": banco.historico(), "enquadramentos": motor.ENQUADRAMENTOS,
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
    P = corpo.get("dados") or _vigente()["dados"]
    try:
        return motor.compor(P, corpo["item"], corpo["venda"])
    except (ValueError, KeyError) as e:
        return JSONResponse({"erro": str(e)}, status_code=422)
