"""Parâmetros padrão da composição do preço de compra e de venda.

Cenário único: Lucro Real com CBS (a partir de jan/2027).
Valores informados pela Cilmara em dez/2026; os marcados com `validar` ainda
dependem de confirmação do contador.
"""
import copy

UFS = [
    # uf, região, alíquota interna, FCP, interestadual nacional (saindo de MG), base dupla no DIFAL
    ("AC", "N", 0.19, 0.0, 0.07, False), ("AL", "NE", 0.19, 0.01, 0.07, False),
    ("AM", "N", 0.20, 0.0, 0.07, False), ("AP", "N", 0.18, 0.0, 0.07, False),
    ("BA", "NE", 0.205, 0.0, 0.07, False), ("CE", "NE", 0.20, 0.0, 0.07, False),
    ("DF", "CO", 0.20, 0.0, 0.07, False), ("ES", "SE", 0.17, 0.0, 0.07, False),
    ("GO", "CO", 0.19, 0.0, 0.07, False), ("MA", "NE", 0.23, 0.0, 0.07, False),
    ("MG", "MG", 0.18, 0.0, 0.0, False), ("MS", "CO", 0.17, 0.0, 0.07, False),
    ("MT", "CO", 0.17, 0.0, 0.07, False), ("PA", "N", 0.19, 0.0, 0.07, False),
    ("PB", "NE", 0.20, 0.0, 0.07, False), ("PE", "NE", 0.205, 0.0, 0.07, False),
    ("PI", "NE", 0.225, 0.0, 0.07, False), ("PR", "S", 0.195, 0.0, 0.12, False),
    ("RJ", "SE", 0.20, 0.02, 0.12, False), ("RN", "NE", 0.20, 0.0, 0.07, False),
    ("RO", "N", 0.195, 0.0, 0.07, False), ("RR", "N", 0.20, 0.0, 0.07, False),
    ("RS", "S", 0.17, 0.0, 0.12, False), ("SC", "S", 0.17, 0.0, 0.12, False),
    ("SE", "NE", 0.20, 0.0, 0.07, False), ("SP", "SE", 0.18, 0.0, 0.12, False),
    ("TO", "N", 0.20, 0.0, 0.07, False),
]

