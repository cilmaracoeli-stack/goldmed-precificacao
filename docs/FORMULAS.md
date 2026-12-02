# Fórmulas do motor de preços

Implementação: `app/domain/pricing.py` (cálculo) e `app/domain/rules.py` (seleção de regras).
Testes: `tests/test_pricing.py` e `tests/test_rules.py`.

## 1. Custo

| Símbolo | Definição |
|---|---|
| Custo bruto | Soma das parcelas de custo do produto no canal escolhido, vigentes na data do cenário. Parcelas em USD: `valor × fator × câmbio do cenário`. |
| Crédito potencial | Parcela de custo marcada com um tributo (ex.: ICMS destacado na compra). |
| Crédito considerado | `crédito potencial × % aproveitável` da regra de crédito vigente. **Sem regra de crédito, o crédito é zero** e o resultado vira preliminar. |
| `C` (custo líquido) | `custo bruto − créditos considerados` |
| `Ff` | Parcelas fixas por unidade (frete fixo, outras). |

O ICMS destacado na compra deve ser lançado **separado** do preço (uma linha "preço sem ICMS" e outra "ICMS destacado"). Assim o custo bruto é o valor pago e o crédito reduz o custo uma única vez.

## 2. Tributos de venda: coeficientes proporcionais ao preço `P`

Para cada regra de venda selecionada:

```
alíq      = alíquota × (1 − redução de base)
c_nominal = alíq × (1 + Σ c[base inclui] − Σ c[base exclui])
ST:  c_st = alíq_interna × (1 + MVA) × (1 + Σ c[base inclui]) − Σ c[deduz]   (mínimo 0)
c_efetivo = c_nominal × carga_efetiva / alíquota     (se houver carga efetiva; senão = c_nominal)
```

- `base inclui` / `base exclui` referenciam outros tributos (ex.: IPI na base do ICMS; ICMS fora da base de PIS/Cofins e de CBS/IBS). As referências usam o valor **destacado** (nominal).
- Dependências circulares bloqueiam o cálculo.
- `efeito = destaque_sem_onus` (ex.: CBS 0,9% e IBS 0,1% em 2026): o valor é destacado mas não entra no preço.

```
D = Σ c_efetivo dos tributos "por dentro" que oneram
F = Σ c_efetivo dos tributos "por fora" e ST que oneram
```

## 3. Despesas variáveis e custo financeiro

```
V = comissão + frete % + despesas adm. + outras + custo financeiro + risco (CAPAG)
custo financeiro = 1 − 1 / (1 + i)^(dias / 30)
```

## 4. Preço

| Método | Fórmula | Interpretação do alvo |
|---|---|---|
| Margem sobre preço | `P = (C + Ff) / (1 − D − V − M)` | `M` = margem de contribuição em % do preço |
| Markup sobre custo | `P = (C + Ff) × (1 + K) / (1 − D − V)` | `K` = contribuição desejada em % do custo |
| Multiplicador | `P = (C + Ff) × fator` | prática atual da empresa (tributos e despesas saem de dentro do fator) |

Se `1 − D − V − M ≤ 0`, o cálculo é bloqueado (parâmetros inviáveis).

```
P' (com desconto)       = P × (1 − desconto)
Total ao cliente        = P' + Σ destacado dos tributos por fora
Margem de contribuição  = P' × (1 − D − V) − C − Ff
Markup efetivo          = P' / (C + Ff) − 1
Carga tributária        = Σ valores que oneram / total ao cliente
```

## 5. Valores por tributo

| Coluna | Definição |
|---|---|
| Destacado | `c_nominal × P'` (o que sai na nota) |
| Onera o preço | `c_efetivo × P'` |
| Benefício | destacado − onerado (ex.: crédito presumido) |
| Crédito considerado | crédito de entrada do mesmo tributo |
| Devido estimado | onerado − crédito considerado, por unidade (a apuração real é por período) |

## 6. Sensibilidade

Recalcula o preço com choques padronizados (custo +10%, alvo +1 p.p., comissão +1 p.p., frete +1 p.p., prazo +30 dias, cada alíquota +1 p.p., fator +0,1) e ordena pelo impacto.

## 7. Seleção de regras (`rules.py`)

1. Considera só regras **ativas** (última versão), **vigentes** na data do cenário e cujos filtros batem com o contexto (regime, UF origem/destino, município, operação interna/interestadual, natureza, perfil, adquirente, NCM, CEST, enquadramento IBS/CBS, origem, canal, regime especial do estabelecimento). Filtro vazio = qualquer.
2. Por tributo e tipo, vence a maior **prioridade** e depois a maior **especificidade** (nº de filtros). Empate = conflito bloqueante.
3. Revogadas/expiradas nunca são usadas. Rascunho/pendente são usadas, mas o resultado vira **preliminar**.
4. Tributo marcado como "exigido na venda" no período, sem regra aplicável, **bloqueia** (o sistema não presume zero).
5. Tributo com data de extinção e regra onerando depois dela **bloqueia** (evita dupla tributação na transição).

## 8. Status do resultado

| Status | Quando |
|---|---|
| Incompleto | Há pendência bloqueante. Nenhum preço é apresentado. |
| Preliminar | Calculado, mas com regra não validada, crédito sem regra, frete ausente, ajuste manual, margem abaixo do mínimo etc. |
| Premissas validadas | Todas as regras usadas validadas e sem alertas. Continua sendo simulação. |
