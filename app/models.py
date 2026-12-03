"""Modelo de dados (persistência). Regras de negócio ficam em app/domain."""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class _Numero(TypeDecorator):
    """Numeric que aceita str/int/float e grava como Decimal (o PostgreSQL rejeita tipos misturados no mesmo lote)."""
    impl = Numeric(18, 6)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or isinstance(value, Decimal):
            return value
        return Decimal(str(value).strip().replace(",", ".")) if str(value).strip() else None


NUM = _Numero()


class Base(DeclarativeBase):
    pass


class Usuario(Base):
    __tablename__ = "usuario"
    id: Mapped[int] = mapped_column(primary_key=True)
    login: Mapped[str] = mapped_column(String(60), unique=True)
    nome: Mapped[str] = mapped_column(String(120))
    senha_hash: Mapped[str] = mapped_column(String(200))
    papel: Mapped[str] = mapped_column(String(20))  # admin | fiscal | comercial | consulta
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)


class Auditoria(Base):
    __tablename__ = "auditoria"
    id: Mapped[int] = mapped_column(primary_key=True)
    quando: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    usuario: Mapped[str] = mapped_column(String(60))
    entidade: Mapped[str] = mapped_column(String(60))
    entidade_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    acao: Mapped[str] = mapped_column(String(40))
    antes: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    depois: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)


class Empresa(Base):
    __tablename__ = "empresa"
    id: Mapped[int] = mapped_column(primary_key=True)
    razao_social: Mapped[str] = mapped_column(String(200))
    cnpj: Mapped[str] = mapped_column(String(20), default="")
    observacoes: Mapped[str] = mapped_column(Text, default="")


class RegimeEmpresa(Base):
    """Regime tributário por período (ex.: presumido até 2026, real a partir de 2027)."""
    __tablename__ = "regime_empresa"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id"))
    regime: Mapped[str] = mapped_column(String(30))  # simples | presumido | real
    simples_ibs_cbs_regular: Mapped[bool] = mapped_column(Boolean, default=False)
    vigencia_inicio: Mapped[date] = mapped_column(Date)
    vigencia_fim: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    observacoes: Mapped[str] = mapped_column(Text, default="")
    empresa: Mapped[Empresa] = relationship()


class Estabelecimento(Base):
    __tablename__ = "estabelecimento"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id"))
    nome: Mapped[str] = mapped_column(String(120))
    cnpj: Mapped[str] = mapped_column(String(20), default="")
    uf: Mapped[str] = mapped_column(String(2))
    municipio: Mapped[str] = mapped_column(String(120), default="")
    municipio_ibge: Mapped[str] = mapped_column(String(10), default="")
    regimes_especiais: Mapped[str] = mapped_column(String(200), default="")  # códigos, separados por vírgula
    empresa: Mapped[Empresa] = relationship()


class Tributo(Base):
    """Cadastro de tributos e quando são exigidos (transição tributária)."""
    __tablename__ = "tributo"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)
    nome: Mapped[str] = mapped_column(String(120))
    esfera: Mapped[str] = mapped_column(String(20))
    exigido_na_venda: Mapped[bool] = mapped_column(Boolean, default=False)
    exigir_de: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    exigir_ate: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    extinto_em: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    descricao: Mapped[str] = mapped_column(Text, default="")


class FonteLegal(Base):
    __tablename__ = "fonte_legal"
    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(String(250))
    tipo_ato: Mapped[str] = mapped_column(String(60), default="")
    numero: Mapped[str] = mapped_column(String(60), default="")
    dispositivo: Mapped[str] = mapped_column(String(200), default="")
    autoridade: Mapped[str] = mapped_column(String(120), default="")
    esfera: Mapped[str] = mapped_column(String(20), default="federal")
    jurisdicao: Mapped[str] = mapped_column(String(20), default="BR")
    link: Mapped[str] = mapped_column(String(400), default="")
    data_publicacao: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    vigencia_inicio: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    vigencia_fim: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    data_consulta: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    observacoes: Mapped[str] = mapped_column(Text, default="")


