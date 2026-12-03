"""Dados de DEMONSTRAÇÃO. Tudo aqui é exemplo e está marcado como tal (exemplo=True, status pendente/rascunho).

Origem dos números:
- Regras fiscais: informadas pela empresa em 02/12/2026 (ex.: ICMS 18% destacado / 14% efetivo em MG,
  4% / 1,5% interestadual para importados, DIFAL só para consumidor final) e ainda NÃO validadas pelo contador.
- CBS a partir de 2027: 11,35% (alíquota prevista informada pela empresa em 02/12/2026), pendente de validação;
  a alíquota de referência depende de resolução do Senado.
- Produtos, fornecedores, custos e multiplicadores: FICTÍCIOS, apenas para demonstrar o método
  (FOB × fator DI × câmbio; multiplicador por segmento). Fretes por região e ajustes CAPAG: ilustrativos.
Nenhum desses valores deve ser usado como definitivo sem validação.
"""
import os
import secrets
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import hash_senha
from ..models import (AjusteCapag, Cenario, Contrato, ContratoItem, CustoProduto, Empresa, Estabelecimento,
                      FonteLegal, Fornecedor, FreteRegiao, PerfilCliente, PoliticaComercial, PrecoReferencia,
                      Produto, RegimeEmpresa, RegraTributaria, Segmento, Tributo, Usuario)

CONSULTA = date(2026, 12, 2)
UFS_REGIAO = {
    "Norte": ["AC", "AM", "AP", "PA", "RO", "RR", "TO"],
    "Nordeste": ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"],
    "Centro-Oeste": ["DF", "GO", "MS", "MT"],
    "Sudeste": ["ES", "MG", "RJ", "SP"],
    "Sul": ["PR", "RS", "SC"],
}
FRETE_ILUSTRATIVO = {"Sudeste": 4, "Sul": 5, "Centro-Oeste": 5, "Nordeste": 6, "Norte": 7}
# Res. SF 22/1989: 7% para N, NE, CO e ES a partir do S/SE (exceto ES); 12% para S/SE.
UF_7 = UFS_REGIAO["Norte"] + UFS_REGIAO["Nordeste"] + UFS_REGIAO["Centro-Oeste"] + ["ES"]
UF_12 = ["PR", "RS", "SC", "RJ", "SP"]

REGIME_ESPECIAL = "RE_IMPORTACAO_MG"


