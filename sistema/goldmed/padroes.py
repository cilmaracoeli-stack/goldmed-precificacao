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
        "cbs": 0.104,               # validada em 11/12/2026: referência do Senado (PRS 76/2026: 10,5% = CBS 10,4% + IBS 0,1%)
        "cbs_referencia_senado": 0.104,
        "ibs_teste": 0.001,
        "ibs_no_preco": False,      # Q9: IBS de teste não destacado nem debitado
        "redutor_compras_gov": 0.397,   # LC 214, compras governamentais em 2027 (fontes divergem)
        "redutor_cumulativo": True, # redutor aplicado sobre a alíquota já reduzida pelo anexo
        "cbs_na_base_icms": True,   # contabilidade (07/12): ICMS e DIFAL sobre produto + frete + CBS
        # LC 214, art. 12, § 2º, V: de 2026 a 2032 o ICMS (inclusive o DIFAL) NÃO integra a base da CBS/IBS.
        # Conferido na NF-e 28832 da Vuelo (04/12/2026): base CBS = produto + frete − ICMS − PIS − COFINS; IPI fora.
        "icms_fora_base_cbs": True,
        # IRPJ e CSLL no preço: sem previsão de lucro real em 2027 (taxas bancárias altas). Tirar dá
        # competitividade, mas se o prejuízo não for comprovado a margem cai. Validar com a Teresinha.
        "irpj_csll_no_preco": True,
        "irpj": 0.012,
        "csll": 0.010,
        "credito_cbs_nacional": True,   # crédito da compra nacional abate o débito
        "credito_cbs_importado_contabil": True,  # importado direto: crédito só contábil (não reduz custo)
    },
    # Enquadramentos da CBS para produtos de saúde (LC 214/2025, texto compilado com a LC 227/2026)
    # reducao: redução da alíquota em qualquer venda; zero_publico: alíquota zero quando o comprador
    # é órgão público (adm. direta, autarquia, fundação) ou entidade de saúde imune com CEBAS que atende o SUS
    "anexos": [
        {"id": "geral", "nome": "Alíquota geral (fora dos anexos)", "lei": "LC 214, art. 14", "reducao": 0.0, "zero_publico": False,
         "explica": "Produto que não está em nenhum anexo de redução: paga a alíquota cheia da CBS. É o caso dos produtos importados diretamente pela GoldMed (Pharmaplast, Kwality). Na venda para órgão público ainda vale o redutor de compras governamentais."},
        {"id": "anexo_iv", "nome": "Anexo IV · Dispositivos médicos", "lei": "art. 131 (60%) e art. 144, II (zero)", "reducao": 0.60, "zero_publico": True,
         "explica": "Alguns produtos de fornecedores nacionais: itens da Cirúrgica Fernandes, a Membracel e os produtos Helianto. Redução de 60% em qualquer venda. Alíquota zero quando quem compra é órgão público ou entidade CEBAS que atende o SUS. O item precisa cumprir as regras da Anvisa."},
        {"id": "anexo_xii", "nome": "Anexo XII · Dispositivos médicos com alíquota zero", "lei": "art. 144, I", "reducao": 1.0, "zero_publico": True,
         "explica": "Dispositivos médicos listados no Anexo XII têm alíquota zero em qualquer venda, para qualquer cliente."},
        {"id": "anexo_v", "nome": "Anexo V · Acessibilidade para pessoas com deficiência", "lei": "art. 132 (60%) e art. 145, II (zero)", "reducao": 0.60, "zero_publico": True,
         "explica": "Dispositivos de acessibilidade próprios para pessoas com deficiência. Redução de 60%; zero quando quem compra é órgão público ou entidade CEBAS."},
        {"id": "anexo_xiii", "nome": "Anexo XIII · Acessibilidade com alíquota zero", "lei": "art. 145, I", "reducao": 1.0, "zero_publico": True,
         "explica": "Dispositivos de acessibilidade do Anexo XIII (ex.: cadeiras de rodas, aparelhos auditivos) têm alíquota zero em qualquer venda."},
        {"id": "medicamento", "nome": "Medicamentos registrados na Anvisa", "lei": "art. 133 (60%) e art. 146, § 1º (zero)", "reducao": 0.60, "zero_publico": True,
         "explica": "Medicamentos com registro na Anvisa têm redução de 60%. São zero quando comprados por órgão público ou entidade CEBAS, e também soros e vacinas."},
        {"id": "medicamento_zero", "nome": "Medicamentos das linhas de cuidado (lista oficial)", "lei": "art. 146, caput (redação da LC 227/2026)", "reducao": 1.0, "zero_publico": True,
         "explica": "Medicamentos para doenças raras, negligenciadas, oncologia, diabetes, HIV/IST, cardiovasculares e Farmácia Popular. Alíquota zero. A lista é publicada a cada 120 dias e substituiu o antigo Anexo XIV."},
        {"id": "anexo_vi", "nome": "Anexo VI · Nutrição enteral e parenteral", "lei": "art. 134 (60%) e art. 146, § 2º (zero)", "reducao": 0.60, "zero_publico": True,
         "explica": "Composições para nutrição enteral ou parenteral e fórmulas para erros inatos do metabolismo. Redução de 60%; zero quando quem compra é órgão público ou entidade CEBAS."},
        {"id": "anexo_viii", "nome": "Anexo VIII · Higiene pessoal e limpeza", "lei": "art. 136", "reducao": 0.60, "zero_publico": False,
         "explica": "Produtos de higiene pessoal e limpeza consumidos principalmente por famílias de baixa renda (ex.: fraldas, absorventes, papel higiênico). Redução de 60%. Curativos não entram aqui."},
    ],
    "icms": {
        "regime_especial_importado": True,
        "mg_destaca": 0.18,
        "mg_efetivo": 0.14,
        "inter_importado_destaca": 0.04,
        "inter_importado_efetivo": 0.015,
        "inter_importado_preco": "destacado",  # 'destacado' (4%) ou 'efetivo' (1,5%)
        "difal_consumidor_final": True,   # DIFAL incluído na nota para todo consumidor final fora de MG
        "st_revenda_fora_mg_cliente": True,
        "mva_padrao_mg": 0.6583,
        "credito_compra_mg": 0.18,
        "credito_compra_s_se": 0.12,
        "credito_compra_outras": 0.07,
        "credito_compra_importado": 0.04,
    },
    "compra": {
        "cambio_modo": "auto",      # 'auto' = média PTAX venda × (1 + acréscimo); 'manual' = valor abaixo
        "cambio_dias": 30,
        "cambio_acrescimo": 0.10,   # decisão da Cilmara 10/12/2026 (corrigido de 22% para 10%)
        "cambio": 6.50,             # valor manual (usado também se a cotação não puder ser consultada)
        "fator_importacao": 1.56,   # antigo fator fixo; substituído pela composição abaixo (10/12/2026)
        "fator_modo": "soma",       # 'soma' = 1 + soma dos percentuais; 'multiplica' = (1+a) × (1+b) × (1+c)
        "fator_cambio_logistica": 0.22,  # câmbio, juros e hedge, frete nacional e internacional, despesas aduaneiras
        "fator_cbs": 0.104,              # CBS da importação
        "fator_operacional": 0.20,       # custos operacionais da empresa
        "ipi_no_custo": True,
        "st_nacional_so_mg": True,       # ST paga por guia entra no preço só em vendas dentro de MG
        "frete_compra_nacional": 0.0,   # padrão para fornecedores sem regra própria
        # regra: 'pct' = percentual sobre a NF; 'embutido' = frete já no preço; 'media_se' = frete médio GoldMed p/ Sudeste
        # cada linha liga o fornecedor cadastrado (chave = CNPJ só com números) à regra de frete
        "fornecedores_frete": [
            {"chave": "61418042000131", "cnpj": "61.418.042/0001-31", "nome": "CIRURGICA FERNANDES C.MAT.CIR.HO.SO.LTDA", "apelido": "CIRÚRGICA FERNANDES", "regra": "pct", "pct": 0.02},
            {"chave": "07642426000198", "cnpj": "07.642.426/0001-98", "nome": "EQUILIBRIUM DISTRIBUIDORA DE MEDICAMENTOS LTDA", "apelido": "EQUILIBRIUM", "regra": "pct", "pct": 0.02},
            {"chave": "04159536000105", "cnpj": "04.159.536/0001-05", "nome": "VUELO PHARMA LTDA", "apelido": "VUELO PHARMA", "regra": "pct", "pct": 0.02},
            {"chave": "04506487000130", "cnpj": "04.506.487/0001-30", "nome": "HELIANTO FARMACEUTICA LTDA", "apelido": "HELIANTO", "regra": "embutido", "pct": 0.0},
            {"chave": "19585158000360", "cnpj": "19.585.158/0003-60", "nome": "CARDINAL HEALTH DO BRASIL LTDA", "apelido": "CARDINAL HEALTH", "regra": "embutido", "pct": 0.0},
            {"chave": "09107943000192", "cnpj": "09.107.943/0001-92", "nome": "POOLTEX INDUSTRIA E COMERCIO", "apelido": "POOLTEX", "regra": "media_se", "pct": 0.0},
        ],
    },
    "venda": {
        "comissao_sobre_cbs": False,
        "taxa_financeira_mes": 0.015,
        "outras_despesas": 0.005,
        "frete_regiao": {"MG": 0.06, "SE": 0.045, "S": 0.04, "CO": 0.055, "NE": 0.06, "N": 0.06},
        "pedido_minimo": {"MG": 800, "SE": 1500, "Outras": 2500},
        # distribuidor (Revenda Atacadista): frete CIF só acima deste valor de mercadoria sem CBS (Cilmara 11/12); até ele, FOB
        "cif_distribuidor": 5000,
    },
    # comissão por perfil de vendedor (decisão da Cilmara, 10/12/2026). Se o vendedor reduzir a margem
    # de contribuição na proposta, a comissão cai na mesma proporção.
    "comissoes": {
        "perfis": [
            {"id": "representante", "nome": "Representante comercial", "membros": "Evandro, Distrigold, Hosmed, Cilmara", "comissao": 0.05, "comissao_licitacao": 0.06},
            {"id": "interno", "nome": "Vendedor interno", "membros": "", "comissao": 0.02, "comissao_licitacao": 0.06},
            {"id": "externo", "nome": "Vendedor externo", "membros": "", "comissao": 0.02, "comissao_licitacao": 0.06},
        ],
        "padrao_tabela": "representante",
        "reducao_proporcional": True,
    },
    "clientes": [
        {"id": "rev_var", "nome": "Revenda Varejista (Cirúrgica)", "mc_imp": 0.25, "mc_nac": 0.17, "prazo": 30, "frete_ad": 0.0, "mc_min_imp": 0.15, "mc_min_nac": 0.08, "revenda": True},
        {"id": "rev_atac", "nome": "Revenda Atacadista (Distribuidor)", "mc_imp": 0.18, "mc_nac": 0.13, "prazo": 45, "frete_ad": 0.0, "mc_min_imp": 0.15, "mc_min_nac": 0.08, "revenda": True},
        {"id": "clinica", "nome": "Clínica / Home Care", "mc_imp": 0.32, "mc_nac": 0.18, "prazo": 30, "frete_ad": 0.0, "mc_min_imp": 0.15, "mc_min_nac": 0.08, "revenda": False},
        {"id": "hospital", "nome": "Hospitalar", "mc_imp": 0.26, "mc_nac": 0.13, "prazo": 60, "frete_ad": 0.0, "mc_min_imp": 0.15, "mc_min_nac": 0.08, "revenda": False},
        {"id": "licitacao", "nome": "Licitação Pública", "mc_imp": 0.31, "mc_nac": 0.18, "prazo": 0, "frete_ad": 0.01, "mc_min_imp": 0.15, "mc_min_nac": 0.08, "revenda": False},
        {"id": "pf", "nome": "Pessoa Física", "mc_imp": 0.42, "mc_nac": 0.25, "prazo": 0, "frete_ad": 0.005, "mc_min_imp": 0.15, "mc_min_nac": 0.08, "revenda": False},
        {"id": "piso", "nome": "Preço Mínimo (piso)", "mc_imp": 0.15, "mc_nac": 0.08, "prazo": 30, "frete_ad": 0.0, "mc_min_imp": 0.15, "mc_min_nac": 0.08, "revenda": False},
    ],
    "capag": [
        {"c": "A", "premio": 0.0, "prazo": 30}, {"c": "B", "premio": 0.015, "prazo": 45},
        {"c": "C", "premio": 0.04, "prazo": 75}, {"c": "D", "premio": 0.08, "prazo": 120},
        {"c": "n.d.", "premio": 0.06, "prazo": 90},
    ],
    "perfis": [
        {"id": "pj_cf", "nome": "PJ consumidor final", "contribuinte": False, "exonerado": False, "redutor_gov": False, "anexo_xii_zero": False},
        {"id": "pj_exon", "nome": "PJ consumidor final, ICMS exonerado (MG)", "contribuinte": False, "exonerado": True, "redutor_gov": False, "anexo_xii_zero": False},
        {"id": "orgao", "nome": "Órgão público (adm. direta, autarquia, fundação)", "contribuinte": False, "exonerado": False, "redutor_gov": True, "anexo_xii_zero": True},
        {"id": "cebas", "nome": "Entidade CEBAS", "contribuinte": False, "exonerado": False, "redutor_gov": False, "anexo_xii_zero": True},
        {"id": "pj_rev", "nome": "PJ revenda (contribuinte)", "contribuinte": True, "exonerado": False, "redutor_gov": False, "anexo_xii_zero": False},
        {"id": "pf_ie", "nome": "PF com inscrição estadual (fora de MG)", "contribuinte": True, "exonerado": False, "redutor_gov": False, "anexo_xii_zero": False},
        {"id": "pf", "nome": "Pessoa física", "contribuinte": False, "exonerado": False, "redutor_gov": False, "anexo_xii_zero": False},
    ],
    "ufs": [
        {"uf": u, "reg": r, "aliq": a, "fcp": f, "inter_nac": i, "base_dupla": b} for (u, r, a, f, i, b) in UFS
    ],
}