class RegraTributaria(Base):
    """Regra versionada. Editar cria nova versão; a anterior fica preservada (ativa=False)."""
    __tablename__ = "regra_tributaria"
    id: Mapped[int] = mapped_column(primary_key=True)
    chave: Mapped[str] = mapped_column(String(60), index=True)
    versao: Mapped[int] = mapped_column(Integer, default=1)
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    descricao: Mapped[str] = mapped_column(String(250), default="")
    tributo: Mapped[str] = mapped_column(String(30))
    esfera: Mapped[str] = mapped_column(String(20))
    jurisdicao: Mapped[str] = mapped_column(String(20))
    tipo: Mapped[str] = mapped_column(String(20), default="venda")        # venda | credito
    forma: Mapped[str] = mapped_column(String(20), default="por_dentro")  # por_dentro | por_fora | st
    efeito: Mapped[str] = mapped_column(String(30), default="onera")      # onera | destaque_sem_onus
    aliquota: Mapped[float] = mapped_column(NUM)
    carga_efetiva: Mapped[Optional[float]] = mapped_column(NUM, nullable=True)
    reducao_base: Mapped[float] = mapped_column(NUM, default=0)
    mva: Mapped[float] = mapped_column(NUM, default=0)
    base_inclui: Mapped[str] = mapped_column(String(120), default="")
    base_exclui: Mapped[str] = mapped_column(String(120), default="")
    deduz: Mapped[str] = mapped_column(String(120), default="")
    # filtros (vazio = qualquer)
    regime: Mapped[str] = mapped_column(String(60), default="")
    uf_origem: Mapped[str] = mapped_column(String(120), default="")
    uf_destino: Mapped[str] = mapped_column(String(200), default="")
    municipio: Mapped[str] = mapped_column(String(200), default="")
    operacao: Mapped[str] = mapped_column(String(40), default="")
    perfis: Mapped[str] = mapped_column(String(200), default="")
    ncm_prefixos: Mapped[str] = mapped_column(String(400), default="")
    origem_produto: Mapped[str] = mapped_column(String(40), default="")
    canal: Mapped[str] = mapped_column(String(60), default="")
    natureza: Mapped[str] = mapped_column(String(80), default="")
    adquirente: Mapped[str] = mapped_column(String(60), default="")
    cest_prefixos: Mapped[str] = mapped_column(String(200), default="")
    classe_reforma: Mapped[str] = mapped_column(String(60), default="")
    regime_especial: Mapped[str] = mapped_column(String(120), default="")
    prioridade: Mapped[int] = mapped_column(Integer, default=0)
    vigencia_inicio: Mapped[date] = mapped_column(Date)
    vigencia_fim: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    fonte_id: Mapped[Optional[int]] = mapped_column(ForeignKey("fonte_legal.id"), nullable=True)
    dispositivo: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="rascunho")
    responsavel: Mapped[str] = mapped_column(String(120), default="")
    validado_por: Mapped[str] = mapped_column(String(60), default="")
    validado_em: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    criado_por: Mapped[str] = mapped_column(String(60), default="")
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    exemplo: Mapped[bool] = mapped_column(Boolean, default=False)
    observacoes: Mapped[str] = mapped_column(Text, default="")
    fonte: Mapped[Optional[FonteLegal]] = relationship()


class Fornecedor(Base):
    __tablename__ = "fornecedor"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(200))
    documento: Mapped[str] = mapped_column(String(30), default="")
    pais: Mapped[str] = mapped_column(String(60), default="Brasil")
    uf: Mapped[str] = mapped_column(String(2), default="")
    canal: Mapped[str] = mapped_column(String(30), default="fornecedor_nacional")
    exemplo: Mapped[bool] = mapped_column(Boolean, default=False)


