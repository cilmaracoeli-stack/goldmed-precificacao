from fastapi.testclient import TestClient


def test_tela_e_versoes(tmp_path, monkeypatch):
    from goldmed import banco
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "t.db"))
    from goldmed.app import app
    c = TestClient(app)
    assert c.get("/parametros").status_code == 200
    assert c.get("/inicio").status_code == 200
    v = c.get("/api/parametros").json()
    v["dados"]["federais"]["cbs"] = 0.104
    assert c.post("/api/parametros", json={"dados": v["dados"], "autor": "teste", "nota": "CBS Senado"}).status_code == 200
    assert c.get("/api/parametros").json()["dados"]["federais"]["cbs"] == 0.104
    r = c.post("/api/compor", json={"item": {"canal": "importado", "fob_usd": 10}, "venda": {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"}})
    assert r.json()["cbs_pct"] == 0.104


def test_migracao_acrescimo_22_para_10(tmp_path, monkeypatch):
    from goldmed import banco
    from goldmed.padroes import padroes
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "m.db"))
    antigo = padroes(); antigo["compra"]["cambio_acrescimo"] = 0.22
    banco.salvar(antigo, "Cilmara", "versão anterior")
    from goldmed.app import app
    c = TestClient(app)
    v = c.get("/api/parametros").json()
    assert v["dados"]["compra"]["cambio_acrescimo"] == 0.10 
    assert v["dados"]["compra"]["fator_cambio_logistica"] == 0.22 and v["dados"]["compra"]["fator_operacional"] == 0.20
    assert len(banco.historico()) == 3  # versão antiga + 2 migrações
    c.get("/api/parametros")
    assert len(banco.historico()) == 3  # só uma vez


def test_migracao_frete_vincula_cnpj_e_razao_social(tmp_path, monkeypatch):
    from goldmed import banco
    from goldmed.padroes import padroes
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "f.db"))
    antigo = padroes()
    antigo["compra"]["fornecedores_frete"] = [{"nome": "CIRÚRGICA FERNANDES", "regra": "pct", "pct": 0.02},
                                              {"nome": "POOLFIX", "regra": "media_se", "pct": 0.0}]
    banco.salvar(antigo, "Cilmara", "versão anterior")
    from goldmed.app import app
    c = TestClient(app)
    linhas = c.get("/api/parametros").json()["dados"]["compra"]["fornecedores_frete"]
    assert linhas[0]["cnpj"] == "61.418.042/0001-31" and linhas[0]["nome"].startswith("CIRURGICA FERNANDES")
    assert linhas[1]["chave"] == "09107943000192" and linhas[1]["nome"] == "POOLTEX INDUSTRIA E COMERCIO"
    assert "CNPJ" in banco.historico()[0]["nota"]
    lista = c.get("/api/fornecedores").json()
    assert len(lista) >= 30 and all(len(f["cnpj"]) in (0, 18) for f in lista)


def test_importa_fluxis_so_pj_de_compra(tmp_path, monkeypatch):
    from goldmed import banco
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "i.db"))
    cab = "".join(f"<Cell><Data>{h}</Data></Cell>" for h in ["#", "#Ent", "Entidade", "CpfCnpj", "Cidade", "Estado", "I.E", "Dt Emissão", "Utilização"])
    def linha(*v): return "<Row>" + "".join(f"<Cell><Data>{x}</Data></Cell>" for x in v) + "</Row>"
    xml = "<Row>" + cab + "</Row>" + linha(1, 9, "NOVO FORNECEDOR LTDA", "11.222.333/0001-81", "Curitiba", "PR", "", "2026-12-01T00:00:00", "Compra Mercadorias") \
        + linha(2, 8, "Fulano de Tal", "123.456.789-09", "BH", "MG", "", "2026-12-01T00:00:00", "Devolução de venda - Entrada") \
        + linha(3, 7, "OUTRA LTDA", "06.065.466/0001-51", "BH", "MG", "", "2026-12-01T00:00:00", "Compra Uso e Consumo")
    from goldmed.app import app
    c = TestClient(app)
    r = c.post("/api/fornecedores/importar", content=xml.encode()).json()
    assert r["novos"] == 1 and any(f["cnpj"] == "11.222.333/0001-81" for f in r["lista"])
    assert not any("Fulano" in f["razao_social"] or f["cnpj"] == "06.065.466/0001-51" for f in r["lista"])
    assert c.post("/api/fornecedores", json={"cnpj": "11.222.333/0001-80", "razao_social": "X LTDA"}).status_code == 400


def test_migracao_cbs_11_35_para_10_40(tmp_path, monkeypatch):
    from goldmed import banco
    from goldmed.padroes import padroes
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "c.db"))
    antigo = padroes(); antigo["federais"]["cbs"] = 0.1135
    banco.salvar(antigo, "Cilmara", "versão anterior")
    from goldmed.app import app
    v = TestClient(app).get("/api/parametros").json()
    assert v["dados"]["federais"]["cbs"] == 0.104


