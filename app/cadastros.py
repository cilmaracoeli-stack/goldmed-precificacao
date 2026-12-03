"""Configuração declarativa dos cadastros (telas de lista e formulário genéricas)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Callable, Optional

from sqlalchemy import select

from . import models as m
from .auth import PAPEIS
from .domain.pricing import METODOS
from .domain.rules import NATUREZAS, STATUS_REGRA

UFS = ["AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR",
       "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO"]
CANAIS = {"importacao_direta": "Importação direta", "fornecedor_nacional": "Fornecedor nacional"}
ESFERAS = {"federal": "Federal", "estadual": "Estadual", "municipal": "Municipal"}
REGIMES = {"simples": "Simples Nacional", "presumido": "Lucro presumido", "real": "Lucro real"}
CLASSES_REFORMA = {"": "—", "cheia": "Alíquota cheia", "reducao_60": "Redução de 60%", "reducao_30": "Redução de 30%",
                   "zero": "Alíquota zero"}
ORIGENS = {"importado": "Importado", "nacional": "Nacional"}


@dataclass
class Campo:
    nome: str
    rotulo: str
    tipo: str = "text"            # text | textarea | number | date | bool | select | password
    ajuda: str = ""
    obrigatorio: bool = False
    opcoes: Optional[Callable] = None  # (db) -> list[(valor, rótulo)]
    lista: bool = False           # exibir na tabela


def _op(d: dict):
    return lambda db: list(d.items())


def _ufs(db):
    return [(u, u) for u in UFS]


def _sel(model, valor, rotulo, vazio=False):
    def f(db):
        itens = [(getattr(o, valor), rotulo(o)) for o in db.scalars(select(model)).all()]
        return ([("", "—")] if vazio else []) + itens
    return f


@dataclass
class Entidade:
    chave: str
    model: type
    titulo: str
    area: str
    campos: list[Campo]
    ajuda: str = ""
    ordem: str = "id"
    excluir: bool = True
    filtros_fixos: dict = field(default_factory=dict)

    @property
    def colunas(self):
        return [c for c in self.campos if c.lista]


def converter(campo: Campo, bruto):
    """Converte e valida o valor do formulário. Levanta ValueError com mensagem em português."""
    if campo.tipo == "bool":
        return bruto in ("on", "true", "1", True)
    v = (bruto or "").strip() if isinstance(bruto, str) else bruto
    if v in ("", None):
        if campo.obrigatorio:
            raise ValueError(f"'{campo.rotulo}' é obrigatório.")
        if campo.tipo in ("number", "date", "select_int"):
            return None
        return ""
    if campo.tipo == "number":
        try:
            return Decimal(str(v).replace(".", "").replace(",", ".")) if "," in str(v) else Decimal(str(v))
        except InvalidOperation:
            raise ValueError(f"'{campo.rotulo}' deve ser um número (use vírgula ou ponto para decimais).")
    if campo.tipo == "int":
        try:
            return int(v)
        except ValueError:
            raise ValueError(f"'{campo.rotulo}' deve ser um número inteiro.")
    if campo.tipo == "date":
        try:
            return date.fromisoformat(v)
        except ValueError:
            raise ValueError(f"'{campo.rotulo}' deve ser uma data válida.")
    if campo.tipo == "select_int":
        return int(v)
    return v


VIG_INI = Campo("vigencia_inicio", "Vigência – início", "date", obrigatorio=True, lista=True)
VIG_FIM = Campo("vigencia_fim", "Vigência – fim", "date", "Vazio = sem data final.", lista=True)
EXEMPLO = Campo("exemplo", "Dado de exemplo", "bool", "Marque para dados fictícios de demonstração.", lista=True)

ENTIDADES: dict[str, Entidade] = {}


def _reg(e: Entidade):
    ENTIDADES[e.chave] = e


_reg(Entidade("empresas", m.Empresa, "Empresas", "cadastros", [
    Campo("razao_social", "Razão social", obrigatorio=True, lista=True),
    Campo("cnpj", "CNPJ", lista=True),
    Campo("observacoes", "Observações", "textarea"),
]))
_reg(Entidade("regimes", m.RegimeEmpresa, "Regime tributário por período", "regras", [
    Campo("empresa_id", "Empresa", "select_int", obrigatorio=True, lista=True,
          opcoes=_sel(m.Empresa, "id", lambda o: o.razao_social)),
    Campo("regime", "Regime", "select", obrigatorio=True, lista=True, opcoes=_op(REGIMES)),
    Campo("simples_ibs_cbs_regular", "Simples com IBS/CBS pelo regime regular", "bool",
          "Somente para optantes do Simples que escolheram recolher IBS/CBS por fora."),
    VIG_INI, VIG_FIM,
    Campo("observacoes", "Observações", "textarea"),
], ajuda="O regime vigente na data do cenário é usado como filtro das regras (ex.: presumido até 2026, real a partir de 2027)."))
_reg(Entidade("estabelecimentos", m.Estabelecimento, "Estabelecimentos", "cadastros", [
    Campo("empresa_id", "Empresa", "select_int", obrigatorio=True, opcoes=_sel(m.Empresa, "id", lambda o: o.razao_social)),
    Campo("nome", "Nome", obrigatorio=True, lista=True),
    Campo("cnpj", "CNPJ", lista=True),
    Campo("uf", "UF", "select", obrigatorio=True, lista=True, opcoes=_ufs),
    Campo("municipio", "Município", lista=True),
    Campo("municipio_ibge", "Código IBGE do município"),
    Campo("regimes_especiais", "Regimes especiais ativos", ajuda="Códigos separados por vírgula (ex.: RE_IMPORTACAO_MG). "
          "Regras com o filtro 'regime especial' só se aplicam se o código estiver aqui.", lista=True),
]))
_reg(Entidade("tributos", m.Tributo, "Tributos e transição", "regras", [
    Campo("codigo", "Código", obrigatorio=True, lista=True, ajuda="Ex.: ICMS, ICMS_DIFAL, PIS, COFINS, IPI, CBS, IBS, IS, ISS."),
    Campo("nome", "Nome", obrigatorio=True, lista=True),
    Campo("esfera", "Esfera", "select", obrigatorio=True, lista=True, opcoes=_op(ESFERAS)),
    Campo("exigido_na_venda", "Exigir regra em toda venda", "bool",
          "Se marcado, a simulação é bloqueada quando não houver regra vigente para o contexto.", lista=True),
    Campo("exigir_de", "Exigir a partir de", "date", lista=True),
    Campo("exigir_ate", "Exigir até", "date", lista=True),
    Campo("extinto_em", "Extinto em", "date", "Regras com alíquota após esta data bloqueiam o cálculo (evita dupla "
          "tributação na transição).", lista=True),
    Campo("descricao", "Descrição", "textarea"),
], ordem="codigo"))
_reg(Entidade("fontes", m.FonteLegal, "Fontes legais", "regras", [
    Campo("titulo", "Título", obrigatorio=True, lista=True),
    Campo("tipo_ato", "Tipo de ato", lista=True),
    Campo("numero", "Número"),
    Campo("dispositivo", "Dispositivo (artigo, inciso, anexo)"),
    Campo("autoridade", "Autoridade emissora", lista=True),
    Campo("esfera", "Esfera", "select", opcoes=_op(ESFERAS), lista=True),
    Campo("jurisdicao", "Jurisdição", ajuda="BR, UF ou código IBGE do município.", lista=True),
    Campo("link", "Link oficial", ajuda="Prefira Planalto, ALMG, SEF/MG, CONFAZ, Receita Federal."),
    Campo("data_publicacao", "Data de publicação", "date"),
    Campo("vigencia_inicio", "Vigência – início", "date"),
    Campo("vigencia_fim", "Vigência – fim", "date"),
    Campo("data_consulta", "Data da consulta", "date", "Quando o texto foi conferido na fonte oficial.", lista=True),
    Campo("observacoes", "Observações", "textarea"),
]))
_reg(Entidade("fornecedores", m.Fornecedor, "Fornecedores", "cadastros", [
    Campo("nome", "Nome", obrigatorio=True, lista=True),
    Campo("documento", "CNPJ / identificação"),
    Campo("pais", "País", lista=True),
    Campo("uf", "UF (se nacional)", lista=True),
    Campo("canal", "Canal de aquisição", "select", opcoes=_op(CANAIS), lista=True),
    EXEMPLO,
]))
_reg(Entidade("produtos", m.Produto, "Produtos e serviços", "cadastros", [
    Campo("codigo", "Código", obrigatorio=True, lista=True),
    Campo("descricao", "Descrição", obrigatorio=True, lista=True),
    Campo("tipo", "Tipo", "select", opcoes=_op({"produto": "Produto", "servico": "Serviço"})),
    Campo("unidade", "Unidade"),
    Campo("familia", "Família", "Usada para escolher a política comercial (multiplicadores por família).", lista=True),
    Campo("ncm", "NCM", ajuda="Classificação confirmada pelo responsável fiscal.", lista=True),
    Campo("cest", "CEST", "Necessário para regras de substituição tributária."),
    Campo("nbs", "NBS (serviços)"),
    Campo("cclasstrib", "cClassTrib (IBS/CBS)"),
    Campo("origem_produto", "Origem", "select", opcoes=_op(ORIGENS), lista=True),
    Campo("classe_reforma", "Enquadramento IBS/CBS", "select", opcoes=_op(CLASSES_REFORMA), lista=True),
    Campo("classe_reforma_status", "Status do enquadramento", "select",
          opcoes=_op({"pendente": "Pendente de validação", "validado": "Validado"}), lista=True),
    Campo("classe_reforma_obs", "Observação do enquadramento", "textarea"),
    Campo("registro_anvisa", "Registro ANVISA"),
    Campo("ref_fornecedor", "Código do fabricante", ajuda="Ex.: Airo 1245. Usado para ligar a tabela de preço às notas."),
    Campo("codigo_erp", "Código no ERP (FLUXIS)", ajuda="Coluna '#Prod.' do relatório de NF-e."),
    Campo("qtd_caixa", "Quantidade por caixa", "number"),
    Campo("ean", "EAN"),
    Campo("ativo", "Ativo", "bool"),
    EXEMPLO,
], ordem="codigo"))
_reg(Entidade("custos", m.CustoProduto, "Custos de aquisição", "cadastros", [
    Campo("produto_id", "Produto", "select_int", obrigatorio=True, lista=True,
          opcoes=_sel(m.Produto, "id", lambda o: f"{o.codigo} – {o.descricao}")),
    Campo("canal", "Canal", "select", obrigatorio=True, opcoes=_op(CANAIS), lista=True),
    Campo("descricao", "Descrição", obrigatorio=True, lista=True),
    Campo("categoria", "Categoria", "select", opcoes=_op({
        "aquisicao": "Aquisição", "frete_entrada": "Frete de entrada", "despesa_aduaneira": "Despesa aduaneira",
        "tributo_recuperavel": "Tributo pago (crédito potencial)", "tributo_nao_recuperavel": "Tributo não recuperável",
        "perda": "Perdas", "insumo": "Insumo / componente", "outros": "Outros"}), lista=True),
    Campo("valor", "Valor unitário", "number", obrigatorio=True, lista=True),
    Campo("moeda", "Moeda", "select", opcoes=_op({"BRL": "R$", "USD": "US$ (convertido pelo câmbio do cenário)"}), lista=True),
    Campo("fator", "Fator", "number", "Multiplicador aplicado ao valor (ex.: fator DI 1,56). Use 1 se não houver.", lista=True),
    Campo("tributo", "Tributo pago (para crédito)", ajuda="Preencha (ex.: ICMS) se esta parcela é tributo destacado na "
          "compra. O crédito só é considerado se houver regra de crédito vigente.", lista=True),
    Campo("fornecedor_id", "Fornecedor", "select_int", opcoes=_sel(m.Fornecedor, "id", lambda o: o.nome, vazio=True)),
    Campo("vigencia_inicio", "Vigência – início", "date"),
    Campo("vigencia_fim", "Vigência – fim", "date"),
    Campo("origem_dado", "Origem do dado", ajuda="Ex.: NF 12345, planilha, cotação."),
], ajuda="Para compras nacionais, separe o ICMS destacado do preço em uma linha própria para que o crédito seja tratado sem dupla contagem."))
_reg(Entidade("perfis", m.PerfilCliente, "Perfis fiscais de cliente", "cadastros", [
    Campo("codigo", "Código", obrigatorio=True, lista=True, ajuda="Usado nos filtros das regras."),
    Campo("nome", "Nome", obrigatorio=True, lista=True),
    Campo("abrangencia", "Abrangência", "select", opcoes=_op({"MG": "Operação interna (MG)", "OUTRAS": "Outras UFs",
                                                              "TODAS": "Todas"}), lista=True),
    Campo("pessoa", "Pessoa", "select", opcoes=_op({"PJ": "Jurídica", "PF": "Física"}), lista=True),
    Campo("contribuinte_icms", "Contribuinte do ICMS", "bool", lista=True),
    Campo("consumidor_final", "Consumidor final", "bool", lista=True),
    Campo("adquirente", "Tipo de adquirente", "select", opcoes=_op({"": "—", "publico_cebas":
                                                                    "Órgão público / entidade CEBAS"}), lista=True),
    Campo("descricao", "Descrição", "textarea"),
], ordem="codigo"))
_reg(Entidade("segmentos", m.Segmento, "Segmentos comerciais", "comercial", [
    Campo("codigo", "Código", obrigatorio=True, lista=True),
    Campo("nome", "Nome", obrigatorio=True, lista=True),
    Campo("licitacao", "Licitação pública", "bool", "Ativa o ajuste por CAPAG.", lista=True),
    Campo("descricao", "Descrição", "textarea"),
]))
_reg(Entidade("politicas", m.PoliticaComercial, "Políticas comerciais (markup / margem)", "comercial", [
    Campo("nome", "Nome", obrigatorio=True, lista=True),
    Campo("segmento", "Segmento", "select", obrigatorio=True, lista=True,
          opcoes=_sel(m.Segmento, "codigo", lambda o: o.nome)),
    Campo("canal", "Canal", "select", opcoes=lambda db: [("", "Qualquer")] + list(CANAIS.items()), lista=True),
    Campo("familia", "Família de produto", "Vazio = todas.", lista=True),
    Campo("perfil", "Perfil fiscal", "select", opcoes=_sel(m.PerfilCliente, "codigo", lambda o: o.nome, vazio=True)),
    Campo("metodo", "Método", "select", obrigatorio=True, opcoes=_op(METODOS), lista=True),
    Campo("fator", "Fator multiplicador", "number", "Para o método multiplicador (ex.: 1,7).", lista=True),
    Campo("alvo_pct", "Margem ou markup alvo (%)", "number", "Margem sobre o preço ou markup sobre o custo, conforme o "
          "método.", lista=True),
    Campo("margem_minima_pct", "Margem mínima (%)", "number", "Alerta quando a margem de contribuição fica abaixo."),
    Campo("comissao_pct", "Comissão (%)", "number", lista=True),
    Campo("despesas_adm_pct", "Despesas administrativas rateadas (%)", "number"),
    Campo("outras_variaveis_pct", "Outras despesas variáveis (%)", "number"),
    Campo("prazo_dias", "Prazo de recebimento (dias)", "int"),
    Campo("taxa_mensal_pct", "Custo financeiro (% ao mês)", "number"),
    Campo("desconto_max_pct", "Desconto máximo (%)", "number"),
    VIG_INI, VIG_FIM, EXEMPLO,
    Campo("observacoes", "Observações", "textarea"),
], ajuda="A simulação escolhe a política vigente mais específica (segmento + canal + família + perfil)."))
_reg(Entidade("fretes", m.FreteRegiao, "Frete por UF / região", "comercial", [
    Campo("uf", "UF", "select", obrigatorio=True, opcoes=_ufs, lista=True),
    Campo("regiao", "Região", lista=True),
    Campo("frete_pct", "Frete (% do preço)", "number", lista=True),
    Campo("frete_fixo", "Frete fixo por unidade (R$)", "number", lista=True),
    VIG_INI, VIG_FIM, EXEMPLO,
], ordem="uf"))
_reg(Entidade("capag", m.AjusteCapag, "Ajuste por CAPAG (licitações)", "comercial", [
    Campo("nota", "Nota CAPAG", obrigatorio=True, lista=True),
    Campo("risco_pct", "Acréscimo de risco (% do preço)", "number", lista=True),
    Campo("prazo_dias", "Prazo esperado de pagamento (dias)", "number", "Se preenchido, substitui o prazo da política "
          "no custo financeiro da licitação.", lista=True),
    Campo("comissao_adicional_pct", "Comissão adicional (%)", "number", lista=True),
    Campo("observacoes", "Observações", "textarea", lista=True),
    EXEMPLO,
], ordem="nota"))
_reg(Entidade("cenarios", m.Cenario, "Cenários", "comercial", [
    Campo("nome", "Nome", obrigatorio=True, lista=True),
    Campo("descricao", "Descrição", "textarea", lista=True),
    Campo("data_referencia", "Data de referência", "date", "Define o período da transição e as regras vigentes.",
          obrigatorio=True, lista=True),
    Campo("cambio_usd", "Câmbio (R$/US$)", "number", "Obrigatório quando houver custo em dólar.", lista=True),
    Campo("ajuste_custo_pct", "Ajuste de custo (%)", "number", "Ex.: 5 para simular custos 5% maiores.", lista=True),
    Campo("responsavel", "Responsável", lista=True),
    EXEMPLO,
], ordem="data_referencia"))
_reg(Entidade("contratos", m.Contrato, "Contratos", "comercial", [
    Campo("numero", "Número", obrigatorio=True, lista=True),
    Campo("cliente", "Cliente", obrigatorio=True, lista=True),
    Campo("objeto", "Objeto", "textarea"),
    VIG_INI, VIG_FIM,
    Campo("regra_reajuste", "Regra de reajuste", "textarea", lista=True),
    Campo("observacoes", "Observações contratuais", "textarea"),
    EXEMPLO,
], ajuda="O sistema não emite parecer jurídico: apenas alerta quando um preço simulado difere do contratado."))
_reg(Entidade("itens_contrato", m.ContratoItem, "Itens de contrato", "comercial", [
    Campo("contrato_id", "Contrato", "select_int", obrigatorio=True, lista=True,
          opcoes=_sel(m.Contrato, "id", lambda o: f"{o.numero} – {o.cliente}")),
    Campo("produto_id", "Produto", "select_int", obrigatorio=True, lista=True,
          opcoes=_sel(m.Produto, "id", lambda o: f"{o.codigo} – {o.descricao}")),
    Campo("preco", "Preço contratado (R$)", "number", obrigatorio=True, lista=True),
]))
_reg(Entidade("precos_referencia", m.PrecoReferencia, "Preços de referência", "comercial", [
    Campo("produto_id", "Produto", "select_int", obrigatorio=True, lista=True,
          opcoes=_sel(m.Produto, "id", lambda o: f"{o.codigo} – {o.descricao}")),
    Campo("segmento", "Segmento", "select", opcoes=_sel(m.Segmento, "codigo", lambda o: o.nome, vazio=True), lista=True),
    Campo("uf_destino", "UF de destino", "select", opcoes=lambda db: [("", "Qualquer")] + _ufs(db), lista=True),
    Campo("descricao", "Descrição", lista=True, ajuda="Ex.: preço atual, concorrente, tabela 2025."),
    Campo("valor", "Valor (R$)", "number", obrigatorio=True, lista=True),
    Campo("data", "Data", "date", lista=True),
]))
_reg(Entidade("usuarios", m.Usuario, "Usuários", "usuarios", [
    Campo("login", "Login", obrigatorio=True, lista=True),
    Campo("nome", "Nome", obrigatorio=True, lista=True),
    Campo("papel", "Papel", "select", obrigatorio=True, opcoes=_op(PAPEIS), lista=True),
    Campo("senha", "Senha", "password", "Deixe em branco para manter a atual."),
    Campo("ativo", "Ativo", "bool", lista=True),
], excluir=False))

# Campos da regra tributária (tela própria, com versionamento e validação)
CAMPOS_REGRA = [
    Campo("descricao", "Descrição", obrigatorio=True, lista=True),
    Campo("tributo", "Tributo", "select", obrigatorio=True, lista=True,
          opcoes=_sel(m.Tributo, "codigo", lambda o: f"{o.codigo} – {o.nome}")),
    Campo("esfera", "Esfera", "select", obrigatorio=True, opcoes=_op(ESFERAS), lista=True),
    Campo("jurisdicao", "Jurisdição", ajuda="BR, a UF (ex.: MG) ou o código IBGE do município.", obrigatorio=True,
          lista=True),
    Campo("tipo", "Tipo", "select", opcoes=_op({"venda": "Tributo na venda", "credito": "Crédito na entrada"}), lista=True),
    Campo("forma", "Forma", "select", opcoes=_op({"por_dentro": "Por dentro (incluído no preço)",
                                                  "por_fora": "Por fora (somado ao preço)",
                                                  "st": "Substituição tributária (por fora, com MVA)"})),
    Campo("efeito", "Efeito", "select", opcoes=_op({"onera": "Onera o preço",
                                                    "destaque_sem_onus": "Só destaque (compensável, sem ônus)"})),
    Campo("aliquota", "Alíquota (%)", "number", "Na venda: alíquota destacada. No crédito: % aproveitável do valor "
          "pago.", obrigatorio=True, lista=True),
    Campo("carga_efetiva", "Carga efetiva (%)", "number", "Se houver crédito presumido ou benefício: o percentual "
          "efetivamente devido (ex.: destaca 18%, carga 14%). Vazio = igual à alíquota.", lista=True),
    Campo("reducao_base", "Redução da base (%)", "number"),
    Campo("mva", "MVA (%)", "number", "Somente para ST."),
    Campo("base_inclui", "Base inclui tributos", ajuda="Códigos separados por vírgula (ex.: IPI)."),
    Campo("base_exclui", "Base exclui tributos", ajuda="Ex.: ICMS na base de PIS/Cofins ou de CBS/IBS."),
    Campo("deduz", "Deduz tributos (ST)", ajuda="Ex.: ICMS próprio na ST."),
    Campo("regime", "Filtro: regime", ajuda="presumido, real, simples. Vazio = qualquer."),
    Campo("uf_origem", "Filtro: UF de origem"),
    Campo("uf_destino", "Filtro: UF de destino", ajuda="Lista separada por vírgula."),
    Campo("municipio", "Filtro: município (IBGE)"),
    Campo("operacao", "Filtro: operação", "select", opcoes=_op({"": "Qualquer", "interna": "Interna",
                                                                 "interestadual": "Interestadual"})),
    Campo("natureza", "Filtro: natureza da operação", ajuda="Ex.: venda, devolucao, bonificacao, transferencia, remessa."),
    Campo("perfis", "Filtro: perfis de cliente", ajuda="Códigos separados por vírgula."),
    Campo("adquirente", "Filtro: adquirente", ajuda="Ex.: publico_cebas."),
    Campo("ncm_prefixos", "Filtro: NCM (prefixos)", ajuda="Ex.: 3005,3006.10"),
    Campo("cest_prefixos", "Filtro: CEST (prefixos)"),
    Campo("classe_reforma", "Filtro: enquadramento IBS/CBS", ajuda="Ex.: reducao_60"),
    Campo("origem_produto", "Filtro: origem", "select", opcoes=lambda db: [("", "Qualquer")] + list(ORIGENS.items())),
    Campo("canal", "Filtro: canal", "select", opcoes=lambda db: [("", "Qualquer")] + list(CANAIS.items())),
    Campo("regime_especial", "Filtro: regime especial", ajuda="Código que deve estar ativo no estabelecimento."),
    Campo("prioridade", "Prioridade", "int", "Maior vence; use para exceções (ex.: isenção para um perfil)."),
    VIG_INI, VIG_FIM,
    Campo("fonte_id", "Fonte legal", "select_int", opcoes=_sel(m.FonteLegal, "id", lambda o: o.titulo, vazio=True)),
    Campo("dispositivo", "Dispositivo", ajuda="Artigo, inciso, item do anexo."),
    Campo("responsavel", "Responsável pela configuração", lista=True),
    EXEMPLO,
    Campo("observacoes", "Observações", "textarea"),
]
NATUREZAS_OPCOES = list(NATUREZAS.items())
STATUS_REGRA_OPCOES = list(STATUS_REGRA.items())
