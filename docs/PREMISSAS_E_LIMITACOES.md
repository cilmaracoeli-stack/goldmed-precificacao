# Premissas, fontes legais e limitações

> Este sistema é uma ferramenta de **simulação**. Os resultados dependem das regras cadastradas e devem ser validados por profissionais tributários e contábeis. Nada aqui é parecer jurídico ou fiscal.

## Princípios de conformidade adotados

- Nenhuma alíquota, crédito, benefício ou tratamento está fixo no código. Tudo é regra cadastrada com esfera (federal, estadual, municipal), jurisdição (BR, UF, município IBGE), vigência, filtros, fonte legal, dispositivo, responsável, status e versão.
- Regras são versionadas: editar cria nova versão em rascunho; as anteriores ficam guardadas e cada simulação grava as versões, fontes e datas de consulta usadas.
- Validação exige perfil fiscal/admin, pessoa diferente de quem criou a versão, fonte legal vinculada e data de consulta registrada.
- Ausência de regra para tributo exigido bloqueia o cálculo. Para "não incide", cadastre regra com alíquota 0 e a fonte.
- Interestadual não usa automaticamente as regras internas de MG: as regras são filtradas pela UF de destino e pelo tipo de operação.
- ICMS e IBS/CBS são regras separadas, cada uma com sua vigência.
- IRPJ/CSLL não são tratados como tributo sobre a venda. No lucro presumido, a empresa pode optar por uma regra de "componente de resultado" (`IRPJ_CSLL_PRESUMIDO`), como já faz nas planilhas.

## Escopo estadual inicial: Minas Gerais

Estabelecimento faturador em MG, venda de mercadorias. O cadastro permite separar:

| Situação | Como configurar |
|---|---|
| Venda interna MG | filtro `operacao = interna`, `uf_origem = MG` |
| Interestadual por UF de destino | `operacao = interestadual`, `uf_destino = SP,RJ…` |
| Consumidor final contribuinte × não contribuinte | perfis de cliente (`perfis`) e campo contribuinte do perfil |
| Com ou sem ST | regra `forma = st` com MVA e filtro de NCM/CEST |
| Benefícios e regimes especiais | `carga_efetiva` (crédito presumido), `reducao_base`, filtro `regime_especial` (código ativo no estabelecimento), `prioridade` para exceções |
| Devolução, bonificação, transferência, remessa | filtro `natureza` |
| Órgão público / CEBAS | perfil com adquirente `publico_cebas` |
| Outros estados com estabelecimento | novo estabelecimento e regras com `uf_origem` da nova UF |

### Fontes cadastradas na carga inicial

Endereços oficiais localizados em 02/12/2026 (data de consulta registrada) ou no padrão do portal oficial (sem data de consulta, marcados "confirmar"):

| Fonte | Endereço |
|---|---|
| Lei MG nº 6.763/1975 | https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/leis/l6763_1975.html · ALMG: https://www.almg.gov.br/legislacao-mineira/texto/LEI/6763/1975/ |
| RICMS/MG – Decreto nº 48.589/2023 | https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/ricms2023/ · decreto: https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/decretos/2023/d48589_2023.html |
| LC nº 214/2025 | https://www2.camara.leg.br/legin/fed/leicom/2025/leicomplementar-214-16-janeiro-2025-796905-normaatualizada-pl.pdf |
| LC nº 227/2026 | https://planalto.gov.br/ccivil_03/leis/lcp/lcp227.htm |
| CONFAZ (convênios, protocolos, ajustes) | https://www.confaz.fazenda.gov.br/legislacao/convenios |
| CF/88, EC 132/2023, LC 87/1996, LC 24/1975, LC 160/2017, LC 190/2022, CTN, Leis 9.718/98, 10.637/02, 10.833/03, 9.249/95 | Portal do Planalto (confirmar) |
| Res. SF 22/1989 e 13/2012, STF Tema 69 | link oficial a informar |

**O sistema não conferiu o texto dos dispositivos.** Os sites oficiais não estavam acessíveis a partir do ambiente onde o app foi construído; os endereços foram localizados por busca. Cada dispositivo precisa ser conferido e a data de consulta atualizada pelo responsável.

## Dados de demonstração (todos marcados como exemplo, nenhum validado)