def test_margem_por_sku_permissao_e_uso_no_calculo(tmp_path, monkeypatch):
    from goldmed import banco
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "s.db"))
    from goldmed.app import app
    c = TestClient(app)
    assert c.get("/margens-sku").status_code == 200
    skus = c.get("/api/skus").json()
    assert {"1108", "1161", "1109", "1110", "2215", "2216", "823"} <= {p["codigo"] for p in skus}
    linhas = {"hospital": {"mc_min": 0.20, "mc": 0.30, "mc_max": 0.35}}
    corpo = {"perfil": "comercial", "autor": "X", "linhas": linhas}
    assert c.post("/api/skus/1108/margens", json=corpo).status_code == 403
    assert c.post("/api/skus/1108/margens", json={**corpo, "perfil": "diretoria", "linhas": {"hospital": {"mc_min": 0.4, "mc": 0.3}}}).status_code == 400
    r = c.post("/api/skus/1108/margens", json={**corpo, "perfil": "diretoria", "aplicar_em": ["1108", "1161"]}).json()
    assert r["gravados"] == ["1108", "1161"]
    item = {"canal": "importado", "fob_usd": 1.11, "codigo": "1108"}
    d = c.post("/api/compor", json={"item": item, "venda": {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"}}).json()
    assert d["tabela"]["mc_padrao"] == 0.30 and d["tabela"]["origem"] == "SKU"
    assert [p for p in d["partes"] if p["k"] == "mc"][0]["pct"] == 0.30
    outro = c.post("/api/compor", json={"item": item, "venda": {"uf": "MG", "perfil": "pj_cf", "cliente": "clinica"}}).json()
    assert outro["tabela"]["origem"] == "tipo de cliente"
    assert c.get("/api/skus/1161/historico").json()[0]["autor"] == "X"


def test_importa_skus_novos_do_fluxis_e_cadastro_manual(tmp_path, monkeypatch):
    from goldmed import banco, skus
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "p.db"))
    monkeypatch.setattr(skus, "BASE_LOCAL", str(tmp_path / "nao_existe.json"))
    cab = "".join(f"<Cell><Data>{h}</Data></Cell>" for h in ["#", "#Ent", "Entidade", "CpfCnpj", "Cidade", "Estado", "Dt Emissão", "Utilização", "#Prod.", "Nome", "NCM", "CFOP", "UN", "Preço", "% ICMS"])
    def linha(*v): return "<Row>" + "".join(f"<Cell><Data>{x}</Data></Cell>" for x in v) + "</Row>"
    xml = "<Row>" + cab + "</Row>" + linha(1, 9, "FORN LTDA", "11.222.333/0001-81", "X", "SP", "2026-12-01T00:00:00", "Compra Mercadorias", "9999", "PRODUTO NOVO", "30059090", "2102", "Un", "10.5", "12") \
        + linha(2, 9, "FORN LTDA", "11.222.333/0001-81", "X", "SP", "2026-12-01T00:00:00", "Compra Uso e Consumo", "8888", "CANETA", "", "2102", "Un", "1", "0")
    from goldmed.app import app
    c = TestClient(app)
    r = c.post("/api/skus/importar", content=xml.encode()).json()
    assert r["novos"] == 1
    p = next(x for x in r["produtos"] if x["codigo"] == "9999")
    assert p["nf_valor"] == 10.5 and p["aliq_icms_compra"] == 0.12 and p["canal"] == "nacional"
    assert not any(x["codigo"] == "8888" for x in r["produtos"])
    assert c.post("/api/skus/importar", content=xml.encode()).json()["novos"] == 0
    assert c.post("/api/skus", json={"perfil": "comercial", "codigo": "7777", "descricao": "X"}).status_code == 403
    ok = c.post("/api/skus", json={"perfil": "diretoria", "codigo": "7777", "descricao": "Curativo teste", "canal": "importado", "fob_usd": 1.2}).json()
    assert ok["produto"]["fob_usd"] == 1.2
    assert c.post("/api/skus", json={"perfil": "diretoria", "codigo": "7777", "descricao": "dup"}).status_code == 400


def test_base_local_vincula_importados_e_anvisa_goldmed(tmp_path, monkeypatch):
    import json
    from goldmed import banco, skus
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "v.db"))
    base = tmp_path / "base.json"
    base.write_text(json.dumps([{"codigo": "1100", "descricao": "Silo1010 - Silotull", "canal": "importado", "fob_usd": 0.47}]), encoding="utf-8")
    monkeypatch.setattr(skus, "BASE_LOCAL", str(base))
    skus.semear()
    # o arquivo da base atualizado (vínculo à tabela de importados) completa o SKU já cadastrado
    base.write_text(json.dumps([{"codigo": "1100", "descricao": "Silo1010 - Silotull", "canal": "importado", "fob_usd": 0.474,
                                 "anvisa": "81606090038", "codigo_fornecedor": "Silo 1010", "linha": "Silotull"},
                                {"codigo": "1178", "descricao": "DOCETAXEL", "canal": "importado", "fora_da_lista": True},
                                {"codigo": "PP-SILO7550", "descricao": "Silo 7550 - Silotull", "canal": "importado", "sem_sku": True, "fob_usd": 0.172}]), encoding="utf-8")
    skus.semear()
    ps = {p["codigo"]: p for p in skus.listar()}
    assert ps["1100"]["anvisa"] == "81606090038" and ps["1100"]["fob_usd"] == 0.474
    assert ps["PP-SILO7550"]["sem_sku"] and "1178" not in ps
    # registro com raiz 816060900 = importado GoldMed (regime especial), mesmo se vier como nacional
    assert skus.anvisa_da_descricao("POREPU1020 - rms: 816060090019") == "81606090019"
    assert skus.anvisa_da_descricao("RMS 10150470516") is None
    p = skus.marcar_goldmed({"codigo": "x", "descricao": "IVFS79 - RMS:81606090022", "canal": "nacional"})
    assert p["canal"] == "importado" and p["regime_especial"] and p["anvisa_goldmed"]
    assert skus.marcar_goldmed({"codigo": "y", "descricao": "Curativo Pharmapore RMS 10150470516", "canal": "nacional"})["canal"] == "nacional"


def _base_clientes(tmp_path, monkeypatch):
    import json
    from goldmed import banco, clientes, skus
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "c.db"))
    monkeypatch.setattr(skus, "BASE_LOCAL", str(tmp_path / "nao_existe.json"))
    base = [
        {"cnpj": "18715383000140", "razao_social": "MUNICIPIO DE BELO HORIZONTE", "uf": "MG", "tipo_cliente": "licitacao", "orgao_publico": "provavel",
         "redutor_gov": True, "cebas": False, "simples": "nao_verificado", "contribuinte": False, "isento_icms": False},
        {"cnpj": "19843929000100", "razao_social": "FUNDACAO HOSPITALAR DO ESTADO DE MINAS GERAIS", "uf": "MG", "tipo_cliente": "licitacao",
         "orgao_publico": "provavel", "redutor_gov": True, "isento_icms": False, "contribuinte": False, "simples": "nao_verificado"},
        {"cnpj": "11222333000181", "razao_social": "CLINICA TESTE LTDA", "uf": "SP", "tipo_cliente": "clinica", "simples": "sim", "simples_confirmado": True,
         "contribuinte": False, "orgao_publico": "nao"},
    ]
    (tmp_path / "cli.json").write_text(json.dumps(base), encoding="utf-8")
    (tmp_path / "vendas.json").write_text(json.dumps({"itens": [{"codigo": "1108", "cliente": "11222333000181", "q": 10, "v": 300, "n": 2, "ult": "2026-11-30"},
                                                                {"codigo": "1108", "cliente": "PF", "q": 1, "v": 50, "n": 1, "ult": "2026-10-01"}]}), encoding="utf-8")
    monkeypatch.setattr(clientes, "BASE_LOCAL", str(tmp_path / "cli.json"))
    monkeypatch.setattr(clientes, "VENDAS_LOCAL", str(tmp_path / "vendas.json"))
    from goldmed.app import app
    return TestClient(app)


