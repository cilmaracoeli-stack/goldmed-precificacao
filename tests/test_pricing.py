"""Testes das fórmulas do motor de preços (docs/FORMULAS.md). Valores são fictícios."""
from decimal import Decimal as Dc

import pytest

from app.domain.pricing import (ATENCAO, BLOQUEANTE, METODO_MARGEM, METODO_MARKUP, METODO_MULTIPLICADOR,
                                STATUS_INCOMPLETO, STATUS_PRELIMINAR, STATUS_PREMISSAS_VALIDADAS, ItemCusto,
                                ParametrosComerciais, RegraAplicada, calcular, custo_financeiro_fracao)


def regra(trib, aliq, forma="por_dentro", tipo="venda", efeito="onera", status="validado", rid=1, **kw):
    return RegraAplicada(id=rid, chave=trib, versao=1, tributo=trib, esfera="x", jurisdicao="x", tipo=tipo,
                         forma=forma, efeito=efeito, aliquota=Dc(str(aliq)), status=status, **kw)


CUSTO = [ItemCusto("Compra", Dc("100"))]


def aprox(a, b, tol="0.000001"):
    return abs(Dc(a) - Dc(b)) <= Dc(tol)


def test_margem_sobre_preco_com_exclusao_icms_da_base_pis_cofins():
    regras = [regra("ICMS", 18), regra("PIS", "0.65", base_exclui=("ICMS",)),
              regra("COFINS", 3, base_exclui=("ICMS",))]
    p = ParametrosComerciais(metodo=METODO_MARGEM, alvo_pct=Dc(20), comissao_pct=Dc(5))
    r = calcular(CUSTO, regras, p)
    d = Dc("0.18") + Dc("0.0065") * Dc("0.82") + Dc("0.03") * Dc("0.82")
    esperado = Dc(100) / (1 - d - Dc("0.05") - Dc("0.20"))
    assert aprox(r.preco_produto, esperado)
    assert aprox(r.margem_pct, Dc("0.20"))
    assert r.status == STATUS_PREMISSAS_VALIDADAS


def test_carga_efetiva_credito_presumido_destaca_nominal_e_onera_efetivo():
    regras = [regra("ICMS", 18, carga_efetiva=Dc(14)), regra("PIS", "0.65", base_exclui=("ICMS",))]
    p = ParametrosComerciais(metodo=METODO_MARGEM, alvo_pct=Dc(10))
    r = calcular(CUSTO, regras, p)
    # PIS exclui o ICMS destacado (18%), e o preço usa a carga efetiva de 14%
    d = Dc("0.14") + Dc("0.0065") * Dc("0.82")
    assert aprox(r.preco_produto, Dc(100) / (1 - d - Dc("0.10")))
    icms = next(t for t in r.tributos if t.tributo == "ICMS")
    assert aprox(icms.destacado, r.preco_produto * Dc("0.18"))
    assert aprox(icms.onerado, r.preco_produto * Dc("0.14"))


def test_ipi_por_fora_entra_na_base_do_icms():
    regras = [regra("IPI", 10, forma="por_fora"), regra("ICMS", 18, base_inclui=("IPI",))]
    r = calcular(CUSTO, regras, ParametrosComerciais(alvo_pct=Dc(0)))
    assert aprox(r.preco_produto, Dc(100) / (1 - Dc("0.198")))
    assert aprox(r.preco_total_cliente, r.preco_produto * Dc("1.1"))


def test_icms_st_com_mva_deduz_icms_proprio():
    regras = [regra("ICMS", 12), regra("ICMS_ST", 18, forma="st", mva=Dc(50), deduz=("ICMS",))]
    r = calcular(CUSTO, regras, ParametrosComerciais(alvo_pct=Dc(0)))
    st = next(t for t in r.tributos if t.tributo == "ICMS_ST")
    assert aprox(st.coeficiente, Dc("0.18") * Dc("1.5") - Dc("0.12"))
    assert aprox(r.preco_total_cliente, r.preco_produto * (1 + Dc("0.15")))


def test_markup_sobre_custo():
    regras = [regra("ICMS", 18)]
    r = calcular(CUSTO, regras, ParametrosComerciais(metodo=METODO_MARKUP, alvo_pct=Dc(50)))
    assert aprox(r.preco_produto, Dc(150) / Dc("0.82"))
    assert aprox(r.margem_valor, Dc(50))


def test_multiplicador_e_alerta_de_margem_minima():
    regras = [regra("ICMS", 18)]
    p = ParametrosComerciais(metodo=METODO_MULTIPLICADOR, fator=Dc("1.7"), comissao_pct=Dc(5),
                             margem_minima_pct=Dc(30))
    r = calcular(CUSTO, regras, p)
    assert aprox(r.preco_produto, Dc(170))
    assert aprox(r.margem_valor, Dc(170) * (1 - Dc("0.23")) - 100)
    assert r.status == STATUS_PRELIMINAR
    assert any("abaixo da mínima" in x.mensagem for x in r.pendencias)