# Itens pendentes de confirmação do contador (aparecem destacados na tela)
# premissas ainda pendentes de validação (as demais foram validadas pela Cilmara em 10/12/2026)
VALIDAR = {"federais.irpj_csll_no_preco", "clientes", "fcp_al_rj", "margens_sku"}


def padroes():
    return copy.deepcopy(PADROES)


def completar(dados):
    """Acrescenta a uma versão salva antes as chaves novas dos padrões (sem mudar o que já foi salvo)."""
    base = padroes()
    def junta(d, b):
        for k, v in b.items():
            if k not in d:
                d[k] = copy.deepcopy(v)
            elif isinstance(v, dict) and isinstance(d[k], dict):
                junta(d[k], v)
    junta(dados, base)
    # nomes, base legal e explicações dos anexos vêm sempre da versão atual do sistema
    textos = {a["id"]: a for a in base["anexos"]}
    for a in dados.get("anexos", []):
        if a.get("id") in textos:
            for k in ("nome", "lei", "explica"):
                a[k] = textos[a["id"]][k]
    for f in dados.get("compra", {}).get("fornecedores_frete", []):
        if str(f.get("nome", "")).upper().startswith("POOLFIX"):
            f["nome"] = "POOLTEX"  # confirmado pela Cilmara em 10/12/2026
    # campos novos dos tipos de cliente (lista): completa pelo id
    cb = {x["id"]: x for x in base["clientes"]}
    for x in dados.get("clientes", []):
        for k, v in cb.get(x.get("id"), {"mc_min_imp": 0.15, "mc_min_nac": 0.08}).items():
            x.setdefault(k, v)
    nomes = {x["id"]: x["nome"] for x in base["perfis"]}
    for x in dados.get("perfis", []):
        if x.get("id") in nomes:
            x["nome"] = nomes[x["id"]]
    return dados