def test_tabela_por_tipo_cnpj_e_pf(tmp_path, monkeypatch):
    c = _base_clientes(tmp_path, monkeypatch)
    assert c.get("/tabela-precos").status_code == 200 and c.get("/clientes").status_code == 200
    t = c.post("/api/tabela", json={"modo": "tipo", "tipo": "clinica", "uf": "SP", "q": "1108"}).json()
    l = t["linhas"][0]
    assert l["codigo"] == "1108" and abs(l["total"] - l["preco"] - l["cbs"]) < 1e-9 and l["difal"] > 0
    assert l["cbs"] < l["preco"] * l["cbs_pct"]  # ICMS e DIFAL fora da base da CBS
    assert l["media_2026"]["media"] == 30.0 and t["contexto"]["pedido_minimo"] == 1500
    # CNPJ: cliente do Simples confirmado, média do próprio cliente, sem alerta de regime
    t = c.post("/api/tabela", json={"modo": "cnpj", "cnpj": "11.222.333/0001-81", "q": "1108"}).json()
    assert t["linhas"][0]["media_cliente"]["media"] == 30.0 and "Simples" in t["contexto"]["cliente"]["simples_info"]
    assert not any("Simples" in a for a in t["contexto"]["avisos"])
    # órgão municipal: redutor na CBS e alerta de regime não confirmado
    t = c.post("/api/tabela", json={"modo": "cnpj", "cnpj": "18715383000140", "q": "1108"}).json()
    assert t["linhas"][0]["cbs_pct"] < 0.104 and any("Simples" in a for a in t["contexto"]["avisos"])
    t = c.post("/api/tabela", json={"modo": "pf", "uf": "MG", "q": "1108"}).json()
    assert t["linhas"][0]["media_2026"]["media"] == 50.0


def test_relacao_sef_mg_isencao_item_114_e_cadastro(tmp_path, monkeypatch):
    c = _base_clientes(tmp_path, monkeypatch)
    c.get("/clientes")
    csv = "CNPJ;Entidade;Classificação\n19.843.929/0001-00;FHEMIG;Fundação\n17.309.790/0001-94;CEMIG;Sociedade de Economia Mista\n"
    r = c.post("/api/clientes/relacao-sef", content=csv.encode(), headers={"x-autor": "Cilmara"}).json()
    assert r["marcados"] == 1 and r["cnpjs_na_relacao"] == 2
    assert not c.get("/api/clientes/18715383000140").json()["isento_icms"]  # município não está na relação estadual
    fh = c.get("/api/clientes/19843929000100").json()
    assert fh["isento_icms"] and fh["redutor_gov"] and fh["isento_conferido"]
    t = c.post("/api/tabela", json={"modo": "cnpj", "cnpj": "19843929000100", "q": "1108"}).json()
    l = t["linhas"][0]
    assert t["contexto"]["venda"]["perfil"] == "pj_exon" and l["exon"]["com_icms"] > l["preco"]
    # novo CNPJ
    assert c.post("/api/clientes", json={"cnpj": "11222333000180", "razao_social": "X", "uf": "MG", "autor": "A"}).status_code == 400
    ok = c.post("/api/clientes", json={"cnpj": "11.444.777/0001-61", "razao_social": "HOSPITAL NOVO", "uf": "BA", "tipo_cliente": "hospital", "autor": "A"})
    assert ok.status_code == 200 and ok.json()["uf"] == "BA"
    s = c.post("/api/clientes/11444777000161", json={"autor": "A", "cebas": True, "tipo_cliente": "hospital", "uf": "BA"}).json()
    assert s["cebas"] and s["historico"][0]["autor"] == "A"


def test_consulta_publica_cnpj_interpreta_natureza_e_simples():
    from goldmed import clientes
    s = clientes.interpretar_consulta({"razao_social": "MUNICIPIO X", "uf": "MG", "codigo_natureza_juridica": 1244, "natureza_juridica": "Município",
                                       "opcao_pelo_simples": False, "opcao_pelo_mei": False})
    assert s["redutor_gov"] and s["orgao_publico"] == "sim" and s["simples"] == "nao"
    s = clientes.interpretar_consulta({"codigo_natureza_juridica": 2011, "opcao_pelo_simples": None})
    assert s["orgao_publico"] == "conferir" and "simples" not in s
    assert clientes.interpretar_consulta({"codigo_natureza_juridica": 2062, "opcao_pelo_simples": True})["simples"] == "sim"


def test_lista_cebas_siscebas_troca_provavel_pela_situacao(tmp_path, monkeypatch):
    c = _base_clientes(tmp_path, monkeypatch)
    from goldmed import clientes
    monkeypatch.setattr(clientes, "LISTA_CEBAS_LOCAL", str(tmp_path / "nao_tem.xls"))
    c.get("/clientes")
    csv = ("CNPJ REQUERENTE;NOME;UF;CEBAS;SITUAÇÃO ATUAL;DATA FINAL DA VIGÊNCIA;NÚMERO DA PORTARIA;DATA ATUALIZAÇÃO\n"
           "11.222.333/0001-81;CLINICA;SP;NÃO;PUBLICADO INDEFERIDO;-;-;10/12/2026\n"
           "11.222.333/0001-81;CLINICA;SP;SIM;PUBLICADO DEFERIDO - VIGENTE;31/12/2027;123;10/12/2026\n")
    assert c.post("/api/clientes/lista-cebas", content=csv.encode()).status_code == 400  # sem nome
    r = c.post("/api/clientes/lista-cebas", content=csv.encode(), headers={"x-autor": "Cilmara"}).json()
    assert r["com_cebas"] == 1
    cl = c.get("/api/clientes/11222333000181").json()
    assert cl["cebas"] and cl["cebas_conferido"] and "2027" in cl["cebas_situacao"]
    t = c.post("/api/tabela", json={"modo": "cnpj", "cnpj": "11222333000181", "q": "1108"}).json()
    assert not any("CEBAS" in a for a in t["contexto"]["avisos"])


