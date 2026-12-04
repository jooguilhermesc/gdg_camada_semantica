# Configuração dos dois Genie Agents

Troque `workspace` pelo seu catálogo em todos os SQLs.

---

## Agent 1 · "Rede Aurora · sem semântica"

**Fontes:** as 5 tabelas de `workspace.aurora_bruto`:
`tb_unidade`, `tb_campanha`, `tb_lead`, `tb_matricula` e `tb_pedido_mat`.

**Descrição:** `Dados da campanha de matrículas da Rede Aurora.`

**Não adicione** instruções, exemplos de SQL, sinônimos ou joins. Quando o Genie Code abrir com sugestões de contexto, **rejeite todas**. Esse agent representa o "só nomes de colunas".

---

## Agent 2 · "Rede Aurora · com semântica"

**Fonte:** só a metric view `workspace.aurora_semantica.mv_campanha_matriculas`.

**Descrição:**
```
Pergunte sobre a campanha de matrículas da Rede Aurora: leads, matrículas novas, conversão e venda de material didático, por unidade, segmento e canal.
```

### Instruções de texto (Configure › Instructions › Text)

```
Contexto de negócio da Rede Aurora (rede de escolas):
- "Campanha N" ou "campanha de matrículas N" = ano letivo N. A campanha N vai de 1º de agosto de N-1 a 28 de fevereiro de N. Sempre filtre por ano_letivo; nunca pelo ano de uma data.
- Em perguntas sobre campanha, captação ou conversão, "matrícula" significa matrícula nova (measure matriculas_novas). Use rematriculas só quando a pergunta disser rematrícula ou renovação.
- "Venda de material" ou "material vendido" = receita faturada. Pedidos cancelados e estornados nunca entram.
- Conversão = matrículas novas ÷ leads. Mostre em porcentagem com 1 casa decimal.
- Valores em reais (R$) com 2 casas decimais. Responda sempre em português.
```

### Exemplos de SQL (Configure › Examples › Add)

**1. Pergunta:** `Qual a conversão da campanha 2027?`
```sql
SELECT
  MEASURE(leads) AS leads,
  MEASURE(matriculas_novas) AS matriculas_novas,
  ROUND(MEASURE(conversao) * 100, 1) AS conversao_pct
FROM workspace.aurora_semantica.mv_campanha_matriculas
WHERE ano_letivo = 2027
```

**2. Pergunta:** `Quanto vendemos de material didático por aluno novo na campanha 2027?`
```sql
SELECT
  ROUND(MEASURE(receita_material_novos), 2) AS receita_material_novos,
  MEASURE(matriculas_novas) AS matriculas_novas,
  ROUND(MEASURE(material_por_aluno_novo), 2) AS material_por_aluno_novo
FROM workspace.aurora_semantica.mv_campanha_matriculas
WHERE ano_letivo = 2027
```

**3. Pergunta (parametrizada, vira trusted asset):** `Conversão por unidade na campanha :ano`
```sql
SELECT
  unidade,
  MEASURE(leads) AS leads,
  MEASURE(matriculas_novas) AS matriculas_novas,
  ROUND(MEASURE(conversao) * 100, 1) AS conversao_pct
FROM workspace.aurora_semantica.mv_campanha_matriculas
WHERE ano_letivo = :ano
GROUP BY unidade
ORDER BY conversao_pct DESC
```
Configure o parâmetro `ano` como **Integer**, com o comentário `Ano letivo da campanha, ex.: 2027`.

> **Na palestra:** os exemplos 1 e 2 são quase a pergunta da demo. Se você quiser mostrar que a **metric view sozinha** resolve, crie o agent sem eles, rode a pergunta e só depois adicione. É mais honesto e mais impactante.

### Benchmarks

Valores esperados com a seed 2027. Confira no notebook 03 antes de cadastrar.

| # | Pergunta | Resposta esperada |
|---|---|---|
| 1 | Qual a conversão da campanha 2027? | 30,5% (2.926 ÷ 9.600) |
| 2 | Quantas matrículas novas tivemos na campanha 2027? | 2.926 |
| 3 | Quantas rematrículas na campanha 2027? | 6.900 |
| 4 | Quanto vendemos de material por aluno novo em 2027? | R$ 1.315,19 |
| 5 | Qual unidade teve a maior conversão na campanha 2027? | Aurora Ponta Verde, 37,6% |
| 6 | Qual unidade teve a menor conversão na campanha 2027? | Aurora Tabuleiro, 23,8% |
| 7 | Qual canal converte mais na campanha 2027? | Indicação, 40,9% |
| 8 | Material por aluno novo no Ensino Médio em 2027? | R$ 1.636,82 |
| 9 | Compare a conversão das campanhas 2026 e 2027 | 30,7% (2026) × 30,5% (2027) |
| 10 | Quanto faturamos de material na campanha 2027? | R$ 13.230.038,17 |

O SQL de referência de cada benchmark segue o padrão dos exemplos acima. Use `MEASURE(...)` sobre a metric view, com `WHERE ano_letivo = ...` e `GROUP BY` no campo pedido.
