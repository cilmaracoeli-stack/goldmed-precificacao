import pytest
from goldmed import motor
from goldmed.padroes import padroes


def P():
    return padroes()


def test_custo_importado_regra_padrao():
    c = motor.custo_compra(P(), {"canal": "importado", "fob_usd": 10})
    assert c["custo"] == pytest.approx(10 * 6.50 * 1.524)


def test_custo_nacional_tira_credito_icms_e_nao_soma_cbs():
    c = motor.custo_compra(P(), {"canal": "nacional", "nf_valor": 100, "aliq_icms_compra": 0.12, "ipi": 5})
    assert c["custo"] == pytest.approx(100 + 5 - 12)
    assert c["credito_cbs"] == pytest.approx((100 - 12) * 0.104)  # ICMS fora da base da CBS (LC 214, art. 12, § 2º, V)


def test_importado_mg_usa_icms_efetivo_14_e_cbs_anexo_iv():
    d = motor.compor(P(), {"canal": "importado", "fob_usd": 10, "enquadramento": "anexo_iv"},
                     {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"})
    cbs = 0.104 * 0.4
    fator = 1 + cbs * (1 - 0.18) / (1 + 0.18 * cbs)  # base do ICMS = P + CBS; base da CBS = P − ICMS
    soma = 0.14 * fator + 0.022 + 0.05 + 0.06 + 2 * 0.015 + 0.005 + 0.26
    assert d["cbs_pct"] == pytest.approx(cbs)
    assert d["preco_sem_cbs"] == pytest.approx(99.06 / (1 - soma))
    assert d["icms_destacado_pct"] == 0.18


def test_importado_fora_mg_usa_4_destacado():
    d = motor.compor(P(), {"canal": "importado", "fob_usd": 10}, {"uf": "SP", "perfil": "pj_rev", "cliente": "rev_var"})
    assert d["icms_efetivo_pct"] == 0.04 and d["difal_pct"] == 0


def test_difal_so_consumidor_final():
    d = motor.compor(P(), {"canal": "nacional", "nf_valor": 100}, {"uf": "SP", "perfil": "pj_cf", "cliente": "clinica"})
    assert d["difal_pct"] == pytest.approx(0.18 - 0.12)


def test_orgao_publico_anexo_iv_zero_e_redutor_fora_do_anexo():
    zero = motor.compor(P(), {"canal": "importado", "fob_usd": 10, "enquadramento": "anexo_iv"},
                        {"uf": "MG", "perfil": "orgao", "cliente": "licitacao", "capag": "A"})
    assert zero["cbs_pct"] == 0
    geral = motor.compor(P(), {"canal": "importado", "fob_usd": 10, "enquadramento": "geral"},
                         {"uf": "MG", "perfil": "orgao", "cliente": "licitacao", "capag": "A"})
    assert geral["cbs_pct"] == pytest.approx(0.104 * (1 - 0.397))


def test_cebas_sem_redutor_fora_do_anexo():
    d = motor.compor(P(), {"canal": "importado", "fob_usd": 10}, {"uf": "MG", "perfil": "cebas", "cliente": "hospital"})
    assert d["cbs_pct"] == pytest.approx(0.104)


def test_credito_cbs_nacional_abate_recolhimento():
    d = motor.compor(P(), {"canal": "nacional", "nf_valor": 100}, {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"})
    assert d["cbs_a_recolher"] == pytest.approx(d["cbs_rs"] - d["compra"]["credito_cbs"])


def test_exonerado_fora_de_mg_recusado():
    with pytest.raises(ValueError):
        motor.compor(P(), {"canal": "importado", "fob_usd": 10}, {"uf": "SP", "perfil": "pj_exon", "cliente": "hospital"})


def test_anexo_xii_zero_para_qualquer_cliente():
    d = motor.compor(P(), {"canal": "importado", "fob_usd": 10, "enquadramento": "anexo_xii"}, {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"})
    assert d["cbs_pct"] == 0


def test_cebas_anexo_iv_zero_e_higiene_sem_zero():
    z = motor.compor(P(), {"canal": "importado", "fob_usd": 10, "enquadramento": "anexo_iv"}, {"uf": "MG", "perfil": "cebas", "cliente": "hospital"})
    assert z["cbs_pct"] == 0
    h = motor.compor(P(), {"canal": "importado", "fob_usd": 10, "enquadramento": "anexo_viii"}, {"uf": "MG", "perfil": "cebas", "cliente": "hospital"})
    assert h["cbs_pct"] == pytest.approx(0.104 * 0.4)


def test_versao_antiga_sem_anexos_e_completada():
    from goldmed.padroes import completar
    antigo = P(); del antigo["anexos"]; antigo["federais"]["cbs"] = 0.104
    novo = completar(antigo)
    assert novo["federais"]["cbs"] == 0.104 and len(novo["anexos"]) == 9


def test_difal_para_pf_com_ie_e_sem_difal_para_revenda():
    d = motor.compor(P(), {"canal": "importado", "fob_usd": 10}, {"uf": "SP", "perfil": "pf_ie", "cliente": "clinica"})
    assert d["difal_pct"] == pytest.approx(0.18 - 0.04)
    r = motor.compor(P(), {"canal": "importado", "fob_usd": 10}, {"uf": "SP", "perfil": "pj_rev", "cliente": "rev_var"})
    assert r["difal_pct"] == 0


def test_st_importado_so_item_sujeito_revenda_e_pf_em_mg():
    it = {"canal": "importado", "fob_usd": 10, "st_sujeito": True}
    rev = motor.compor(P(), it, {"uf": "MG", "perfil": "pj_rev", "cliente": "rev_var"})
    assert rev["st_venda"] == pytest.approx(rev["preco_sem_cbs"] * 0.18 * 0.6583)
    pf = motor.compor(P(), it, {"uf": "MG", "perfil": "pf", "cliente": "pf"})
    assert pf["st_venda"] > 0
    pj = motor.compor(P(), it, {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"})
    assert pj["st_venda"] == 0
    nao = motor.compor(P(), {"canal": "importado", "fob_usd": 10}, {"uf": "MG", "perfil": "pj_rev", "cliente": "rev_var"})
    assert nao["st_venda"] == 0


def test_st_guia_nacional_soma_fora_do_divisor_so_em_mg():
    it = {"canal": "nacional", "nf_valor": 100, "aliq_icms_compra": 0.18, "st_guia": 10}
    sem = motor.compor(P(), {**it, "st_guia": 0}, {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"})
    mg = motor.compor(P(), it, {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"})
    assert mg["preco_sem_cbs"] == pytest.approx(sem["preco_sem_cbs"] + 10)
    sp = motor.compor(P(), it, {"uf": "SP", "perfil": "pj_cf", "cliente": "hospital"})
    sp0 = motor.compor(P(), {**it, "st_guia": 0}, {"uf": "SP", "perfil": "pj_cf", "cliente": "hospital"})
    assert sp["preco_sem_cbs"] == pytest.approx(sp0["preco_sem_cbs"])


def test_cambio_media_ptax_mais_22_e_reserva_manual():
    p = P(); p["compra"]["ptax"] = {"media": 5.40, "n": 21, "dias": 30, "inicio": "2026-11-10", "fim": "2026-12-10", "ultima": 5.5, "consultado_em": "2026-12-10"}
    v, origem = motor.cambio_efetivo(p)
    assert v == pytest.approx(5.40 * 1.10) and "PTAX" in origem
    c = motor.custo_compra(p, {"canal": "importado", "fob_usd": 10})
    assert c["custo"] == pytest.approx(10 * 5.40 * 1.10 * 1.524)
    p["compra"]["ptax"] = None
    assert motor.cambio_efetivo(p)[0] == 6.50


def test_frete_por_fornecedor():
    p = P()
    f = lambda nome: motor.custo_compra(p, {"canal": "nacional", "nf_valor": 100, "aliq_icms_compra": 0.12, "fornecedor": nome})["custo"]
    assert f("CIRÚRGICA FERNANDES") == pytest.approx(100 + 2 - 12)
    assert f("HELIANTO") == pytest.approx(100 - 12)
    assert f("POOLTEX") == pytest.approx(100 + 4.5 - 12)
    assert f("61.418.042/0001-31") == pytest.approx(100 + 2 - 12)  # pelo CNPJ
    assert f("OUTRO") == pytest.approx(100 - 12)


def test_buscar_ptax_calcula_media():
    import io, json
    from datetime import date
    from goldmed import cambio
    resp = {"value": [{"cotacaoVenda": 5.0, "dataHoraCotacao": "2026-11-11 13:00"}, {"cotacaoVenda": 6.0, "dataHoraCotacao": "2026-12-10 13:00"}]}
    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): pass
    d = cambio.buscar_ptax(30, hoje=date(2026, 12, 10), abrir=lambda url, timeout: R(json.dumps(resp).encode()))
    assert d["media"] == 5.5 and d["n"] == 2 and d["fim"] == "2026-12-10"


def test_dois_cambios_e_custo_alternativo():
    p = P(); p["compra"]["ptax"] = {"media": 5.7045, "n": 22, "dias": 30, "inicio": "2026-11-10", "fim": "2026-12-10", "ultima": 5.7344, "consultado_em": "2026-12-10"}
    cs = motor.cambios(p)
    assert cs["em_uso"] == "auto" and cs["auto"] == pytest.approx(5.7045 * 1.10) and cs["manual"] == 6.5
    c = motor.custo_compra(p, {"canal": "importado", "fob_usd": 10})
    assert c["alternativa"]["tipo"] == "manual" and c["alternativa"]["custo"] == pytest.approx(10 * 6.5 * 1.524)


def test_fator_importacao_soma_dos_percentuais():
    p = P()
    assert motor.fator_importacao(p) == pytest.approx(1.524)
    p["compra"]["fator_operacional"] = 0.15
    assert motor.fator_importacao(p) == pytest.approx(1.474)
    c = motor.custo_compra(p, {"canal": "importado", "fob_usd": 10})
    assert c["custo"] == pytest.approx(10 * motor.cambio_efetivo(p)[0] * 1.474)


def test_comissao_por_perfil_e_reducao_proporcional():
    it = {"canal": "importado", "fob_usd": 10}
    v = {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"}
    rep = motor.compor(P(), it, {**v, "vendedor": "representante"})
    interno = motor.compor(P(), it, {**v, "vendedor": "interno"})
    lic = motor.compor(P(), it, {**v, "cliente": "licitacao", "vendedor": "interno"})
    assert rep["comissao"]["aplicada"] == pytest.approx(0.05) and interno["comissao"]["aplicada"] == pytest.approx(0.02)
    assert lic["comissao"]["aplicada"] == pytest.approx(0.06)
    assert interno["preco_sem_cbs"] < rep["preco_sem_cbs"]
    red = motor.compor(P(), it, {**v, "vendedor": "representante", "margem": 0.20})
    assert red["comissao"]["aplicada"] == pytest.approx(0.05 * 0.20 / 0.26)
    assert red["tabela"]["preco_tabela"] == pytest.approx(rep["preco_sem_cbs"])
    assert 0 < red["tabela"]["desconto"] < red["tabela"]["desconto_max"]


def test_desconto_maximo_pela_margem_minima():
    it = {"canal": "importado", "fob_usd": 10}
    v = {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital", "vendedor": "representante"}
    no_min = motor.compor(P(), it, {**v, "margem": 0.15})
    assert no_min["tabela"]["desconto"] == pytest.approx(no_min["tabela"]["desconto_max"])
    abaixo = motor.compor(P(), it, {**v, "margem": 0.10})
    assert any("abaixo da mínima" in a for a in abaixo["avisos"])


def test_irpj_csll_fora_do_preco():
    it = {"canal": "importado", "fob_usd": 10}
    v = {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"}
    com = motor.compor(P(), it, v)
    p = P(); p["federais"]["irpj_csll_no_preco"] = False
    sem = motor.compor(p, it, v)
    assert sem["soma_pct"] == pytest.approx(com["soma_pct"] - 0.022)
    assert sem["preco_sem_cbs"] < com["preco_sem_cbs"] and any("IRPJ e CSLL fora" in a for a in sem["avisos"])


def test_base_cbs_exclui_icms_como_na_nf_vuelo():
    """NF-e 28832 da Vuelo (2026): produto + frete 1.826,57, ICMS 12% = 219,19; base antes de PIS/COFINS = 1.607,38."""
    p = P()
    p["federais"]["cbs_na_base_icms"] = False  # em 2026 a CBS de teste não entra na base do ICMS
    t = motor.tributos_nota(p, 1826.57, 0.009, 0.12, 0.0)
    assert t["icms_rs"] == pytest.approx(219.19, abs=0.01)
    assert t["base_cbs"] == pytest.approx(1607.38, abs=0.01)


def test_cbs_e_icms_circulares_2027():
    """2027: ICMS sobre P + CBS e CBS sobre P − ICMS; as duas contas fecham entre si."""
    p = P()
    t = motor.tributos_nota(p, 100.0, 0.104, 0.18, 0.0)
    assert t["icms_rs"] == pytest.approx(0.18 * (100 + t["cbs_rs"]))
    assert t["cbs_rs"] == pytest.approx(0.104 * (100 - t["icms_rs"]))
