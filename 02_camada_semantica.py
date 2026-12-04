# Databricks notebook source
# MAGIC %md
# MAGIC # Rede Aurora · 02 · Camada semântica (Metric View)
# MAGIC
# MAGIC Cria `<catalogo>.aurora_semantica.mv_campanha_matriculas`, uma **metric view** do Unity Catalog que guarda as regras de negócio:
# MAGIC
# MAGIC | Armadilha | Regra na camada |
# MAGIC |---|---|
# MAGIC | Rematrícula contada como matrícula | `matriculas_novas` só conta `tp_mat = 'N'` |
# MAGIC | Pedido cancelado/estornado somado | receitas só somam `st_ped = 'F'` (faturado) |
# MAGIC | Ano civil × ano letivo | campo `ano_letivo` vem da campanha (`ano_ref`), não da data |
# MAGIC
# MAGIC A fonte é uma consulta que empilha leads, matrículas e pedidos num único "fato de eventos" — assim a conversão (matrículas novas ÷ leads) sai de uma métrica só.
# MAGIC
# MAGIC Requer SQL warehouse/serverless recente (metric views com YAML 1.1). O mesmo YAML está em `mv_campanha_matriculas.yaml`.

# COMMAND ----------

dbutils.widgets.text("catalogo", "workspace", "Catálogo (Unity Catalog)")
CATALOGO = dbutils.widgets.get("catalogo").strip()
spark.sql(f"CREATE SCHEMA IF NOT EXISTS `{CATALOGO}`.`aurora_semantica`")

# COMMAND ----------

