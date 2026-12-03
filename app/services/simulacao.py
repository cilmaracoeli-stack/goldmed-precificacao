"""Monta o contexto a partir do banco, chama o motor de domínio e grava o histórico da simulação."""
from __future__ import annotations

import dataclasses
import uuid
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..domain.pricing import (ATENCAO, BLOQUEANTE, ItemCusto, ParametrosComerciais, Pendencia, calcular, money)
from ..domain.rules import Contexto, RegraCandidata, TributoExigido, selecionar
from ..models import (AjusteCapag, Cenario, ContratoItem, CustoProduto, Estabelecimento, FreteRegiao,
                      PerfilCliente, PoliticaComercial, PrecoReferencia, Produto, RegimeEmpresa, RegraTributaria,
                      Segmento, Simulacao, Tributo)

AJUSTAVEIS = ("metodo", "alvo_pct", "fator", "comissao_pct", "frete_pct", "frete_fixo", "despesas_adm_pct",
              "outras_variaveis_pct", "prazo_dias", "taxa_mensal_pct", "risco_pct", "desconto_pct",
              "margem_minima_pct")


def _d(v) -> Optional[Decimal]:
    if v is None or v == "":
        return None
    d = Decimal(str(v))
    return Decimal(format(d.normalize(), "f")) if d == d.to_integral_value() or "." in str(d) else d


def _vigente(ini, fim, d: date) -> bool:
    return (ini is None or ini <= d) and (fim is None or d <= fim)


def _csv(v: str) -> tuple:
    return tuple(x.strip().upper() for x in (v or "").split(",") if x.strip())


def regra_para_candidata(r: RegraTributaria) -> RegraCandidata:
    fonte = ""
    if r.fonte:
        fonte = f"{r.fonte.titulo}" + (f", {r.dispositivo}" if r.dispositivo else "")
    elif r.dispositivo:
        fonte = r.dispositivo
    return RegraCandidata(
        id=r.id, chave=r.chave, versao=r.versao, tributo=r.tributo.upper(), esfera=r.esfera,
        jurisdicao=r.jurisdicao, tipo=r.tipo, forma=r.forma, efeito=r.efeito, aliquota=_d(r.aliquota),
        vigencia_inicio=r.vigencia_inicio, vigencia_fim=r.vigencia_fim, status=r.status,
        reducao_base=_d(r.reducao_base) or Decimal(0), mva=_d(r.mva) or Decimal(0),
        carga_efetiva=_d(r.carga_efetiva), base_inclui=_csv(r.base_inclui), base_exclui=_csv(r.base_exclui),
        deduz=_csv(r.deduz), fonte=fonte, prioridade=r.prioridade or 0,
        filtros={k: getattr(r, k) for k in ("regime", "uf_origem", "uf_destino", "municipio", "operacao", "natureza",
                                            "perfis", "adquirente", "ncm_prefixos", "cest_prefixos",
                                            "classe_reforma", "origem_produto", "canal", "regime_especial")},
    )


def escolher_politica(db: Session, segmento: str, canal: str, familia: str, perfil: str, d: date):
    pend = []
    cands = [p for p in db.scalars(select(PoliticaComercial).where(PoliticaComercial.segmento == segmento)).all()
             if _vigente(p.vigencia_inicio, p.vigencia_fim, d)
             and (not p.canal or p.canal == canal) and (not p.familia or p.familia.upper() == (familia or "").upper())
             and (not p.perfil or p.perfil == perfil)]
    if not cands:
        pend.append(Pendencia(BLOQUEANTE, f"Sem política comercial vigente para o segmento '{segmento}', canal "
                                          f"'{canal}', família '{familia or '—'}' em {d.isoformat()}.", "política"))
        return None, pend
    esp = lambda p: bool(p.canal) + bool(p.familia) + bool(p.perfil)
    cands.sort(key=esp, reverse=True)
    topo = [p for p in cands if esp(p) == esp(cands[0])]
    if len(topo) > 1:
        pend.append(Pendencia(BLOQUEANTE, "Conflito entre políticas comerciais igualmente específicas: "
                                          + ", ".join(f"#{p.id} {p.nome}" for p in topo), "política"))
        return None, pend
    return topo[0], pend


