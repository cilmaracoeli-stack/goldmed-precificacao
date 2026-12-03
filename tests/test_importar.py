"""Importação de dados reais com arquivos sintéticos no mesmo formato dos originais (sem dados da empresa)."""
import io
import re
from decimal import Decimal

import openpyxl
import pytest

from app.services import importar as imp

CAB = {1: "#", 2: "#Ent", 3: "Entidade", 4: "CpfCnpj", 5: "Cidade", 6: "Estado", 10: "Dt Registro",
       12: "Dt Emissão", 15: "Utilização", 19: "#NFe", 20: "NFe", 23: "Tipo", 26: "#Prod.", 27: "Nome", 28: "NCM",
       29: "CFOP", 31: "UN", 33: "Quant", 34: "Preço", 35: "$ Prod.", 40: "% ICMS", 41: "ICMS", 46: "ICMSST",
       54: "IPI", 58: "PIS", 63: "COFINS", 67: "Frete", 68: "II", 69: "Seguro", 71: "Desp. Aduan.", 76: "$Desc.",
       77: "$T"}


def _xml_fluxis(tipo_nota: str, linhas: list[dict]) -> bytes:
    def row(cells):
        out = []
        for k in sorted(cells):
            v = cells[k]
            out.append(f'<Cell ss:Index="{k}"><Data ss:Type="String">{v}</Data></Cell>' if v is not None
                       else f'<Cell ss:Index="{k}"/>')
        return "<Row>" + "".join(out) + "</Row>"
    rows = [row({16: "Relatório Analítico de NFe"}),
            row({1: "Tipo de data:", 7: "Emissão", 13: "Tipo da nota:", 17: tipo_nota}),
            row({1: "Início:", 7: "2025-01-01T00:00:00.000"}), row(CAB)]
    inv = {v: k for k, v in CAB.items()}
    for i, ln in enumerate(linhas, 1):
        rows.append(row({1: str(i), **{inv[k]: v for k, v in ln.items()}}))
    return ('<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" '
            'xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"><Worksheet ss:Name="R"><Table>'
            + "".join(rows) + "</Table></Worksheet></Workbook>").encode()


def _linha(**kw):
    base = {"Entidade": "Fabricante Exemplo SA", "CpfCnpj": "", "Estado": "EX", "Dt Emissão": "2025-03-10T00:00:00.000",
            "NFe": "100", "Tipo": "E", "#Prod.": "9001", "Nome": "XT 1010 - Curativo teste 10x10 cm", "NCM": "30059090",
            "CFOP": "3.102", "UN": "Un", "Quant": "100.0", "Preço": "1.5", "$ Prod.": "150.0", "% ICMS": "0.0",
            "ICMS": "0.0", "ICMSST": "0.0", "IPI": "0.0", "PIS": "3.15", "COFINS": "14.48", "Frete": "0.0",
            "$Desc.": "0.0", "$T": "150.0", "Utilização": "Compra para comercialização"}
    base.update(kw)
    return base


def _tabela() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Fabricante Exemplo"
    ws.append(["Código, dimensão e quantidade por caixa"])
    ws.append(["Produto:", "Curativo teste (exemplo)", None, "DI", 1.52])
    ws.append(["Registro ANVISA:", 12345, None, None, "NCM:", "3005.90.90", "Dolar", 6])
    ws.append(["Código", "Dimensões", "FOB USD", "CB", "Preço Unitário Distribuidor", "Preço Mínimo Cirurgica",
               "Preço Unitário mínimo Hospital", "Preço Mínimo Cliente Final/ Home Care/ Clínica",
               "Valor Liquido Nota Distribuidor", "Lucro Liquido Distribuidor", "Quantidade por caixa", "EAN"])
    ws.append(["XT 1010", "10x10 cm", 0.5, 4.56, 7.3, 10.2, 12.4, 18.2, 0, 0, 10, "789000000001"])
    ws.append(["XT 2020", "20x20 cm", "1.70", "#VALUE!", "#VALUE!", None, None, None, None, None, 5, ""])
    ws.append(["Produto: Outra linha (exemplo)"])
    ws.append(["Registro ANVISA:", None, None, None, "NCM:", None])
    ws.append(["Código", "Dimensões", "FOB USD", "CB", "Preço Unitário Distribuidor"])
    ws.append(["OL 5", "5 cm", 0.2, 1, 2.0])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_extrair_ref_e_ncm():
    assert imp.extrair_ref("FibAgEx 1010 - Fibrosol") == "FibAgEx 1010"
    assert imp.extrair_ref("JN150150 - Pharma Jelly") == "JN150150"
    assert imp.extrair_ref("Papel A4") == ""
    assert imp.extrair_ref("Pharmacoll Thick (1mm) - 10x10") == ""
    assert imp.normalizar_ref("Pad C Ag 1010") == imp.normalizar_ref("PadCAg1010")
    assert imp.formatar_ncm("30059090") == "3005.90.90"