def test_alerta_atualizar_lista_cebas(tmp_path, monkeypatch):
    from datetime import date, timedelta
    c = _base_clientes(tmp_path, monkeypatch)
    from goldmed import banco, clientes
    monkeypatch.setattr(clientes, "LISTA_CEBAS_LOCAL", str(tmp_path / "nao_tem.xls"))
    c.get("/clientes")
    assert clientes.alerta_lista_cebas()["alertas"]  # nunca importada
    venc = (date.today() + timedelta(days=20)).strftime("%d/%m/%Y")
    csv = ("CNPJ REQUERENTE;NOME;CEBAS;SITUAÇÃO ATUAL;DATA FINAL DA VIGÊNCIA;DATA ATUALIZAÇÃO\n"
           f"11.222.333/0001-81;CLINICA;SIM;PUBLICADO DEFERIDO - VIGENTE;{venc};10/12/2026\n")
    c.post("/api/clientes/lista-cebas", content=csv.encode(), headers={"x-autor": "Cilmara"})
    a = clientes.alerta_lista_cebas()
    assert a["dias"] == 0 and a["vencendo"] == 1 and len(a["alertas"]) == 1
    assert any("vence em" in x for x in c.post("/api/tabela", json={"modo": "cnpj", "cnpj": "11222333000181", "q": "1108"}).json()["contexto"]["avisos"])
    assert clientes.alerta_lista_cebas(date.today() + timedelta(days=31))["alertas"][0].startswith("Lista do CEBAS-Saúde importada há 31 dias")
    assert "CEBAS" in c.get("/inicio").text


def test_proposta_licitacao_exonerada_e_direta(tmp_path, monkeypatch):
    c = _base_clientes(tmp_path, monkeypatch)
    assert c.get("/propostas").status_code == 200
    # licitação com ICMS exonerado para órgão estadual de MG
    corpo = {"vendedor_nome": "Evandro", "tipo": "licitacao_exon", "modo": "cnpj", "cnpj": "19843929000100", "processo": "Pregão 37/2026", "capag": "B",
             "itens": [{"codigo": "1108", "qtd": 10}, {"codigo": "NAOEXISTE", "qtd": 1}]}
    r = c.post("/api/propostas/calcular", json=corpo).json()
    l = r["linhas"][0]
    assert r["venda"]["cliente"] == "licitacao" and l["exon"] and l["icms_rs"] == 0
    assert abs(l["exon"]["com_icms"] * 0.82 - l["preco"]) < 1e-6 and "erro" in r["linhas"][1]
    assert any("órgão estadual" in a for a in r["avisos"])
    # preço digitado abaixo do mínimo: margem recalculada e alerta
    corpo["itens"] = [{"codigo": "1108", "qtd": 10, "preco": l["preco_minimo"] * 0.9}]
    r2 = c.post("/api/propostas/calcular", json=corpo).json()
    l2 = r2["linhas"][0]
    assert r2["bloqueio"] and "abaixo do mínimo" in l2["motivo_bloqueio"]
    bloq = {"autor": "T", "proposta": {**corpo, "situacao": "enviada"}}
    assert c.post("/api/propostas", json=bloq).status_code == 400
    sb = c.post("/api/propostas", json={"autor": "T", "proposta": {**corpo, "situacao": "rascunho"}}).json()
    assert c.get(f"/propostas/{sb['id']}/imprimir").status_code == 409
    assert l2["abaixo_minimo"] and l2["mc_aplicada"] < l["mc_aplicada"] and abs(l2["preco"] - l["preco_minimo"] * 0.9) < 1e-6
    # licitação exonerada fora de MG é recusada
    assert c.post("/api/propostas/calcular", json={**corpo, "modo": "tipo", "cnpj": None, "uf": "SP"}).status_code == 400
    # proposta direta para clínica em SP: DIFAL na linha e CBS sem ICMS/DIFAL na base
    d = c.post("/api/propostas/calcular", json={"tipo": "direta", "modo": "cnpj", "cnpj": "11222333000181", "itens": [{"codigo": "1108", "qtd": 5}]}).json()
    ld = d["linhas"][0]
    assert ld["difal_pct"] > 0 and ld["difal_rs"] > 0
    assert abs(ld["base_cbs"] - (ld["preco"] - ld["icms_rs"] - ld["difal_rs"])) < 1e-6
    assert abs(d["totais"]["total_un"] - 5 * (ld["preco"] + ld["cbs_rs"] + ld["st_rs"])) < 1e-6
    # salvar exige nome; depois numera e imprime
    assert c.post("/api/propostas", json={"proposta": {"tipo": "direta", "modo": "cnpj", "cnpj": "11222333000181", "itens": [{"codigo": "1108", "qtd": 5}]}}).status_code == 400
    s = c.post("/api/propostas", json={"autor": "Teste", "proposta": {"vendedor_nome": "Evandro", "tipo": "direta", "modo": "cnpj", "cnpj": "11222333000181", "itens": [{"codigo": "1108", "qtd": 5}]}}).json()
    assert s["numero"].endswith("-0002") and len(s["lista"]) == 2
    h = c.get(f"/propostas/{s['id']}/imprimir")
    assert h.status_code == 200 and "PROPOSTA COMERCIAL" in h.text and "CLINICA TESTE" in h.text and "DIFAL" in h.text


def test_proposta_ganha_exige_pedido_fluxis(tmp_path, monkeypatch):
    c = _base_clientes(tmp_path, monkeypatch)
    prop = {"vendedor_nome": "Evandro", "tipo": "direta", "modo": "cnpj", "cnpj": "11222333000181", "itens": [{"codigo": "1108", "qtd": 5}], "situacao": "ganha"}
    r = c.post("/api/propostas", json={"autor": "T", "proposta": prop})
    assert r.status_code == 400 and "pedido" in r.json()["erro"]
    s = c.post("/api/propostas", json={"autor": "T", "proposta": {**prop, "pedido_fluxis": "10536"}}).json()
    assert s["lista"][0]["pedido_fluxis"] == "10536"
    assert c.get("/api/propostas?q=10536").json()[0]["id"] == s["id"]
    # o mesmo pedido não pode ir para outra proposta
    r2 = c.post("/api/propostas", json={"autor": "T", "proposta": {**prop, "pedido_fluxis": "10536"}})
    assert r2.status_code == 400 and s["numero"] in r2.json()["erro"]
    assert "Pedido nº 10536" in c.get(f"/propostas/{s['id']}/imprimir").text