PADROES = {
    "versao": {"nome": "Lucro Real com CBS 2027", "vigencia": "2027-01-01"},
    "federais": {
        "cbs": 0.1135,              # em uso no painel; Senado fixou referência 10,5% (CBS 10,4% + IBS 0,1%) em 09/12/2026
        "cbs_referencia_senado": 0.104,
        "ibs_teste": 0.001,
        "ibs_no_preco": False,      # Q9: IBS de teste não destacado nem debitado
        "red_anexo_iv": 0.60,       # LC 214, dispositivos médicos (Anexo IV)
        "red_anexo_xii_publico": 1.00,  # LC 214, Anexo XII: alíquota zero p/ adm. pública e CEBAS
        "redutor_compras_gov": 0.397,   # LC 214, compras governamentais em 2027 (fontes divergem)
        "redutor_cumulativo": True, # redutor aplicado sobre a alíquota já reduzida pelo anexo
        "cbs_na_base_icms": True,   # contabilidade (07/12): ICMS e DIFAL sobre produto + frete + CBS
        "irpj": 0.012,
        "csll": 0.010,
        "credito_cbs_nacional": True,   # crédito da compra nacional abate o débito
        "credito_cbs_importado_contabil": True,  # importado direto: crédito só contábil (não reduz custo)
    },
    "icms": {
        "regime_especial_importado": True,
        "mg_destaca": 0.18,
        "mg_efetivo": 0.14,
        "inter_importado_destaca": 0.04,
        "inter_importado_efetivo": 0.015,
        "inter_importado_preco": "destacado",  # 'destacado' (4%) ou 'efetivo' (1,5%)
        "difal_so_consumidor_final": True,
        "st_revenda_fora_mg_cliente": True,
        "mva_padrao_mg": 0.6583,
        "credito_compra_mg": 0.18,
        "credito_compra_s_se": 0.12,
        "credito_compra_outras": 0.07,
        "credito_compra_importado": 0.04,
    },
    "compra": {
        "cambio": 6.00,
        "fator_importacao": 1.56,
        "ipi_no_custo": True,
        "st_compra_sem_margem": True,
        "frete_compra_nacional": 0.0,
    },
    "venda": {
        "comissao": 0.05,
        "comissao_licitacao": 0.06,
        "comissao_sobre_cbs": False,
        "taxa_financeira_mes": 0.015,
        "outras_despesas": 0.005,
        "frete_regiao": {"MG": 0.06, "SE": 0.045, "S": 0.04, "CO": 0.055, "NE": 0.06, "N": 0.06},
        "pedido_minimo": {"MG": 800, "SE": 1500, "Outras": 2500},
    },
    "clientes": [
        {"id": "rev_var", "nome": "Revenda Varejista (Cirúrgica)", "mc_imp": 0.25, "mc_nac": 0.17, "prazo": 30, "frete_ad": 0.0, "revenda": True},
        {"id": "rev_atac", "nome": "Revenda Atacadista (Distribuidor)", "mc_imp": 0.18, "mc_nac": 0.13, "prazo": 45, "frete_ad": 0.0, "revenda": True},
        {"id": "clinica", "nome": "Clínica / Home Care", "mc_imp": 0.32, "mc_nac": 0.18, "prazo": 30, "frete_ad": 0.0, "revenda": False},
        {"id": "hospital", "nome": "Hospitalar", "mc_imp": 0.26, "mc_nac": 0.13, "prazo": 60, "frete_ad": 0.0, "revenda": False},
        {"id": "licitacao", "nome": "Licitação Pública", "mc_imp": 0.31, "mc_nac": 0.18, "prazo": 0, "frete_ad": 0.01, "revenda": False},
        {"id": "pf", "nome": "Pessoa Física", "mc_imp": 0.42, "mc_nac": 0.25, "prazo": 0, "frete_ad": 0.005, "revenda": False},
        {"id": "piso", "nome": "Preço Mínimo (piso)", "mc_imp": 0.15, "mc_nac": 0.08, "prazo": 30, "frete_ad": 0.0, "revenda": False},
    ],
    "capag": [
        {"c": "A", "premio": 0.0, "prazo": 30}, {"c": "B", "premio": 0.015, "prazo": 45},
        {"c": "C", "premio": 0.04, "prazo": 75}, {"c": "D", "premio": 0.08, "prazo": 120},
        {"c": "n.d.", "premio": 0.06, "prazo": 90},
    ],
    "perfis": [
        {"id": "pj_cf", "nome": "PJ consumidor final com ICMS (DIFAL fora de MG)", "contribuinte": False, "exonerado": False, "redutor_gov": False, "anexo_xii_zero": False},
        {"id": "pj_exon", "nome": "PJ consumidor final, ICMS exonerado (só MG)", "contribuinte": False, "exonerado": True, "redutor_gov": False, "anexo_xii_zero": False},
        {"id": "orgao", "nome": "Órgão público (adm. direta, autarquia, fundação)", "contribuinte": False, "exonerado": False, "redutor_gov": True, "anexo_xii_zero": True},
        {"id": "cebas", "nome": "Entidade CEBAS", "contribuinte": False, "exonerado": False, "redutor_gov": False, "anexo_xii_zero": True},
        {"id": "pj_rev", "nome": "PJ revenda (contribuinte)", "contribuinte": True, "exonerado": False, "redutor_gov": False, "anexo_xii_zero": False},
        {"id": "pf_ie", "nome": "PF consumidor final com IE (fora de MG)", "contribuinte": True, "exonerado": False, "redutor_gov": False, "anexo_xii_zero": False},
        {"id": "pf", "nome": "Pessoa física", "contribuinte": False, "exonerado": False, "redutor_gov": False, "anexo_xii_zero": False},
    ],
    "ufs": [
        {"uf": u, "reg": r, "aliq": a, "fcp": f, "inter_nac": i, "base_dupla": b} for (u, r, a, f, i, b) in UFS
    ],
}

# Itens pendentes de confirmação do contador (aparecem destacados na tela)
VALIDAR = {
    "federais.cbs", "federais.redutor_compras_gov", "federais.red_anexo_xii_publico",
    "federais.cbs_na_base_icms", "federais.irpj", "federais.csll", "icms.mva_padrao_mg",
}


def padroes():
    return copy.deepcopy(PADROES)
