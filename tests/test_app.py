"""Testes de integração: telas, simulação, comparação, exportação, versionamento e validação de regras."""
import io
import re

import openpyxl
from sqlalchemy import select

from app import models as m
from app.cadastros import ENTIDADES
from app.db import SessionLocal


def _id(model, **kw):
    with SessionLocal() as db:
        return db.scalar(select(model).filter_by(**kw)).id


def test_login_obrigatorio(app):
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        r = c.get("/", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login"
        assert c.post("/login", data={"login": "admin", "senha": "errada"}).status_code == 200


def test_todas_as_telas_abrem(admin):
    for url in ["/", "/regras", "/regras?todas=1", "/simular", "/simulacoes", "/impacto", "/premissas", "/auditoria",
                "/ajuda", "/regras/nova"] + [f"/c/{k}" for k in ENTIDADES] + [f"/c/{k}/novo" for k in ENTIDADES]:
        r = admin.get(url)
        assert r.status_code == 200, url
        assert "Simulação sujeita à validação" in r.text, url


def test_exportacoes_csv_xlsx(admin):
    for url in ["/c/produtos", "/regras", "/simulacoes"]:
        csv = admin.get(url + "?formato=csv")
        assert csv.status_code == 200 and ";" in csv.text
        x = admin.get(url + "?formato=xlsx")
        wb = openpyxl.load_workbook(io.BytesIO(x.content))
        assert wb.worksheets[0].max_row >= 3


def _simular(cliente, cenarios, **kw):
    dados = {"produto_id": _id(m.Produto, codigo="IMP-001"), "estabelecimento_id": _id(m.Estabelecimento),
             "uf_destino": "MG", "perfil": "MG_PJ_REVENDA", "segmento": "DISTRIBUIDOR", "canal": "importacao_direta",
             "natureza": "venda", "cenarios": cenarios}
    dados.update(kw)
    return cliente.post("/simular", data=dados, follow_redirects=False)


def test_simulacao_unica_mostra_composicao_e_memoria(comercial):
    c26 = _id(m.Cenario, nome="2026 – atual (lucro presumido)")
    r = _simular(comercial, [c26])
    assert r.status_code == 303 and "/simulacoes/" in r.headers["location"]
    pag = comercial.get(r.headers["location"]).text
    for trecho in ["Composição do preço", "Memória de cálculo", "Premissas legais e versões usadas", "Preliminar",
                   "ICMS", "Custo líquido", "Premissas que mais influenciam"]:
        assert trecho in pag, trecho
    x = comercial.get(r.headers["location"] + "?formato=xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert {"Resumo", "Tributos", "Premissas legais", "Memória de cálculo"} <= set(wb.sheetnames)


def test_comparacao_de_cenarios_e_bloqueio_sem_regra(comercial):
    cens = [_id(m.Cenario, nome="2026 – atual (lucro presumido)"), _id(m.Cenario, nome="2027 – CBS + lucro real"),
            _id(m.Cenario, nome="2029 – início da transição ICMS→IBS")]
    r = _simular(comercial, cens, uf_destino="SP", perfil="UF_PJ_CF_DIFAL", segmento="HOSPITAL")
    assert "/simulacoes/lote/" in r.headers["location"]
    pag = comercial.get(r.headers["location"]).text
    assert "Comparação de cenários" in pag
    assert "Sem regra vigente de ICMS" in pag  # 2029 não inventa alíquota
    lote = r.headers["location"].rsplit("/", 1)[1]
    with SessionLocal() as db:
        sims = db.scalars(select(m.Simulacao).where(m.Simulacao.lote == lote).order_by(m.Simulacao.data_referencia)).all()
        assert [s.status for s in sims] == ["preliminar", "preliminar", "incompleto"]
        assert sims[2].preco_produto is None
        # 2027 usa CBS e não usa PIS/Cofins (extintos)
        trib27 = {t["tributo"] for t in sims[1].resultado["tributos"]}
        assert "CBS" in trib27 and "PIS" not in trib27 and "COFINS" not in trib27
        # premissas gravadas com versão da regra
        assert all("versao" in x for x in sims[0].premissas["regras"])


def test_licitacao_aplica_capag_e_orgao_publico_tem_icms_exonerado(comercial):
    c26 = _id(m.Cenario, nome="2026 – atual (lucro presumido)")
    r = _simular(comercial, [c26], perfil="MG_PJ_CF_EXON", segmento="LICITACAO", capag="C")
    sid = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        s = db.get(m.Simulacao, sid)
        assert float(s.parametros["risco_pct"]) == 4 and int(s.parametros["prazo_dias"]) == 75  # CAPAG C (tabela v10)
        icms = next(t for t in s.resultado["tributos"] if t["tributo"] == "ICMS")
        assert icms["destacado"] == "0.00"


def test_ajuste_manual_de_aliquota_marca_preliminar(comercial):
    c27 = _id(m.Cenario, nome="2027 – CBS + lucro real")
    r = _simular(comercial, [c27], aliq_CBS="12")
    pag = comercial.get(r.headers["location"]).text
    assert "alterada manualmente" in pag


def test_validacao_de_entrada_no_simulador(comercial):
    r = comercial.post("/simular", data={"produto_id": "x"})
    assert r.status_code == 200 and "Preencha produto" in r.text


def test_versionamento_e_segregacao_na_validacao(fiscal, admin):
    rid = _id(m.RegraTributaria, chave="ICMS-MG-INT-IMP-RE", ativa=True)
    form = fiscal.get(f"/regras/{rid}/editar").text
    dados = {k: v for k, v in re.findall(r'name="([a-z_]+)"\s[^>]*value="([^"]*)"', form)}
    for sel in re.findall(r'<select id="f_([a-z_]+)" name="\1"', form):
        bloco = form.split(f'name="{sel}"', 1)[1].split("</select>", 1)[0]
        escolhido = re.search(r'<option value="([^"]*)" selected', bloco)
        dados[sel] = escolhido.group(1) if escolhido else ""
    dados["carga_efetiva"] = "13"
    dados["fonte_id"] = str(_id(m.FonteLegal, numero="48.589/2023"))  # fonte com data de consulta
    r = fiscal.post(f"/regras/{rid}/editar", data=dados, follow_redirects=False)
    assert r.status_code == 303, r.text[:500]
    nova_id = int(r.headers["location"].rsplit("/", 1)[1])
    with SessionLocal() as db:
        antiga, nova = db.get(m.RegraTributaria, rid), db.get(m.RegraTributaria, nova_id)
        assert not antiga.ativa and nova.ativa and nova.versao == antiga.versao + 1 and nova.status == "rascunho"
        assert float(nova.carga_efetiva) == 13
    # quem criou não valida
    fiscal.post(f"/regras/{nova_id}/status", data={"status": "validado"})
    with SessionLocal() as db:
        assert db.get(m.RegraTributaria, nova_id).status == "rascunho"
    # outro usuário com fonte + data de consulta valida
    admin.post(f"/regras/{nova_id}/status", data={"status": "validado"})
    with SessionLocal() as db:
        r = db.get(m.RegraTributaria, nova_id)
        assert r.status == "validado" and r.validado_por == "admin"
        assert db.scalars(select(m.Auditoria).where(m.Auditoria.entidade == "regra",
                                                    m.Auditoria.entidade_id == nova_id)).all()


def test_validar_sem_data_de_consulta_e_bloqueado(admin):
    rid = _id(m.RegraTributaria, chave="DIFAL-CF-EXEMPLO", ativa=True)
    admin.post(f"/regras/{rid}/status", data={"status": "validado"})
    with SessionLocal() as db:
        assert db.get(m.RegraTributaria, rid).status != "validado"


def test_regra_invalida_e_recusada(fiscal):
    r = fiscal.post("/regras/nova", data={"descricao": "x", "tributo": "ICMS", "esfera": "estadual",
                                          "jurisdicao": "MG", "aliquota": "18", "carga_efetiva": "20",
                                          "vigencia_inicio": "2027-01-01", "vigencia_fim": "2026-01-01"})
    assert r.status_code == 200 and "carga efetiva não pode" in r.text and "anterior à inicial" in r.text


def test_permissoes(consulta, comercial):
    assert consulta.get("/c/produtos/novo").status_code == 403
    assert consulta.post("/simular", data={}).status_code == 403
    assert comercial.get("/regras/nova").status_code == 403
    assert comercial.get("/c/usuarios").status_code == 200  # lista visível
    assert comercial.get("/c/usuarios/novo").status_code == 403


def test_cadastro_produto_com_auditoria(comercial):
    r = comercial.post("/c/produtos/novo", data={"codigo": "TESTE-1", "descricao": "Produto teste",
                                                 "origem_produto": "nacional", "ativo": "on"}, follow_redirects=False)
    assert r.status_code == 303
    r = comercial.post("/c/produtos/novo", data={"codigo": "", "descricao": ""})
    assert "obrigatório" in r.text
    with SessionLocal() as db:
        assert db.scalars(select(m.Auditoria).where(m.Auditoria.entidade == "produtos")).first()


def test_impacto_em_lote(comercial):
    cens = [_id(m.Cenario, nome="2026 – atual (lucro presumido)")]
    r = comercial.post("/impacto", data={"estabelecimento_id": _id(m.Estabelecimento), "cenarios": cens,
                                         "produtos": [_id(m.Produto, codigo="IMP-004")], "ufs": ["MG", "SP"],
                                         "combos": ["MG_PJ_REVENDA|DISTRIBUIDOR", "UF_PJ_REVENDA|DISTRIBUIDOR"]},
                       follow_redirects=False)
    assert r.status_code == 303 and "lote=" in r.headers["location"]
    pag = comercial.get(r.headers["location"]).text
    assert pag.count("IMP-004") >= 2
