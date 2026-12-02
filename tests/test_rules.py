from datetime import date
from decimal import Decimal as Dc

from app.domain.pricing import ATENCAO, BLOQUEANTE
from app.domain.rules import Contexto, RegraCandidata, TributoExigido, selecionar

HOJE = date(2026, 12, 2)


def cand(rid, trib="ICMS", aliq=18, ini=date(2020, 1, 1), fim=None, status="validado", **filtros):
    return RegraCandidata(id=rid, chave=f"k{rid}", versao=1, tributo=trib, esfera="estadual", jurisdicao="MG",
                          tipo="venda", forma="por_dentro", efeito="onera", aliquota=Dc(aliq),
                          vigencia_inicio=ini, vigencia_fim=fim, status=status, filtros=filtros)


def ctx(**kw):
    base = dict(data_ref=date(2026, 12, 1), regime="presumido", uf_origem="MG", uf_destino="MG",
                perfil="PJ_REVENDA", ncm="3005.90.90", origem_produto="importado", canal="importacao_direta")
    base.update(kw)
    return Contexto(**base)


def test_mais_especifica_vence():
    regras = [cand(1, aliq=18), cand(2, aliq=4, operacao="interestadual", origem_produto="importado")]
    sel, pend = selecionar(regras, ctx(uf_destino="SP"), [], HOJE)
    assert [r.id for r in sel] == [2]
    sel, _ = selecionar(regras, ctx(), [], HOJE)
    assert [r.id for r in sel] == [1]


def test_conflito_de_mesma_especificidade_bloqueia():
    sel, pend = selecionar([cand(1, uf_destino="MG"), cand(2, uf_destino="MG")], ctx(), [], HOJE)
    assert not sel and pend[0].severidade == BLOQUEANTE


def test_vigencia_por_periodo():
    regras = [cand(1, aliq=18, fim=date(2028, 12, 31)), cand(2, aliq=16, ini=date(2029, 1, 1))]
    assert selecionar(regras, ctx(), [], HOJE)[0][0].id == 1
    assert selecionar(regras, ctx(data_ref=date(2029, 6, 1)), [], HOJE)[0][0].id == 2


def test_tributo_exigido_sem_regra_bloqueia():
    _, pend = selecionar([], ctx(), [TributoExigido("ICMS")], HOJE)
    assert pend[0].severidade == BLOQUEANTE and "Sem regra vigente de ICMS" in pend[0].mensagem


def test_tributo_fora_do_periodo_de_exigencia_nao_bloqueia():
    _, pend = selecionar([], ctx(), [TributoExigido("CBS", exigir_de=date(2027, 1, 1))], HOJE)
    assert pend == []


def test_regra_revogada_nao_e_usada_e_informa():
    sel, pend = selecionar([cand(1, status="revogado")], ctx(), [TributoExigido("ICMS")], HOJE)
    assert sel == [] and "expirada ou revogada" in pend[0].mensagem


def test_regra_pendente_gera_atencao():
    sel, pend = selecionar([cand(1, status="pendente")], ctx(), [], HOJE)
    assert sel and pend[0].severidade == ATENCAO


def test_filtros_perfil_e_ncm():
    r = cand(1, trib="DIFAL", aliq=14, perfis="PJ_CF_ICMS,PF", ncm_prefixos="3005")
    assert selecionar([r], ctx(perfil="PF"), [], HOJE)[0]
    assert not selecionar([r], ctx(perfil="PJ_REVENDA"), [], HOJE)[0]
    assert not selecionar([r], ctx(perfil="PF", ncm="9018.90.99"), [], HOJE)[0]


def test_tributo_extinto_com_aliquota_bloqueia():
    regras = [cand(1, trib="PIS", aliq="0.65")]
    _, pend = selecionar(regras, ctx(data_ref=date(2027, 3, 1)), [TributoExigido("PIS", extinto_em=date(2027, 1, 1))],
                         HOJE)
    assert any("extinto" in p.mensagem for p in pend)


def test_filtros_natureza_regime_especial_classe_reforma_e_adquirente():
    r = cand(1, trib="CBS", aliq="0", classe_reforma="reducao_60", adquirente="publico_cebas")
    assert selecionar([r], ctx(classe_reforma="reducao_60", adquirente="publico_cebas"), [], HOJE)[0]
    assert not selecionar([r], ctx(classe_reforma="reducao_60"), [], HOJE)[0]
    ttd = cand(2, aliq=18, regime_especial="TTD_IMPORTACAO")
    assert not selecionar([ttd], ctx(), [], HOJE)[0]
    assert selecionar([ttd], ctx(regimes_especiais=("TTD_IMPORTACAO",)), [], HOJE)[0]
    dev = cand(3, natureza="devolucao")
    assert not selecionar([dev], ctx(), [], HOJE)[0]
    assert selecionar([dev], ctx(natureza="devolucao"), [], HOJE)[0]


def test_prioridade_desempata_antes_da_especificidade():
    geral = cand(1, aliq=18, uf_origem="MG", operacao="interna", origem_produto="importado")
    excecao = cand(2, aliq=0, perfis="MG_PJ_CF_EXON")
    excecao.prioridade = 10
    sel, pend = selecionar([geral, excecao], ctx(perfil="MG_PJ_CF_EXON"), [], HOJE)
    assert [r.id for r in sel] == [2] and not pend
