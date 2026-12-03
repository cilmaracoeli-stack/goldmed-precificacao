"""Premissas da "Tabela de Preço por Perfil Fiscal v10" da empresa (planilha de 03/12/2026).

Aplica uma única vez (fica registrado na trilha de auditoria) sobre a carga inicial:
- IRPJ + CSLL no lucro presumido: 2,2% da receita (IRPJ 1,2% + CSLL 1,0%; federais totais 5,85%).
- Políticas por margem de contribuição sobre o preço, por segmento e canal (importação direta x nacional),
  comissão 5% (licitação 6%), prazo médio, outras despesas 0,5% + frete adicional (licitação 1%, PF 0,5%).
- Segmento "Preço mínimo (piso)": margem 15% (importação) / 8% (nacional); o piso é também a margem mínima.
- Frete por região: SE 3%, S 3,5%, CO 4%, NE 4,5%, N 5,5%.
- CAPAG: prêmio de risco e prazo de pagamento por nota (A, B, C, D e ND = sem nota).
- DIFAL por UF de destino (base dupla, convertida em % do preço) para PJ não contribuinte e PF.
- ICMS-ST por fora em MG na venda de importado direto para revenda e PF, MVA 65,83%.

Tudo continua como premissa PENDENTE de validação do contador: nada é marcado como validado.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (AjusteCapag, Auditoria, FonteLegal, FreteRegiao, PoliticaComercial, RegraTributaria,
                      Segmento)
from .auditoria import registrar

MARCA = "premissas_tabela_v10"
ORIGEM = "Tabela de preço por perfil fiscal v10 (planilha da empresa, 03/12/2026)"
INICIO = date(2025, 1, 1)
FIM_ICMS = date(2028, 12, 31)
REGIME_ESPECIAL = "RE_IMPORTACAO_MG"

# segmento: (nome, margem importação, margem nacional, comissão, prazo, outras variáveis % [0,5 + frete adicional])
POLITICAS = {
    "CIRURGICA": ("Revenda varejista (cirúrgica)", 25, 17, 5, 30, "0.5"),
    "DISTRIBUIDOR": ("Revenda atacadista (distribuidor)", 18, 13, 5, 45, "0.5"),
    "CLINICA_HOMECARE": ("Clínica / home care", 32, 18, 5, 30, "0.5"),
    "HOSPITAL": ("Hospitalar", 26, 13, 5, 60, "0.5"),
    "LICITACAO": ("Licitação pública", 31, 18, 6, 0, "1.5"),
    "PF": ("Pessoa física", 42, 25, 5, 0, "1.0"),
    "PISO": ("Preço mínimo (piso de negociação)", 15, 8, 5, 30, "0.5"),
}
PISO = {"importacao_direta": 15, "fornecedor_nacional": 8}

FRETE_REGIAO = {"SE": "3", "S": "3.5", "CO": "4", "NE": "4.5", "N": "5.5"}
REGIAO_UF = {
    "N": ["AC", "AM", "AP", "PA", "RO", "RR", "TO"],
    "NE": ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"],
    "CO": ["DF", "GO", "MS", "MT"],
    "SE": ["ES", "MG", "RJ", "SP"],
    "S": ["PR", "RS", "SC"],
}
NOME_REGIAO = {"N": "Norte", "NE": "Nordeste", "CO": "Centro-Oeste", "SE": "Sudeste", "S": "Sul"}

# nota: (prêmio de risco % do preço, prazo de pagamento em dias)
CAPAG = {"A": ("0", 30), "B": ("1.5", 45), "C": ("4", 75), "D": ("8", 120), "ND": ("6", 90)}

# UF: (alíquota interna %, FCP %) – aba UF da v10 (suposição a confirmar)
UF_ICMS = {
    "AC": (19, 0), "AL": (19, 1), "AM": (20, 0), "AP": (18, 0), "BA": ("20.5", 0), "CE": (20, 0), "DF": (20, 0),
    "ES": (17, 0), "GO": (19, 0), "MA": (23, 0), "MS": (17, 0), "MT": (17, 0), "PA": (19, 0), "PB": (20, 0),
    "PE": ("20.5", 0), "PI": ("22.5", 0), "PR": ("19.5", 0), "RJ": (20, 2), "RN": (20, 0), "RO": ("19.5", 0),
    "RR": (20, 0), "RS": (17, 0), "SC": (17, 0), "SE": (20, 0), "SP": (18, 0), "TO": (20, 0),
}
UF_12 = {"PR", "RS", "SC", "RJ", "SP"}
PERFIS_DIFAL = "UF_PJ_CF_DIFAL,UF_PF,UF_PJ_ORGAO_PUBLICO"
MVA_ST_MG = "65.83"


def difal_pct_preco(uf: str, inter: Decimal) -> Decimal:
    """DIFAL por base dupla como fração do preço: (1 − inter) / (1 − interna − FCP) × (interna + FCP) − inter."""
    interna, fcp = UF_ICMS[uf]
    t = (Decimal(str(interna)) + Decimal(str(fcp))) / 100
    return ((1 - inter) / (1 - t) * t - inter) * 100


def ja_aplicado(db: Session) -> bool:
    return db.scalar(select(Auditoria.id).where(Auditoria.entidade == "premissas", Auditoria.acao == MARCA)) is not None


def _nova_versao(db: Session, r: RegraTributaria, usuario: str, **mudancas) -> RegraTributaria:
    campos = {c.name: getattr(r, c.name) for c in RegraTributaria.__table__.columns
              if c.name not in ("id", "versao", "ativa", "criado_em", "criado_por", "validado_por", "validado_em",
                                "status")}
    campos.update(mudancas)
    nova = RegraTributaria(**campos, versao=r.versao + 1, ativa=True, status="pendente", criado_por=usuario)
    r.ativa = False
    db.add(nova)
    return nova


def aplicar(db: Session, usuario: str = "premissas-v10") -> bool:
    if ja_aplicado(db):
        return False
    fonte_lc190 = db.scalar(select(FonteLegal).where(FonteLegal.titulo.like("%190/2022%")))
    fonte_ricms = db.scalar(select(FonteLegal).where(FonteLegal.titulo.like("RICMS/MG%")))
    fonte_9249 = db.scalar(select(FonteLegal).where(FonteLegal.titulo.like("%9.249/1995%")))
    resumo = []

    # 1. IRPJ + CSLL presumido 2,2%
    for r in db.scalars(select(RegraTributaria).where(RegraTributaria.tributo == "IRPJ_CSLL_PRESUMIDO",
                                                      RegraTributaria.ativa.is_(True))).all():
        if r.status != "validado" and Decimal(str(r.aliquota)) != Decimal("2.2"):
            _nova_versao(db, r, usuario, aliquota=Decimal("2.2"),
                         descricao="IRPJ 1,2% (15% × presunção 8%) + CSLL 1,0% sobre a receita",
                         responsavel="Gestão da empresa (tabela v10)",
                         fonte_id=r.fonte_id or (fonte_9249.id if fonte_9249 else None),
                         observacoes=f"{ORIGEM}. Federais totais 5,85% com PIS/Cofins. Confirmar com o contador.")
            resumo.append("IRPJ+CSLL presumido 2,28% → 2,2%")

    # 2. DIFAL por UF (substitui a regra genérica de 18,5%)
    for r in db.scalars(select(RegraTributaria).where(RegraTributaria.chave == "DIFAL-CF-EXEMPLO",
                                                      RegraTributaria.ativa.is_(True))).all():
        if r.status != "validado":
            r.status = "revogado"
            r.observacoes = (r.observacoes or "") + f" Substituída pelas regras de DIFAL por UF ({ORIGEM})."
    existentes = set(db.scalars(select(RegraTributaria.chave)).all())
    n_difal = 0
    for uf in UF_ICMS:
        for origem, inter in (("importado", Decimal("0.04")),
                              ("nacional", Decimal("0.12") if uf in UF_12 else Decimal("0.07"))):
            chave = f"DIFAL-{uf}-{'IMP' if origem == 'importado' else 'NAC'}"
            if chave in existentes:
                continue
            interna, fcp = UF_ICMS[uf]
            db.add(RegraTributaria(
                chave=chave, tributo="ICMS_DIFAL", esfera="estadual", jurisdicao=uf,
                aliquota=difal_pct_preco(uf, inter).quantize(Decimal("0.0001")), vigencia_inicio=INICIO,
                vigencia_fim=FIM_ICMS, fonte_id=fonte_lc190.id if fonte_lc190 else None, status="pendente",
                exemplo=False, criado_por=usuario, responsavel="Gestão da empresa (tabela v10)",
                descricao=f"DIFAL {uf} – {origem}: interna {interna}% + FCP {fcp}% − interestadual "
                          f"{inter * 100:.0f}%, base dupla, em % do preço",
                uf_origem="MG", uf_destino=uf, operacao="interestadual", origem_produto=origem,
                perfis=PERFIS_DIFAL, natureza="venda",
                dispositivo=f"EC 87/2015, LC 190/2022 e lei do ICMS de {uf} (base dupla) – conferir",
                observacoes=f"{ORIGEM}. Alíquota interna, FCP e base dupla são suposições a confirmar por UF. "
                            f"Revenda e PF com IE não pagam DIFAL."))
            n_difal += 1
    if n_difal:
        resumo.append(f"{n_difal} regras de DIFAL por UF (base dupla)")

    # 3. ICMS-ST por fora em MG (importado direto, revenda e PF)
    if "ICMS-ST-MG-IMP-RE" not in existentes:
        db.add(RegraTributaria(
            chave="ICMS-ST-MG-IMP-RE", tributo="ICMS_ST", esfera="estadual", jurisdicao="MG", aliquota=18,
            mva=Decimal(MVA_ST_MG), deduz="ICMS", forma="st", vigencia_inicio=INICIO, vigencia_fim=FIM_ICMS,
            fonte_id=fonte_ricms.id if fonte_ricms else None, status="pendente", exemplo=False, criado_por=usuario,
            responsavel="Gestão da empresa (tabela v10)",
            descricao="ICMS-ST por fora: venda de importado direto para revenda e PF em MG (MVA 65,83%)",
            uf_origem="MG", operacao="interna", origem_produto="importado", regime_especial=REGIME_ESPECIAL,
            perfis="MG_PJ_REVENDA,MG_PF", natureza="venda",
            dispositivo="RICMS/MG Anexo VII (ST) – conferir item, MVA por NCM e se a MVA ajustada se aplica",
            observacoes=f"{ORIGEM}. ST = preço × 18% × (1 + MVA) − ICMS destacado (18%). MVA 65,83% é a usada "
                        f"hoje nas planilhas; MVA por NCM pendente (pergunta 18 ao contador)."))
        resumo.append("ICMS-ST por fora em MG, MVA 65,83%")

    # 4. Segmento piso e políticas por margem
    if not db.scalar(select(Segmento).where(Segmento.codigo == "PISO")):
        db.add(Segmento(codigo="PISO", nome="Preço mínimo (piso de negociação)", licitacao=False))
    for p in db.scalars(select(PoliticaComercial).where(PoliticaComercial.exemplo.is_(True))).all():
        db.delete(p)
    for seg, (nome, m_imp, m_nac, comissao, prazo, outras) in POLITICAS.items():
        for canal, margem, sufixo in (("importacao_direta", m_imp, "importação direta"),
                                      ("fornecedor_nacional", m_nac, "nacional")):
            db.add(PoliticaComercial(
                nome=f"{nome} – {sufixo}", segmento=seg, canal=canal, metodo="margem_sobre_preco", alvo_pct=margem,
                margem_minima_pct=PISO[canal], comissao_pct=comissao, despesas_adm_pct=0,
                outras_variaveis_pct=Decimal(outras), prazo_dias=prazo, taxa_mensal_pct=Decimal("1.5"),
                desconto_max_pct=0 if seg == "LICITACAO" else 5, vigencia_inicio=INICIO, exemplo=False,
                observacoes=f"{ORIGEM}. Margem de contribuição alvo sobre o preço; outras despesas 0,5% "
                            f"(inadimplência, tarifas, embalagem) + frete adicional do tipo de cliente. "
                            f"Suposição calibrada nos markups realizados de 2024–2026: confirmar."))
    resumo.append("políticas por margem de contribuição (7 segmentos × 2 canais)")

    # 5. Frete por região
    for f in db.scalars(select(FreteRegiao)).all():
        reg = next((k for k, ufs in REGIAO_UF.items() if f.uf in ufs), None)
        if reg and (f.exemplo or Decimal(str(f.frete_pct)) == 0):
            f.frete_pct, f.regiao, f.exemplo = Decimal(FRETE_REGIAO[reg]), NOME_REGIAO[reg], False
    resumo.append("frete por região (SE 3%, S 3,5%, CO 4%, NE 4,5%, N 5,5%)")

    # 6. CAPAG
    for nota, (risco, prazo) in CAPAG.items():
        a = db.scalar(select(AjusteCapag).where(AjusteCapag.nota == nota))
        if a is None:
            a = AjusteCapag(nota=nota)
            db.add(a)
        if a.exemplo or a.id is None:
            a.risco_pct, a.prazo_dias, a.exemplo = Decimal(risco), prazo, False
            a.observacoes = (f"{ORIGEM}: prêmio de risco e prazo esperado de pagamento."
                             + (" Órgão sem nota CAPAG." if nota == "ND" else ""))
    resumo.append("CAPAG com prêmio e prazo (A, B, C, D, ND)")

    registrar(db, usuario, "premissas", None, MARCA, depois={"origem": ORIGEM, "alteracoes": resumo})
    db.commit()
    return True