class Produto(Base):
    __tablename__ = "produto"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(60), unique=True)
    descricao: Mapped[str] = mapped_column(String(250))
    unidade: Mapped[str] = mapped_column(String(10), default="UN")
    familia: Mapped[str] = mapped_column(String(80), default="")
    tipo: Mapped[str] = mapped_column(String(10), default="produto")  # produto | servico
    ncm: Mapped[str] = mapped_column(String(12), default="")
    nbs: Mapped[str] = mapped_column(String(12), default="")
    cest: Mapped[str] = mapped_column(String(10), default="")
    cclasstrib: Mapped[str] = mapped_column(String(10), default="")
    classe_reforma: Mapped[str] = mapped_column(String(30), default="")  # cheia | reducao_60 | zero
    classe_reforma_status: Mapped[str] = mapped_column(String(20), default="pendente")
    classe_reforma_obs: Mapped[str] = mapped_column(Text, default="")
    origem_produto: Mapped[str] = mapped_column(String(20), default="importado")
    registro_anvisa: Mapped[str] = mapped_column(String(30), default="")
    codigo_erp: Mapped[str] = mapped_column(String(30), default="")  # código interno no ERP fiscal (FLUXIS #Prod.)
    ref_fornecedor: Mapped[str] = mapped_column(String(60), default="")  # código do fabricante (ex.: Airo 1245)
    qtd_caixa: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ean: Mapped[str] = mapped_column(String(20), default="")
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    exemplo: Mapped[bool] = mapped_column(Boolean, default=False)
    custos: Mapped[list["CustoProduto"]] = relationship(back_populates="produto", cascade="all, delete-orphan")


class CustoProduto(Base):
    """Parcela de custo por produto e canal. Em USD, é convertida pelo câmbio do cenário × fator."""
    __tablename__ = "custo_produto"
    id: Mapped[int] = mapped_column(primary_key=True)
    produto_id: Mapped[int] = mapped_column(ForeignKey("produto.id"))
    canal: Mapped[str] = mapped_column(String(30))  # importacao_direta | fornecedor_nacional
    descricao: Mapped[str] = mapped_column(String(200))
    categoria: Mapped[str] = mapped_column(String(40), default="aquisicao")
    valor: Mapped[float] = mapped_column(NUM)
    moeda: Mapped[str] = mapped_column(String(3), default="BRL")
    fator: Mapped[float] = mapped_column(NUM, default=1)
    tributo: Mapped[str] = mapped_column(String(30), default="")  # tributo pago na entrada (crédito potencial)
    fornecedor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("fornecedor.id"), nullable=True)
    vigencia_inicio: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    vigencia_fim: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    origem_dado: Mapped[str] = mapped_column(String(200), default="")
    produto: Mapped[Produto] = relationship(back_populates="custos")
    fornecedor: Mapped[Optional[Fornecedor]] = relationship()


class PerfilCliente(Base):
    __tablename__ = "perfil_cliente"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)
    nome: Mapped[str] = mapped_column(String(150))
    abrangencia: Mapped[str] = mapped_column(String(10), default="TODAS")  # MG | OUTRAS | TODAS
    pessoa: Mapped[str] = mapped_column(String(2), default="PJ")
    contribuinte_icms: Mapped[bool] = mapped_column(Boolean, default=False)
    consumidor_final: Mapped[bool] = mapped_column(Boolean, default=True)
    adquirente: Mapped[str] = mapped_column(String(30), default="")  # ex.: publico_cebas
    descricao: Mapped[str] = mapped_column(Text, default="")


class Segmento(Base):
    __tablename__ = "segmento"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)
    nome: Mapped[str] = mapped_column(String(120))
    licitacao: Mapped[bool] = mapped_column(Boolean, default=False)
    descricao: Mapped[str] = mapped_column(Text, default="")


class PoliticaComercial(Base):
    __tablename__ = "politica_comercial"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(150))
    segmento: Mapped[str] = mapped_column(String(30))
    canal: Mapped[str] = mapped_column(String(30), default="")
    familia: Mapped[str] = mapped_column(String(80), default="")
    perfil: Mapped[str] = mapped_column(String(30), default="")
    metodo: Mapped[str] = mapped_column(String(30), default="multiplicador")
    alvo_pct: Mapped[float] = mapped_column(NUM, default=0)
    fator: Mapped[float] = mapped_column(NUM, default=0)
    margem_minima_pct: Mapped[Optional[float]] = mapped_column(NUM, nullable=True)
    comissao_pct: Mapped[float] = mapped_column(NUM, default=0)
    despesas_adm_pct: Mapped[float] = mapped_column(NUM, default=0)
    outras_variaveis_pct: Mapped[float] = mapped_column(NUM, default=0)
    prazo_dias: Mapped[int] = mapped_column(Integer, default=0)
    taxa_mensal_pct: Mapped[float] = mapped_column(NUM, default=0)
    desconto_max_pct: Mapped[float] = mapped_column(NUM, default=0)
    vigencia_inicio: Mapped[date] = mapped_column(Date)
    vigencia_fim: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    exemplo: Mapped[bool] = mapped_column(Boolean, default=False)
    observacoes: Mapped[str] = mapped_column(Text, default="")