YAML = r"""
version: 1.1
comment: >-
  Camada semântica da campanha de matrículas da Rede Aurora (rede de escolas fictícia).
  Uma linha por evento: LEAD, MATRICULA ou PEDIDO de material didático.
  Use ano_letivo para filtrar campanhas: a campanha N vai de agosto de N-1 a fevereiro de N.

source: |
  SELECT 'LEAD' AS tipo_evento, l.id_camp, l.id_unid, l.cd_seg, l.cd_canal,
         l.dt_lead AS dt_evento, CAST(NULL AS STRING) AS tp_mat,
         CAST(NULL AS STRING) AS st_ped, CAST(NULL AS DECIMAL(12,2)) AS vl_ped
  FROM {CAT}.aurora_bruto.tb_lead l
  UNION ALL
  SELECT 'MATRICULA', m.id_camp, m.id_unid, m.cd_seg, l.cd_canal,
         m.dt_mat, m.tp_mat, CAST(NULL AS STRING), CAST(NULL AS DECIMAL(12,2))
  FROM {CAT}.aurora_bruto.tb_matricula m
  LEFT JOIN {CAT}.aurora_bruto.tb_lead l ON m.id_lead = l.id_lead
  UNION ALL
  SELECT 'PEDIDO', m.id_camp, p.id_unid, m.cd_seg, l.cd_canal,
         p.dt_ped, m.tp_mat, p.st_ped, p.vl_ped
  FROM {CAT}.aurora_bruto.tb_pedido_mat p
  JOIN {CAT}.aurora_bruto.tb_matricula m ON p.id_mat = m.id_mat
  LEFT JOIN {CAT}.aurora_bruto.tb_lead l ON m.id_lead = l.id_lead

joins:
  - name: dim_unidade
    source: {CAT}.aurora_bruto.tb_unidade
    'on': source.id_unid = dim_unidade.id_unid
  - name: dim_campanha
    source: {CAT}.aurora_bruto.tb_campanha
    'on': source.id_camp = dim_campanha.id_camp

fields:
  - name: ano_letivo
    expr: dim_campanha.ano_ref
    display_name: Ano letivo da campanha
    comment: "Ano letivo da campanha. A campanha 2027 vai de 01/08/2026 a 28/02/2027. Nunca filtre campanhas pelo ano da data."
    synonyms: ["campanha", "ano da campanha", "ciclo de matrículas", "ano letivo"]
  - name: nome_campanha
    expr: dim_campanha.ds_camp
    display_name: Campanha
  - name: unidade
    expr: dim_unidade.nm_unid
    display_name: Unidade
    synonyms: ["escola", "colégio", "filial", "unidade escolar"]
  - name: cidade
    expr: dim_unidade.nm_cidade
    display_name: Cidade
  - name: segmento
    expr: "CASE cd_seg WHEN 'EI' THEN 'Educação Infantil' WHEN 'EF1' THEN 'Fundamental I' WHEN 'EF2' THEN 'Fundamental II' WHEN 'EM' THEN 'Ensino Médio' END"
    display_name: Segmento
    synonyms: ["etapa", "nível de ensino", "série"]
  - name: canal
    expr: "CASE cd_canal WHEN 'SITE' THEN 'Site' WHEN 'INDICACAO' THEN 'Indicação' WHEN 'EVENTO' THEN 'Evento' WHEN 'REDES' THEN 'Redes sociais' ELSE 'Sem lead (rematrícula)' END"
    display_name: Canal de captação
    comment: "Canal de origem do lead. Rematrículas não têm lead."
    synonyms: ["origem", "canal", "fonte do lead"]
  - name: mes_evento
    expr: "DATE_TRUNC('MONTH', dt_evento)"
    display_name: Mês do evento
    synonyms: ["mês", "período"]

measures:
  - name: leads
    expr: "COUNT(1) FILTER (WHERE tipo_evento = 'LEAD')"
    display_name: Leads
    comment: "Interessados captados na campanha."
    synonyms: ["interessados", "contatos", "inscritos"]
  - name: matriculas_novas
    expr: "COUNT(1) FILTER (WHERE tipo_evento = 'MATRICULA' AND tp_mat = 'N')"
    display_name: Matrículas novas
    comment: "Alunos novos matriculados. Exclui rematrículas. É o que o negócio chama de 'matrícula' na campanha."
    synonyms: ["matrículas", "alunos novos", "captação", "novos alunos"]
  - name: rematriculas
    expr: "COUNT(1) FILTER (WHERE tipo_evento = 'MATRICULA' AND tp_mat = 'R')"
    display_name: Rematrículas
    comment: "Alunos da casa que renovaram. Só use quando a pergunta pedir rematrícula explicitamente."
    synonyms: ["renovações", "alunos que renovaram"]
  - name: conversao
    expr: "COUNT(1) FILTER (WHERE tipo_evento = 'MATRICULA' AND tp_mat = 'N') / NULLIF(COUNT(1) FILTER (WHERE tipo_evento = 'LEAD'), 0)"
    display_name: Conversão da campanha
    comment: "Matrículas novas ÷ leads. Fração entre 0 e 1; mostre em %."
    synonyms: ["taxa de conversão", "conversão", "lead para matrícula"]
  - name: receita_material_faturada
    expr: "SUM(vl_ped) FILTER (WHERE tipo_evento = 'PEDIDO' AND st_ped = 'F')"
    display_name: Receita de material (faturada)
    comment: "Venda de material didático: só pedidos faturados. Cancelados (C) e estornados (E) não contam."
    synonyms: ["venda de material", "material vendido", "faturamento de material"]
  - name: receita_material_novos
    expr: "SUM(vl_ped) FILTER (WHERE tipo_evento = 'PEDIDO' AND st_ped = 'F' AND tp_mat = 'N')"
    display_name: Receita de material de alunos novos
    comment: "Venda faturada de material para alunos novos."
  - name: material_por_aluno_novo
    expr: "SUM(vl_ped) FILTER (WHERE tipo_evento = 'PEDIDO' AND st_ped = 'F' AND tp_mat = 'N') / NULLIF(COUNT(1) FILTER (WHERE tipo_evento = 'MATRICULA' AND tp_mat = 'N'), 0)"
    display_name: Material por aluno novo (R$)
    comment: "Receita faturada de material de alunos novos ÷ matrículas novas."
    synonyms: ["ticket de material", "material por aluno", "venda por aluno novo"]
"""

ddl = (
    f"CREATE OR REPLACE VIEW `{CATALOGO}`.aurora_semantica.mv_campanha_matriculas\n"
    "WITH METRICS LANGUAGE YAML AS $$\n"
    + YAML.replace("{CAT}", CATALOGO)
    + "$$"
)
spark.sql(ddl)
print("Metric view criada:", f"{CATALOGO}.aurora_semantica.mv_campanha_matriculas")

# COMMAND ----------

# Conferência rápida: a resposta certa para a pergunta da palestra
display(spark.sql(f"""
SELECT
  MEASURE(leads)                   AS leads,
  MEASURE(matriculas_novas)        AS matriculas_novas,
  ROUND(MEASURE(conversao) * 100, 1) AS conversao_pct,
  ROUND(MEASURE(material_por_aluno_novo), 2) AS material_por_aluno_novo
FROM `{CATALOGO}`.aurora_semantica.mv_campanha_matriculas
WHERE ano_letivo = 2027
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC Esperado (seed 2027): **9.600 leads · 2.926 matrículas novas · 30,5% · R$ 1.315,19 por aluno novo**.
# MAGIC Próximo passo: notebook **03_validar** e a configuração dos dois Genie Agents (`genie_config.md`).
