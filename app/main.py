"""Aplicação web (camada de interface). Regras de negócio: app/domain. Persistência: app/models + app/db."""
from __future__ import annotations

import os
import secrets
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from . import models as m
from .auth import PAPEIS, conferir_senha, hash_senha, pode
from .cadastros import (CAMPOS_REGRA, CANAIS, ENTIDADES, NATUREZAS_OPCOES, STATUS_REGRA_OPCOES, UFS, Campo,
                        converter)
from .db import SessionLocal, get_db, init_db
from .domain.pricing import METODOS, STATUS_LABEL
from .domain.rules import STATUS_REGRA
from .services import exportar
from .services import importar as imp
from .services import simulacao as sim
from .services.auditoria import registrar, snapshot

BASE = Path(__file__).parent
AVISO = ("Simulação sujeita à validação de profissionais tributários e contábeis. "
         "Não constitui parecer jurídico ou fiscal.")

@asynccontextmanager
async def _ciclo(_app):
    init_db()
    if os.environ.get("CARREGAR_DEMO", "1") == "1":
        from .services.seed import seed
        with SessionLocal() as db:
            seed(db)
    with SessionLocal() as db:  # bancos já existentes recebem as premissas da tabela v10 uma única vez
        from .services import premissas_frete, premissas_v10
        if db.scalar(select(m.Empresa.id)) is not None:
            premissas_v10.aplicar(db)
            premissas_frete.aplicar(db)
    yield


app = FastAPI(title="Formação de preços – simulador tributário", lifespan=_ciclo)
app.add_middleware(SessionMiddleware, secret_key=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
                   same_site="strict", https_only=os.environ.get("HTTPS_ONLY") == "1", max_age=8 * 3600)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


# ---------------------------------------------------------------- formatação
def brl(v) -> str:
    if v in (None, ""):
        return "—"
    v = Decimal(str(v))
    s = f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'-' if v < 0 else ''}R$ {s}"


def pct(v, casas=2) -> str:
    if v in (None, ""):
        return "—"
    return f"{Decimal(str(v)):.{casas}f}".replace(".", ",") + "%"


def num(v) -> str:
    if v in (None, ""):
        return ""
    d = Decimal(str(v)).normalize()
    return format(d, "f").replace(".", ",")


def data_br(v) -> str:
    if not v:
        return "—"
    if isinstance(v, str):
        try:
            v = date.fromisoformat(v[:10])
        except ValueError:
            return v
    return v.strftime("%d/%m/%Y")


templates.env.filters.update(brl=brl, pct=pct, num=num, data=data_br)
templates.env.globals.update(AVISO=AVISO, STATUS_REGRA=STATUS_REGRA, STATUS_LABEL=STATUS_LABEL, CANAIS=CANAIS,
                             PAPEIS=PAPEIS, pode=pode, METODOS=METODOS)


# ---------------------------------------------------------------- autenticação
class Redirecionar(Exception):
    def __init__(self, url):
        self.url = url


@app.exception_handler(Redirecionar)
def _redir(request, exc: Redirecionar):
    return RedirectResponse(exc.url, status_code=303)


def usuario_atual(request: Request, db: Session = Depends(get_db)) -> m.Usuario:
    uid = request.session.get("uid")
    u = db.get(m.Usuario, uid) if uid else None
    if not u or not u.ativo:
        raise Redirecionar("/login")
    return u


def exigir(u: m.Usuario, area: str):
    if not pode(u.papel, area):
        raise HTTPException(403, "Seu perfil não tem permissão para esta ação.")


def render(request, nome, u=None, **ctx):
    ctx.update(request=request, usuario=u, flash=request.session.pop("flash", None))
    return templates.TemplateResponse(request, nome, ctx)


def flash(request, msg):
    request.session["flash"] = msg


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return render(request, "login.html")


@app.post("/login")
async def login(request: Request, db: Session = Depends(get_db)):
    f = await request.form()
    u = db.scalar(select(m.Usuario).where(m.Usuario.login == f.get("login", "")))
    if not u or not u.ativo or not conferir_senha(f.get("senha", ""), u.senha_hash):
        return render(request, "login.html", erro="Login ou senha inválidos.")
    request.session.clear()
    request.session["uid"] = u.id
    return RedirectResponse("/", status_code=303)


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


# ---------------------------------------------------------------- painel
def pendencias_legais(db: Session, hoje: Optional[date] = None) -> list[dict]:
    hoje = hoje or date.today()
    itens = []
    for r in db.scalars(select(m.RegraTributaria).where(m.RegraTributaria.ativa.is_(True))).all():
        motivo = []
        if r.status in ("rascunho", "pendente"):
            motivo.append(STATUS_REGRA[r.status])
        if r.status not in ("revogado",) and r.vigencia_fim and r.vigencia_fim < hoje:
            motivo.append("Expirada")
        elif r.vigencia_fim and r.vigencia_fim < hoje + timedelta(days=90):
            motivo.append("Vigência termina em até 90 dias")
        if not r.fonte_id:
            motivo.append("Sem fonte legal")
        elif r.fonte and (not r.fonte.data_consulta or r.fonte.data_consulta < hoje - timedelta(days=180)):
            motivo.append("Fonte sem consulta recente (180 dias)")
        if r.exemplo:
            motivo.append("Dado de exemplo")
        if motivo:
            itens.append({"regra": r, "motivos": motivo})
    return itens