| Premissa | Origem |
|---|---|
| ICMS MG interno importado com regime especial: destaca 18%, carga efetiva 14% | Informado pela empresa |
| ICMS interestadual importado: destaca 4%, efetivo 1,5% | Informado pela empresa |
| Sem ICMS na entrada da importação (regime especial) | Informado pela empresa |
| DIFAL só para consumidor final; 18,5% (DIFAL + FCP máximo) | Informado pela empresa; precisa virar uma regra por UF |
| ICMS nacional 18% interno, 7%/12% interestadual | Regra geral, conferir NCM |
| PIS 0,65% e Cofins 3% (cumulativo) até 12/2026, base sem ICMS | Informado pela empresa |
| IRPJ/CSLL presumido 2,28% sobre receita | Lei 9.249/95, sem adicional de IR |
| Lucro presumido até 12/2026, lucro real a partir de 01/2027 | Informado pela empresa |
| CBS 0,9% e IBS 0,1% em 2026, só destaque | Informado pela empresa |
| CBS 11,35% a partir de 2027, redução de 60% (Anexo IV), zero para órgão público/CEBAS | Alíquota prevista informada pela empresa; enquadramento da planilha NCMs_LC214 |
| Custo importado = FOB USD × câmbio 6,00 × fator 1,56 | Decisão da empresa (cobre hedge e nacionalização) |
| Produtos, fornecedores, custos FOB e multiplicadores por segmento | **Fictícios**, só para demonstrar o método |
| Frete por UF: MG 6%; SP, RJ e ES 4,5%; Sul 4%; Centro-Oeste 5,5%; Nordeste 6%; Norte 10% | Análise de frete por estado (186 cotações, dez/2026); substitui o frete regional da v10; a confirmar com frete pago |
| Frete fixo por remessa abaixo de um pedido mínimo por região | Ainda não aplicado: mínimos a validar (o campo "frete fixo" do cadastro já existe) |
| Regras de ICMS terminam em 31/12/2028 | Proposital: o cenário 2029 mostra o bloqueio por falta das regras de transição ICMS→IBS |

## O que a empresa precisa configurar e validar

1. **Regime especial de importação** (e-PTA/TTD): número, vigência, condições, carga efetiva por operação e se alcança vendas a consumidor final e a órgãos públicos.
2. **DIFAL por UF de destino**: alíquota interna + FCP de cada UF, base de cálculo (única ou dupla) e responsabilidade (contribuinte × não contribuinte).
3. **ICMS por NCM em MG**: alíquota, reduções de base, isenções (ex.: Anexo I do RICMS/MG) e se há ST (NCM/CEST dos produtos nacionais e protocolos aplicáveis).
4. **Perfil "ICMS exonerado"**: hipótese legal e se o imposto dispensado deve ser abatido do preço.
5. **IPI** na saída do importador: alíquota TIPI por NCM até 2026.
6. **Transição 2029–2032**: percentuais de ICMS e IBS de cada ano; alíquotas de referência de CBS e IBS fixadas pelo Senado; tratamento de 2027–2028 do IBS 0,1%.
7. **Créditos**: regras de crédito de CBS/IBS na importação e nas compras nacionais a partir de 2027 (lucro real) e de ICMS nas compras nacionais.
8. **Enquadramento de cada produto** nos anexos da LC 214/2025 (levantamento por NCM já iniciado, todo pendente).
9. **Cadastros reais**: CNPJ, município, regimes especiais do estabelecimento; NCM dos produtos nacionais; custos atualizados; fretes por região; política de CAPAG; comissões.

## Dados importados (notas e tabela de preço)

- O custo de importados usado na simulação é **FOB US$ × câmbio do cenário × fator** (decisão da empresa, fator
  1,56). O custo real das notas (FOB em R$, frete, seguro, despesas aduaneiras, PIS/COFINS-importação) fica só como
  acompanhamento no resumo por produto.
- Produtos criados a partir das notas ou da tabela entram **sem enquadramento na reforma** (status pendente).
- A ligação nota ↔ tabela usa o código do fabricante no início da descrição do ERP (ex.: "FibAgEx 1010 - ...").
  Itens sem esse padrão ficam como produtos separados (código `ERP-<#Prod.>`) e podem ser ajustados no cadastro.
- Unidades de compra e de venda podem divergir (caixa × unidade); a importação avisa quando a unidade da nota
  difere do cadastro, mas não converte.
- Custos nacionais gerados pela última nota consideram o ICMS destacado como crédito apenas se houver regra de
  crédito vigente; ICMS-ST e IPI entram como custo não recuperável.

## Limitações conhecidas

- Base de cálculo "por dentro" é modelada como coeficiente proporcional ao preço. Casos de base dupla do DIFAL, pauta fiscal, preço máximo ao consumidor e ST com base em PMC precisam ser convertidos para alíquota efetiva equivalente ou exigem extensão do motor.
- O frete entra em % do preço ou valor fixo e não compõe a base do ICMS/ST.
- O "devido estimado" é por unidade; não substitui a apuração do período.
- Não há importação automática de NF-e/ERP nesta versão (um importador do relatório de NF-e do ERP pode ser o próximo passo).
- Autenticação local simples (usuário/senha); para uso em rede, configurar HTTPS, `SECRET_KEY` e trocar as senhas de demonstração.
- Simples Nacional e ISS/serviços estão previstos no modelo (regime, NBS, regras municipais por IBGE), mas não há regras de exemplo.
