# Sistema interno de precificação GoldMed — Lucro Real com CBS

Uso interno, para rodar no servidor da GoldMed (não publicar na internet).
Cenário único: Lucro Real com CBS a partir de jan/2027. O app antigo (pasta `app/`) e o painel do contador não são alterados.

## Etapa 1 (esta): parâmetros de composição do preço

Tela inicial `/inicio` com cards configuráveis por perfil (métricas, preços de referência com totalizador, composição, tarefas) e tela `/parametros` com todos os parâmetros da composição do preço de compra e de venda, versionados
(cada gravação cria uma nova versão com autor e nota), e um teste da composição que recalcula na hora.

1. CBS e federais: CBS em uso e referência do Senado, IBS de teste, IRPJ/CSLL, reduções da LC 214 (Anexo IV 60%, Anexo XII zero para órgão público/CEBAS), redutor de compras governamentais, créditos e base do ICMS.
2. ICMS: regime especial do importado direto (MG 18% → 14%; fora de MG 4%), créditos de compra nacional, DIFAL, ST.
3. Custo de compra: importado = FOB × câmbio × fator; nacional = NF sem CBS + IPI + ST + frete − crédito de ICMS (CBS da compra vira crédito).
4. Despesas de venda e frete por região, pedido mínimo.
5. Tipos de cliente (margens, prazo, frete adicional) e CAPAG.
6. Perfil fiscal do destinatário (contribuinte, exonerado, redutor de compras governamentais, Anexo XII zero).
7. ICMS por UF de destino.

Próximas etapas: propostas de fornecedores (Cirúrgica Fernandes primeiro), cadastro de clientes com busca de CNPJ (órgão público, CEBAS) e tabela de preços.

## Como executar

```bash
cd sistema
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn goldmed.app:app --host 0.0.0.0 --port 8080
```

Abra `http://<servidor>:8080`. O banco SQLite fica em `sistema/dados/goldmed.db` (ou na variável `GOLDMED_DB`).

Testes: `pip install pytest httpx && python -m pytest -q`

Todos os valores marcados "validar com contador" dependem de confirmação da contabilidade.

## Perfis de acesso

O perfil **Comercial** não vê nem abre **Parâmetros** e **Margem por SKU** (menu escondido e bloqueio no servidor).
Para que essa regra valha de verdade, defina uma senha para os perfis Diretoria e Fiscal antes de iniciar o servidor:

```
# Windows (PowerShell)
$env:GOLDMED_SENHA_PERFIL = "escolha-uma-senha"
# Linux
export GOLDMED_SENHA_PERFIL="escolha-uma-senha"
```

Com a senha definida, quem abre o sistema entra como Comercial, e a troca para Diretoria ou Fiscal pede a senha.
Sem a senha, a troca de perfil é livre (modo de teste). A senha não fica no GitHub.