class FreteRegiao(Base):
    __tablename__ = "frete_regiao"
    id: Mapped[int] = mapped_column(primary_key=True)
    uf: Mapped[str] = mapped_column(String(2))
    regiao: Mapped[str] = mapped_column(String(30))
    frete_pct: Mapped[float] = mapped_column(NUM, default=0)
    frete_fixo: Mapped[float] = mapped_column(NUM, default=0)
    vigencia_inicio: Mapped[date] = mapped_column(Date)
    vigencia_fim: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    exemplo: Mapped[bool] = mapped_column(Boolean, default=False)


class AjusteCapag(Base):
    __tablename__ = "ajuste_capag"
    id: Mapped[int] = mapped_column(primary_key=True)
    nota: Mapped[str] = mapped_column(String(2), unique=True)
    risco_pct: Mapped[float] = mapped_column(NUM, default=0)
    prazo_dias: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # prazo esperado de pagamento do órgão
    comissao_adicional_pct: Mapped[float] = mapped_column(NUM, default=0)
    observacoes: Mapped[str] = mapped_column(Text, default="")
    exemplo: Mapped[bool] = mapped_column(Boolean, default=False)


class Cenario(Base):
    __tablename__ = "cenario"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    descricao: Mapped[str] = mapped_column(Text, default="")
    data_referencia: Mapped[date] = mapped_column(Date)
    cambio_usd: Mapped[Optional[float]] = mapped_column(NUM, nullable=True)
    ajuste_custo_pct: Mapped[float] = mapped_column(NUM, default=0)
    responsavel: Mapped[str] = mapped_column(String(120), default="")
    exemplo: Mapped[bool] = mapped_column(Boolean, default=False)


class Contrato(Base):
    __tablename__ = "contrato"
    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[str] = mapped_column(String(60))
    cliente: Mapped[str] = mapped_column(String(200))
    objeto: Mapped[str] = mapped_column(Text, default="")
    vigencia_inicio: Mapped[date] = mapped_column(Date)
    vigencia_fim: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    regra_reajuste: Mapped[str] = mapped_column(Text, default="")
    observacoes: Mapped[str] = mapped_column(Text, default="")
    exemplo: Mapped[bool] = mapped_column(Boolean, default=False)


class ContratoItem(Base):
    __tablename__ = "contrato_item"
    id: Mapped[int] = mapped_column(primary_key=True)
    contrato_id: Mapped[int] = mapped_column(ForeignKey("contrato.id"))
    produto_id: Mapped[int] = mapped_column(ForeignKey("produto.id"))
    preco: Mapped[float] = mapped_column(NUM)
    contrato: Mapped[Contrato] = relationship()
    produto: Mapped[Produto] = relationship()


class PrecoReferencia(Base):
    """Preço praticado ou de mercado informado pelo usuário, para comparação."""
    __tablename__ = "preco_referencia"
    id: Mapped[int] = mapped_column(primary_key=True)
    produto_id: Mapped[int] = mapped_column(ForeignKey("produto.id"))
    segmento: Mapped[str] = mapped_column(String(30), default="")
    uf_destino: Mapped[str] = mapped_column(String(2), default="")
    descricao: Mapped[str] = mapped_column(String(200), default="Preço atual")
    valor: Mapped[float] = mapped_column(NUM)
    data: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    produto: Mapped[Produto] = relationship()


