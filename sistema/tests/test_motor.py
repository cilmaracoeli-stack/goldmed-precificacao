import pytest
from goldmed import motor
from goldmed.padroes import padroes


def P():
    return padroes()


def test_custo_importado_regra_padrao():
    c = motor.custo_compra(P(), {"canal": "importado", "fob_usd": 10})
    assert c["custo"] == pytest.approx(10 * 6.00 * 1.56)


def test_custo_nacional_tira_credito_icms_e_nao_soma_cbs():
    c = motor.custo_compra(P(), {"canal": "nacional", "nf_valor": 100, "aliq_icms_compra": 0.12, "ipi": 5})
    assert c["custo"] == pytest.approx(100 + 5 - 12)
    assert c["credito_cbs"] == pytest.approx(100 * 0.1135)


def test_importado_mg_usa_icms_efetivo_14_e_cbs_anexo_iv():
    d = motor.compor(P(), {"canal": "importado", "fob_usd": 10, "enquadramento": "anexo_iv"},
                     {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"})
    cbs = 0.1135 * 0.4
    soma = 0.14 * (1 + cbs) + 0.022 + 0.05 + 0.06 + 2 * 0.015 + 0.005 + 0.26
    assert d["cbs_pct"] == pytest.approx(cbs)
    assert d["preco_sem_cbs"] == pytest.approx(93.6 / (1 - soma))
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
    assert geral["cbs_pct"] == pytest.approx(0.1135 * (1 - 0.397))


def test_cebas_sem_redutor_fora_do_anexo():
    d = motor.compor(P(), {"canal": "importado", "fob_usd": 10}, {"uf": "MG", "perfil": "cebas", "cliente": "hospital"})
    assert d["cbs_pct"] == pytest.approx(0.1135)


def test_credito_cbs_nacional_abate_recolhimento():
    d = motor.compor(P(), {"canal": "nacional", "nf_valor": 100}, {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"})
    assert d["cbs_a_recolher"] == pytest.approx(d["cbs_rs"] - 11.35)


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
    assert h["cbs_pct"] == pytest.approx(0.1135 * 0.4)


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