@app.get("/", response_class=HTMLResponse)
def painel(request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    por_status = dict(db.execute(select(m.RegraTributaria.status, func.count()).where(
        m.RegraTributaria.ativa.is_(True)).group_by(m.RegraTributaria.status)).all())
    recentes = db.scalars(select(m.Simulacao).order_by(m.Simulacao.id.desc()).limit(10)).all()
    # Última simulação por produto/segmento/UF com margem abaixo do mínimo ou negativa
    abaixo, vistos = [], set()
    for s in db.scalars(select(m.Simulacao).order_by(m.Simulacao.id.desc()).limit(500)).all():
        chave = (s.produto_id, s.segmento, s.uf_destino, s.cenario_id)
        if chave in vistos:
            continue
        vistos.add(chave)
        msgs = [p["mensagem"] for p in s.resultado.get("pendencias", [])
                if "abaixo da mínima" in p["mensagem"] or "negativa" in p["mensagem"]]
        comp = s.resultado.get("comparacao_preco_atual") or {}
        if comp.get("abaixo_do_objetivo"):
            msgs.append("Preço atual abaixo do preço simulado")
        if msgs:
            abaixo.append({"sim": s, "msgs": msgs})
    hoje = date.today()
    contratos = db.scalars(select(m.Contrato).where(m.Contrato.vigencia_fim.is_not(None),
                                                    m.Contrato.vigencia_fim <= hoje + timedelta(days=90),
                                                    m.Contrato.vigencia_fim >= hoje)).all()
    return render(request, "painel.html", u, por_status=por_status, recentes=recentes, abaixo=abaixo[:20],
                  pend=pendencias_legais(db)[:15], total_pend=len(pendencias_legais(db)), contratos=contratos,
                  n_produtos=db.scalar(select(func.count()).select_from(m.Produto)),
                  n_sims=db.scalar(select(func.count()).select_from(m.Simulacao)))


# ---------------------------------------------------------------- cadastros genéricos
def _opcoes(db, campos):
    return {c.nome: c.opcoes(db) for c in campos if c.opcoes}


def _rotulo_opcao(opcoes, campo, valor):
    for v, r in opcoes.get(campo.nome, []):
        if str(v) == str(valor):
            return r
    return valor


def _linhas(db, ent, objs):
    ops = _opcoes(db, ent.colunas)
    linhas = []
    for o in objs:
        ln = {"id": o.id}
        for c in ent.colunas:
            v = getattr(o, c.nome)
            ln[c.nome] = _rotulo_opcao(ops, c, v) if c.opcoes else v
        linhas.append(ln)
    return linhas


@app.get("/c/{chave}", response_class=HTMLResponse)
def lista(chave: str, request: Request, q: str = "", formato: str = "", db: Session = Depends(get_db),
          u=Depends(usuario_atual)):
    ent = ENTIDADES.get(chave) or _404()
    objs = db.scalars(select(ent.model).order_by(getattr(ent.model, ent.ordem))).all()
    linhas = _linhas(db, ent, objs)
    if q:
        ql = q.lower()
        linhas = [ln for ln in linhas if any(ql in str(v).lower() for v in ln.values() if v is not None)]
    cols = [(c.nome, c.rotulo) for c in ent.colunas]
    if formato == "csv":
        return Response(exportar.csv_bytes([("id", "ID")] + cols, linhas), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{chave}.csv"'})
    if formato == "xlsx":
        return _xlsx(chave, {ent.titulo: ([("id", "ID")] + cols, linhas)})
    return render(request, "lista.html", u, ent=ent, linhas=linhas, q=q)


def _404():
    raise HTTPException(404, "Não encontrado")


def _xlsx(nome, abas):
    return Response(exportar.xlsx_bytes(abas, AVISO),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nome}.xlsx"'})


@app.get("/c/{chave}/novo", response_class=HTMLResponse)
def novo_form(chave: str, request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    ent = ENTIDADES.get(chave) or _404()
    exigir(u, ent.area)
    valores = dict(request.query_params)
    return render(request, "form.html", u, ent=ent, campos=ent.campos, valores=valores, opcoes=_opcoes(db, ent.campos),
                  acao=f"/c/{chave}/novo", titulo=f"Novo – {ent.titulo}")


def _aplicar(obj, campos: list[Campo], form) -> list[str]:
    erros = []
    for c in campos:
        if c.tipo == "password":
            continue
        try:
            setattr(obj, c.nome, converter(c, form.get(c.nome)))
        except ValueError as e:
            erros.append(str(e))
    return erros


def _salvar_usuario(obj, form, novo: bool) -> list[str]:
    senha = form.get("senha", "")
    if senha:
        if len(senha) < 8:
            return ["A senha deve ter pelo menos 8 caracteres."]
        obj.senha_hash = hash_senha(senha)
    elif novo:
        return ["Informe a senha."]
    return []


@app.post("/c/{chave}/novo")
async def novo(chave: str, request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    ent = ENTIDADES.get(chave) or _404()
    exigir(u, ent.area)
    form = await request.form()
    obj = ent.model()
    erros = _aplicar(obj, ent.campos, form)
    if chave == "usuarios":
        erros += _salvar_usuario(obj, form, True)
    if not erros:
        db.add(obj)
        try:
            db.flush()
        except Exception as e:  # violação de unicidade etc.
            db.rollback()
            erros.append(f"Não foi possível salvar: {e.__class__.__name__}. Verifique campos únicos (ex.: código).")
    if erros:
        return render(request, "form.html", u, ent=ent, campos=ent.campos, valores=dict(form), erros=erros,
                      opcoes=_opcoes(db, ent.campos), acao=f"/c/{chave}/novo", titulo=f"Novo – {ent.titulo}")
    depois = snapshot(obj)
    depois.pop("senha_hash", None)
    registrar(db, u.login, chave, obj.id, "criar", None, depois)
    db.commit()
    flash(request, "Registro criado.")
    return RedirectResponse(f"/c/{chave}", status_code=303)


@app.get("/c/{chave}/{oid}", response_class=HTMLResponse)
def editar_form(chave: str, oid: int, request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    ent = ENTIDADES.get(chave) or _404()
    obj = db.get(ent.model, oid) or _404()
    valores = {c.nome: getattr(obj, c.nome, "") for c in ent.campos if c.tipo != "password"}
    extra = {}
    if chave == "produtos":
        extra["custos"] = obj.custos
    historico = db.scalars(select(m.Auditoria).where(m.Auditoria.entidade == chave, m.Auditoria.entidade_id == oid)
                           .order_by(m.Auditoria.id.desc())).all()
    return render(request, "form.html", u, ent=ent, campos=ent.campos, valores=valores, opcoes=_opcoes(db, ent.campos),
                  acao=f"/c/{chave}/{oid}", titulo=f"{ent.titulo} #{oid}", obj=obj, historico=historico,
                  somente_leitura=not pode(u.papel, ent.area), **extra)


@app.post("/c/{chave}/{oid}")
async def editar(chave: str, oid: int, request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    ent = ENTIDADES.get(chave) or _404()
    exigir(u, ent.area)
    obj = db.get(ent.model, oid) or _404()
    antes = snapshot(obj)
    form = await request.form()
    erros = _aplicar(obj, ent.campos, form)
    if chave == "usuarios":
        erros += _salvar_usuario(obj, form, False)
    if erros:
        db.rollback()
        return render(request, "form.html", u, ent=ent, campos=ent.campos, valores=dict(form), erros=erros,
                      opcoes=_opcoes(db, ent.campos), acao=f"/c/{chave}/{oid}", titulo=f"{ent.titulo} #{oid}", obj=obj)
    depois = snapshot(obj)
    for d in (antes, depois):
        d.pop("senha_hash", None)
    registrar(db, u.login, chave, oid, "alterar", antes, depois)
    db.commit()
    flash(request, "Alterações salvas.")
    return RedirectResponse(f"/c/{chave}/{oid}", status_code=303)


@app.post("/c/{chave}/{oid}/excluir")
def excluir(chave: str, oid: int, request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    ent = ENTIDADES.get(chave) or _404()
    exigir(u, ent.area)
    if not ent.excluir:
        raise HTTPException(400, "Este cadastro não pode ser excluído; desative-o.")
    obj = db.get(ent.model, oid) or _404()
    antes = snapshot(obj)
    try:
        db.delete(obj)
        db.flush()
    except Exception:
        db.rollback()
        flash(request, "Não foi possível excluir: o registro está em uso (ex.: em simulações ou custos).")
        return RedirectResponse(f"/c/{chave}/{oid}", status_code=303)
    registrar(db, u.login, chave, oid, "excluir", antes, None)
    db.commit()
    flash(request, "Registro excluído.")
    return RedirectResponse(f"/c/{chave}", status_code=303)


# ---------------------------------------------------------------- regras tributárias (versionadas)
@app.get("/regras", response_class=HTMLResponse)
def regras(request: Request, tributo: str = "", esfera: str = "", jurisdicao: str = "", status: str = "",
           todas: str = "", formato: str = "", db: Session = Depends(get_db), u=Depends(usuario_atual)):
    st = select(m.RegraTributaria).order_by(m.RegraTributaria.tributo, m.RegraTributaria.chave,
                                             m.RegraTributaria.versao.desc())
    if not todas:
        st = st.where(m.RegraTributaria.ativa.is_(True))
    if tributo:
        st = st.where(m.RegraTributaria.tributo == tributo)
    if esfera:
        st = st.where(m.RegraTributaria.esfera == esfera)
    if jurisdicao:
        st = st.where(m.RegraTributaria.jurisdicao == jurisdicao)
    if status:
        st = st.where(m.RegraTributaria.status == status)
    itens = db.scalars(st).all()
    if formato in ("csv", "xlsx"):
        cols, linhas = _regras_export(itens)
        if formato == "csv":
            return Response(exportar.csv_bytes(cols, linhas), media_type="text/csv",
                            headers={"Content-Disposition": 'attachment; filename="regras.csv"'})
        return _xlsx("regras", {"Regras": (cols, linhas)})
    tributos = db.scalars(select(m.Tributo.codigo).order_by(m.Tributo.codigo)).all()
    return render(request, "regras.html", u, itens=itens, tributos=tributos, f=dict(request.query_params),
                  hoje=date.today())


def _regras_export(itens):
    cols = [("id", "ID"), ("chave", "Chave"), ("versao", "Versão"), ("ativa", "Ativa"), ("descricao", "Descrição"),
            ("tributo", "Tributo"), ("esfera", "Esfera"), ("jurisdicao", "Jurisdição"), ("tipo", "Tipo"),
            ("forma", "Forma"), ("efeito", "Efeito"), ("aliquota", "Alíquota %"), ("carga_efetiva", "Carga efetiva %"),
            ("reducao_base", "Redução base %"), ("filtros", "Filtros"), ("vigencia_inicio", "Início"),
            ("vigencia_fim", "Fim"), ("status", "Status"), ("responsavel", "Responsável"),
            ("validado_por", "Validado por"), ("validado_em", "Validado em"), ("fonte", "Fonte"),
            ("dispositivo", "Dispositivo"), ("link", "Link"), ("data_consulta", "Data consulta"), ("exemplo", "Exemplo")]
    linhas = []
    for r in itens:
        filtros = "; ".join(f"{k}={getattr(r, k)}" for k in ("regime", "uf_origem", "uf_destino", "municipio",
                                                              "operacao", "natureza", "perfis", "adquirente",
                                                              "ncm_prefixos", "cest_prefixos", "classe_reforma",
                                                              "origem_produto", "canal", "regime_especial")
                            if getattr(r, k))
        ln = {c: getattr(r, c, None) for c, _ in cols if hasattr(r, c)}
        ln.update(filtros=filtros, fonte=r.fonte.titulo if r.fonte else "", link=r.fonte.link if r.fonte else "",
                  data_consulta=r.fonte.data_consulta if r.fonte else None, status=STATUS_REGRA.get(r.status, r.status))
        for k, v in ln.items():
            if isinstance(v, (date, datetime)):
                ln[k] = v.isoformat()
        linhas.append(ln)
    return cols, linhas


@app.get("/regras/nova", response_class=HTMLResponse)
def regra_nova_form(request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    exigir(u, "regras")
    valores = {"tipo": "venda", "forma": "por_dentro", "efeito": "onera", "natureza": "venda", "prioridade": 0}
    valores.update(request.query_params)
    return render(request, "form.html", u, ent=None, campos=CAMPOS_REGRA, valores=valores,
                  opcoes=_opcoes(db, CAMPOS_REGRA), acao="/regras/nova", titulo="Nova regra tributária",
                  ajuda_regra=True)


def _validar_regra(r: m.RegraTributaria) -> list[str]:
    erros = []
    if r.vigencia_fim and r.vigencia_fim < r.vigencia_inicio:
        erros.append("A vigência final é anterior à inicial.")
    if r.aliquota is not None and (r.aliquota < 0 or (r.tipo == "credito" and r.aliquota > 100)):
        erros.append("Alíquota inválida (crédito deve estar entre 0 e 100% do valor pago).")
    if r.carga_efetiva is not None and r.aliquota is not None and r.carga_efetiva > r.aliquota:
        erros.append("A carga efetiva não pode ser maior que a alíquota destacada.")
    if r.forma == "st" and not r.mva:
        erros.append("Regra de ST requer MVA.")
    return erros


@app.post("/regras/nova")
async def regra_nova(request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    exigir(u, "regras")
    form = await request.form()
    r = m.RegraTributaria(versao=1, ativa=True, status="rascunho", criado_por=u.login)
    erros = _aplicar(r, CAMPOS_REGRA, form)
    if not erros:
        r.tributo = r.tributo.upper()
        erros = _validar_regra(r)
    if erros:
        return render(request, "form.html", u, ent=None, campos=CAMPOS_REGRA, valores=dict(form), erros=erros,
                      opcoes=_opcoes(db, CAMPOS_REGRA), acao="/regras/nova", titulo="Nova regra tributária",
                      ajuda_regra=True)
    r.chave = (form.get("chave") or f"{r.tributo}-{r.jurisdicao}-{secrets.token_hex(3)}").upper()
    db.add(r)
    db.flush()
    registrar(db, u.login, "regra", r.id, "criar", None, snapshot(r))
    db.commit()
    flash(request, "Regra criada como rascunho. Envie para validação quando estiver completa.")
    return RedirectResponse(f"/regras/{r.id}", status_code=303)


@app.get("/regras/{rid}", response_class=HTMLResponse)
def regra_detalhe(rid: int, request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    r = db.get(m.RegraTributaria, rid) or _404()
    versoes = db.scalars(select(m.RegraTributaria).where(m.RegraTributaria.chave == r.chave)
                         .order_by(m.RegraTributaria.versao.desc())).all()
    ids = [v.id for v in versoes]
    historico = db.scalars(select(m.Auditoria).where(m.Auditoria.entidade == "regra",
                                                     m.Auditoria.entidade_id.in_(ids)).order_by(m.Auditoria.id.desc())).all()
    usos = [s.id for s in db.scalars(select(m.Simulacao).order_by(m.Simulacao.id.desc()).limit(2000)).all()
            if any(x.get("id") in ids for x in s.premissas.get("regras", []))]
    return render(request, "regra.html", u, r=r, versoes=versoes, historico=historico, campos=CAMPOS_REGRA,
                  opcoes=_opcoes(db, CAMPOS_REGRA), hoje=date.today(), usos=usos)


@app.get("/regras/{rid}/editar", response_class=HTMLResponse)
def regra_editar_form(rid: int, request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    exigir(u, "regras")
    r = db.get(m.RegraTributaria, rid) or _404()
    valores = {c.nome: getattr(r, c.nome) for c in CAMPOS_REGRA}
    return render(request, "form.html", u, ent=None, campos=CAMPOS_REGRA, valores=valores,
                  opcoes=_opcoes(db, CAMPOS_REGRA), acao=f"/regras/{rid}/editar",
                  titulo=f"Nova versão da regra {r.chave} (atual v{r.versao})", ajuda_regra=True,
                  aviso_versao=True)


@app.post("/regras/{rid}/editar")
async def regra_editar(rid: int, request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    """Alterar uma regra cria nova versão em rascunho; a versão anterior é preservada (usada no histórico)."""
    exigir(u, "regras")
    antiga = db.get(m.RegraTributaria, rid) or _404()
    if not antiga.ativa:
        raise HTTPException(400, "Somente a versão ativa pode originar nova versão.")
    form = await request.form()
    nova = m.RegraTributaria(chave=antiga.chave, versao=antiga.versao + 1, ativa=True, status="rascunho",
                             criado_por=u.login)
    erros = _aplicar(nova, CAMPOS_REGRA, form)
    if not erros:
        nova.tributo = nova.tributo.upper()
        erros = _validar_regra(nova)
    if erros:
        return render(request, "form.html", u, ent=None, campos=CAMPOS_REGRA, valores=dict(form), erros=erros,
                      opcoes=_opcoes(db, CAMPOS_REGRA), acao=f"/regras/{rid}/editar",
                      titulo=f"Nova versão da regra {antiga.chave}", ajuda_regra=True)
    antiga.ativa = False
    db.add(nova)
    db.flush()
    registrar(db, u.login, "regra", nova.id, "nova_versao", snapshot(antiga), snapshot(nova))
    db.commit()
    flash(request, f"Versão {nova.versao} criada como rascunho. A versão {antiga.versao} foi preservada.")
    return RedirectResponse(f"/regras/{nova.id}", status_code=303)


@app.post("/regras/{rid}/status")
async def regra_status(rid: int, request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    r = db.get(m.RegraTributaria, rid) or _404()
    form = await request.form()
    novo = form.get("status")
    if novo not in STATUS_REGRA:
        raise HTTPException(400, "Status inválido.")
    if novo == "validado":
        exigir(u, "validar")
        if r.criado_por == u.login:
            flash(request, "Segregação de funções: quem criou a versão não pode validá-la.")
            return RedirectResponse(f"/regras/{rid}", status_code=303)
        if not r.fonte_id:
            flash(request, "Não é possível validar sem fonte legal vinculada.")
            return RedirectResponse(f"/regras/{rid}", status_code=303)
        if r.fonte and not r.fonte.data_consulta:
            flash(request, "Registre a data de consulta da fonte legal antes de validar.")
            return RedirectResponse(f"/regras/{rid}", status_code=303)
        r.validado_por, r.validado_em = u.login, datetime.now()
    else:
        exigir(u, "regras")
        if r.status == "validado":
            r.validado_por, r.validado_em = "", None
    antes = snapshot(r)
    r.status = novo
    registrar(db, u.login, "regra", r.id, f"status:{novo}", antes, snapshot(r))
    db.commit()
    flash(request, f"Status alterado para '{STATUS_REGRA[novo]}'.")
    return RedirectResponse(f"/regras/{rid}", status_code=303)


# ---------------------------------------------------------------- simulador
AJUSTES_FORM = [
    ("metodo", "Método", "select"), ("fator", "Fator multiplicador", "number"), ("alvo_pct", "Margem/markup alvo (%)", "number"),
    ("comissao_pct", "Comissão (%)", "number"), ("frete_pct", "Frete (%)", "number"),
    ("desconto_pct", "Desconto (%)", "number"), ("prazo_dias", "Prazo (dias)", "number"),
    ("taxa_mensal_pct", "Custo financeiro (% a.m.)", "number"), ("ajuste_custo_pct", "Ajuste de custo (%)", "number"),
    ("margem_minima_pct", "Margem mínima (%)", "number"),
]


def _dados_form_simulador(db):
    return dict(
        produtos=db.scalars(select(m.Produto).where(m.Produto.ativo.is_(True)).order_by(m.Produto.codigo)).all(),
        estabelecimentos=db.scalars(select(m.Estabelecimento)).all(),
        perfis=db.scalars(select(m.PerfilCliente).order_by(m.PerfilCliente.codigo)).all(),
        segmentos=db.scalars(select(m.Segmento)).all(),
        cenarios=db.scalars(select(m.Cenario).order_by(m.Cenario.data_referencia)).all(),
        capags=db.scalars(select(m.AjusteCapag).order_by(m.AjusteCapag.nota)).all(),
        tributos=db.scalars(select(m.Tributo).order_by(m.Tributo.codigo)).all(),
        ufs=UFS, naturezas=NATUREZAS_OPCOES, ajustes=AJUSTES_FORM,
    )


@app.get("/simular", response_class=HTMLResponse)
def simular_form(request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    exigir(u, "simular")
    return render(request, "simular.html", u, v=dict(request.query_params), **_dados_form_simulador(db))


def _ler_ajustes(form) -> dict:
    aj = {}
    for nome, _, _ in AJUSTES_FORM:
        v = (form.get(nome) or "").strip().replace(",", ".")
        if v:
            aj[nome] = v
    aliq = {}
    for k, v in form.items():
        if k.startswith("aliq_") and str(v).strip():
            aliq[k[5:]] = str(v).strip().replace(",", ".")
    if aliq:
        aj["aliquotas"] = aliq
    return aj


@app.post("/simular")
async def simular(request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    exigir(u, "simular")
    form = await request.form()
    erros = []
    try:
        produto = db.get(m.Produto, int(form.get("produto_id")))
        est = db.get(m.Estabelecimento, int(form.get("estabelecimento_id")))
        perfil = db.scalar(select(m.PerfilCliente).where(m.PerfilCliente.codigo == form.get("perfil")))
        seg = db.scalar(select(m.Segmento).where(m.Segmento.codigo == form.get("segmento")))
        cen_ids = [int(x) for x in form.getlist("cenarios")]
    except (TypeError, ValueError):
        produto = est = perfil = seg = None
        cen_ids = []
    uf = form.get("uf_destino", "")
    if not all([produto, est, perfil, seg]) or uf not in UFS:
        erros.append("Preencha produto, estabelecimento, UF de destino, perfil e segmento.")
    if not cen_ids:
        erros.append("Escolha pelo menos um cenário (até 4 para comparar lado a lado).")
    if len(cen_ids) > 6:
        erros.append("Escolha no máximo 6 cenários por vez.")
    ajustes = _ler_ajustes(form)
    for k, v in ajustes.items():
        if k not in ("metodo", "aliquotas"):
            try:
                Decimal(v)
            except Exception:
                erros.append(f"Valor inválido em '{k}'.")
    preco_atual = (form.get("preco_atual") or "").replace(",", ".").strip() or None
    if erros:
        return render(request, "simular.html", u, v=dict(form), erros=erros, **_dados_form_simulador(db))
    lote = sim.novo_lote()
    ids = []
    for cid in cen_ids:
        cen = db.get(m.Cenario, cid)
        dados = sim.simular(db, produto=produto, estabelecimento=est, uf_destino=uf, perfil=perfil, segmento=seg,
                            cenario=cen, canal=form.get("canal") or "importacao_direta",
                            natureza=form.get("natureza") or "venda", capag=form.get("capag", ""),
                            ajustes=dict(ajustes), preco_atual=preco_atual, municipio=form.get("municipio", ""))
        s = sim.gravar(db, dados, u.login, lote, form.get("observacoes", ""))
        ids.append(s.id)
    db.commit()
    if len(ids) == 1:
        return RedirectResponse(f"/simulacoes/{ids[0]}", status_code=303)
    return RedirectResponse(f"/simulacoes/lote/{lote}", status_code=303)


FILTROS_SIM = ("produto_id", "uf_destino", "perfil", "segmento", "status", "cenario_id", "canal", "lote")


def _sims_filtradas(db, params):
    st = select(m.Simulacao).order_by(m.Simulacao.id.desc())
    for k in FILTROS_SIM:
        v = params.get(k)
        if v:
            col = getattr(m.Simulacao, k)
            st = st.where(col == (int(v) if k.endswith("_id") else v))
    return db.scalars(st.limit(int(params.get("limite") or 500))).all()


COLS_SIM = [("id", "ID"), ("criado_em", "Data"), ("usuario", "Usuário"), ("produto", "Produto"), ("cenario", "Cenário"),
            ("data_referencia", "Data ref."), ("canal", "Canal"), ("uf_origem", "UF origem"), ("uf_destino", "UF destino"),
            ("perfil", "Perfil"), ("segmento", "Segmento"), ("natureza", "Natureza"), ("status", "Status"),
            ("custo_liquido", "Custo líquido"), ("preco_produto", "Preço produto"), ("preco_total", "Total cliente"),
            ("margem_pct", "Margem %"), ("carga_pct", "Carga tributária %"), ("pendencias", "Pendências"),
            ("regras", "Regras (id v)")]


def _linha_sim(s: m.Simulacao) -> dict:
    return {"id": s.id, "criado_em": s.criado_em.strftime("%Y-%m-%d %H:%M"), "usuario": s.usuario,
            "produto": f"{s.produto.codigo} – {s.produto.descricao}", "cenario": s.cenario.nome if s.cenario else "",
            "data_referencia": s.data_referencia.isoformat(), "canal": CANAIS.get(s.canal, s.canal),
            "uf_origem": s.uf_origem, "uf_destino": s.uf_destino, "perfil": s.perfil, "segmento": s.segmento,
            "natureza": s.natureza, "status": STATUS_LABEL.get(s.status, s.status),
            "custo_liquido": s.resultado.get("custo_liquido"), "preco_produto": s.preco_produto,
            "preco_total": s.preco_total, "margem_pct": s.margem_pct, "carga_pct": s.carga_pct,
            "pendencias": " | ".join(p["mensagem"] for p in s.resultado.get("pendencias", [])),
            "regras": ", ".join(f"#{r['id']} v{r['versao']}" for r in s.premissas.get("regras", []))}


@app.get("/simulacoes", response_class=HTMLResponse)
def simulacoes(request: Request, formato: str = "", db: Session = Depends(get_db), u=Depends(usuario_atual)):
    params = dict(request.query_params)
    itens = _sims_filtradas(db, params)
    if formato in ("csv", "xlsx"):
        linhas = [_linha_sim(s) for s in itens]
        if formato == "csv":
            return Response(exportar.csv_bytes(COLS_SIM, linhas), media_type="text/csv",
                            headers={"Content-Disposition": 'attachment; filename="simulacoes.csv"'})
        return _xlsx("simulacoes", {"Simulações": (COLS_SIM, linhas)})
    return render(request, "simulacoes.html", u, itens=itens, f=params, **_dados_form_simulador(db))


@app.get("/simulacoes/lote/{lote}", response_class=HTMLResponse)
def lote(lote: str, request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    itens = db.scalars(select(m.Simulacao).where(m.Simulacao.lote == lote).order_by(m.Simulacao.data_referencia,
                                                                                   m.Simulacao.id)).all()
    if not itens:
        _404()
    return render(request, "lote.html", u, itens=itens, lote=lote)


@app.get("/simulacoes/{sid}", response_class=HTMLResponse)
def simulacao(sid: int, request: Request, formato: str = "", db: Session = Depends(get_db), u=Depends(usuario_atual)):
    s = db.get(m.Simulacao, sid) or _404()
    if formato == "xlsx":
        return _xlsx(f"simulacao_{sid}", _abas_memoria(s))
    return render(request, "simulacao.html", u, s=s, r=s.resultado, p=s.premissas, c=s.contexto)


def _abas_memoria(s: m.Simulacao) -> dict:
    r = s.resultado
    resumo = [{"campo": k, "valor": v} for k, v in [
        ("Simulação", s.id), ("Data", s.criado_em.isoformat()), ("Usuário", s.usuario),
        ("Status", r["status_label"]), ("Produto", s.contexto["produto"]["codigo"]),
        ("Cenário", s.contexto["cenario"]["nome"]), ("Data de referência", s.contexto["cenario"]["data_referencia"]),
        ("Operação", f"{s.uf_origem}→{s.uf_destino} ({s.contexto['operacao']}, {s.natureza})"),
        ("Perfil", s.perfil), ("Segmento", s.segmento), ("Regime", s.contexto.get("regime")),
        ("Custo bruto", r["custo_bruto"]), ("Custo líquido", r["custo_liquido"]),
        ("Preço do produto", r["preco_com_desconto"]), ("Tributos por fora", r["tributos_por_fora"]),
        ("Total ao cliente", r["preco_total_cliente"]), ("Margem de contribuição", r["margem_valor"]),
        ("Margem %", r["margem_pct"]), ("Carga tributária %", r["carga_tributaria_pct"])]]
    trib_cols = [("tributo", "Tributo"), ("forma", "Forma"), ("efeito", "Efeito"), ("coeficiente_pct", "Coef. destacado %"),
                 ("coeficiente_efetivo_pct", "Coef. efetivo %"), ("destacado", "Destacado"), ("onerado", "Onera o preço"),
                 ("beneficio", "Benefício"), ("credito_considerado", "Crédito considerado"),
                 ("devido_estimado", "Devido estimado"), ("regra_id", "Regra"), ("regra_versao", "Versão"),
                 ("status", "Status"), ("fonte", "Fonte")]
    reg_cols = [("id", "ID"), ("versao", "Versão"), ("chave", "Chave"), ("tributo", "Tributo"), ("aliquota", "Alíquota"),
                ("carga_efetiva", "Carga efetiva"), ("status", "Status"), ("vigencia", "Vigência"), ("fonte", "Fonte"),
                ("dispositivo", "Dispositivo"), ("fonte_link", "Link"), ("fonte_data_consulta", "Consulta"),
                ("responsavel", "Responsável"), ("validado_por", "Validado por")]
    return {
        "Resumo": ([("campo", "Campo"), ("valor", "Valor")], resumo),
        "Tributos": (trib_cols, r["tributos"]),
        "Créditos": ([("tributo", "Tributo"), ("descricao", "Descrição"), ("potencial", "Potencial"),
                      ("considerado", "Considerado"), ("regra", "Regra")], r["creditos"]),
        "Custos": ([("descricao", "Descrição"), ("valor_origem", "Valor origem"), ("moeda", "Moeda"), ("fator", "Fator"),
                    ("valor_brl", "Valor R$"), ("tributo", "Tributo"), ("origem_dado", "Origem")],
                   s.premissas.get("custos", [])),
        "Premissas legais": (reg_cols, s.premissas.get("regras", [])),
        "Pendências": ([("severidade", "Severidade"), ("mensagem", "Mensagem"), ("origem", "Origem")], r["pendencias"]),
        "Memória de cálculo": ([("linha", "Passo")], [{"linha": x} for x in r["memoria"]]),
        "Sensibilidade": ([("premissa", "Premissa"), ("variacao_preco", "Variação R$"), ("variacao_pct", "Variação %")],
                          r["sensibilidade"]),
    }


# ---------------------------------------------------------------- impacto em lote
@app.get("/impacto", response_class=HTMLResponse)
def impacto_form(request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    exigir(u, "simular")
    return render(request, "impacto.html", u, **_dados_form_simulador(db))


@app.post("/impacto")
async def impacto(request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    exigir(u, "simular")
    form = await request.form()
    prods = [db.get(m.Produto, int(x)) for x in form.getlist("produtos")] or \
        db.scalars(select(m.Produto).where(m.Produto.ativo.is_(True))).all()
    est = db.get(m.Estabelecimento, int(form.get("estabelecimento_id")))
    cens = [db.get(m.Cenario, int(x)) for x in form.getlist("cenarios")]
    ufs = [x for x in form.getlist("ufs") if x in UFS]
    combos = [x.split("|") for x in form.getlist("combos")]
    if not (cens and ufs and combos and est):
        return render(request, "impacto.html", u, erros=["Escolha cenários, UFs e combinações perfil/segmento."],
                      **_dados_form_simulador(db))
    total = len(prods) * len(cens) * len(ufs) * len(combos)
    if total > 2000:
        return render(request, "impacto.html", u, erros=[f"{total} simulações é demais para uma vez (máx. 2000)."],
                      **_dados_form_simulador(db))
    lote_id = sim.novo_lote()
    perfis = {p.codigo: p for p in db.scalars(select(m.PerfilCliente)).all()}
    segs = {s.codigo: s for s in db.scalars(select(m.Segmento)).all()}
    for p in prods:
        canais = sorted({c.canal for c in p.custos}) or ["importacao_direta"]
        for cen in cens:
            for uf in ufs:
                for perf, seg in combos:
                    if perf not in perfis or seg not in segs:
                        continue
                    pf = perfis[perf]
                    if (pf.abrangencia == "MG" and uf != est.uf) or (pf.abrangencia == "OUTRAS" and uf == est.uf):
                        continue  # perfil não se aplica a esse destino
                    for canal in canais:
                        dados = sim.simular(db, produto=p, estabelecimento=est, uf_destino=uf, perfil=pf,
                                            segmento=segs[seg], cenario=cen, canal=canal,
                                            capag=form.get("capag", ""))
                        sim.gravar(db, dados, u.login, lote_id, "Impacto em lote")
    db.commit()
    return RedirectResponse(f"/simulacoes?lote={lote_id}", status_code=303)


# ---------------------------------------------------------------- relatórios
@app.get("/premissas", response_class=HTMLResponse)
def premissas(request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    return render(request, "premissas.html", u, pend=pendencias_legais(db),
                  produtos=db.scalars(select(m.Produto).where(m.Produto.classe_reforma_status != "validado")).all(),
                  fontes=db.scalars(select(m.FonteLegal).order_by(m.FonteLegal.esfera, m.FonteLegal.titulo)).all())


@app.get("/auditoria", response_class=HTMLResponse)
def auditoria(request: Request, entidade: str = "", usuario: str = "", db: Session = Depends(get_db),
              u=Depends(usuario_atual)):
    st = select(m.Auditoria).order_by(m.Auditoria.id.desc())
    if entidade:
        st = st.where(m.Auditoria.entidade == entidade)
    if usuario:
        st = st.where(m.Auditoria.usuario == usuario)
    return render(request, "auditoria.html", u, itens=db.scalars(st.limit(500)).all(), f=dict(request.query_params))


# ---------------------------------------------------------------------------------------------------------------
# Importação de dados reais (NF-e do ERP e tabela de preço)
# ---------------------------------------------------------------------------------------------------------------
async def _arquivo_temporario(upload) -> tuple[str, str]:
    import shutil
    import tempfile
    if not upload or not getattr(upload, "filename", ""):
        raise ValueError("Selecione um arquivo.")
    sufixo = Path(upload.filename).suffix.lower()[:6]
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=sufixo)
    with tmp:
        shutil.copyfileobj(upload.file, tmp)
    return tmp.name, Path(upload.filename).name


def _tab(cab: list[str], linhas: list[list]):
    cols = [(f"c{i}", rot) for i, rot in enumerate(cab)]
    return cols, [{f"c{i}": v for i, v in enumerate(ln)} for ln in linhas]


def _contagens_importacao(db):
    return {"notas_entrada": db.scalar(select(func.count(m.NotaItem.id)).where(m.NotaItem.tipo == "entrada")),
            "notas_saida": db.scalar(select(func.count(m.NotaItem.id)).where(m.NotaItem.tipo == "saida")),
            "produtos": db.scalar(select(func.count(m.Produto.id))),
            "produtos_exemplo": db.scalar(select(func.count(m.Produto.id)).where(m.Produto.exemplo.is_(True)))}


@app.get("/importar", response_class=HTMLResponse)
def importar_form(request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    exigir(u, "cadastros")
    return render(request, "importar.html", u, cont=_contagens_importacao(db), rel=None)


@app.post("/importar/{tipo}")
async def importar(tipo: str, request: Request, db: Session = Depends(get_db), u=Depends(usuario_atual)):
    exigir(u, "cadastros")
    form = await request.form()
    rel, erro, caminho = None, None, None
    try:
        if tipo == "notas":
            caminho, nome = await _arquivo_temporario(form.get("arquivo"))
            rel = imp.importar_notas(db, caminho, nome, u.login, criar_produtos=form.get("criar_produtos") == "on")
            if form.get("custos_nacionais") == "on":
                r2 = imp.custos_nacionais_pela_ultima_compra(db, u.login)
                r3 = imp.custos_importados_sem_fob(db, u.login)
                rel.custos_gravados = r2.custos_gravados + r3.custos_gravados
                rel.avisos = rel.avisos + r2.avisos
        elif tipo == "tabela":
            caminho, nome = await _arquivo_temporario(form.get("arquivo"))
            usar_di = form.get("fator_origem") == "planilha"
            fator = None if usar_di else (converter(Campo("fator", "Fator", "number", obrigatorio=True),
                                                    form.get("fator") or "1.56"))
            rel = imp.importar_tabela_dinamica(db, caminho, nome, u.login, fator=fator,
                                               fornecedor=(form.get("fornecedor") or "").strip())
        elif tipo == "custos_nacionais":
            rel = imp.custos_nacionais_pela_ultima_compra(db, u.login, sobrescrever=form.get("sobrescrever") == "on")
            r3 = imp.custos_importados_sem_fob(db, u.login)
            rel.custos_gravados += r3.custos_gravados
        elif tipo == "remover_exemplos":
            exigir(u, "usuarios")
            n = 0
            usados = set(db.scalars(select(m.Simulacao.produto_id)).all())
            for p in db.scalars(select(m.Produto).where(m.Produto.exemplo.is_(True))).all():
                if p.id in usados:
                    p.ativo = False
                    continue
                for ref in db.scalars(select(m.PrecoReferencia).where(m.PrecoReferencia.produto_id == p.id)).all():
                    db.delete(ref)
                for it in db.scalars(select(m.ContratoItem).where(m.ContratoItem.produto_id == p.id)).all():
                    db.delete(it)
                db.delete(p)
                n += 1
            registrar(db, u.login, "produto", None, "remover_exemplos", depois={"removidos": n})
            db.commit()
            rel = imp.Relatorio()
            rel.avisos.append(f"{n} produto(s) fictício(s) removido(s). Os usados em simulações gravadas foram apenas "
                              f"desativados.")
        else:
            _404()
    except ValueError as e:
        db.rollback()
        erro = str(e)
    except Exception as e:  # arquivo corrompido ou formato inesperado
        db.rollback()
        erro = f"Não foi possível ler o arquivo: {e.__class__.__name__}: {e}"
    finally:
        if caminho:
            os.unlink(caminho)
    return render(request, "importar.html", u, cont=_contagens_importacao(db), rel=rel, erro=erro, tipo=tipo)


@app.get("/notas", response_class=HTMLResponse)
def notas(request: Request, tipo: str = "", q: str = "", cfop: str = "", produto: str = "", formato: str = "",
          db: Session = Depends(get_db), u=Depends(usuario_atual)):
    st = select(m.NotaItem).order_by(m.NotaItem.data_emissao.desc(), m.NotaItem.id.desc())
    if tipo:
        st = st.where(m.NotaItem.tipo == tipo)
    if cfop:
        st = st.where(m.NotaItem.cfop.like(f"%{cfop}%"))
    if produto:
        st = st.where(m.NotaItem.produto_id == int(produto)) if produto.isdigit() else st
    if q:
        like = f"%{q}%"
        st = st.where(m.NotaItem.descricao.ilike(like) | m.NotaItem.entidade.ilike(like) |
                      m.NotaItem.numero_nfe.like(like) | m.NotaItem.codigo_erp.like(like))
    if formato in ("csv", "xlsx"):
        cab = ["Tipo", "Emissão", "NF-e", "Entidade", "CNPJ/CPF", "UF", "Utilização", "Cód. ERP", "Descrição", "NCM",
               "CFOP", "UN", "Quant.", "Preço unit.", "Valor produtos", "Desconto", "Frete", "Seguro", "Desp. aduaneiras",
               "II", "% ICMS", "ICMS", "ICMS-ST", "IPI", "PIS", "COFINS", "Total", "Produto no app"]
        linhas = [[i.tipo, i.data_emissao, i.numero_nfe, i.entidade, i.documento, i.uf, i.utilizacao, i.codigo_erp,
                   i.descricao, i.ncm, i.cfop, i.unidade, i.quantidade, i.preco_unitario, i.valor_produtos, i.desconto,
                   i.frete, i.seguro, i.despesas_aduaneiras, i.ii, i.aliq_icms, i.icms, i.icms_st, i.ipi, i.pis,
                   i.cofins, i.valor_total, i.produto.codigo if i.produto else ""]
                  for i in db.scalars(st).all()]
        if formato == "csv":
            return Response(exportar.csv_bytes(*_tab(cab, linhas)), media_type="text/csv",
                            headers={"Content-Disposition": "attachment; filename=notas.csv"})
        return _xlsx("notas", {"Notas": _tab(cab, linhas)})
    total = db.scalar(select(func.count()).select_from(st.order_by(None).subquery()))
    return render(request, "notas.html", u, itens=db.scalars(st.limit(500)).all(), total=total,
                  f=dict(request.query_params))


@app.get("/notas/resumo", response_class=HTMLResponse)
def notas_resumo(request: Request, desde: str = "", formato: str = "", db: Session = Depends(get_db),
                 u=Depends(usuario_atual)):
    d = None
    if desde:
        try:
            d = date.fromisoformat(desde)
        except ValueError:
            d = None
    linhas = imp.resumo_por_produto(db, d)
    for r in linhas:
        regra = [c for c in r["produto"].custos if c.canal == "importacao_direta" and c.moeda == "USD"]
        r["fob"] = regra[0].valor if regra else None
        r["fator"] = regra[0].fator if regra else None
        r["custo_nacional"] = sum(Decimal(str(c.valor)) for c in r["produto"].custos
                                  if c.canal == "fornecedor_nacional" and c.categoria != "tributo_recuperavel") or None
    if formato == "xlsx":
        cab = ["Código", "Descrição", "Origem", "NCM", "Qtd. comprada", "Preço médio de compra (R$)", "Última compra",
               "FOB US$ (regra)", "Fator", "Custo nacional (R$, última nota)", "Qtd. vendida", "Faturamento (R$)",
               "Preço médio de venda (R$)", "Última venda"]
        dados = [[r["produto"].codigo, r["produto"].descricao, r["produto"].origem_produto, r["produto"].ncm,
                  r["qtd_compra"], r["preco_medio_compra"],
                  r["ultima_compra"].data_emissao if r["ultima_compra"] else None, r["fob"], r["fator"],
                  r["custo_nacional"], r["qtd_venda"], r["faturamento"], r["preco_medio_venda"],
                  r["ultima_venda"].data_emissao if r["ultima_venda"] else None] for r in linhas]
        return _xlsx("resumo_produtos", {"Resumo": _tab(cab, dados)})
    return render(request, "notas_resumo.html", u, linhas=linhas, desde=desde)


@app.get("/ajuda", response_class=HTMLResponse)
def ajuda(request: Request, u=Depends(usuario_atual)):
    return render(request, "ajuda.html", u)
