"""Motor de formação de preços (módulo de domínio puro, sem banco nem interface).

Todas as fórmulas estão documentadas em docs/FORMULAS.md. Resumo:

    C   = custo bruto unitário − créditos de entrada considerados (custo líquido)
    Ff  = parcelas fixas por unidade (frete fixo, outras)
    D   = soma dos coeficientes dos tributos "por dentro" que oneram o preço
    V   = soma das despesas variáveis em % do preço (comissão, frete %, custo financeiro, ...)
    F   = soma dos coeficientes dos tributos "por fora" (IPI, ICMS-ST, ...)

    Método margem sobre preço:   P = (C + Ff) / (1 − D − V − M)
    Método markup sobre custo:   P = (C + Ff) × (1 + K) / (1 − D − V)
    Preço total ao cliente:      P × (1 + F)

Cada coeficiente de tributo é proporcional a P:
    c = alíquota × (1 − redução de base) × (1 + Σ c[incluídos na base] − Σ c[excluídos da base])
ICMS-ST:
    c = alíquota_interna × (1 + MVA) × (1 + Σ c[incluídos]) − Σ c[deduzidos]   (mínimo 0)

O motor nunca inventa alíquotas: só usa as regras recebidas. A seleção das regras
(vigência, jurisdição, filtros, status) fica em domain/rules.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP, getcontext
from typing import Optional

getcontext().prec = 28

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")

METODO_MARGEM = "margem_sobre_preco"
METODO_MARKUP = "markup_sobre_custo"
METODO_MULTIPLICADOR = "multiplicador"
METODOS = {
    METODO_MARGEM: "Margem sobre o preço (% do preço de venda)",
    METODO_MARKUP: "Markup sobre o custo (% sobre o custo líquido + parcelas fixas, com tributos e despesas por dentro)",
    METODO_MULTIPLICADOR: "Multiplicador sobre o custo (preço = custo × fator; tributos e despesas saem de dentro do fator)",
}

# Severidades de pendência
BLOQUEANTE = "bloqueante"   # impede apresentar preço
ATENCAO = "atencao"         # preço é apresentado, mas como preliminar

STATUS_INCOMPLETO = "incompleto"
STATUS_PRELIMINAR = "preliminar"
STATUS_PREMISSAS_VALIDADAS = "premissas_validadas"

STATUS_LABEL = {
    STATUS_INCOMPLETO: "Incompleto: cálculo não concluído",
    STATUS_PRELIMINAR: "Preliminar: há premissas não validadas",
    STATUS_PREMISSAS_VALIDADAS: "Premissas validadas (ainda é simulação)",
}


def D(v) -> Decimal:
    if v is None or v == "":
        return ZERO
    if isinstance(v, Decimal):
        return v
    return Decimal(str(v).replace(",", ".")) if isinstance(v, str) else Decimal(str(v))


def pct(v) -> Decimal:
    """Converte percentual (ex.: 18 para 18%) em fração (0.18)."""
    return D(v) / HUNDRED


def money(v: Decimal) -> Decimal:
    return D(v).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class Pendencia:
    severidade: str
    mensagem: str
    origem: str = ""

    def as_dict(self):
        return {"severidade": self.severidade, "mensagem": self.mensagem, "origem": self.origem}


@dataclass
class RegraAplicada:
    """Regra tributária já selecionada para o contexto (ver rules.py)."""
    id: int
    chave: str
    versao: int
    tributo: str
    esfera: str
    jurisdicao: str
    tipo: str                 # "venda" ou "credito"
    forma: str                # "por_dentro", "por_fora", "st"
    efeito: str               # "onera" ou "destaque_sem_onus"
    aliquota: Decimal         # % (venda) ou % aproveitável (crédito)
    reducao_base: Decimal = ZERO
    mva: Decimal = ZERO
    base_inclui: tuple = ()
    base_exclui: tuple = ()
    deduz: tuple = ()
    carga_efetiva: Optional[Decimal] = None  # % efetivamente devido (ex.: crédito presumido); None = igual à alíquota
    status: str = "rascunho"
    fonte: str = ""
    vigencia: str = ""


@dataclass
class ItemCusto:
    descricao: str
    valor: Decimal
    categoria: str = "aquisicao"
    tributo: Optional[str] = None   # quando o item é tributo pago na entrada (crédito potencial)


@dataclass
class ParametrosComerciais:
    metodo: str = METODO_MARGEM
    alvo_pct: Decimal = ZERO              # margem % do preço, ou markup % sobre custo
    fator: Decimal = ZERO                 # multiplicador sobre o custo (método multiplicador)
    margem_minima_pct: Optional[Decimal] = None  # alerta quando a margem resultante fica abaixo
    comissao_pct: Decimal = ZERO
    frete_pct: Decimal = ZERO
    frete_fixo: Decimal = ZERO
    despesas_adm_pct: Decimal = ZERO      # despesas fixas rateadas em % do preço
    outras_variaveis_pct: Decimal = ZERO
    outras_fixas: Decimal = ZERO
    prazo_dias: int = 0
    taxa_mensal_pct: Decimal = ZERO       # custo de oportunidade / antecipação
    risco_pct: Decimal = ZERO             # ex.: ajuste CAPAG em licitação
    desconto_pct: Decimal = ZERO          # desconto simulado sobre o preço calculado
    preco_atual: Optional[Decimal] = None  # preço do produto (sem tributos por fora)


@dataclass
class LinhaTributo:
    tributo: str
    forma: str
    efeito: str
    coeficiente: Decimal
    coeficiente_efetivo: Decimal
    destacado: Decimal
    onerado: Decimal
    credito_considerado: Decimal
    devido_estimado: Decimal
    regra_id: int
    regra_versao: int
    status: str
    fonte: str

    def as_dict(self):
        return {
            "tributo": self.tributo, "forma": self.forma, "efeito": self.efeito,
            "coeficiente_pct": str((self.coeficiente * HUNDRED).quantize(Decimal("0.0001"))),
            "coeficiente_efetivo_pct": str((self.coeficiente_efetivo * HUNDRED).quantize(Decimal("0.0001"))),
            "destacado": str(money(self.destacado)),
            "onerado": str(money(self.onerado)),
            "beneficio": str(money(self.destacado - self.onerado)),
            "credito_considerado": str(money(self.credito_considerado)),
            "devido_estimado": str(money(self.devido_estimado)),
            "regra_id": self.regra_id, "regra_versao": self.regra_versao,
            "status": self.status, "fonte": self.fonte,
        }


@dataclass
class Resultado:
    status: str
    pendencias: list = field(default_factory=list)
    memoria: list = field(default_factory=list)
    custo_bruto: Decimal = ZERO
    creditos: list = field(default_factory=list)       # dicts por tributo
    custo_liquido: Decimal = ZERO
    fixas: Decimal = ZERO
    despesas_variaveis: list = field(default_factory=list)
    tributos: list = field(default_factory=list)       # LinhaTributo
    preco_produto: Optional[Decimal] = None
    preco_com_desconto: Optional[Decimal] = None
    tributos_por_fora: Decimal = ZERO
    preco_total_cliente: Optional[Decimal] = None
    margem_valor: Optional[Decimal] = None
    margem_pct: Optional[Decimal] = None
    markup_efetivo_pct: Optional[Decimal] = None
    carga_tributaria_pct: Optional[Decimal] = None
    comparacao_preco_atual: Optional[dict] = None
    sensibilidade: list = field(default_factory=list)
    coef: dict = field(default_factory=dict)

    @property
    def concluido(self) -> bool:
        return self.status != STATUS_INCOMPLETO

    def as_dict(self) -> dict:
        def m(v):
            return None if v is None else str(money(v))

        def p(v):
            return None if v is None else str((v * HUNDRED).quantize(Decimal("0.01")))

        return {
            "status": self.status,
            "status_label": STATUS_LABEL[self.status],
            "pendencias": [x.as_dict() for x in self.pendencias],
            "memoria": self.memoria,
            "custo_bruto": m(self.custo_bruto),
            "creditos": self.creditos,
            "custo_liquido": m(self.custo_liquido),
            "fixas": m(self.fixas),
            "despesas_variaveis": self.despesas_variaveis,
            "tributos": [t.as_dict() for t in self.tributos],
            "preco_produto": m(self.preco_produto),
            "preco_com_desconto": m(self.preco_com_desconto),
            "tributos_por_fora": m(self.tributos_por_fora),
            "preco_total_cliente": m(self.preco_total_cliente),
            "margem_valor": m(self.margem_valor),
            "margem_pct": p(self.margem_pct),
            "markup_efetivo_pct": p(self.markup_efetivo_pct),
            "carga_tributaria_pct": p(self.carga_tributaria_pct),
            "comparacao_preco_atual": self.comparacao_preco_atual,
            "sensibilidade": self.sensibilidade,
        }


def custo_financeiro_fracao(prazo_dias: int, taxa_mensal_pct: Decimal) -> Decimal:
    """Fração do preço perdida por receber em `prazo_dias`, a valor presente.

    custo = 1 − 1 / (1 + i) ^ (dias / 30)
    """
    if not prazo_dias or D(taxa_mensal_pct) <= 0:
        return ZERO
    i = pct(taxa_mensal_pct)
    fator = (ONE + i) ** (D(prazo_dias) / D(30))
    return ONE - ONE / fator


def _coeficientes(regras: list[RegraAplicada], pend: list[Pendencia], memoria: list[str]) -> dict:
    """Resolve os coeficientes (fração de P) de cada tributo de venda, respeitando dependências."""
    vendas = {r.tributo: r for r in regras if r.tipo == "venda"}
    coef: dict[str, Decimal] = {}
    visitando: set[str] = set()

    def resolver(cod: str) -> Decimal:
        if cod in coef:
            return coef[cod]
        r = vendas.get(cod)
        if r is None:
            return ZERO  # tributo referenciado na base, mas sem regra: tratado como 0 e sinalizado
        if cod in visitando:
            raise ValueError(cod)
        visitando.add(cod)
        aliq = pct(r.aliquota) * (ONE - pct(r.reducao_base))
        inc = sum((resolver(c) for c in r.base_inclui), ZERO)
        exc = sum((resolver(c) for c in r.base_exclui), ZERO)
        if r.forma == "st":
            ded = sum((resolver(c) for c in r.deduz), ZERO)
            val = aliq * (ONE + pct(r.mva)) * (ONE + inc) - ded
            val = max(val, ZERO)
            memoria.append(
                f"{cod} (ST): {aliq*HUNDRED:.4f}% × (1 + MVA {r.mva}%) × (1 + {inc*HUNDRED:.4f}%) − "
                f"{ded*HUNDRED:.4f}% = {val*HUNDRED:.4f}% de P"
            )
        else:
            val = aliq * (ONE + inc - exc)
            memoria.append(
                f"{cod} ({r.forma}): {r.aliquota}% × (1 − redução {r.reducao_base}%) × "
                f"(1 + incluídos {inc*HUNDRED:.4f}% − excluídos {exc*HUNDRED:.4f}%) = {val*HUNDRED:.4f}% de P"
            )
        visitando.discard(cod)
        coef[cod] = val
        return val

    for r in vendas.values():
        for ref in (*r.base_inclui, *r.base_exclui, *r.deduz):
            if ref not in vendas:
                pend.append(Pendencia(ATENCAO, f"A regra de {r.tributo} referencia {ref} na base, mas não há regra de "
                                               f"{ref} para este contexto; considerado zero.", f"regra {r.id} v{r.versao}"))
    for cod in list(vendas):
        try:
            resolver(cod)
        except ValueError:
            pend.append(Pendencia(BLOQUEANTE, f"Dependência circular na base de cálculo envolvendo {cod}.",
                                  f"regra {vendas[cod].id}"))
            coef[cod] = ZERO
    efetivo: dict[str, Decimal] = {}
    for cod, r in vendas.items():
        if r.carga_efetiva is not None and r.forma != "st":
            if D(r.aliquota) > 0:
                efetivo[cod] = coef[cod] * D(r.carga_efetiva) / D(r.aliquota)
            else:
                efetivo[cod] = ZERO
            memoria.append(f"{cod}: destacado {r.aliquota}%, carga efetiva {r.carga_efetiva}% "
                           f"=> coeficiente efetivo {efetivo[cod]*HUNDRED:.4f}% de P")
        else:
            efetivo[cod] = coef[cod]
    return coef, efetivo


def calcular(
    itens_custo: list[ItemCusto],
    regras: list[RegraAplicada],
    params: ParametrosComerciais,
    pendencias_previas: Optional[list[Pendencia]] = None,
    com_sensibilidade: bool = True,
) -> Resultado:
    pend: list[Pendencia] = list(pendencias_previas or [])
    mem: list[str] = []
    res = Resultado(status=STATUS_INCOMPLETO, pendencias=pend, memoria=mem)

    # 1. Custo e créditos ---------------------------------------------------
    if not itens_custo:
        pend.append(Pendencia(BLOQUEANTE, "Produto sem custo de aquisição cadastrado para o canal escolhido.", "custos"))
    for it in itens_custo:
        if D(it.valor) < 0:
            pend.append(Pendencia(BLOQUEANTE, f"Item de custo negativo: {it.descricao}.", "custos"))
    custo_bruto = sum((D(i.valor) for i in itens_custo), ZERO)
    res.custo_bruto = custo_bruto
    mem.append(f"Custo bruto = soma dos itens de custo = R$ {money(custo_bruto)}")

    credito_regras = {r.tributo: r for r in regras if r.tipo == "credito"}
    creditos_por_tributo: dict[str, Decimal] = {}
    total_credito = ZERO
    for it in itens_custo:
        if not it.tributo:
            continue
        r = credito_regras.get(it.tributo)
        potencial = D(it.valor)
        if r is None:
            considerado = ZERO
            pend.append(Pendencia(ATENCAO, f"Sem regra de crédito para {it.tributo} pago na entrada "
                                           f"(R$ {money(potencial)}): crédito NÃO considerado.", "créditos"))
        else:
            considerado = potencial * pct(r.aliquota)
            mem.append(f"Crédito {it.tributo}: R$ {money(potencial)} destacado × {r.aliquota}% aproveitável "
                       f"= R$ {money(considerado)} (regra {r.id} v{r.versao})")
        total_credito += considerado
        creditos_por_tributo[it.tributo] = creditos_por_tributo.get(it.tributo, ZERO) + considerado
        res.creditos.append({
            "tributo": it.tributo, "descricao": it.descricao,
            "potencial": str(money(potencial)), "considerado": str(money(considerado)),
            "regra": f"{r.id} v{r.versao}" if r else None,
        })
    custo_liq = custo_bruto - total_credito
    res.custo_liquido = custo_liq
    mem.append(f"Custo líquido C = R$ {money(custo_bruto)} − créditos R$ {money(total_credito)} = R$ {money(custo_liq)}")

    # 2. Tributos de venda --------------------------------------------------
    coef, efet = _coeficientes(regras, pend, mem)
    res.coef = efet
    vendas = [r for r in regras if r.tipo == "venda"]
    onera_dentro = sum((efet[r.tributo] for r in vendas if r.forma == "por_dentro" and r.efeito == "onera"), ZERO)
    onera_fora = sum((efet[r.tributo] for r in vendas if r.forma in ("por_fora", "st") and r.efeito == "onera"), ZERO)
    # Tributos por fora são cobrados do cliente: o destacado (nominal) compõe o total da nota.
    fora_destacado = sum((coef[r.tributo] for r in vendas if r.forma in ("por_fora", "st") and r.efeito == "onera"), ZERO)
    mem.append(f"D (tributos por dentro que oneram) = {onera_dentro*HUNDRED:.4f}% ; "
               f"F (tributos por fora) = {onera_fora*HUNDRED:.4f}%")

    # 3. Despesas variáveis -------------------------------------------------
    fin = custo_financeiro_fracao(params.prazo_dias, params.taxa_mensal_pct)
    variaveis = [
        ("Comissão", pct(params.comissao_pct)),
        ("Frete (% do preço)", pct(params.frete_pct)),
        ("Despesas administrativas rateadas", pct(params.despesas_adm_pct)),
        ("Outras despesas variáveis", pct(params.outras_variaveis_pct)),
        (f"Custo financeiro ({params.prazo_dias} dias a {params.taxa_mensal_pct}% a.m.)", fin),
        ("Ajuste de risco (ex.: CAPAG)", pct(params.risco_pct)),
    ]
    V = sum((v for _, v in variaveis), ZERO)
    Ff = D(params.frete_fixo) + D(params.outras_fixas)
    res.fixas = Ff
    mem.append(f"V (despesas variáveis) = {V*HUNDRED:.4f}% ; Ff (parcelas fixas) = R$ {money(Ff)}")

    for nome, v in variaveis:
        if v < 0:
            pend.append(Pendencia(BLOQUEANTE, f"Percentual negativo em {nome}.", "parâmetros"))

    # 4. Preço --------------------------------------------------------------
    alvo = pct(params.alvo_pct)
    if params.metodo not in METODOS:
        pend.append(Pendencia(BLOQUEANTE, f"Método de precificação desconhecido: {params.metodo}.", "parâmetros"))
    base = custo_liq + Ff
    P = None
    if params.metodo == METODO_MARGEM:
        den = ONE - onera_dentro - V - alvo
        mem.append(f"Método margem sobre preço: P = (C + Ff) / (1 − D − V − M) = "
                   f"R$ {money(base)} / (1 − {onera_dentro*HUNDRED:.4f}% − {V*HUNDRED:.4f}% − {params.alvo_pct}%)")
    elif params.metodo == METODO_MULTIPLICADOR:
        den = ONE
        if D(params.fator) <= 0:
            pend.append(Pendencia(BLOQUEANTE, "Método multiplicador sem fator informado.", "parâmetros"))
        base = base * D(params.fator)
        mem.append(f"Método multiplicador: P = (C + Ff) × fator = R$ {money(custo_liq + Ff)} × {params.fator}")
    else:
        den = ONE - onera_dentro - V
        base = base * (ONE + alvo)
        mem.append(f"Método markup sobre custo: P = (C + Ff) × (1 + K) / (1 − D − V) = "
                   f"R$ {money(custo_liq + Ff)} × (1 + {params.alvo_pct}%) / (1 − {onera_dentro*HUNDRED:.4f}% − {V*HUNDRED:.4f}%)")
    if den <= 0:
        pend.append(Pendencia(BLOQUEANTE, "Parâmetros inviáveis: tributos por dentro + despesas variáveis + margem "
                                          "somam 100% ou mais do preço.", "parâmetros"))

    if any(p.severidade == BLOQUEANTE for p in pend):
        res.status = STATUS_INCOMPLETO
        mem.append("Cálculo interrompido: há pendências bloqueantes. Nenhum preço é apresentado.")
        return res

    P = base / den
    res.preco_produto = P
    mem.append(f"P = R$ {money(P)}")
    d = pct(params.desconto_pct)
    Pd = P * (ONE - d)
    res.preco_com_desconto = Pd
    if d:
        mem.append(f"Desconto simulado de {params.desconto_pct}%: P' = R$ {money(Pd)}")

    def margem_em(preco: Decimal) -> Decimal:
        return preco * (ONE - onera_dentro - V) - custo_liq - Ff

    # Linhas de tributo (sobre o preço praticado P')
    total_onera = ZERO
    for r in vendas:
        c = coef[r.tributo]
        dest = c * Pd
        onerado = efet[r.tributo] * Pd if r.efeito == "onera" else ZERO
        cred = creditos_por_tributo.get(r.tributo, ZERO)
        devido = onerado - cred if r.efeito == "onera" else ZERO
        total_onera += onerado
        res.tributos.append(LinhaTributo(r.tributo, r.forma, r.efeito, c, efet[r.tributo], dest, onerado, cred, devido,
                                         r.id, r.versao, r.status, r.fonte))
    res.tributos_por_fora = fora_destacado * Pd
    res.preco_total_cliente = Pd + res.tributos_por_fora
    mem.append(f"Preço total ao cliente = P' × (1 + F) = R$ {money(res.preco_total_cliente)}")
    for nome, v in variaveis:
        if v:
            res.despesas_variaveis.append({"nome": nome, "pct": str((v*HUNDRED).quantize(Decimal('0.0001'))),
                                           "valor": str(money(v * Pd))})
    mv = margem_em(Pd)
    res.margem_valor = mv
    res.margem_pct = mv / Pd if Pd else None
    res.markup_efetivo_pct = (Pd / (custo_liq + Ff) - ONE) if (custo_liq + Ff) else None
    res.carga_tributaria_pct = total_onera / res.preco_total_cliente if res.preco_total_cliente else None
    mem.append(f"Margem de contribuição = P'×(1 − D − V) − C − Ff = R$ {money(mv)} "
               f"({(res.margem_pct or ZERO)*HUNDRED:.2f}% do preço)")
    if mv < 0:
        pend.append(Pendencia(ATENCAO, "Margem de contribuição negativa: o preço não cobre custos, tributos e despesas.",
                              "resultado"))
    elif params.margem_minima_pct is not None and res.margem_pct is not None and res.margem_pct < pct(params.margem_minima_pct):
        pend.append(Pendencia(ATENCAO, f"Margem resultante ({res.margem_pct*HUNDRED:.2f}%) abaixo da mínima da política "
                                       f"({params.margem_minima_pct}%).", "resultado"))

    if params.preco_atual:
        pa = D(params.preco_atual)
        ma = margem_em(pa)
        res.comparacao_preco_atual = {
            "preco_atual": str(money(pa)),
            "margem_valor": str(money(ma)),
            "margem_pct": str((ma / pa * HUNDRED).quantize(Decimal("0.01"))) if pa else None,
            "diferenca_preco": str(money(Pd - pa)),
            "diferenca_pct": str(((Pd / pa - ONE) * HUNDRED).quantize(Decimal("0.01"))) if pa else None,
            "abaixo_do_objetivo": bool(pa and Pd and ma / pa < mv / Pd - Decimal("0.00005")),
        }

    # 5. Status ------------------------------------------------------------
    res.status = STATUS_PRELIMINAR if any(p.severidade == ATENCAO for p in pend) else STATUS_PREMISSAS_VALIDADAS

    # 6. Sensibilidade ------------------------------------------------------
    if com_sensibilidade:
        res.sensibilidade = sensibilidade(itens_custo, regras, params)
    return res


def sensibilidade(itens_custo, regras, params: ParametrosComerciais) -> list[dict]:
    """Variação do preço para choques padronizados em cada premissa, ordenada por impacto."""
    import dataclasses

    base = calcular(itens_custo, regras, params, com_sensibilidade=False)
    if not base.concluido:
        return []
    P0 = base.preco_produto
    choques = []

    def rodar(nome, itens=None, regs=None, prm=None):
        r = calcular(itens or itens_custo, regs or regras, prm or params, com_sensibilidade=False)
        if r.concluido and r.preco_produto != P0:
            choques.append({"premissa": nome, "variacao_preco": str(money(r.preco_produto - P0)),
                            "variacao_pct": str(((r.preco_produto / P0 - ONE) * HUNDRED).quantize(Decimal("0.01")))})

    rodar("Custo de aquisição +10%",
          itens=[dataclasses.replace(i, valor=D(i.valor) * Decimal("1.1")) for i in itens_custo])
    if params.metodo == METODO_MULTIPLICADOR:
        rodar("Fator multiplicador +0,1", prm=dataclasses.replace(params, fator=D(params.fator) + Decimal("0.1")))
    for campo, nome in [("alvo_pct", "Margem/markup alvo +1 p.p."), ("comissao_pct", "Comissão +1 p.p."),
                        ("frete_pct", "Frete +1 p.p."), ("risco_pct", "Ajuste de risco +1 p.p.")]:
        rodar(nome, prm=dataclasses.replace(params, **{campo: D(getattr(params, campo)) + 1}))
    rodar("Prazo de recebimento +30 dias", prm=dataclasses.replace(params, prazo_dias=params.prazo_dias + 30))
    for r in regras:
        if r.tipo == "venda" and r.efeito == "onera":
            novas = [dataclasses.replace(x, aliquota=D(x.aliquota) + 1) if x is r else x for x in regras]
            rodar(f"Alíquota {r.tributo} +1 p.p.", regs=novas)
    choques.sort(key=lambda c: abs(Decimal(c["variacao_preco"])), reverse=True)
    return choques