def simular(db: Session, *, produto: Produto, estabelecimento: Estabelecimento, uf_destino: str,
            perfil: PerfilCliente, segmento: Segmento, cenario: Cenario, canal: str, natureza: str = "venda",
            capag: str = "", ajustes: Optional[dict] = None, preco_atual=None, municipio: str = "",
            hoje: Optional[date] = None) -> dict:
    ajustes = {k: v for k, v in (ajustes or {}).items() if v not in (None, "")}
    d = cenario.data_referencia
    pend: list[Pendencia] = []
    alertas: list[str] = []
    uf_destino = uf_destino.upper()

    # Regime tributário do período
    regimes = [r for r in db.scalars(select(RegimeEmpresa).where(
        RegimeEmpresa.empresa_id == estabelecimento.empresa_id)).all() if _vigente(r.vigencia_inicio, r.vigencia_fim, d)]
    regime = regimes[0].regime if len(regimes) == 1 else ""
    if not regimes:
        pend.append(Pendencia(BLOQUEANTE, f"Regime tributário da empresa não cadastrado para {d.isoformat()}.", "empresa"))
    elif len(regimes) > 1:
        pend.append(Pendencia(BLOQUEANTE, "Mais de um regime tributário vigente na data.", "empresa"))

    if perfil.abrangencia == "MG" and uf_destino != estabelecimento.uf:
        pend.append(Pendencia(ATENCAO, f"Perfil '{perfil.nome}' é de operação interna, mas o destino é {uf_destino}.",
                              "perfil"))
    if perfil.abrangencia == "OUTRAS" and uf_destino == estabelecimento.uf:
        pend.append(Pendencia(ATENCAO, f"Perfil '{perfil.nome}' é de operação interestadual, mas o destino é "
                                       f"{uf_destino}.", "perfil"))
    if not produto.ncm:
        pend.append(Pendencia(ATENCAO, "Produto sem NCM: regras filtradas por NCM não serão aplicadas.", "produto"))
    if produto.classe_reforma and produto.classe_reforma_status != "validado":
        pend.append(Pendencia(ATENCAO, f"Enquadramento do produto na reforma ({produto.classe_reforma}) ainda não "
                                       f"validado.", "produto"))

    # Custos
    itens: list[ItemCusto] = []
    custos_snap = []
    ajuste_custo = (_d(cenario.ajuste_custo_pct) or Decimal(0)) + (_d(ajustes.pop("ajuste_custo_pct", None)) or Decimal(0))
    for c in produto.custos:
        if c.canal != canal or not _vigente(c.vigencia_inicio, c.vigencia_fim, d):
            continue
        valor = _d(c.valor) * (_d(c.fator) or Decimal(1))
        if c.moeda == "USD":
            if not cenario.cambio_usd:
                pend.append(Pendencia(BLOQUEANTE, f"Custo em USD ({c.descricao}) e cenário sem câmbio informado.",
                                      "cenário"))
                continue
            valor = valor * _d(cenario.cambio_usd)
        if ajuste_custo:
            valor = valor * (1 + ajuste_custo / 100)
        itens.append(ItemCusto(c.descricao, valor, c.categoria, (c.tributo or "").upper() or None))
        custos_snap.append({"id": c.id, "descricao": c.descricao, "valor_origem": str(c.valor), "moeda": c.moeda,
                            "fator": str(c.fator), "valor_brl": str(money(valor)), "tributo": c.tributo,
                            "origem_dado": c.origem_dado})
    if ajuste_custo:
        alertas.append(f"Custos ajustados em {ajuste_custo}% neste cenário/simulação.")

    # Regras
    ctx = Contexto(data_ref=d, regime=regime, uf_origem=estabelecimento.uf.upper(), uf_destino=uf_destino,
                   municipio=municipio or None, perfil=perfil.codigo, ncm=produto.ncm, cest=produto.cest,
                   origem_produto=produto.origem_produto, canal=canal, natureza=natureza,
                   classe_reforma=produto.classe_reforma, adquirente=perfil.adquirente,
                   regimes_especiais=_csv(estabelecimento.regimes_especiais))
    regras_db = db.scalars(select(RegraTributaria).where(RegraTributaria.ativa.is_(True))).all()
    tributos = [TributoExigido(t.codigo.upper(), t.exigir_de, t.exigir_ate, t.extinto_em)
                for t in db.scalars(select(Tributo)).all() if t.exigido_na_venda]
    aplicadas, p_regras = selecionar([regra_para_candidata(r) for r in regras_db], ctx, tributos, hoje)
    pend += p_regras
    for trib, aliq in (ajustes.pop("aliquotas", None) or {}).items():
        if aliq in (None, ""):
            continue
        achou = False
        for i, a in enumerate(aplicadas):
            if a.tributo == trib.upper() and a.tipo == "venda":
                aplicadas[i] = dataclasses.replace(a, aliquota=_d(aliq), carga_efetiva=None, status="ajuste_manual")
                achou = True
        if achou:
            pend.append(Pendencia(ATENCAO, f"Alíquota de {trib} alterada manualmente para {aliq}% nesta simulação "
                                           f"(não é regra validada).", "ajuste"))
    por_id = {r.id: r for r in regras_db}

    # Política comercial, frete, CAPAG
    politica, p_pol = escolher_politica(db, segmento.codigo, canal, produto.familia, perfil.codigo, d)
    pend += p_pol
    params = ParametrosComerciais()
    if politica:
        params = ParametrosComerciais(
            metodo=politica.metodo, alvo_pct=_d(politica.alvo_pct) or Decimal(0), fator=_d(politica.fator) or Decimal(0),
            margem_minima_pct=_d(politica.margem_minima_pct), comissao_pct=_d(politica.comissao_pct) or Decimal(0),
            despesas_adm_pct=_d(politica.despesas_adm_pct) or Decimal(0),
            outras_variaveis_pct=_d(politica.outras_variaveis_pct) or Decimal(0), prazo_dias=politica.prazo_dias or 0,
            taxa_mensal_pct=_d(politica.taxa_mensal_pct) or Decimal(0))
    fretes = [f for f in db.scalars(select(FreteRegiao).where(FreteRegiao.uf == uf_destino)).all()
              if _vigente(f.vigencia_inicio, f.vigencia_fim, d)]
    frete = fretes[0] if fretes else None
    if frete:
        params = dataclasses.replace(params, frete_pct=_d(frete.frete_pct) or Decimal(0),
                                     frete_fixo=_d(frete.frete_fixo) or Decimal(0))
    elif "frete_pct" not in ajustes:
        pend.append(Pendencia(ATENCAO, f"Frete não configurado para {uf_destino}: considerado zero.", "frete"))
    capag_obj = None
    if segmento.licitacao:
        if not capag:
            pend.append(Pendencia(ATENCAO, "Licitação sem nota CAPAG informada: nenhum ajuste de risco aplicado.",
                                  "licitação"))
        else:
            capag_obj = db.scalar(select(AjusteCapag).where(AjusteCapag.nota == capag.upper()))
            if not capag_obj:
                pend.append(Pendencia(BLOQUEANTE, f"Nota CAPAG {capag} sem ajuste cadastrado.", "licitação"))
            else:
                params = dataclasses.replace(
                    params, risco_pct=_d(capag_obj.risco_pct) or Decimal(0),
                    comissao_pct=params.comissao_pct + (_d(capag_obj.comissao_adicional_pct) or Decimal(0)))
                if capag_obj.prazo_dias is not None:
                    params = dataclasses.replace(params, prazo_dias=capag_obj.prazo_dias)

    # Ajustes do usuário
    alteracoes = {}
    for k in AJUSTAVEIS:
        if k in ajustes:
            v = ajustes[k]
            if k == "metodo":
                alteracoes[k] = v
            elif k == "prazo_dias":
                alteracoes[k] = int(v)
            else:
                alteracoes[k] = _d(v)
    if alteracoes:
        params = dataclasses.replace(params, **alteracoes)
        alertas.append("Parâmetros alterados manualmente: " + ", ".join(f"{k}={v}" for k, v in alteracoes.items()))
    if politica and params.desconto_pct and _d(politica.desconto_max_pct) is not None \
            and params.desconto_pct > (_d(politica.desconto_max_pct) or 0):
        pend.append(Pendencia(ATENCAO, f"Desconto de {params.desconto_pct}% acima do limite comercial da política "
                                       f"({politica.desconto_max_pct}%).", "política"))

    # Preço de referência
    referencias = []
    for ref in db.scalars(select(PrecoReferencia).where(PrecoReferencia.produto_id == produto.id)).all():
        if (not ref.segmento or ref.segmento == segmento.codigo) and (not ref.uf_destino or ref.uf_destino == uf_destino):
            referencias.append({"descricao": ref.descricao, "valor": str(money(_d(ref.valor))),
                                "segmento": ref.segmento, "uf": ref.uf_destino,
                                "data": ref.data.isoformat() if ref.data else None})
    if preco_atual in (None, "") and referencias:
        especificas = [r for r in referencias if r["segmento"]]
        preco_atual = (especificas or referencias)[0]["valor"]
    params = dataclasses.replace(params, preco_atual=_d(preco_atual))

    res = calcular(itens, aplicadas, params, pendencias_previas=pend)

    # Contratos com vigência: alerta para revisão jurídica
    for item in db.scalars(select(ContratoItem).where(ContratoItem.produto_id == produto.id)).all():
        ct = item.contrato
        if _vigente(ct.vigencia_inicio, ct.vigencia_fim, d) and res.preco_com_desconto is not None:
            dif = res.preco_com_desconto - _d(item.preco)
            if abs(dif) >= Decimal("0.01"):
                alertas.append(f"Contrato {ct.numero} ({ct.cliente}) fixa R$ {money(_d(item.preco))} para este produto; "
                               f"o preço simulado difere em R$ {money(dif)}. Alteração pode exigir revisão jurídica "
                               f"(reajuste: {ct.regra_reajuste or 'não informado'}).")

    resultado = res.as_dict()
    resultado["alertas"] = alertas
    resultado["referencias"] = referencias

    contexto = {
        "produto": {"id": produto.id, "codigo": produto.codigo, "descricao": produto.descricao, "ncm": produto.ncm,
                    "cest": produto.cest, "familia": produto.familia, "origem": produto.origem_produto,
                    "classe_reforma": produto.classe_reforma},
        "estabelecimento": {"id": estabelecimento.id, "nome": estabelecimento.nome, "uf": estabelecimento.uf},
        "uf_destino": uf_destino, "operacao": ctx.operacao, "natureza": natureza, "municipio": municipio,
        "perfil": {"codigo": perfil.codigo, "nome": perfil.nome},
        "segmento": {"codigo": segmento.codigo, "nome": segmento.nome},
        "canal": canal, "capag": capag, "regime": regime,
        "cenario": {"id": cenario.id, "nome": cenario.nome, "data_referencia": d.isoformat(),
                    "cambio_usd": str(cenario.cambio_usd) if cenario.cambio_usd else None,
                    "ajuste_custo_pct": str(cenario.ajuste_custo_pct)},
    }
    parametros = {f.name: (str(getattr(params, f.name)) if getattr(params, f.name) is not None else None)
                  for f in dataclasses.fields(params)}
    premissas = {
        "regras": [_snap_regra(por_id.get(a.id), a) for a in aplicadas],
        "politica": ({"id": politica.id, "nome": politica.nome, "metodo": politica.metodo,
                      "alvo_pct": str(politica.alvo_pct), "fator": str(politica.fator), "exemplo": politica.exemplo}
                     if politica else None),
        "frete": ({"uf": frete.uf, "regiao": frete.regiao, "frete_pct": str(frete.frete_pct),
                   "exemplo": frete.exemplo} if frete else None),
        "capag": ({"nota": capag_obj.nota, "risco_pct": str(capag_obj.risco_pct)} if capag_obj else None),
        "custos": custos_snap,
    }
    return {"resultado": resultado, "contexto": contexto, "parametros": parametros, "premissas": premissas, "res": res}


