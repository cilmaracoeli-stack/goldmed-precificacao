# Simulador de formação de preços

Aplicativo web para simular e administrar a formação de preços de produtos no Brasil, com regras tributárias configuráveis por esfera, jurisdição, período e tipo de operação, incluindo a transição da reforma tributária (CBS/IBS).

> **Todos os resultados são simulações sujeitas à validação de profissionais tributários e contábeis.** Os dados que acompanham o app são de demonstração (produtos, fornecedores e custos fictícios; regras fiscais informadas pela empresa), marcados como exemplo e não validados.

## Como executar

Requisitos: Python 3.11 ou superior.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Abra http://localhost:8000. Na primeira execução o banco SQLite (`precificacao.db`) é criado com dados de demonstração.

Na primeira execução são criados os usuários `admin`, `fiscal`, `comercial` e `consulta`. A senha inicial é a da variável `SENHA_INICIAL` ou, se ela não for definida, uma senha aleatória exibida uma única vez no console. Troque as senhas em *Sistema › Usuários*.

| Login | Papel |
|---|---|
| admin | Administrador |
| fiscal | Cadastra e valida regras tributárias |
| comercial | Produtos, políticas, cenários e simulações |
| consulta | Somente leitura |

### Configuração

| Variável | Padrão | Uso |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./precificacao.db` | Use PostgreSQL em produção (ex.: `postgresql+psycopg://…`) |
| `SECRET_KEY` | aleatória a cada início | Defina um valor fixo para manter as sessões |
| `HTTPS_ONLY` | `0` | `1` para cookies só por HTTPS |
| `CARREGAR_DEMO` | `1` | `0` para iniciar sem dados de demonstração |
| `SENHA_INICIAL` | aleatória | Senha dos usuários de demonstração criados na primeira execução |

## Como validar

```bash
pip install -r requirements-dev.txt
pytest -q
```

Os testes cobrem as fórmulas (margem, markup, multiplicador, ST, IPI na base do ICMS, exclusão do ICMS da base, carga efetiva/crédito presumido, créditos, destaque sem ônus, custo financeiro, inviabilidade, dependência circular), a seleção de regras (vigência, especificidade, prioridade, conflito, tributo exigido, tributo extinto, filtros) e as telas (simulação, comparação, exportação, versionamento, segregação na validação, permissões, auditoria).

Roteiro manual sugerido:
1. Entre como `comercial`, abra **Simular**, escolha um produto importado, destino SP, perfil "Outras UFs · PJ consumidor final com ICMS/DIFAL", segmento Hospital e marque os quatro cenários. Veja a comparação lado a lado e o cenário 2029 bloqueado por falta de regra.
2. Abra uma simulação: composição do preço, destacado × efetivo × crédito × devido, sensibilidade, premissas legais com versão e fonte, memória de cálculo. Exporte para Excel.
3. Entre como `fiscal`, crie uma nova versão de uma regra e tente validá-la (bloqueado: quem cria não valida). Entre como `admin` e valide.
4. Veja **Regras fiscais › Premissas pendentes** e o **Painel**.

## Funcionalidades

- Cadastros: empresas, regime tributário por período, estabelecimentos (UF, município, regimes especiais), produtos/serviços (NCM, CEST, NBS, cClassTrib, origem, família, enquadramento IBS/CBS), custos por canal (BRL/USD × fator), fornecedores, perfis fiscais de cliente, segmentos, políticas comerciais, frete por UF, ajuste CAPAG, cenários, contratos e preços de referência.
- Regras tributárias versionadas com fonte legal, dispositivo, vigência, responsável e status (rascunho, pendente, validado, expirado, revogado).
- Simulador com três métodos (margem sobre preço, markup sobre custo, multiplicador), carga efetiva (crédito presumido), créditos de entrada, ST com MVA, tributos por dentro e por fora, despesas variáveis, custo financeiro, desconto, CAPAG, comparação com preço atual e alerta de contrato.
- Comparação de até 6 cenários/períodos lado a lado; impacto em lote por produto × UF × perfil × segmento × cenário.
- Histórico imutável com as premissas e versões usadas; exportação CSV/Excel; memória de cálculo em Excel.
- Painel de pendências legais, margens abaixo do objetivo e contratos a vencer; trilha de auditoria; controle de acesso por papel.

## Publicar online (Render)