def test_perfil_comercial_sem_parametros_e_margens(tmp_path, monkeypatch):
    from goldmed import acesso
    c = _base_clientes(tmp_path, monkeypatch)
    monkeypatch.setattr(acesso, "SENHA", "segredo")
    # sem cookie, com senha configurada: entra como Comercial
    assert c.get("/parametros").status_code == 403 and c.get("/margens-sku").status_code == 403
    assert c.get("/api/parametros").status_code == 403
    assert c.post("/api/skus/1108/margens", json={"perfil": "diretoria"}).status_code == 403
    h = c.get("/inicio").text
    assert 'href="/parametros"' not in h and 'href="/margens-sku"' not in h
    assert c.get("/tabela-precos").status_code == 200 and c.get("/propostas").status_code == 200
    # Diretoria precisa da senha
    assert c.post("/api/perfil", json={"perfil": "diretoria", "senha": "errada"}).status_code == 403
    assert c.post("/api/perfil", json={"perfil": "diretoria", "senha": "segredo"}).status_code == 200
    assert c.get("/parametros").status_code == 200 and 'href="/margens-sku"' in c.get("/inicio").text
    # volta para Comercial sem senha
    assert c.post("/api/perfil", json={"perfil": "comercial"}).status_code == 200
    assert c.get("/margens-sku").status_code == 403


def test_membracel_isento_em_todas_as_ufs():
    from goldmed import motor, padroes, propostas
    P = padroes.padroes(); P["compra"]["ptax"] = None
    p = {"codigo": "1842", "canal": "nacional", "descricao": "MEMBRACEL - 7,5X10CM", "nf_valor": 319.82, "aliq_icms_compra": 0.0, "enquadramento": "anexo_iv"}
    for uf, perfil in (("MG", "pj_cf"), ("SP", "pj_cf"), ("BA", "pj_rev")):
        d = motor.compor(P, propostas.item_do_produto(p), {"uf": uf, "perfil": perfil, "cliente": "hospital"})
        assert d["icms_destacado_pct"] == 0 and d["difal_pct"] == 0 and d["st_venda"] == 0 and "01/99" in d["regra_icms"]


def test_simples_com_regime_regular_ibs_cbs(tmp_path, monkeypatch):
    """Cilmara 11/12: Simples tem duas opções; com regime regular de IBS/CBS o cliente credita a CBS (custo = preço sem CBS)."""
    from goldmed import clientes
    c = _base_clientes(tmp_path, monkeypatch)
    c.get("/clientes")
    t1 = c.post("/api/tabela", json={"modo": "cnpj", "cnpj": "11222333000181", "q": "1108"}).json()
    assert "total com CBS" in t1["contexto"]["cliente"]["simples_info"]
    r = c.post("/api/clientes/11222333000181", json={"autor": "A", "simples": "sim_regular", "simples_confirmado": True})
    assert r.status_code == 200 and r.json()["simples"] == "sim_regular"
    t2 = c.post("/api/tabela", json={"modo": "cnpj", "cnpj": "11222333000181", "q": "1108"}).json()
    assert "preço sem CBS" in t2["contexto"]["cliente"]["simples_info"] and "regime regular" in t2["contexto"]["cliente"]["simples_info"]
    assert abs(t2["linhas"][0]["preco"] - t1["linhas"][0]["preco"]) < 1e-9  # preço da GoldMed não muda
    assert clientes.estatisticas()["simples_regular"] == 1
    assert c.post("/api/clientes/11222333000181", json={"autor": "A", "simples": "outro"}).json()["simples"] == "nao_verificado"


def test_proposta_vendedor_e_frete_cif_distribuidor(tmp_path, monkeypatch):
    """Cilmara 11/12: vendedor responsável na proposta (lista de representantes/externos) e frete CIF p/ distribuidor > R$ 5.000 sem CBS."""
    c = _base_clientes(tmp_path, monkeypatch)
    c.get("/propostas")
    base = {"tipo": "direta", "modo": "tipo", "tipo_cliente": "rev_atac", "uf": "SP", "itens": [{"codigo": "1108", "qtd": 10}]}
    r = c.post("/api/propostas/calcular", json=base).json()
    assert r["frete"]["distribuidor"] and r["frete"]["modalidade"] == "FOB" and r["totais"]["preco"] < 5000
    assert any("frete FOB" in a for a in r["avisos"])
    un = r["linhas"][0]["preco"]
    qtd = int(5000 / un) + 1
    r = c.post("/api/propostas/calcular", json={**base, "itens": [{"codigo": "1108", "qtd": qtd}]}).json()
    assert r["totais"]["preco"] > 5000 and r["frete"]["modalidade"] == "CIF"
    # outro tipo de cliente segue o pedido mínimo da UF
    r = c.post("/api/propostas/calcular", json={**base, "tipo_cliente": "hospital"}).json()
    assert not r["frete"]["distribuidor"]
    # vendedor obrigatório; nome da lista define o perfil de comissão
    s = c.post("/api/propostas", json={"proposta": base, "autor": "Ana"})
    assert s.status_code == 400 and "vendedor" in s.json()["erro"].lower()
    s = c.post("/api/propostas", json={"proposta": {**base, "vendedor_nome": "Evandro", "vendedor": "interno"}, "autor": "Ana"}).json()
    d = c.get(f"/api/propostas/{s['id']}").json()
    assert d["vendedor_nome"] == "Evandro" and d["calculo"]["venda"]["vendedor"] == "representante"
    assert any(p["vendedor_nome"] == "Evandro" for p in c.get("/api/propostas?q=Evandro").json())
    html = c.get(f"/propostas/{s['id']}/imprimir").text
    assert "Pedido mínimo para frete CIF" in html and "5.000,00" in html and "frete FOB" in html
    assert "<b>Evandro</b> – Representante comercial" in html and "Cilmara Lage" not in html.split('class="assin"')[1].split("rodape")[0]
    assert "60 (sessenta) dias" in c.get("/propostas").text
    assert "Pedido mínimo com frete incluso" not in html
    t = c.post("/api/tabela", json={"modo": "tipo", "tipo": "rev_atac", "uf": "SP", "q": "1108"}).json()
    assert t["contexto"]["pedido_minimo"] == 5000

    assert 'value="Evandro"' in c.get("/propostas").text  # lista de representantes/externos na Diretoria


