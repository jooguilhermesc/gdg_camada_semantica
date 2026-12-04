# Agentes de IA & Camada Semântica de Dados · Rede Aurora

Kit da demo da palestra **Agentes de IA & Camada Semântica de Dados** (GDG Maceió, 26/11/2026).

A ideia é mostrar, com números, por que um agente de IA que consulta dados precisa de uma **camada semântica**.
O kit monta dois Genie Agents no Databricks on Google Cloud, sobre os mesmos dados de uma rede de escolas fictícia, a **Rede Aurora**:

| Agente | O que ele enxerga | Resultado típico |
|---|---|---|
| **sem semântica** | as 5 tabelas cruas, com códigos de sistema legado e sem nenhum contexto | cai nas armadilhas de negócio e erra |
| **com semântica** | uma *metric view* do Unity Catalog que guarda as regras de negócio | acerta |

Além da demo ao vivo, o repositório traz dois notebooks de **avaliação** que medem a diferença entre os agentes com 20 perguntas e gabarito automático.

## Como o kit está organizado

```
01_gerar_dados        →  <catalogo>.aurora_bruto        5 tabelas cruas (fonte do agente "sem")
02_camada_semantica   →  <catalogo>.aurora_semantica    metric view mv_campanha_matriculas (fonte do agente "com")
genie_config.md       →  Genie Agents                   configuração manual dos dois agents da demo
03_avaliar_agentes    →  <catalogo>.aurora_avaliacao    acurácia dos dois agentes (20 perguntas)
04_avaliar_nao_sei    →  <catalogo>.aurora_avaliacao    acerto × erro × "não sei" (20 + 5 de controle)
```

### Arquivos

| Arquivo | O que faz |
|---|---|
| `01_gerar_dados.py` | Notebook Databricks. Gera as 5 tabelas cruas em `<catalogo>.aurora_bruto` com seed fixa (`2027`), cerca de 60 mil linhas. |
| `02_camada_semantica.py` | Notebook Databricks. Cria a metric view `<catalogo>.aurora_semantica.mv_campanha_matriculas` e confere a resposta da pergunta da palestra. |
| `03_avaliar_agentes.py` | Notebook Databricks. Cria (ou reaproveita) os dois agentes via API, faz as mesmas 20 perguntas a cada um e compara o resultado com um gabarito escrito direto nas tabelas cruas. |
| `04_avaliar_nao_sei.py` | Notebook Databricks. Repete a avaliação dando aos dois agentes a instrução de dizer "NÃO SEI" quando não tiverem confiança, e acrescenta 5 perguntas sem resposta nos dados. |
| `mv_campanha_matriculas.yaml` | O YAML da metric view (o mesmo do notebook 02), para mostrar no telão. |
| `genie_config.md` | Texto pronto para colar nos dois agents da demo: descrição, instruções, exemplos de SQL e benchmarks. |
| `Agentes de IA & Camada Semântica de Dados.pptx` | Slides da palestra. |

## As três armadilhas

Os dados foram desenhados para que a pergunta "óbvia" tenha três pegadinhas que só quem conhece o negócio evita.
A metric view resolve as três:

| Armadilha | Regra de negócio | Como a metric view resolve |
|---|---|---|
| Rematrícula contada como matrícula | matrícula de campanha é só a **nova** (`tp_mat = 'N'`) | `matriculas_novas` só conta `tp_mat = 'N'` |
| Pedido cancelado/estornado somado | venda é só pedido **faturado** (`st_ped = 'F'`) | as receitas só somam `st_ped = 'F'` |
| Ano civil × ano letivo | "campanha 2027" vai de ago/2026 a fev/2027 | a dimensão `ano_letivo` vem da campanha (`ano_ref`), não da data |

## Setup

Tempo estimado: **~1h**, a maior parte para criar o workspace. A avaliação (notebooks 03 e 04) é opcional e leva mais 30 a 75 minutos cada.

### 1. Workspace (~30 min)
1. No Google Cloud, use um projeto com faturamento ativo.
2. Assine **Databricks** pelo **Google Cloud Marketplace**. Há trial gratuito.
3. Crie um workspace (serverless é o caminho mais curto).
4. Confirme que os recursos de IA estão ligados: **Partner-powered AI features**, nas configurações de conta/workspace. Sem isso, o Genie não abre.
5. Em **Catalog**, anote o nome do catálogo padrão do workspace (geralmente `workspace` ou o nome do workspace). Ele vai no widget `catalogo` dos notebooks.

### 2. Dados e camada semântica (~10 min)
1. Importe os notebooks (Workspace › Import).
2. Rode o `01_gerar_dados` em compute **serverless**.
3. Rode o `02_camada_semantica`. A última célula deve mostrar **9.600 leads · 2.926 matrículas novas · 30,5% · R$ 1.315,19 por aluno novo**.

> O catálogo entra no YAML sem crases: use um nome só com letras, números e `_`.

### 3. Os dois Genie Agents da demo (~15 min)
1. Na barra lateral, abra **Genie Agents › New**. Até pouco tempo, eles se chamavam Genie Spaces.
2. Crie os dois agents seguindo o `genie_config.md`, com o mesmo **SQL warehouse serverless**.
3. No agent **sem semântica**, rejeite as sugestões do Genie Code e não adicione nada.
4. No agent **com semântica**, cadastre as instruções, os exemplos e os benchmarks. Rode os benchmarks uma vez.

### 4. Ensaio e backup (~10 min)
1. Faça a pergunta da palestra nos dois agents, **3 vezes cada**. O Genie não é determinístico: veja que erros o agent "sem" costuma cometer e ajuste a fala.
2. **Grave a tela** de uma rodada boa de cada um. Esse é o vídeo de backup se o Wi-Fi cair.
3. Deixe as duas abas abertas e logadas antes de subir no palco.