O arquivo `render.yaml` cria no [Render](https://render.com) o app e um banco PostgreSQL privado
(sem acesso externo), com HTTPS e chave de sessão gerada automaticamente.

1. Crie uma conta no Render entrando com o GitHub e autorize o acesso ao repositório `goldmed-precificacao`.
2. No painel: **New → Blueprint**, escolha o repositório e confirme.
3. Quando pedir `SENHA_INICIAL`, digite uma senha forte: ela vale para os usuários `admin`, `fiscal`,
   `comercial` e `consulta`. Troque as senhas em **Sistema → Usuários** no primeiro acesso.
4. Ao terminar, o endereço fica como `https://goldmed-precificacao.onrender.com` (pode ter um sufixo).
   O acesso exige login; quem não tiver usuário não vê nada.
5. Importe os dados reais em **Dados reais → Importar**.

O `render.yaml` está nos **planos gratuitos** (teste): o app "dorme" após 15 min sem acesso e o banco grátis
expira 30 dias após a criação (é apagado após mais 14 dias). Antes disso, exporte o que precisar ou troque para os
planos pagos (em 12/2026: US$ 7/mês o app e US$ 6/mês o banco, mais US$ 0,30/GB), editando `plan` no arquivo. Cada novo commit na branch `main` atualiza o app automaticamente.

## Carregar os dados reais da empresa

Os dados reais **não ficam no repositório**: são importados para o banco do app.

1. Menu **Dados reais → Importar notas e tabela de preço** (perfis admin, fiscal e comercial).
2. **Tabela de preço dinâmica (.xlsx)**: cria/atualiza os produtos, grava o custo FOB em US$ com o fator de
   custo Brasil (padrão 1,56, a regra da empresa; opcionalmente o DI de cada bloco da planilha) e grava os preços
   praticados (distribuidor, cirúrgica, hospital, clínica/home care) como preços de referência.
3. **Relatório analítico de NF-e do FLUXIS (`nfeAnaliticoPorPeriodo.xls`)**, de entrada e de saída. Os itens ficam
   em **Itens de NF-e importados**; produtos e fornecedores de compras para revenda e vendas de mercadoria são
   criados e ligados à tabela pelo código do fabricante. Reimportar não duplica linhas.
4. Opcional: **Custos nacionais pela última compra** grava, para produtos de fornecedor nacional, preço sem ICMS,
   ICMS destacado (crédito potencial), ICMS-ST, IPI e frete por unidade, citando a NF-e de origem.
5. **Resumo por produto** compara compra x venda (preço médio, faturamento, FOB × fator).
6. Admin pode remover os produtos fictícios da demonstração.

Também pela linha de comando:

```bash
python -m app.importar tabela "Tabela de preço Dinâmica - 2025.xlsx"          # fator 1,56
python -m app.importar notas nfeAnaliticoPorPeriodo.xls --custos-nacionais
python -m app.importar notas "nfeAnaliticoPorPeriodo(1).xls"
```

Bancos criados por versões anteriores recebem as colunas novas automaticamente na inicialização.

## Arquitetura

```
app/
  domain/        regras de negócio puras (sem banco nem web)
    pricing.py   motor de cálculo e fórmulas
    rules.py     seleção de regras por contexto, vigência, prioridade e status
  services/      orquestração (simulação, carga de demonstração, exportação, auditoria)
  models.py      modelo de dados (SQLAlchemy)
  db.py          conexão
  cadastros.py   definição declarativa dos cadastros (telas genéricas)
  main.py        rotas web (FastAPI) e controle de acesso
  templates/     telas (Jinja2, português do Brasil)
docs/
  FORMULAS.md                  fórmulas documentadas
  PREMISSAS_E_LIMITACOES.md    fontes legais, premissas, o que configurar, limitações
tests/
```

Escolhas: Python + FastAPI pela clareza das fórmulas e pela facilidade de ler planilhas e relatórios do ERP no futuro; SQLite para rodar com um comando, com troca para PostgreSQL por variável de ambiente; telas renderizadas no servidor, sem etapa de build. O motor de cálculo não conhece banco nem interface, então novas regras ou jurisdições são cadastradas sem alterar o código.

Veja [docs/FORMULAS.md](docs/FORMULAS.md) e [docs/PREMISSAS_E_LIMITACOES.md](docs/PREMISSAS_E_LIMITACOES.md).