def test_ler_tabela_dinamica():
    itens, avisos = imp.ler_tabela_dinamica(io.BytesIO(_tabela()))
    assert [i.codigo for i in itens] == ["XT 1010", "XT 2020", "OL 5"]
    a = itens[0]
    assert a.fob == Decimal("0.5") and a.fator_planilha == Decimal("1.52") and a.ncm == "3005.90.90"
    assert a.precos == {"DISTRIBUIDOR": Decimal("7.3"), "CIRURGICA": Decimal("10.2"), "HOSPITAL": Decimal("12.4"),
                        "CLINICA_HOMECARE": Decimal("18.2")}
    assert itens[1].fob == Decimal("1.70") and itens[1].precos == {}  # FOB como texto, preços com erro
    assert itens[2].familia == "Outra linha (exemplo)" and itens[2].fator_planilha == Decimal("1.52")
    assert any("texto" in av for av in avisos)


def test_ler_fluxis_rejeita_arquivo_errado():
    meta, linhas = imp.ler_fluxis(io.BytesIO(b'<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:'
                                             b'office:spreadsheet"><Worksheet><Table></Table></Worksheet></Workbook>'))
    with pytest.raises(ValueError):
        list(linhas)


def test_importacao_pela_tela(admin, comercial, consulta):
    r = admin.post("/importar/tabela", files={"arquivo": ("tabela.xlsx", _tabela())},
                   data={"fator_origem": "regra", "fator": "1.56"})
    assert r.status_code == 200 and "3 linhas importadas" in r.text
    entradas = _xml_fluxis("Entrada", [
        _linha(),
        _linha(NFe="200", **{"#Prod.": "9002", "Nome": "NB 77 - Atadura teste", "CFOP": "2.102", "Estado": "SP",
                             "Entidade": "Distribuidor Exemplo Ltda", "CpfCnpj": "00.000.000/0001-00",
                             "% ICMS": "12.0", "ICMS": "12.0", "Quant": "10.0", "$ Prod.": "100.0",
                             "ICMSST": "5.0", "Frete": "3.0"}),
        _linha(NFe="300", **{"#Prod.": "42", "Nome": "Papel A4", "CFOP": "1.556"}),
    ])
    r = admin.post("/importar/notas", files={"arquivo": ("entradas.xls", entradas)},
                   data={"criar_produtos": "on", "custos_nacionais": "on"})
    assert r.status_code == 200 and "3 linhas importadas" in r.text, r.text[:2000]
    # reimportar não duplica
    r = admin.post("/importar/notas", files={"arquivo": ("entradas.xls", entradas)}, data={"criar_produtos": "on"})
    assert "0 linhas importadas" in r.text and "3 já existentes" in r.text
    saidas = _xml_fluxis("Saída", [_linha(Tipo="S", NFe="900", CFOP="5.102", Entidade="Cliente Exemplo",
                                          **{"Preço": "8.0", "$ Prod.": "80.0", "Quant": "10.0"})])
    r = admin.post("/importar/notas", files={"arquivo": ("saidas.xls", saidas)}, data={"criar_produtos": "on"})
    assert "1 linhas importadas" in r.text

    from sqlalchemy import select
    from app import models as m
    from app.db import SessionLocal
    with SessionLocal() as db:
        p = db.scalar(select(m.Produto).where(m.Produto.ref_fornecedor == "XT 1010"))
        assert p.codigo_erp == "9001"  # a nota foi ligada ao produto da tabela pelo código do fabricante
        usd = [c for c in p.custos if c.moeda == "USD"]
        assert len(usd) == 1 and Decimal(str(usd[0].fator)) == Decimal("1.56")
        refs = db.scalars(select(m.PrecoReferencia).where(m.PrecoReferencia.produto_id == p.id)).all()
        assert {r.segmento for r in refs} == {"DISTRIBUIDOR", "CIRURGICA", "HOSPITAL", "CLINICA_HOMECARE"}
        nac = db.scalar(select(m.Produto).where(m.Produto.codigo_erp == "9002"))
        partes = {c.descricao.split(" (")[0]: Decimal(str(c.valor)) for c in nac.custos}
        assert partes["Preço de compra sem o ICMS destacado"] == Decimal("8.8")
        assert partes["ICMS destacado na compra"] == Decimal("1.2")
        assert partes["ICMS-ST pago na compra"] == Decimal("0.5")
        assert nac.origem_produto == "nacional"
        assert db.scalar(select(m.Produto).where(m.Produto.codigo_erp == "42")) is None  # uso e consumo
        pid = p.id
    r = admin.get("/notas/resumo")
    assert r.status_code == 200 and "XT 1010" in r.text
    assert admin.get(f"/notas?produto={pid}&formato=xlsx").status_code == 200
    assert "Cliente Exemplo" in admin.get("/notas?tipo=saida").text
    # perfil sem permissão de cadastro não importa
    assert consulta.post("/importar/custos_nacionais").status_code == 403
    assert comercial.get("/importar").status_code == 200


def test_arquivo_invalido_mostra_erro(admin):
    r = admin.post("/importar/notas", files={"arquivo": ("x.xls", b"isto nao e xml")}, data={})
    assert r.status_code == 200 and "msg erro" in r.text