def test_vendedor_responsavel_qualquer_vendedor(tmp_path, monkeypatch):
    """Cilmara 11/12: na Diretoria, o campo Vendedor responsável aceita qualquer vendedor (perfis + Fluxis + digitado)."""
    import copy, json
    from goldmed import propostas, padroes, clientes
    P = copy.deepcopy(padroes.PADROES)
    assert propostas.perfil_do_vendedor(P, "Evandro Hintz") == "representante"
    assert propostas.perfil_do_vendedor(P, "HOSMED DISTRIBUIDORA LTDA") == "representante"
    assert propostas.perfil_do_vendedor(P, "Fulana de Tal") is None
    emp = propostas.empresa()
    assert propostas.assinatura(P, {"vendedor_nome": "Cilmara Coeli Moraes Lage"}, emp)["nome"] == emp["assinante"]
    a = propostas.assinatura(P, {"vendedor_nome": "Fulana de Tal", "vendedor": "interno"}, emp)
    assert a["nome"] == "Fulana de Tal" and a["cargo"] == "Vendedor interno"
    # vendedor do cadastro do Fluxis entra na lista e é sugerido pelo cliente
    monkeypatch.setattr(clientes, "BASE_LOCAL", str(tmp_path / "cli.json"))
    (tmp_path / "cli.json").write_text(json.dumps([{"cnpj": "11222333000181", "razao_social": "CLINICA TESTE LTDA", "uf": "SP", "tipo_cliente": "clinica",
                                                    "simples": "nao", "vendedor": "Fulana de Tal"}]), encoding="utf-8")
    from goldmed import banco, skus
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "v.db"))
    monkeypatch.setattr(skus, "BASE_LOCAL", str(tmp_path / "nao_existe.json"))
    monkeypatch.setattr(clientes, "VENDAS_LOCAL", str(tmp_path / "nao_existe2.json"))
    from fastapi.testclient import TestClient
    from goldmed.app import app
    c = TestClient(app)
    html = c.get("/propostas").text
    assert 'value="Fulana de Tal"' in html and 'value="Evandro"' in html
    r = c.post("/api/propostas/calcular", json={"tipo": "direta", "modo": "cnpj", "cnpj": "11222333000181", "itens": [{"codigo": "1108", "qtd": 1}]}).json()
    assert r["cliente"]["vendedor_fluxis"] == "Fulana de Tal"


def test_importado_por_terceiros_icms_4_fora_de_mg():
    """Cilmara 11/12 (SKU 1995 Missner): nacional comprado com ICMS de 4% é importado por terceiros -> vende p/ fora de MG com 4%."""
    import copy
    from goldmed import skus, propostas, padroes, motor
    p = {"codigo": "1995", "canal": "nacional", "descricao": "CURATIVO ALGINATO", "nf_valor": 19.587, "aliq_icms_compra": 0.04,
         "fornecedor": "MISSNER & MISSNER LTDA", "enquadramento": "geral"}
    assert skus.origem_importada(p) and not skus.origem_importada({**p, "aliq_icms_compra": 0.12})
    assert not skus.origem_importada({**p, "origem_importada": False})
    P = copy.deepcopy(padroes.PADROES)
    it = propostas.item_do_produto(p)
    d = motor.compor(P, it, {"uf": "SP", "perfil": "pj_rev", "cliente": "rev_atac"})
    assert abs(d["icms_destacado_pct"] - 0.04) < 1e-9
    d = motor.compor(P, it, {"uf": "MG", "perfil": "pj_rev", "cliente": "rev_atac"})
    assert abs(d["icms_destacado_pct"] - 0.18) < 1e-9


def test_cadastro_produto_e_proposta_fornecedor(tmp_path, monkeypatch):
    """Cilmara 11/12: editar cadastro do produto (Diretoria) e proposta de fornecedor com antes × depois."""
    import json
    from goldmed import banco, skus, clientes, compras
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "f.db"))
    base = [{"codigo": "1995", "descricao": "CURATIVO ALGINATO PRATA 10x10", "canal": "nacional", "ncm": "30059090", "un": "Un",
             "fornecedor": "MISSNER & MISSNER LTDA", "nf_valor": 19.587, "aliq_icms_compra": 0.04, "enquadramento": "geral", "sem_custo": False}]
    (tmp_path / "p.json").write_text(json.dumps(base), encoding="utf-8")
    monkeypatch.setattr(skus, "BASE_LOCAL", str(tmp_path / "p.json"))
    monkeypatch.setattr(clientes, "BASE_LOCAL", str(tmp_path / "nao.json"))
    from fastapi.testclient import TestClient
    from goldmed.app import app
    c = TestClient(app)
    assert c.get("/propostas-fornecedores").status_code == 200
    # edição do cadastro
    r = c.post("/api/skus/1995/cadastro", json={"campos": {"nf_valor": "21,50", "enquadramento": "anexo_iv"}, "autor": "Cilmara"})
    assert r.status_code == 200 and set(r.json()["alterados"]) == {"nf_valor", "enquadramento"}
    p = banco.obter_produto("1995")
    assert p["nf_valor"] == 21.5 and "nf_valor" in p["_editados"]
    skus.semear()  # recarga da base não desfaz a edição
    assert banco.obter_produto("1995")["nf_valor"] == 21.5
    assert c.get("/api/skus/1995/cadastro").json()["historico"][0]["autor"] == "Cilmara"
    # proposta de fornecedor: lê colado, prévia, aplica
    txt = ("SKU\tCódigo\tDescrição\tNCM\tUN\tPreço unit.\tICMS %\tIPI %\tcClassTrib\n"
           "1995\tPA0896\tCURATIVO ALGINATO PRATA 10x10\t30059090\tUn\t22,00\t4\t0\t000001\n"
           "\tPA0900\tESPUMA NOVA 10x10\t30059090\tCx\t15,00\t12\t\t999999\n")
    itens = c.post("/api/compras/ler", content=txt.encode()).json()["itens"]
    pv = c.post("/api/compras/previa", json={"fornecedor": "MISSNER & MISSNER LTDA", "itens": itens}).json()
    l1, l2 = pv["linhas"]
    assert l1["status"] == "atualiza" and any(m["campo"] == "nf_valor" and m["antes"] == 21.5 and m["depois"] == 22.0 for m in l1["mudancas"])
    assert l1["trib_validada"] and l1["campos"]["enquadramento"] == "geral"
    assert l1["ref_depois"]["hosp_mg"] > l1["ref_antes"]["hosp_mg"] * 0.9
    assert l2["status"] == "novo" and not l2["trib_validada"] and l2["avisos"]
    assert banco.obter_produto("1995")["nf_valor"] == 21.5  # prévia não grava
    a = c.post("/api/compras/aplicar", json={"cab": {"fornecedor": "MISSNER & MISSNER LTDA", "numero": "123", "itens": itens}, "autor": "Cilmara",
                                            "escolhas": [{"n": 1, "aplicar": True}, {"n": 2, "aplicar": True, "sku": "2501", "enquadramento": "anexo_iv"}]}).json()
    assert a["novos"] == 1 and a["atualizados"] == 1
    assert banco.obter_produto("1995")["nf_valor"] == 22.0 and banco.obter_produto("2501")["enquadramento"] == "anexo_iv"
    assert c.get("/api/compras").json()[0]["numero"] == "123"
    # perfil comercial não grava
    c.cookies.set("gm_perfil", "comercial.x")
    monkeypatch.setattr(__import__("goldmed.acesso", fromlist=["x"]), "SENHA", "s")
    assert c.post("/api/compras/aplicar", json={}).status_code == 403


