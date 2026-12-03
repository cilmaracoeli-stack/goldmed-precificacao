"""O simulador reproduz as premissas da tabela v10 da empresa (margem, comissão, frete, IRPJ/CSLL, ST, DIFAL)."""
from decimal import Decimal

from sqlalchemy import select

from app import models as m
from app.db import SessionLocal
from app.domain.pricing import custo_financeiro_fracao
from app.services import premissas_v10 as v10


def _id(model, **kw):
    with SessionLocal() as db:
        return db.scalar(select(model).filter_by(**kw)).id


def _sim(cliente, **kw):
    dados = {"produto_id": _id(m.Produto, codigo="IMP-004"), "estabelecimento_id": _id(m.Estabelecimento),
             "uf_destino": "MG", "perfil": "MG_PJ_REVENDA", "segmento": "CIRURGICA", "canal": "importacao_direta",
             "natureza": "venda", "cenarios": [_id(m.Cenario, nome="2026 – atual (lucro presumido)")]}
    dados.update(kw)
    r = cliente.post("/simular", data=dados, follow_redirects=False)
    with SessionLocal() as db:
        return db.get(m.Simulacao, int(r.headers["location"].rsplit("/", 1)[1]))


def test_difal_base_dupla_por_uf():
    assert v10.difal_pct_preco("SP", Decimal("0.04")).quantize(Decimal("0.0001")) == Decimal("17.0732")
    assert v10.difal_pct_preco("RJ", Decimal("0.12")).quantize(Decimal("0.0001")) == Decimal("12.8205")


def test_aplicado_uma_vez(app):
    with SessionLocal() as db:
        assert v10.ja_aplicado(db) and v10.aplicar(db) is False
        assert db.scalar(select(m.PoliticaComercial).where(m.PoliticaComercial.exemplo.is_(True))) is None
        assert db.scalar(select(m.Segmento).where(m.Segmento.codigo == "PISO")) is not None


def test_revenda_varejista_mg_igual_tabela_v10(comercial):
    s = _sim(comercial)
    p = s.parametros
    assert p["metodo"] == "margem_sobre_preco" and Decimal(p["alvo_pct"]) == 25
    assert Decimal(p["comissao_pct"]) == 5 and Decimal(p["frete_pct"]) == 6 and Decimal(p["outras_variaveis_pct"]) == Decimal("0.5")
    r = s.resultado
    custo = Decimal(r["custo_liquido"])
    trib = {t["tributo"]: t for t in r["tributos"]}
    assert Decimal(trib["IRPJ_CSLL_PRESUMIDO"]["coeficiente_pct"]) == Decimal("2.2")
    # Preço da v10 = custo ÷ (1 − tributos por dentro − comissão 5% − frete MG 6% − custo financeiro − outras 0,5%
    # − margem 25%). Os tributos por dentro vêm das regras vigentes (outros testes criam versões de regras).
    d = sum(Decimal(t["coeficiente_efetivo_pct"]) for t in r["tributos"]
            if t["forma"] == "por_dentro" and t["efeito"] == "onera")
    fin = custo_financeiro_fracao(30, Decimal("1.5")) * 100
    den = 1 - (d + 5 + 6 + fin + Decimal("0.5") + 25) / 100
    assert abs(Decimal(r["preco_produto"]) - custo / den) < Decimal("0.02")
    st = Decimal(trib["ICMS_ST"]["coeficiente_pct"])
    assert st == Decimal("11.8494")  # 18% × 1,6583 − 18%


def test_difal_sp_e_piso(comercial):
    s = _sim(comercial, uf_destino="SP", perfil="UF_PJ_CF_DIFAL", segmento="HOSPITAL")
    trib = {t["tributo"]: t for t in s.resultado["tributos"]}
    assert Decimal(trib["ICMS_DIFAL"]["coeficiente_pct"]) == Decimal("17.0732")
    assert Decimal(s.parametros["frete_pct"]) == Decimal("4.5") and int(s.parametros["prazo_dias"]) == 60
    piso = _sim(comercial, segmento="PISO")
    assert Decimal(piso.parametros["alvo_pct"]) == 15
    revenda_sp = _sim(comercial, uf_destino="SP", perfil="UF_PJ_REVENDA", segmento="DISTRIBUIDOR")
    assert "ICMS_DIFAL" not in {t["tributo"] for t in revenda_sp.resultado["tributos"]}