class Simulacao(Base):
    """Histórico imutável: nunca é sobrescrito."""
    __tablename__ = "simulacao"
    id: Mapped[int] = mapped_column(primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    usuario: Mapped[str] = mapped_column(String(60))
    lote: Mapped[str] = mapped_column(String(40), default="", index=True)
    produto_id: Mapped[int] = mapped_column(ForeignKey("produto.id"))
    cenario_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cenario.id"), nullable=True)
    canal: Mapped[str] = mapped_column(String(30))
    uf_origem: Mapped[str] = mapped_column(String(2))
    uf_destino: Mapped[str] = mapped_column(String(2))
    perfil: Mapped[str] = mapped_column(String(30))
    segmento: Mapped[str] = mapped_column(String(30))
    natureza: Mapped[str] = mapped_column(String(30), default="venda")
    data_referencia: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(30))
    preco_produto: Mapped[Optional[float]] = mapped_column(NUM, nullable=True)
    preco_total: Mapped[Optional[float]] = mapped_column(NUM, nullable=True)
    margem_pct: Mapped[Optional[float]] = mapped_column(NUM, nullable=True)
    carga_pct: Mapped[Optional[float]] = mapped_column(NUM, nullable=True)
    contexto: Mapped[dict] = mapped_column(JSON)
    parametros: Mapped[dict] = mapped_column(JSON)
    resultado: Mapped[dict] = mapped_column(JSON)
    premissas: Mapped[dict] = mapped_column(JSON)  # snapshot das regras, fontes e políticas usadas
    observacoes: Mapped[str] = mapped_column(Text, default="")
    produto: Mapped[Produto] = relationship()
    cenario: Mapped[Optional[Cenario]] = relationship()


class NotaItem(Base):
    """Item de NF-e importado de relatório do ERP (acompanhamento de custo real e de preço praticado)."""
    __tablename__ = "nota_item"
    id: Mapped[int] = mapped_column(primary_key=True)
    chave: Mapped[str] = mapped_column(String(120), unique=True)  # evita importar duas vezes a mesma linha
    tipo: Mapped[str] = mapped_column(String(10))  # entrada | saida
    data_emissao: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    numero_nfe: Mapped[str] = mapped_column(String(20), default="")
    entidade: Mapped[str] = mapped_column(String(200), default="")
    documento: Mapped[str] = mapped_column(String(30), default="")
    cidade: Mapped[str] = mapped_column(String(80), default="")
    uf: Mapped[str] = mapped_column(String(2), default="")
    utilizacao: Mapped[str] = mapped_column(String(80), default="")
    codigo_erp: Mapped[str] = mapped_column(String(30), default="")
    descricao: Mapped[str] = mapped_column(String(300), default="")
    ncm: Mapped[str] = mapped_column(String(12), default="")
    cfop: Mapped[str] = mapped_column(String(10), default="")
    unidade: Mapped[str] = mapped_column(String(10), default="")
    quantidade: Mapped[float] = mapped_column(NUM, default=0)
    preco_unitario: Mapped[float] = mapped_column(NUM, default=0)
    valor_produtos: Mapped[float] = mapped_column(NUM, default=0)
    desconto: Mapped[float] = mapped_column(NUM, default=0)
    frete: Mapped[float] = mapped_column(NUM, default=0)
    seguro: Mapped[float] = mapped_column(NUM, default=0)
    despesas_aduaneiras: Mapped[float] = mapped_column(NUM, default=0)
    ii: Mapped[float] = mapped_column(NUM, default=0)
    aliq_icms: Mapped[float] = mapped_column(NUM, default=0)
    icms: Mapped[float] = mapped_column(NUM, default=0)
    icms_st: Mapped[float] = mapped_column(NUM, default=0)
    ipi: Mapped[float] = mapped_column(NUM, default=0)
    pis: Mapped[float] = mapped_column(NUM, default=0)
    cofins: Mapped[float] = mapped_column(NUM, default=0)
    valor_total: Mapped[float] = mapped_column(NUM, default=0)
    produto_id: Mapped[Optional[int]] = mapped_column(ForeignKey("produto.id"), nullable=True)
    arquivo: Mapped[str] = mapped_column(String(200), default="")
    importado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    produto: Mapped[Optional[Produto]] = relationship()