## Roteiro da demo

**Pergunta (igual nas duas):**
> Qual a conversão da campanha de matrículas 2027 e quanto vendemos de material didático por aluno novo?

**Demo 1, no slide 7 (sem semântica).** Abra o SQL gerado ("Show code") e procure:

| Armadilha | Sinal no SQL | Número típico |
|---|---|---|
| Rematrícula como matrícula | `COUNT(*)` em `tb_matricula` sem `tp_mat = 'N'` | 9.826 matrículas → conversão **102,4%** |
| Cancelado/estornado somado | `SUM(vl_ped)` sem `st_ped = 'F'` | R$ 15,7 mi → **R$ 5.382 por aluno novo** |
| Ano civil | `YEAR(dt_...) = 2027` | só 1.022 leads e 617 matrículas (jan–fev/2027) |

O agent pode cair em uma, duas ou nas três armadilhas. Pode também "acertar sem querer" ao adivinhar o código. Se acertar, pergunte "e se eu perguntar de novo?" ou mostre o SQL e pergunte à plateia "como ele sabe que N é nova?".

**Demo 2, no slide 14 (com semântica).** Mesma pergunta. O SQL usa `MEASURE(conversao)` e `MEASURE(material_por_aluno_novo)` com `ano_letivo = 2027`.
Resposta: **30,5% de conversão (2.926 ÷ 9.600) · R$ 1.315,19 por aluno novo**.

Bônus se sobrar tempo: "e por unidade?" → Aurora Ponta Verde lidera (37,6%) e Aurora Tabuleiro fica por último (23,8%).

## Avaliação dos agentes (opcional)

A demo ao vivo mostra uma pergunta. Os notebooks de avaliação mostram que a diferença se repete em escala.
Os dois rodam em compute serverless (inclusive na Free Edition) e precisam dos notebooks 01 e 02 já rodados.

**Como funcionam**
- Se os widgets `space_sem` e `space_com` ficarem vazios, o notebook cria dois agentes novos pela API, sem mexer nos agents da demo. Os agentes de avaliação não têm exemplos de SQL nem benchmarks, para medir a camada e não a memorização.
- O gabarito de cada pergunta é um SQL escrito **direto nas tabelas cruas**, com as regras de negócio explícitas. Ele não usa a metric view, então o agente "com semântica" não é corrigido pela própria fonte.
- O comparador confere o **resultado** de cada agente, não o texto do SQL. Contagens precisam bater exatamente; valores e percentuais aceitam 0,2% de diferença.
- Cada pergunta roda `rodadas` vezes, sempre numa conversa nova. Para um teste rápido, use `limite_perguntas = 3` e `rodadas = 1`.

**`03_avaliar_agentes`** mede a acurácia: acertos sobre tentativas e a porcentagem de perguntas acertadas em todas as rodadas. Com 3 rodadas são 120 chamadas, de 30 a 60 minutos. Grava em `<catalogo>.aurora_avaliacao.resultados`.

**`04_avaliar_nao_sei`** pergunta se o agente sabe dizer "não sei". Os dois agentes recebem a mesma instrução de abstenção, e cada resposta vira **acerto**, **erro**, **não sei** ou **falha**. Entram também 5 perguntas de controle (marketing, mensalidade, evasão, NPS, professores) cuja resposta não está nos dados. As métricas incluem a precisão quando responde e uma pontuação de −1 a +1 que pune o erro mais que a abstenção, no estilo de Allemang e Sequeda (2024). Com 3 rodadas são 150 chamadas, de 40 a 75 minutos. Grava em `<catalogo>.aurora_avaliacao.resultados_nao_sei`.

Os resultados são acrescentados (`append`) com um identificador de execução, para comparar rodadas ao longo do tempo. Antes de concluir algo, leia as tabelas de erros que os notebooks exibem: o comparador e o classificador são automáticos e podem errar nas duas direções.

## Os dados (fictícios)

- **Unidades:** 12 da Rede Aurora (Maceió, Arapiraca, Rio Largo).
- **Tabelas cruas (`aurora_bruto`):** `tb_unidade`, `tb_campanha`, `tb_lead`, `tb_matricula` e `tb_pedido_mat`.
- **Campanhas:** 2026 (ago/2025–fev/2026) e 2027 (ago/2026–fev/2027).
- **Códigos de sistema legado:**
  - `tp_mat`: `N` = nova, `R` = rematrícula.
  - `st_ped`: `F` = faturado, `C` = cancelado, `E` = estornado.
  - `cd_seg`: `EI`, `EF1`, `EF2`, `EM`.
- **Rematrículas:** acontecem de set a dez do ano anterior ao letivo. Por isso o filtro de ano civil quebra a conta.
- **Material:** cada matrícula tem um kit, e 20% têm um pedido complementar. Por isso existe "por aluno" ≠ "por pedido".
- **Tabelas cruas sem comentários nem constraints:** de propósito, para o contraste ser honesto. Num projeto real, documente as tabelas gold também (passo 1 do slide 13).

## Se der problema

- **Erro ao criar a metric view:** confira se o compute é serverless/SQL warehouse recente (metric views com YAML 1.1) e se o nome do catálogo está certo.
- **Genie não aparece:** verifique os Partner-powered AI features e se você tem o entitlement Databricks SQL.
- **Números diferentes dos daqui:** versões diferentes do numpy podem mudar a amostra. Vale o que a última célula do notebook 02 e a tabela de gabarito do notebook 03 mostrarem. Ajuste os benchmarks do `genie_config.md` a eles.
- **Avaliação lenta ou com erros de limite da API:** aumente o widget `pausa_s` ou reduza `rodadas` e `limite_perguntas`.