def seed(db: Session, com_usuarios: bool = True):
    if db.scalar(select(Empresa)):
        return False
    if com_usuarios:
        # Senha inicial: variável SENHA_INICIAL ou gerada aleatoriamente e exibida uma única vez no console.
        senha = os.environ.get("SENHA_INICIAL") or secrets.token_urlsafe(9)
        for login, nome, papel in [("admin", "Administrador (demo)", "admin"), ("fiscal", "Fiscal (demo)", "fiscal"),
                                   ("comercial", "Comercial (demo)", "comercial"), ("consulta", "Consulta (demo)", "consulta")]:
            db.add(Usuario(login=login, nome=nome, papel=papel, senha_hash=hash_senha(senha)))
        if not os.environ.get("SENHA_INICIAL"):
            print(f"[demo] Usuários admin, fiscal, comercial e consulta criados com a senha inicial: {senha}")

    emp = Empresa(razao_social="Empresa exemplo – MG (complete os dados)", cnpj="",
                  observacoes="Cadastro de demonstração. Informe CNPJ, municípios e regimes especiais reais.")
    db.add(emp)
    db.flush()
    db.add_all([
        RegimeEmpresa(empresa_id=emp.id, regime="presumido", vigencia_inicio=date(2023, 1, 1),
                      vigencia_fim=date(2026, 12, 31), observacoes="Informado pela empresa: lucro presumido até dez/2026."),
        RegimeEmpresa(empresa_id=emp.id, regime="real", vigencia_inicio=date(2027, 1, 1),
                      observacoes="Informado pela empresa: lucro real a partir de jan/2027."),
    ])
    est = Estabelecimento(empresa_id=emp.id, nome="Matriz MG (exemplo)", uf="MG", municipio="(informar)",
                          regimes_especiais=REGIME_ESPECIAL)
    db.add(est)

    # Tributos e exigência no tempo (transição) -------------------------------------------
    db.add_all([
        Tributo(codigo="ICMS", nome="ICMS próprio", esfera="estadual", exigido_na_venda=True,
                exigir_ate=date(2032, 12, 31), extinto_em=date(2033, 1, 1),
                descricao="EC 132/2023: redução gradual 2029–2032 e extinção em 2033. Confirmar no texto vigente."),
        Tributo(codigo="ICMS_DIFAL", nome="ICMS diferencial de alíquota (DIFAL) + FCP", esfera="estadual",
                extinto_em=date(2033, 1, 1)),
        Tributo(codigo="ICMS_ST", nome="ICMS substituição tributária", esfera="estadual", extinto_em=date(2033, 1, 1)),
        Tributo(codigo="PIS", nome="PIS/Pasep", esfera="federal", exigido_na_venda=True, exigir_ate=date(2026, 12, 31),
                extinto_em=date(2027, 1, 1), descricao="Extinto a partir de 2027 (EC 132/2023), substituído pela CBS."),
        Tributo(codigo="COFINS", nome="Cofins", esfera="federal", exigido_na_venda=True, exigir_ate=date(2026, 12, 31),
                extinto_em=date(2027, 1, 1)),
        Tributo(codigo="IPI", nome="IPI", esfera="federal", exigido_na_venda=True,
                descricao="A partir de 2027 alíquotas zeradas, exceto produtos com industrialização na ZFM (EC 132)."),
        Tributo(codigo="CBS", nome="Contribuição sobre Bens e Serviços", esfera="federal", exigido_na_venda=True,
                exigir_de=date(2026, 1, 1)),
        Tributo(codigo="IBS", nome="Imposto sobre Bens e Serviços (estadual + municipal)", esfera="estadual",
                exigido_na_venda=True, exigir_de=date(2026, 1, 1)),
        Tributo(codigo="IS", nome="Imposto Seletivo", esfera="federal",
                descricao="Somente para bens prejudiciais à saúde/meio ambiente listados na LC 214."),
        Tributo(codigo="IRPJ_CSLL_PRESUMIDO", nome="IRPJ/CSLL sobre receita (lucro presumido)", esfera="federal",
                descricao="Componente de resultado: no presumido, a base é um percentual da receita. "
                          "No lucro real não é tratado como tributo sobre a venda."),
    ])

    # Fontes legais ---------------------------------------------------------------------
    def fonte(titulo, **kw):
        f = FonteLegal(titulo=titulo, **kw)
        db.add(f)
        return f
    obs_link = "Endereço localizado em busca de 02/12/2026; o dispositivo aplicável ainda precisa ser conferido."
    obs_padrao = "Endereço no padrão do portal oficial, não conferido nesta configuração. Confirmar."
    cf = fonte("Constituição Federal (arts. 145, 150, 153, 155, 156, 156-A, 195)", tipo_ato="Constituição",
               autoridade="Congresso Nacional", link="https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm",
               observacoes=obs_padrao)
    ec132 = fonte("Emenda Constitucional nº 132/2023 (reforma tributária do consumo)", tipo_ato="Emenda Constitucional",
                  numero="132/2023", autoridade="Congresso Nacional",
                  link="https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc132.htm", observacoes=obs_padrao)
    lc214 = fonte("Lei Complementar nº 214/2025 (IBS, CBS e Imposto Seletivo)", tipo_ato="Lei Complementar",
                  numero="214/2025", autoridade="Congresso Nacional", data_publicacao=date(2025, 1, 16),
                  link="https://www2.camara.leg.br/legin/fed/leicom/2025/leicomplementar-214-16-janeiro-2025-796905-normaatualizada-pl.pdf",
                  data_consulta=CONSULTA, observacoes=obs_link + " Planalto: /ccivil_03/leis/lcp/lcp214.htm")
    fonte("Lei Complementar nº 227/2026 (administração do IBS, Comitê Gestor)", tipo_ato="Lei Complementar",
          numero="227/2026", autoridade="Congresso Nacional", data_publicacao=date(2026, 1, 13),
          link="https://planalto.gov.br/ccivil_03/leis/lcp/lcp227.htm", data_consulta=CONSULTA, observacoes=obs_link)
    lc87 = fonte("Lei Complementar nº 87/1996 (Lei Kandir)", tipo_ato="Lei Complementar", numero="87/1996",
                 autoridade="Congresso Nacional", link="https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp87.htm",
                 observacoes=obs_padrao)
    lc190 = fonte("Lei Complementar nº 190/2022 e EC 87/2015 (DIFAL para não contribuinte)", tipo_ato="Lei Complementar",
                  numero="190/2022", autoridade="Congresso Nacional",
                  link="https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp190.htm", observacoes=obs_padrao)
    fonte("Lei Complementar nº 24/1975 e LC nº 160/2017 (benefícios fiscais de ICMS)", tipo_ato="Lei Complementar",
          autoridade="Congresso Nacional", link="https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp160.htm",
          observacoes=obs_padrao)
    fonte("Código Tributário Nacional (Lei nº 5.172/1966)", tipo_ato="Lei", numero="5.172/1966",
          autoridade="Congresso Nacional", link="https://www.planalto.gov.br/ccivil_03/leis/l5172compilado.htm",
          observacoes=obs_padrao)
    l9718 = fonte("Lei nº 9.718/1998 e Lei nº 9.715/1998 (PIS/Cofins cumulativos)", tipo_ato="Lei",
                  autoridade="Congresso Nacional", link="https://www.planalto.gov.br/ccivil_03/leis/l9718compilada.htm",
                  observacoes=obs_padrao)
    fonte("Leis nº 10.637/2002 e 10.833/2003 (PIS/Cofins não cumulativos)", tipo_ato="Lei",
          autoridade="Congresso Nacional", link="https://www.planalto.gov.br/ccivil_03/leis/2003/l10.833.htm",
          observacoes=obs_padrao)
    l9249 = fonte("Lei nº 9.249/1995 (presunção IRPJ/CSLL, arts. 15 e 20)", tipo_ato="Lei",
                  autoridade="Congresso Nacional", link="https://www.planalto.gov.br/ccivil_03/leis/l9249.htm",
                  observacoes=obs_padrao)
    stf69 = fonte("STF, RE 574.706 (Tema 69): exclusão do ICMS da base de PIS/Cofins", tipo_ato="Decisão judicial",
                  autoridade="STF", observacoes="Informar link oficial e a modulação aplicável.")
    rsf22 = fonte("Resolução do Senado Federal nº 22/1989 (alíquotas interestaduais 7% e 12%)", tipo_ato="Resolução",
                  numero="22/1989", autoridade="Senado Federal", observacoes="Informar link oficial.")
    rsf13 = fonte("Resolução do Senado Federal nº 13/2012 (4% para importados)", tipo_ato="Resolução",
                  numero="13/2012", autoridade="Senado Federal", observacoes="Informar link oficial.")
    l6763 = fonte("Lei estadual MG nº 6.763/1975 (consolidação da legislação tributária)", tipo_ato="Lei estadual",
                  numero="6.763/1975", autoridade="ALMG / SEF-MG", esfera="estadual", jurisdicao="MG",
                  link="https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/leis/l6763_1975.html",
                  data_consulta=CONSULTA,
                  observacoes=obs_link + " ALMG: https://www.almg.gov.br/legislacao-mineira/texto/LEI/6763/1975/")
    ricms = fonte("RICMS/MG – Decreto nº 48.589/2023 e anexos", tipo_ato="Decreto estadual", numero="48.589/2023",
                  autoridade="SEF-MG", esfera="estadual", jurisdicao="MG",
                  link="https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/ricms2023/",
                  data_consulta=CONSULTA,
                  observacoes=obs_link + " Decreto: https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/decretos/2023/d48589_2023.html")
    reg_esp = fonte("Regime especial de importação da empresa (e-PTA/TTD) – informar número", tipo_ato="Regime especial",
                    autoridade="SEF-MG", esfera="estadual", jurisdicao="MG",
                    observacoes="Informado pela empresa: sem ICMS no desembaraço; crédito presumido na saída. "
                                "Anexar número, vigência e condições do regime.")
    fonte("CONFAZ – convênios, protocolos e ajustes SINIEF", tipo_ato="Portal", autoridade="CONFAZ", esfera="estadual",
          link="https://www.confaz.fazenda.gov.br/legislacao/convenios", observacoes=obs_padrao)
    db.flush()

    # Regras tributárias (todas exemplo, nenhuma validada) ------------------------------------
    def regra(chave, tributo, esfera, jurisdicao, aliquota, ini, fim=None, fonte_=None, status="pendente", **kw):
        db.add(RegraTributaria(chave=chave, tributo=tributo, esfera=esfera, jurisdicao=jurisdicao, aliquota=aliquota,
                               vigencia_inicio=ini, vigencia_fim=fim, fonte_id=fonte_.id if fonte_ else None,
                               status=status, exemplo=True, criado_por="carga-inicial",
                               responsavel=kw.pop("responsavel", "Gestão da empresa (informado em 02/12/2026)"), **kw))
    ini = date(2025, 1, 1)
    fim_icms = date(2028, 12, 31)
    regra("ICMS-MG-INT-IMP-RE", "ICMS", "estadual", "MG", 18, ini, fim_icms, reg_esp, carga_efetiva=14,
          descricao="Venda interna MG de importado com regime especial: destaca 18%, carga efetiva 14%",
          uf_origem="MG", operacao="interna", origem_produto="importado", regime_especial=REGIME_ESPECIAL,
          natureza="venda", dispositivo="Lei 6.763/75 art. 42 (alíquota interna) + regime especial – conferir",
          observacoes="Vigência final em 2028 é apenas para a demonstração: a partir de 2029 a redução do ICMS deve "
                      "ser cadastrada conforme a EC 132 (o simulador acusa a falta).")
    regra("ICMS-MG-INTER-IMP-RE", "ICMS", "estadual", "MG", 4, ini, fim_icms, rsf13, carga_efetiva="1.5",
          descricao="Venda interestadual de importado com regime especial: destaca 4%, carga efetiva 1,5%",
          uf_origem="MG", operacao="interestadual", origem_produto="importado", regime_especial=REGIME_ESPECIAL,
          natureza="venda", dispositivo="Res. SF 13/2012 + regime especial – conferir")
    regra("ICMS-MG-INT-NAC", "ICMS", "estadual", "MG", 18, ini, fim_icms, l6763,
          descricao="Venda interna MG de produto nacional (sem regime especial)",
          uf_origem="MG", operacao="interna", origem_produto="nacional", natureza="venda",
          dispositivo="art. 42 – conferir alínea e eventual redução no RICMS/MG para o NCM")
    regra("ICMS-MG-INTER-NAC-7", "ICMS", "estadual", "MG", 7, ini, fim_icms, rsf22,
          descricao="Interestadual nacional para N/NE/CO/ES", uf_origem="MG", operacao="interestadual",
          origem_produto="nacional", uf_destino=",".join(UF_7), natureza="venda")
    regra("ICMS-MG-INTER-NAC-12", "ICMS", "estadual", "MG", 12, ini, fim_icms, rsf22,
          descricao="Interestadual nacional para S/SE (exceto ES)", uf_origem="MG", operacao="interestadual",
          origem_produto="nacional", uf_destino=",".join(UF_12), natureza="venda")
    regra("ICMS-MG-EXONERADO", "ICMS", "estadual", "MG", 0, ini, fim_icms, ricms, status="rascunho", prioridade=10,
          descricao="PJ consumidor final com ICMS exonerado (ex.: órgão público estadual)",
          uf_origem="MG", operacao="interna", perfis="MG_PJ_CF_EXON", natureza="venda",
          dispositivo="RICMS/MG Anexo I (isenções) – identificar item e se exige dedução do ICMS no preço",
          observacoes="Exemplo. Confirmar a hipótese de isenção/exoneração e a exigência de abatimento do imposto.")
    regra("DIFAL-CF-EXEMPLO", "ICMS_DIFAL", "estadual", "UF destino", "18.5", ini, fim_icms, lc190, status="rascunho",
          descricao="DIFAL + FCP para consumidor final em outra UF (valor máximo informado pela empresa)",
          uf_origem="MG", operacao="interestadual", perfis="UF_PJ_CF_DIFAL,UF_PF_CF_IE,UF_PF,UF_PJ_ORGAO_PUBLICO",
          natureza="venda", responsavel="Gestão da empresa (informado)",
          observacoes="Substituir por uma regra por UF de destino: alíquota interna do destino + FCP − interestadual, "
                      "com a base de cálculo prevista na lei do destino. Revenda não recolhe DIFAL (informado).")
    regra("PIS-CUMULATIVO", "PIS", "federal", "BR", "0.65", ini, date(2026, 12, 31), l9718, regime="presumido",
          base_exclui="ICMS", descricao="PIS cumulativo (lucro presumido), base sem ICMS destacado",
          dispositivo="Lei 9.715/98 art. 8º; exclusão do ICMS: Tema 69 STF – conferir", responsavel="Gestão da empresa (informado)")
    regra("COFINS-CUMULATIVO", "COFINS", "federal", "BR", 3, ini, date(2026, 12, 31), l9718, regime="presumido",
          base_exclui="ICMS", descricao="Cofins cumulativa (lucro presumido), base sem ICMS destacado",
          dispositivo="Lei 9.718/98 art. 8º – conferir", responsavel="Gestão da empresa (informado)")
    regra("IRPJ-CSLL-PRESUMIDO", "IRPJ_CSLL_PRESUMIDO", "federal", "BR", "2.28", ini, date(2026, 12, 31), l9249,
          regime="presumido", descricao="IRPJ 15% × 8% + CSLL 9% × 12% sobre a receita (sem adicional de IR)",
          dispositivo="Lei 9.249/95 arts. 15 e 20 – conferir adicional de 10% e percentuais por atividade",
          observacoes="Componente de resultado incluído por opção da empresa (federais efetivos sobre a receita)." )
    regra("IPI-ATE-2026", "IPI", "federal", "BR", 0, ini, date(2026, 12, 31), None, forma="por_fora",
          status="rascunho", descricao="IPI na saída do importador – alíquota TIPI do NCM a confirmar",
          dispositivo="TIPI – conferir NCM 3005/3006/9018", observacoes="Zero apenas como marcador: confirmar na TIPI.")
    regra("IPI-2027", "IPI", "federal", "BR", 0, date(2027, 1, 1), None, ec132, forma="por_fora", status="rascunho",
          descricao="IPI zerado a partir de 2027 (exceto ZFM)", dispositivo="EC 132/2023 – conferir")
    regra("CBS-2026-TESTE", "CBS", "federal", "BR", "0.9", date(2026, 1, 1), date(2026, 12, 31), lc214,
          forma="por_fora", efeito="destaque_sem_onus", base_exclui="ICMS,PIS,COFINS",
          descricao="2026: CBS 0,9% destacada, compensável, sem ônus no preço",
          dispositivo="LC 214/2025 – regras de transição de 2026 (conferir artigo)",
          responsavel="Gestão da empresa (informado)")
    regra("IBS-2026-TESTE", "IBS", "estadual", "BR", "0.1", date(2026, 1, 1), date(2026, 12, 31), lc214,
          forma="por_fora", efeito="destaque_sem_onus", base_exclui="ICMS,PIS,COFINS",
          descricao="2026: IBS 0,1% destacado, compensável, sem ônus no preço",
          responsavel="Gestão da empresa (informado)")
    obs_ilustr = ("Alíquota prevista informada pela empresa (11,35%). A alíquota de referência da CBS é fixada por "
                  "resolução do Senado: confirmar o valor oficial antes de validar.")
    regra("CBS-2027-CHEIA", "CBS", "federal", "BR", "11.35", date(2027, 1, 1), date(2028, 12, 31), lc214,
          forma="por_fora", base_exclui="ICMS", descricao="CBS alíquota cheia prevista (11,35%)",
          observacoes=obs_ilustr)
    regra("CBS-2027-RED60", "CBS", "federal", "BR", "11.35", date(2027, 1, 1), date(2028, 12, 31), lc214,
          forma="por_fora", base_exclui="ICMS", reducao_base=60, classe_reforma="reducao_60",
          descricao="CBS com redução de 60% (Anexo IV – dispositivos médicos)",
          dispositivo="LC 214/2025 art. 131 e Anexo IV – enquadramento por produto pendente",
          observacoes=obs_ilustr, responsavel="Levantamento de enquadramento por NCM (pendente)")
    regra("CBS-2027-ZERO-PUBLICO", "CBS", "federal", "BR", 0, date(2027, 1, 1), date(2028, 12, 31), lc214,
          status="rascunho", forma="por_fora", classe_reforma="reducao_60", adquirente="publico_cebas",
          descricao="CBS zero: item do Anexo IV vendido a órgão público ou entidade CEBAS",
          dispositivo="LC 214/2025 art. 144, II – conferir", responsavel="Levantamento de enquadramento por NCM (pendente)")
    regra("IBS-2027-TESTE", "IBS", "estadual", "BR", "0.1", date(2027, 1, 1), date(2028, 12, 31), lc214,
          status="rascunho", forma="por_fora", efeito="destaque_sem_onus", base_exclui="ICMS",
          descricao="2027–2028: IBS 0,1% (conferir tratamento de compensação com a CBS)",
          observacoes="Exemplo. Conferir regra de transição de 2027–2028 na LC 214.", responsavel="Exemplo do sistema")
    regra("CRED-ICMS-NAC", "ICMS", "estadual", "MG", 100, ini, fim_icms, l6763, tipo="credito",
          canal="fornecedor_nacional", descricao="Crédito integral do ICMS destacado na compra de fornecedor nacional",
          dispositivo="Não cumulatividade (LC 87/96 arts. 19–20) – conferir estornos e o regime especial")
    regra("CRED-CBS-2027", "CBS", "federal", "BR", 100, date(2027, 1, 1), None, lc214, tipo="credito",
          status="rascunho", regime="real", descricao="Crédito da CBS paga na aquisição/importação (regime regular)",
          dispositivo="LC 214/2025 – não cumulatividade (conferir artigos e condições de pagamento)")
    db.flush()

    # Perfis e segmentos ---------------------------------------------------------------------
    perfis = [
        ("MG_PJ_CF_ICMS", "MG · PJ consumidor final com ICMS", "MG", "PJ", False, True, ""),
        ("MG_PJ_CF_EXON", "MG · PJ consumidor final sem ICMS (ICMS exonerado)", "MG", "PJ", False, True, "publico_cebas"),
        ("MG_PJ_REVENDA", "MG · PJ contribuinte – revenda", "MG", "PJ", True, False, ""),
        ("MG_PF", "MG · Pessoa física", "MG", "PF", False, True, ""),
        ("UF_PJ_CF_DIFAL", "Outras UFs · PJ consumidor final com ICMS/DIFAL", "OUTRAS", "PJ", False, True, ""),
        ("UF_PF_CF_IE", "Outras UFs · PF consumidor final com inscrição estadual", "OUTRAS", "PF", True, True, ""),
        ("UF_PJ_REVENDA", "Outras UFs · PJ contribuinte – revenda", "OUTRAS", "PJ", True, False, ""),
        ("UF_PF", "Outras UFs · Pessoa física", "OUTRAS", "PF", False, True, ""),
        ("UF_PJ_ORGAO_PUBLICO", "Outras UFs · Órgão público / CEBAS (sugestão)", "OUTRAS", "PJ", False, True,
         "publico_cebas"),
    ]
    for cod, nome, abr, pes, contrib, cf_, adq in perfis:
        db.add(PerfilCliente(codigo=cod, nome=nome, abrangencia=abr, pessoa=pes, contribuinte_icms=contrib,
                             consumidor_final=cf_, adquirente=adq))
    segmentos = [
        ("DISTRIBUIDOR", "Revenda atacadista / distribuidor", False),
        ("CIRURGICA", "Revenda varejista / cirúrgica", False),
        ("HOSPITAL", "Consumidor final hospitalar", False),
        ("CLINICA_HOMECARE", "Consumidor final clínica / home care", False),
        ("PF", "Pessoa física", False),
        ("LICITACAO", "Licitação pública", True),
    ]
    for cod, nome, lic in segmentos:
        db.add(Segmento(codigo=cod, nome=nome, licitacao=lic))

    # Políticas (multiplicadores FICTÍCIOS) ----------------------
    def pol(nome, seg, canal, fator, comissao, familia="", minima=10, desc_max=5, **kw):
        db.add(PoliticaComercial(nome=nome, segmento=seg, canal=canal, familia=familia, metodo="multiplicador",
                                 fator=fator, comissao_pct=comissao, despesas_adm_pct=8, margem_minima_pct=minima,
                                 prazo_dias=kw.pop("prazo", 30), taxa_mensal_pct=kw.pop("taxa", "1.5"),
                                 desconto_max_pct=desc_max, vigencia_inicio=date(2025, 1, 1), exemplo=True,
                                 observacoes="Multiplicador fictício de demonstração. Cadastre a política real.", **kw))
    for canal, base, extra in [("importacao_direta", 1.6, ""), ("fornecedor_nacional", 1.35, " (nacional)")]:
        pol(f"Distribuidor{extra}", "DISTRIBUIDOR", canal, base, 3)
        pol(f"Cirúrgica{extra}", "CIRURGICA", canal, round(base * 1.5, 2), 3)
        pol(f"Hospital{extra}", "HOSPITAL", canal, round(base * 1.6, 2), 3, prazo=45)
        pol(f"Clínica / home care{extra}", "CLINICA_HOMECARE", canal, round(base * 2.2, 2), 3)
        pol(f"Pessoa física{extra}", "PF", canal, round(base * 2.2, 2), 3, prazo=0)
        pol(f"Licitação{extra}", "LICITACAO", canal, round(base * 1.6, 2), 5, minima=12, desc_max=0, prazo=60)
    pol("Distribuidor – família Fixação", "DISTRIBUIDOR", "importacao_direta", 2.0, 3, familia="Fixação")

    for regiao, ufs in UFS_REGIAO.items():
        for uf in ufs:
            db.add(FreteRegiao(uf=uf, regiao=regiao, frete_pct=FRETE_ILUSTRATIVO[regiao],
                               vigencia_inicio=date(2025, 1, 1), exemplo=True))
    for nota, risco in [("A", 0), ("B", 1), ("C", 3), ("D", 5)]:
        db.add(AjusteCapag(nota=nota, risco_pct=risco, exemplo=True,
                           observacoes="Ilustrativo: acréscimo de risco no preço conforme a CAPAG do órgão."))

    # Fornecedores e produtos ------------------------------------------------------------------
    forn_a = Fornecedor(nome="Fornecedor estrangeiro A (fictício)", pais="Exterior", canal="importacao_direta", exemplo=True)
    forn_b = Fornecedor(nome="Fornecedor nacional B (fictício)", uf="SP", canal="fornecedor_nacional", exemplo=True)
    forn_c = Fornecedor(nome="Fornecedor nacional C (fictício)", uf="SP", canal="fornecedor_nacional", exemplo=True)
    db.add_all([forn_a, forn_b, forn_c])
    db.flush()
    obs_enq = "Enquadramento provável pelo NCM (pendente de validação)."

    def prod(codigo, desc, ncm, familia, origem, classe, custos, obs=""):
        p = Produto(codigo=codigo, descricao=desc, ncm=ncm, familia=familia, origem_produto=origem,
                    classe_reforma=classe, classe_reforma_status="pendente", classe_reforma_obs=obs or obs_enq,
                    exemplo=True)
        for c in custos:
            p.custos.append(CustoProduto(**c))
        db.add(p)
        return p

    def imp(fob, fator="1.56"):
        return [dict(canal="importacao_direta", descricao="FOB × fator DI (custo Brasil: cobre hedge cambial e nacionalização)", categoria="aquisicao",
                     valor=fob, moeda="USD", fator=fator, fornecedor_id=forn_a.id,
                     origem_dado="Valor fictício de demonstração")]

    fib_ag = prod("IMP-001", "Curativo com prata 10x10 cm (fictício)", "3005.90.90", "Curativos com prata",
                  "importado", "reducao_60", imp("1.00"),
                  obs=obs_enq + " Verificar se é 'substituto temporário de pele' (Anexo IV item 35).")
    prod("IMP-002", "Curativo não aderente 10x10 cm (fictício)", "3005.90.90", "Curativos", "importado", "reducao_60",
         imp("0.40"))
    prod("IMP-003", "Curativo de alginato 10x10 cm (fictício)", "3005.90.90", "Alginatos", "importado", "reducao_60",
         imp("0.25"))
    prod("IMP-004", "Fita de fixação 10 cm x 10 m (fictício)", "3005.10.20", "Fixação", "importado", "cheia",
         imp("0.80"))
    prod("IMP-005", "Fita microporosa 1,25 cm x 4,5 m (fictício)", "3005.90.90", "Fixação", "importado", "reducao_60",
         imp("0.15", "1.52"))
    # Nacional: o ICMS destacado na compra é separado do preço para permitir o crédito
    preco, st, cred = 7.0, round(7.0 * 0.2585, 4), round(7.0 * 0.12, 4)
    prod("NAC-001", "Malha tubular elástica – 1 m (fictício)", "", "Malhas", "nacional", "cheia", [
        dict(canal="fornecedor_nacional", descricao="Preço de compra sem o ICMS destacado", valor=round(preco - cred, 4),
             fornecedor_id=forn_b.id, origem_dado="Valor fictício de demonstração"),
        dict(canal="fornecedor_nacional", descricao="ICMS destacado na compra (12%)", valor=cred, tributo="ICMS",
             categoria="tributo_recuperavel", fornecedor_id=forn_b.id),
        dict(canal="fornecedor_nacional", descricao="ICMS-ST pago na compra (25,85%)", valor=st,
             categoria="tributo_nao_recuperavel", fornecedor_id=forn_b.id),
        dict(canal="fornecedor_nacional", descricao="Frete de entrada (3%)", valor=round(preco * 0.03, 4),
             categoria="frete_entrada"),
    ], obs="NCM não informado: cadastre antes de validar.")
    preco = 10.0
    prod("NAC-002", "Atadura de gaze em rolo (fictício)", "", "Ataduras", "nacional", "", [
        dict(canal="fornecedor_nacional", descricao="Preço de compra sem o ICMS destacado",
             valor=round(preco * 0.96, 4), fornecedor_id=forn_c.id, origem_dado="Valor fictício de demonstração"),
        dict(canal="fornecedor_nacional", descricao="ICMS destacado na compra (4%)", valor=round(preco * 0.04, 4),
             tributo="ICMS", categoria="tributo_recuperavel", fornecedor_id=forn_c.id),
        dict(canal="fornecedor_nacional", descricao="ICMS-ST pago na compra (25,85%)", valor=round(preco * 0.2585, 4),
             categoria="tributo_nao_recuperavel", fornecedor_id=forn_c.id),
    ], obs="NCM e enquadramento não informados.")
    db.flush()

    db.add_all([
        Cenario(nome="2026 – atual (lucro presumido)", data_referencia=date(2026, 12, 1), cambio_usd=6,
                descricao="Regras atuais; CBS/IBS só destacados.", responsavel="Demo", exemplo=True),
        Cenario(nome="2027 – CBS + lucro real", data_referencia=date(2027, 3, 1), cambio_usd=6,
                descricao="PIS/Cofins extintos; CBS prevista 11,35% (pendente de validação).", responsavel="Demo", exemplo=True),
        Cenario(nome="2027 – câmbio 6,50", data_referencia=date(2027, 3, 1), cambio_usd="6.5",
                descricao="Sensibilidade cambial.", responsavel="Demo", exemplo=True),
        Cenario(nome="2029 – início da transição ICMS→IBS", data_referencia=date(2029, 3, 1), cambio_usd=6,
                descricao="Sem regras cadastradas: demonstra o bloqueio por falta de premissas.", responsavel="Demo",
                exemplo=True),
    ])
    ct = Contrato(numero="CT-EXEMPLO-001", cliente="Hospital Exemplo", objeto="Fornecimento de curativos",
                  vigencia_inicio=date(2026, 1, 1), vigencia_fim=date(2027, 12, 31),
                  regra_reajuste="IPCA a cada 12 meses", exemplo=True)
    db.add(ct)
    db.flush()
    db.add(ContratoItem(contrato_id=ct.id, produto_id=fib_ag.id, preco=25))
    db.add(PrecoReferencia(produto_id=fib_ag.id, segmento="CLINICA_HOMECARE", descricao="Preço praticado (fictício)", valor="20.00", data=date(2026, 11, 1)))
    db.commit()
    from .premissas_v10 import aplicar
    aplicar(db, "carga-inicial")
    from .premissas_frete import aplicar as aplicar_frete
    aplicar_frete(db, "carga-inicial")
    return True