def test_le_pdf_de_proposta_do_fornecedor():
    """Cilmara 11/12: o fornecedor manda a proposta em PDF (layout tipo Cirúrgica Fernandes)."""
    import io
    import pytest
    pytest.importorskip("pdfplumber")
    rl = pytest.importorskip("reportlab.pdfgen.canvas")
    from goldmed import compras
    buf = io.BytesIO()
    c = rl.Canvas(buf)
    c.setFont("Helvetica", 7)
    c.drawString(40, 800, "Proposta de Venda - Número S999001")
    c.drawString(40, 790, "CNPJ: 61.418.042/0001-31   Cliente CNPJ 28.215.470/0001-91")
    y = 760
    for x, t in [(40, "N°"), (60, "Código"), (110, "Descrição"), (260, "Un"), (285, "Qtd"), (320, "Vl. Unitário"), (380, "Vl. Total"), (430, "%ICMS"), (465, "%IPI")]:
        c.drawString(x, y, t)
    for y, linha in [(748, [(40, "10"), (60, "IVFS.67"), (110, "CURATIVO TRANSP. IV 6X7CM CX/100"), (260, "CX"), (285, "32"), (320, "R$ 59,40000"), (380, "R$ 1.900,80"), (432, "4,00"), (467, "0")]),
                     (740, [(110, "PHARMAPORE")]),
                     (700, [(40, "Valor Líquido R$ 1.900,80")])]:
        for x, t in linha:
            c.drawString(x, y, t)
    c.save()
    r = compras.ler_pdf(buf.getvalue())
    assert r["cnpj_fornecedor"] == "61418042000131" and r["numero"] == "S999001"
    (it,) = r["itens"]
    assert it["codigo_fornecedor"] == "IVFS.67" and it["un"] == "CX" and it["preco"] == "59,4" and it["icms"] == "4" and it["ipi"] == "0"
    assert it["descricao"] == "CURATIVO TRANSP. IV 6X7CM CX/100 PHARMAPORE"
    assert compras._br("1.400,00") == 1400 and compras._br("0.00") == 0 and compras._br("100") == 100


def test_obsoleto_e_caixa_para_unidade(tmp_path, monkeypatch):
    """Cilmara 11/12: item obsoleto sai da tabela e das propostas; proposta em CX/100 vira preço por unidade."""
    import json
    from goldmed import banco, skus, clientes
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "o.db"))
    base = [{"codigo": "2063", "descricao": "CURATIVO TRANSP. IV 6X7CM CX/100 PHARMAPORE", "canal": "nacional", "ncm": "30059090", "un": "Un",
             "fornecedor": "CIRURGICA FERNANDES C.MAT.CIR.HO.SO.LTDA", "nf_valor": 0.6108, "aliq_icms_compra": 0.04, "enquadramento": "geral", "sem_custo": False},
            {"codigo": "1132", "descricao": "IVFS657ADV CURATIVO", "canal": "nacional", "ncm": "30059090", "un": "Un", "fornecedor": "NATEK",
             "nf_valor": 1.26, "aliq_icms_compra": 0.12, "enquadramento": "geral", "sem_custo": False}]
    (tmp_path / "p.json").write_text(json.dumps(base), encoding="utf-8")
    monkeypatch.setattr(skus, "BASE_LOCAL", str(tmp_path / "p.json"))
    monkeypatch.setattr(clientes, "BASE_LOCAL", str(tmp_path / "nao.json"))
    from fastapi.testclient import TestClient
    from goldmed.app import app
    c = TestClient(app)
    c.get("/inicio")
    assert c.post("/api/skus/1132/cadastro", json={"campos": {"obsoleto": True, "obsoleto_motivo": "não compramos mais"}, "autor": "C"}).status_code == 200
    t = c.post("/api/tabela", json={"modo": "tipo", "tipo": "hospital", "uf": "MG", "q": ""}).json()
    cods = {l["codigo"] for l in t["linhas"]}
    assert "1132" not in cods and "2063" in cods
    r = c.post("/api/propostas/calcular", json={"tipo": "direta", "modo": "tipo", "tipo_cliente": "hospital", "uf": "MG", "itens": [{"codigo": "1132", "qtd": 1}]}).json()
    assert "obsoleto" in r["linhas"][0]["erro"]
    pv = c.post("/api/compras/previa", json={"fornecedor": "CIRURGICA FERNANDES C.MAT.CIR.HO.SO.LTDA", "itens": [
        {"codigo_fornecedor": "IVFS.67", "descricao": "CURATIVO TRANSP. IV 6X7CM CX/100 PHARMAPORE", "un": "CX", "preco": "59,40", "icms": "4"}]}).json()
    (l,) = pv["linhas"]
    assert l["sku"] == "2063" and abs(l["campos"]["nf_valor"] - 0.594) < 1e-9 and any("convertido" in a for a in l["avisos"])