def _snap_regra(r: Optional[RegraTributaria], a) -> dict:
    base = {"id": a.id, "versao": a.versao, "tributo": a.tributo, "tipo": a.tipo, "forma": a.forma,
            "efeito": a.efeito, "aliquota": str(a.aliquota),
            "carga_efetiva": str(a.carga_efetiva) if a.carga_efetiva is not None else None,
            "status": a.status, "vigencia": a.vigencia, "fonte": a.fonte}
    if r is not None:
        base.update({"chave": r.chave, "descricao": r.descricao, "esfera": r.esfera, "jurisdicao": r.jurisdicao,
                     "dispositivo": r.dispositivo, "responsavel": r.responsavel, "validado_por": r.validado_por,
                     "exemplo": r.exemplo,
                     "fonte_link": r.fonte.link if r.fonte else "",
                     "fonte_data_consulta": r.fonte.data_consulta.isoformat() if r.fonte and r.fonte.data_consulta else None})
    return base


def gravar(db: Session, dados: dict, usuario: str, lote: str = "", observacoes: str = "") -> Simulacao:
    ctx, res = dados["contexto"], dados["resultado"]
    s = Simulacao(
        usuario=usuario, lote=lote, produto_id=ctx["produto"]["id"], cenario_id=ctx["cenario"]["id"],
        canal=ctx["canal"], uf_origem=ctx["estabelecimento"]["uf"], uf_destino=ctx["uf_destino"],
        perfil=ctx["perfil"]["codigo"], segmento=ctx["segmento"]["codigo"], natureza=ctx["natureza"],
        data_referencia=date.fromisoformat(ctx["cenario"]["data_referencia"]), status=res["status"],
        preco_produto=_d(res["preco_com_desconto"]), preco_total=_d(res["preco_total_cliente"]),
        margem_pct=_d(res["margem_pct"]), carga_pct=_d(res["carga_tributaria_pct"]),
        contexto=ctx, parametros=dados["parametros"], resultado=res, premissas=dados["premissas"],
        observacoes=observacoes)
    db.add(s)
    db.flush()
    return s


def novo_lote() -> str:
    return uuid.uuid4().hex[:10]