def test_multiplicador_que_nao_cobre_custos_sinaliza_margem_negativa():
    r = calcular(CUSTO, [regra("ICMS", 18)], ParametrosComerciais(metodo=METODO_MULTIPLICADOR, fator=Dc("1.1")))
    assert r.margem_valor < 0
    assert any("negativa" in x.mensagem for x in r.pendencias)


def test_sem_custo_nao_apresenta_preco():
    r = calcular([], [regra("ICMS", 18)], ParametrosComerciais(alvo_pct=Dc(10)))
    assert r.status == STATUS_INCOMPLETO and r.preco_produto is None
    assert any(x.severidade == BLOQUEANTE for x in r.pendencias)


def test_parametros_inviaveis_bloqueiam():
    r = calcular(CUSTO, [regra("ICMS", 18)], ParametrosComerciais(alvo_pct=Dc(50), comissao_pct=Dc(40)))
    assert r.status == STATUS_INCOMPLETO and r.preco_produto is None


def test_credito_de_entrada_reduz_custo_e_sem_regra_nao_e_considerado():
    itens = [ItemCusto("Compra", Dc(100)), ItemCusto("ICMS pago", Dc(12), tributo="ICMS")]
    com = calcular(itens, [regra("ICMS", 18), regra("ICMS", 100, tipo="credito", rid=2)],
                   ParametrosComerciais(alvo_pct=Dc(10)))
    assert com.custo_liquido == Dc(100)
    icms = next(t for t in com.tributos if t.tributo == "ICMS")
    assert aprox(icms.devido_estimado, icms.onerado - 12)
    sem = calcular(itens, [regra("ICMS", 18)], ParametrosComerciais(alvo_pct=Dc(10)))
    assert sem.custo_liquido == Dc(112)
    assert sem.status == STATUS_PRELIMINAR
    assert any("NÃO considerado" in x.mensagem for x in sem.pendencias)


def test_destaque_sem_onus_nao_altera_preco():
    base = calcular(CUSTO, [regra("ICMS", 18)], ParametrosComerciais(alvo_pct=Dc(10)))
    com_cbs = calcular(CUSTO, [regra("ICMS", 18), regra("CBS", "0.9", forma="por_fora", efeito="destaque_sem_onus")],
                       ParametrosComerciais(alvo_pct=Dc(10)))
    assert com_cbs.preco_produto == base.preco_produto
    assert com_cbs.preco_total_cliente == base.preco_total_cliente
    cbs = next(t for t in com_cbs.tributos if t.tributo == "CBS")
    assert cbs.destacado > 0 and cbs.onerado == 0


def test_custo_financeiro_valor_presente():
    assert custo_financeiro_fracao(0, Dc(2)) == 0
    assert aprox(custo_financeiro_fracao(30, Dc(2)), 1 - 1 / Dc("1.02"))
    assert aprox(custo_financeiro_fracao(60, Dc(2)), 1 - 1 / Dc("1.02") ** 2)


def test_dependencia_circular_bloqueia():
    regras = [regra("A", 1, base_inclui=("B",)), regra("B", 1, base_inclui=("A",), rid=2)]
    r = calcular(CUSTO, regras, ParametrosComerciais(alvo_pct=Dc(10)))
    assert r.status == STATUS_INCOMPLETO


def test_desconto_reduz_margem_e_preco_atual_comparado():
    p = ParametrosComerciais(alvo_pct=Dc(20), desconto_pct=Dc(10), preco_atual=Dc(120))
    r = calcular(CUSTO, [regra("ICMS", 18)], p)
    assert aprox(r.preco_com_desconto, r.preco_produto * Dc("0.9"))
    assert r.margem_pct < Dc("0.20")
    assert r.comparacao_preco_atual["preco_atual"] == "120.00"


def test_regra_nao_validada_torna_resultado_preliminar():
    r = calcular(CUSTO, [regra("ICMS", 18)], ParametrosComerciais(alvo_pct=Dc(10)),
                 pendencias_previas=[])
    assert r.status == STATUS_PREMISSAS_VALIDADAS
    from app.domain.pricing import Pendencia
    r2 = calcular(CUSTO, [regra("ICMS", 18)], ParametrosComerciais(alvo_pct=Dc(10)),
                  pendencias_previas=[Pendencia(ATENCAO, "regra pendente")])
    assert r2.status == STATUS_PRELIMINAR and r2.preco_produto == r.preco_produto


def test_sensibilidade_ordena_por_impacto():
    r = calcular(CUSTO, [regra("ICMS", 18)], ParametrosComerciais(alvo_pct=Dc(20), comissao_pct=Dc(5)))
    impactos = [abs(Dc(s["variacao_preco"])) for s in r.sensibilidade]
    assert impactos == sorted(impactos, reverse=True)
    assert r.sensibilidade[0]["premissa"] == "Custo de aquisição +10%"


@pytest.mark.parametrize("comissao", [0, 1, 10])
def test_margem_resultante_igual_alvo(comissao):
    r = calcular(CUSTO, [regra("ICMS", 18)], ParametrosComerciais(alvo_pct=Dc(15), comissao_pct=Dc(comissao)))
    assert aprox(r.margem_pct, Dc("0.15"))