def test_proposta_fornecedor_sem_fornecedor_usa_o_dos_skus(tmp_path, monkeypatch):
    """Cilmara 11/12: proposta de teste sem fornecedor não carregava; agora usa o fornecedor do SKU ou avisa o que falta."""
    import json
    from goldmed import banco, skus, clientes
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "f.db"))
    base = [{"codigo": "1995", "descricao": "CURATIVO ALGINATO PRATA 10x10", "canal": "nacional", "ncm": "30059090", "un": "Un",
             "fornecedor": "MISSNER & MISSNER LTDA", "nf_valor": 19.587, "aliq_icms_compra": 0.04, "enquadramento": "geral", "sem_custo": False}]
    (tmp_path / "p.json").write_text(json.dumps(base), encoding="utf-8")
    monkeypatch.setattr(skus, "BASE_LOCAL", str(tmp_path / "p.json"))
    monkeypatch.setattr(clientes, "BASE_LOCAL", str(tmp_path / "nao.json"))
    from fastapi.testclient import TestClient
    from goldmed.app import app
    c = TestClient(app)
    r = c.post("/api/compras/previa", json={"fornecedor": "", "itens": [{"sku": "1995", "preco": "18,90"}]})
    assert r.status_code == 200, r.text
    assert r.json()["fornecedor_inferido"] == "MISSNER & MISSNER LTDA"
    r = c.post("/api/compras/previa", json={"fornecedor": "", "itens": [{"descricao": "item qualquer", "preco": "1"}]})
    assert r.status_code == 400 and "Falta o FORNECEDOR" in r.json()["erro"]
    r = c.post("/api/compras/previa", json={"fornecedor": "CIRURGICA FERNANDES C.MAT.CIR.HO.SO.LTDA", "itens": [{"sku": "1995", "preco": "20,10"}]}).json()
    assert r["linhas"][0]["conferir"] and any("outro fornecedor" in a for a in r["linhas"][0]["avisos"])


def test_cst_40_na_compra_marca_isento_de_icms(tmp_path, monkeypatch):
    """Cilmara 11/12: cânulas Blue Select 2031/2032 compradas com CST 140 (isentas) -> venda sem ICMS/DIFAL."""
    import json
    from goldmed import banco, skus, clientes
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "f.db"))
    base = [{"codigo": "2031", "descricao": "101/811/080- CANULA TRAQ.S/BL C/INNER 8,0MM BLUE SELECT", "canal": "nacional", "ncm": "90183929", "un": "pc",
             "fornecedor": "CIRURGICA FERNANDES C.MAT.CIR.HO.SO.LTDA", "nf_valor": 177.70, "aliq_icms_compra": 0.0, "enquadramento": "geral", "sem_custo": False}]
    (tmp_path / "p.json").write_text(json.dumps(base), encoding="utf-8")
    monkeypatch.setattr(skus, "BASE_LOCAL", str(tmp_path / "p.json"))
    monkeypatch.setattr(clientes, "BASE_LOCAL", str(tmp_path / "nao.json"))
    from fastapi.testclient import TestClient
    from goldmed.app import app
    c = TestClient(app)
    pv = c.post("/api/compras/previa", json={"fornecedor": "CIRURGICA FERNANDES C.MAT.CIR.HO.SO.LTDA",
                                             "itens": [{"sku": "2031", "preco": "177,70", "cst": "140"}]}).json()
    l = pv["linhas"][0]
    assert any(m["campo"] == "icms_isento" and m["depois"] is True for m in l["mudancas"])
    assert any("CST 140" in a for a in l["avisos"])


def test_le_xml_da_nfe_e_mostra_divergencias(tmp_path, monkeypatch):
    """Cilmara 11/12: ler o XML da NF-e do fornecedor e mostrar divergências de parametrização antes de alterar."""
    import json
    from goldmed import banco, skus, clientes
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "f.db"))
    base = [{"codigo": "1844", "descricao": "SPRAY DE BARREIRA FRASCO COM 28ML - PROTETOR CUTANEO VUELO", "canal": "nacional", "ncm": "39069029", "un": "Un",
             "fornecedor": "VUELO PHARMA LTDA", "nf_valor": 52.9, "aliq_icms_compra": 0.04, "enquadramento": "anexo_iv", "sem_custo": False,
             "codigo_fornecedor": "SVL28ml"}]
    (tmp_path / "p.json").write_text(json.dumps(base), encoding="utf-8")
    monkeypatch.setattr(skus, "BASE_LOCAL", str(tmp_path / "p.json"))
    monkeypatch.setattr(clientes, "BASE_LOCAL", str(tmp_path / "nao.json"))
    xml = ('<?xml version="1.0"?><nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe1"><ide><nNF>28832</nNF><dhEmi>2026-12-04T10:00:00-03:00</dhEmi></ide>'
           '<emit><CNPJ>04159536000105</CNPJ></emit><det nItem="1"><prod><cProd>SVL28ml</cProd><xProd>Spray Barreira 28ml</xProd><NCM>39069029</NCM>'
           '<uCom>UN</uCom><qCom>34.0000</qCom><vUnCom>52.90</vUnCom></prod><imposto><ICMS><ICMS00><orig>0</orig><CST>00</CST><pICMS>12.0000</pICMS></ICMS00></ICMS>'
           '<IPI><IPITrib><CST>50</CST><pIPI>3.2500</pIPI></IPITrib></IPI><IBSCBS><CST>000</CST><cClassTrib>000001</cClassTrib></IBSCBS></imposto></det></infNFe></NFe></nfeProc>')
    from fastapi.testclient import TestClient
    from goldmed.app import app
    c = TestClient(app)
    r = c.post("/api/compras/ler", content=xml.encode()).json()
    assert r["numero"] == "28832" and r["data"] == "2026-12-04"
    it = r["itens"][0]
    assert it["cst"] == "000" and abs(it["icms"] - 0.12) < 1e-9 and abs(it["ipi"] - 0.0325) < 1e-9 and it["cclass"] == "000001"
    pv = c.post("/api/compras/previa", json={"fornecedor": "VUELO PHARMA LTDA", "itens": r["itens"]}).json()
    l = pv["linhas"][0]
    campos = {x["campo"] for x in l["divergencias"]}
    assert {"ICMS na compra", "Enquadramento CBS"} <= campos and l["conferir"] and pv["resumo"]["divergencias"] == 1


def test_proposta_impressa_mostra_icms_e_difal(tmp_path, monkeypatch):
    """Cilmara 15/12: proposta mostra o valor do ICMS de referência destacado e do DIFAL."""
    c = _base_clientes(tmp_path, monkeypatch)
    c.get("/propostas")
    base = {"tipo": "direta", "modo": "tipo", "tipo_cliente": "hospital", "uf": "SP", "itens": [{"codigo": "1108", "qtd": 10}], "vendedor_nome": "Evandro"}
    s = c.post("/api/propostas", json={"proposta": base, "autor": "Ana"}).json()
    html = c.get(f"/propostas/{s['id']}/imprimir").text
    assert "ICMS unit. (incluso)" in html and "DIFAL unit. (incluso)" in html and "ICMS destacado (referência" in html
