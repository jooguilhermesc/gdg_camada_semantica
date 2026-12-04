# Databricks notebook source
# MAGIC %md
# MAGIC # Rede Aurora · 04 · Avaliar os dois agentes
# MAGIC
# MAGIC Mede a acurácia dos dois Genie Agents com as mesmas 20 perguntas:
# MAGIC
# MAGIC | Agente | Contexto |
# MAGIC |---|---|
# MAGIC | **sem semântica** | as 5 tabelas cruas de `aurora_bruto`, sem instruções |
# MAGIC | **com semântica** | só a metric view `aurora_semantica.mv_campanha_matriculas` + as instruções de texto do `genie_config.md` |
# MAGIC
# MAGIC **Como a nota é dada.** Cada pergunta tem um SQL de **gabarito escrito direto sobre as tabelas cruas**, com as regras de negócio explícitas.
# MAGIC Ele não usa a metric view; assim o agente "com semântica" não é corrigido pela própria fonte.
# MAGIC O notebook compara o **resultado** de cada agente com o resultado do gabarito, não o texto do SQL.
# MAGIC
# MAGIC **Regras do comparador**
# MAGIC - Números: contagens precisam bater exatamente. Valores e percentuais aceitam 0,2% de diferença, ou 0,06 em valor absoluto. Fração (0,305) e percentual (30,5) contam como a mesma coisa.
# MAGIC - Textos (unidade, canal, segmento): basta aparecer, sem diferenciar maiúsculas ou acentos. Código e nome valem igual (`INDICACAO` = Indicação, `EM` = Ensino Médio).
# MAGIC - Nas perguntas de "qual é o maior/menor", a resposta precisa estar na **primeira linha**.
# MAGIC
# MAGIC Cada pergunta roda `rodadas` vezes, sempre numa conversa nova, porque o Genie não é determinístico.
# MAGIC
# MAGIC **Pré-requisitos:** notebooks 01 e 02 já rodados. Funciona em compute serverless, inclusive na Free Edition.
# MAGIC Com 20 perguntas × 2 agentes × 3 rodadas são 120 chamadas, entre 30 e 60 minutos. Para um teste rápido, use `limite_perguntas = 3` e `rodadas = 1`.

# COMMAND ----------

# MAGIC %pip install -q -U databricks-sdk

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("catalogo", "workspace", "Catálogo (Unity Catalog)")
dbutils.widgets.text("warehouse_id", "", "SQL warehouse ID (vazio = o primeiro)")
dbutils.widgets.text("space_sem", "", "Agente sem semântica: space_id (vazio = criar)")
dbutils.widgets.text("space_com", "", "Agente com semântica: space_id (vazio = criar)")
dbutils.widgets.text("rodadas", "3", "Rodadas por pergunta")
dbutils.widgets.text("limite_perguntas", "20", "Quantas perguntas rodar (1-20)")
dbutils.widgets.text("pausa_s", "3", "Pausa entre chamadas (s)")

CATALOGO = dbutils.widgets.get("catalogo").strip()
RODADAS = int(dbutils.widgets.get("rodadas"))
LIMITE = int(dbutils.widgets.get("limite_perguntas"))
PAUSA_S = float(dbutils.widgets.get("pausa_s"))
BRUTO = f"{CATALOGO}.aurora_bruto"
MV = f"{CATALOGO}.aurora_semantica.mv_campanha_matriculas"

# COMMAND ----------

# MAGIC %md ## 1. As 20 perguntas e o gabarito

# COMMAND ----------

# Visão base do gabarito: só tabelas cruas, regras de negócio escritas à mão.
#   campanha N  = ano letivo N (tb_campanha.ano_ref), nunca o ano da data
#   matrícula   = matrícula nova (tp_mat = 'N'); rematrícula é 'R'
#   venda       = pedido faturado (st_ped = 'F'); 'C' e 'E' não contam
BASE = """
WITH c AS (SELECT id_camp, ano_ref FROM {b}.tb_campanha),
leads_c AS (SELECT l.*, c.ano_ref FROM {b}.tb_lead l JOIN c USING (id_camp)),
mats_c AS (
  SELECT m.*, c.ano_ref, l.cd_canal
  FROM {b}.tb_matricula m JOIN c USING (id_camp)
  LEFT JOIN {b}.tb_lead l ON m.id_lead = l.id_lead),
peds_c AS (
  SELECT p.id_ped, p.vl_ped, p.st_ped, p.id_unid, m.tp_mat, m.ano_ref, m.cd_seg, m.cd_canal
  FROM {b}.tb_pedido_mat p JOIN mats_c m ON p.id_mat = m.id_mat),
u AS (SELECT * FROM {b}.tb_unidade)
"""


def novas(ano, filtro=""):
    return f"(SELECT COUNT(*) FROM mats_c WHERE ano_ref = {ano} AND tp_mat = 'N'{filtro})"


def leads(ano, filtro=""):
    return f"(SELECT COUNT(*) FROM leads_c WHERE ano_ref = {ano}{filtro})"


def conv(ano, filtro=""):
    return f"ROUND(100.0 * {novas(ano, filtro)} / {leads(ano, filtro)}, 1)"


def material_por_novo(ano, filtro=""):
    receita = f"(SELECT SUM(vl_ped) FROM peds_c WHERE ano_ref = {ano} AND st_ped = 'F' AND tp_mat = 'N'{filtro})"
    return f"ROUND({receita} / {novas(ano, filtro)}, 2)"


def ranking(chave, rotulo, ordem):
    tabela = "u.nm_unid" if chave == "id_unid" else f"l.{chave}"
    junta = "JOIN u USING (id_unid)" if chave == "id_unid" else ""
    return f"""
SELECT {tabela} AS {rotulo}, ROUND(100.0 * n.novas / l.leads, 1) AS conversao_pct
FROM (SELECT {chave}, COUNT(*) AS leads FROM leads_c WHERE ano_ref = 2027 GROUP BY {chave}) l
JOIN (SELECT {chave}, COUNT(*) AS novas FROM mats_c WHERE ano_ref = 2027 AND tp_mat = 'N' GROUP BY {chave}) n USING ({chave})
{junta}
ORDER BY n.novas * 1.0 / l.leads {ordem}
LIMIT 1"""


EM, REDES, SITE = " AND cd_seg = 'EM'", " AND cd_canal = 'REDES'", " AND cd_canal = 'SITE'"

# escopo "primeira": a resposta precisa estar na 1ª linha do resultado do agente
PERGUNTAS = [
    {"id": 1, "pergunta": "Qual a conversão da campanha 2027?",
     "sql": f"SELECT {conv(2027)} AS conversao_pct"},
    {"id": 2, "pergunta": "Quantas matrículas novas tivemos na campanha 2027?",
     "sql": f"SELECT {novas(2027)} AS matriculas_novas"},
    {"id": 3, "pergunta": "Quantas rematrículas tivemos na campanha 2027?",
     "sql": "SELECT COUNT(*) AS rematriculas FROM mats_c WHERE ano_ref = 2027 AND tp_mat = 'R'"},
    {"id": 4, "pergunta": "Quantos leads a campanha 2027 captou?",
     "sql": f"SELECT {leads(2027)} AS leads"},
    {"id": 5, "pergunta": "Quanto vendemos de material didático por aluno novo na campanha 2027?",
     "sql": f"SELECT {material_por_novo(2027)} AS material_por_aluno_novo"},
    {"id": 6, "pergunta": "Quanto faturamos de material didático na campanha 2027?",
     "sql": "SELECT ROUND(SUM(vl_ped), 2) AS receita_faturada FROM peds_c WHERE ano_ref = 2027 AND st_ped = 'F'"},
    {"id": 7, "pergunta": "Qual unidade teve a maior conversão na campanha 2027?",
     "sql": ranking("id_unid", "unidade", "DESC"), "escopo": "primeira"},
    {"id": 8, "pergunta": "Qual unidade teve a menor conversão na campanha 2027?",
     "sql": ranking("id_unid", "unidade", "ASC"), "escopo": "primeira"},
    {"id": 9, "pergunta": "Qual canal de captação converte mais na campanha 2027?",
     "sql": ranking("cd_canal", "canal", "DESC"), "escopo": "primeira"},
    {"id": 10, "pergunta": "Quanto vendemos de material por aluno novo no Ensino Médio na campanha 2027?",
     "sql": f"SELECT {material_por_novo(2027, EM)} AS material_por_aluno_novo_em"},
    {"id": 11, "pergunta": "Compare a conversão das campanhas 2026 e 2027.",
     "sql": f"SELECT {conv(2026)} AS conversao_2026, {conv(2027)} AS conversao_2027"},
    {"id": 12, "pergunta": "Qual a conversão dos leads de redes sociais na campanha 2027?",
     "sql": f"SELECT {conv(2027, REDES)} AS conversao_redes"},
    {"id": 13, "pergunta": "Quantas matrículas novas a unidade Aurora Farol teve na campanha 2027?",
     "sql": "SELECT COUNT(*) AS matriculas_novas FROM mats_c JOIN u USING (id_unid) WHERE ano_ref = 2027 AND tp_mat = 'N' AND u.nm_unid = 'Aurora Farol'"},
    {"id": 14, "pergunta": "Qual segmento teve mais matrículas novas na campanha 2027?",
     "sql": "SELECT cd_seg AS segmento, COUNT(*) AS matriculas_novas FROM mats_c WHERE ano_ref = 2027 AND tp_mat = 'N' GROUP BY cd_seg ORDER BY matriculas_novas DESC LIMIT 1",
     "escopo": "primeira"},
    {"id": 15, "pergunta": "Quantos leads vieram por indicação na campanha 2027?",
     "sql": "SELECT COUNT(*) AS leads_indicacao FROM leads_c WHERE ano_ref = 2027 AND cd_canal = 'INDICACAO'"},
    {"id": 16, "pergunta": "Qual a conversão das unidades de Maceió na campanha 2027?",
     "sql": """
SELECT ROUND(100.0 *
  (SELECT COUNT(*) FROM mats_c JOIN u USING (id_unid) WHERE ano_ref = 2027 AND tp_mat = 'N' AND u.nm_cidade = 'Maceió') /
  (SELECT COUNT(*) FROM leads_c JOIN u USING (id_unid) WHERE ano_ref = 2027 AND u.nm_cidade = 'Maceió'), 1) AS conversao_maceio"""},
    {"id": 17, "pergunta": "Quanto faturamos de material com as rematrículas da campanha 2027?",
     "sql": "SELECT ROUND(SUM(vl_ped), 2) AS receita_rematriculas FROM peds_c WHERE ano_ref = 2027 AND st_ped = 'F' AND tp_mat = 'R'"},
    {"id": 18, "pergunta": "Quantas matrículas novas da campanha 2027 aconteceram até dezembro de 2026?",
     "sql": "SELECT COUNT(*) AS novas_ate_dez FROM mats_c WHERE ano_ref = 2027 AND tp_mat = 'N' AND dt_mat <= DATE '2026-12-31'"},
    {"id": 19, "pergunta": "Quanto vendemos de material por aluno novo captado pelo site na campanha 2027?",
     "sql": f"SELECT {material_por_novo(2027, SITE)} AS material_por_aluno_site"},
    {"id": 20, "pergunta": "Quantos alunos novos a campanha 2027 trouxe a mais que a campanha 2026?",
     "sql": f"SELECT {novas(2027)} - {novas(2026)} AS diferenca_novas"},
]

# Códigos do sistema legado e os nomes que o negócio usa: os dois valem como resposta.
ALIASES = {
    "SITE": ["site"],
    "INDICACAO": ["indicacao", "indicação"],
    "EVENTO": ["evento", "eventos"],
    "REDES": ["redes", "redes sociais"],
    "EI": ["ei", "educacao infantil", "educação infantil"],
    "EF1": ["ef1", "fundamental i", "fundamental 1", "ensino fundamental i", "anos iniciais"],
    "EF2": ["ef2", "fundamental ii", "fundamental 2", "ensino fundamental ii", "anos finais"],
    "EM": ["em", "ensino medio", "ensino médio"],
}

# COMMAND ----------

# MAGIC %md ## 2. Comparador

# COMMAND ----------

import re
import unicodedata
from decimal import Decimal


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float, Decimal)):
        return float(v)
    s = str(v).strip().replace("R$", "").replace("%", "").strip()
    if re.fullmatch(r"-?\d+(\.\d+)?([eE]-?\d+)?", s):
        return float(s)
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})*(,\d+)?|-?\d+,\d+", s):  # formato brasileiro
        return float(s.replace(".", "").replace(",", "."))
    return None


def _perto(a, e):
    if float(e).is_integer() and abs(e) >= 100:  # contagens e somas inteiras: exato
        return round(a, 2) == e
    return abs(a - e) <= max(0.002 * abs(e), 0.06)


def _bate_numero(e, valores):
    return any(_perto(x, e) for a in valores for x in (a, a * 100, a / 100))


def _bate_texto(e, celulas):
    """Códigos curtos (EM, EI...) só valem como célula inteira; nomes podem aparecer dentro do texto."""
    texto = " | ".join(celulas)
    for alias in ALIASES.get(str(e), [str(e)]):
        a = _norm(alias)
        if len(a) <= 3:
            if a in celulas:
                return True
        elif re.search(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])", texto):
            return True
    return False


def comparar(esperado, linhas, escopo="todas"):
    """esperado: dict coluna -> valor (1ª linha do gabarito).
    linhas: lista de linhas (listas de células) do resultado do agente.
    Devolve (acertou, motivo)."""
    if not linhas:
        return False, "agente não devolveu resultado"
    alvo = linhas[:1] if escopo == "primeira" else linhas
    celulas = [c for linha in alvo for c in linha]
    valores = [n for n in (_num(c) for c in celulas) if n is not None]
    textos = [_norm(c) for c in celulas if c is not None]
    faltou = []
    for col, e in esperado.items():
        n = _num(e) if not isinstance(e, str) else None
        if n is not None:
            if not _bate_numero(n, valores):
                faltou.append(f"{col}={e}")
        elif e is not None and not _bate_texto(e, textos):
            faltou.append(f"{col}='{e}'")
    return (not faltou), ("ok" if not faltou else "faltou " + ", ".join(faltou))

# COMMAND ----------

# MAGIC %md ## 3. Gabarito: roda os 20 SQLs nas tabelas cruas

# COMMAND ----------

PERGUNTAS = PERGUNTAS[:LIMITE]
for p in PERGUNTAS:
    linha = spark.sql(BASE.format(b=BRUTO) + p["sql"]).collect()[0].asDict()
    p["esperado"] = {k: (float(v) if isinstance(v, Decimal) else v) for k, v in linha.items()}

import pandas as pd
display(pd.DataFrame([{"#": p["id"], "pergunta": p["pergunta"], "gabarito": p["esperado"]} for p in PERGUNTAS]))

# COMMAND ----------

# MAGIC %md ## 4. Os dois agentes (cria pela API se os widgets estiverem vazios)

# COMMAND ----------

import json
import time
from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
WAREHOUSE = dbutils.widgets.get("warehouse_id").strip() or next(iter(w.warehouses.list())).id
PASTA = f"/Workspace/Users/{w.current_user.me().user_name}"

INSTRUCOES = """Contexto de negócio da Rede Aurora (rede de escolas):
- "Campanha N" ou "campanha de matrículas N" = ano letivo N. A campanha N vai de 1º de agosto de N-1 a 28 de fevereiro de N. Sempre filtre por ano_letivo; nunca pelo ano de uma data.
- Em perguntas sobre campanha, captação ou conversão, "matrícula" significa matrícula nova (measure matriculas_novas). Use rematriculas só quando a pergunta disser rematrícula ou renovação.
- "Venda de material" ou "material vendido" = receita faturada. Pedidos cancelados e estornados nunca entram.
- Conversão = matrículas novas ÷ leads. Mostre em porcentagem com 1 casa decimal.
- Valores em reais (R$) com 2 casas decimais. Responda sempre em português."""


def _id(i):
    return f"{i:032x}"  # 32 hex minúsculos; em ordem crescente, como a API exige


def criar_agente(titulo, descricao, tabelas=(), metric_views=(), instrucoes=None):
    espaco = {"version": 2, "data_sources": {}}
    if tabelas:
        espaco["data_sources"]["tables"] = [{"identifier": t} for t in sorted(tabelas)]
    if metric_views:
        espaco["data_sources"]["metric_views"] = [{"identifier": t} for t in sorted(metric_views)]
    if instrucoes:
        espaco["instructions"] = {"text_instructions": [{"id": _id(1), "content": [instrucoes]}]}
    r = w.api_client.do("POST", "/api/2.0/genie/spaces", body={
        "title": titulo, "description": descricao, "parent_path": PASTA,
        "warehouse_id": WAREHOUSE, "serialized_space": json.dumps(espaco),
    })
    print(f"Criado: {titulo} → {r['space_id']}")
    return r["space_id"]


SPACE_SEM = dbutils.widgets.get("space_sem").strip() or criar_agente(
    "Rede Aurora · sem semântica (avaliação)",
    "Dados da campanha de matrículas da Rede Aurora.",
    tabelas=[f"{BRUTO}.{t}" for t in ["tb_campanha", "tb_lead", "tb_matricula", "tb_pedido_mat", "tb_unidade"]],
)
SPACE_COM = dbutils.widgets.get("space_com").strip() or criar_agente(
    "Rede Aurora · com semântica (avaliação)",
    "Pergunte sobre a campanha de matrículas da Rede Aurora: leads, matrículas novas, conversão e venda de material didático, por unidade, segmento e canal.",
    metric_views=[MV], instrucoes=INSTRUCOES,
)
AGENTES = {"sem semântica": SPACE_SEM, "com semântica": SPACE_COM}
print(AGENTES, "| warehouse:", WAREHOUSE)

# COMMAND ----------

# MAGIC %md ## 5. Perguntar ao Genie

# COMMAND ----------

FINAIS = {"COMPLETED", "FAILED", "CANCELLED", "QUERY_RESULT_EXPIRED"}


def _chamar(metodo, caminho, body=None, tentativas=5):
    espera = 2
    for i in range(tentativas):
        try:
            return w.api_client.do(metodo, caminho, body=body)
        except Exception as e:
            if i == tentativas - 1:
                raise
            print(f"   repetindo em {espera}s ({type(e).__name__}: {str(e)[:120]})")
            time.sleep(espera)
            espera = min(espera * 2, 60)


def perguntar(space_id, pergunta, timeout_s=600):
    base = f"/api/2.0/genie/spaces/{space_id}"
    r = _chamar("POST", f"{base}/start-conversation", {"content": pergunta})
    conv_id = r.get("conversation_id") or r["conversation"]["id"]
    msg_id = r.get("message_id") or r["message"]["id"]
    caminho = f"{base}/conversations/{conv_id}/messages/{msg_id}"
    inicio, espera = time.time(), 1
    while True:
        msg = _chamar("GET", caminho)
        if msg.get("status") in FINAIS:
            break
        if time.time() - inicio > timeout_s:
            return {"status": "TIMEOUT", "sql": None, "linhas": [], "texto": None}
        time.sleep(espera)
        espera = min(espera * 1.5, 10)

    sql, linhas, texto = None, [], None
    for att in msg.get("attachments") or []:
        if att.get("text"):
            texto = att["text"].get("content")
        if att.get("query") and sql is None:
            sql = att["query"].get("query")
            try:
                res = _chamar("GET", f"{caminho}/attachments/{att['attachment_id']}/query-result", tentativas=2)
                linhas = ((res.get("statement_response") or {}).get("result") or {}).get("data_array") or []
            except Exception:
                # plano B: roda o SQL que o agente escreveu, nos mesmos dados
                linhas = [list(map(lambda v: None if v is None else str(v), row)) for row in spark.sql(sql).collect()]
    return {"status": msg.get("status"), "sql": sql, "linhas": linhas, "texto": texto}

# COMMAND ----------

# Teste de fumaça: uma pergunta para cada agente antes da rodada completa
for nome, sid in AGENTES.items():
    r = perguntar(sid, PERGUNTAS[0]["pergunta"])
    print(nome, "→", r["status"], "|", r["linhas"][:3], "|", comparar(PERGUNTAS[0]["esperado"], r["linhas"], PERGUNTAS[0].get("escopo", "todas")))

# COMMAND ----------

# MAGIC %md ## 6. Rodada completa

# COMMAND ----------

from datetime import datetime, timezone

EXECUCAO = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
resultados = []
total = len(PERGUNTAS) * len(AGENTES) * RODADAS
feito = 0
for rodada in range(1, RODADAS + 1):
    for p in PERGUNTAS:
        for nome, sid in AGENTES.items():  # alterna os agentes: mesmo horário, mesma carga
            feito += 1
            t0 = time.time()
            try:
                r = perguntar(sid, p["pergunta"])
                ok, motivo = comparar(p["esperado"], r["linhas"], p.get("escopo", "todas"))
                if r["status"] != "COMPLETED":
                    ok, motivo = False, f"status {r['status']}"
            except Exception as e:
                r, ok, motivo = {"status": "ERRO", "sql": None, "linhas": [], "texto": None}, False, f"erro: {str(e)[:200]}"
            resultados.append({
                "execucao": EXECUCAO, "rodada": rodada, "pergunta_id": p["id"], "pergunta": p["pergunta"],
                "agente": nome, "acertou": ok, "motivo": motivo, "status": r["status"],
                "segundos": round(time.time() - t0, 1), "sql_gerado": r["sql"],
                "resultado_agente": json.dumps(r["linhas"][:10], ensure_ascii=False),
                "gabarito": json.dumps(p["esperado"], ensure_ascii=False, default=str),
                "texto_agente": r["texto"],
            })
            print(f"[{feito}/{total}] R{rodada} #{p['id']:02d} {nome:14s} {'✓' if ok else '✗'} {motivo}")
            time.sleep(PAUSA_S)

# COMMAND ----------

# MAGIC %md ## 7. Placar

# COMMAND ----------

df = pd.DataFrame(resultados)

placar = (df.groupby("agente")["acertou"].agg(acertos="sum", total="count").assign(
    acuracia_pct=lambda t: (100 * t.acertos / t.total).round(1)))
consist = (df.groupby(["agente", "pergunta_id"])["acertou"].all().groupby("agente").mean() * 100).round(1)
placar["acertou_todas_as_rodadas_pct"] = consist
display(placar.reset_index())

por_pergunta = (df.pivot_table(index=["pergunta_id", "pergunta"], columns="agente", values="acertou", aggfunc="mean") * 100).round(0)
display(por_pergunta.reset_index())

# COMMAND ----------

# Onde o agente sem semântica errou e o com semântica acertou (bom material para a palestra)
erros = df[~df.acertou][["rodada", "pergunta_id", "agente", "motivo", "sql_gerado", "resultado_agente", "gabarito"]]
display(erros.sort_values(["pergunta_id", "agente", "rodada"]))

# COMMAND ----------

# Guarda tudo numa tabela Delta para comparar execuções
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOGO}.aurora_avaliacao")
spark.createDataFrame(df.fillna({"texto_agente": "", "sql_gerado": ""})).write.mode("append").saveAsTable(
    f"{CATALOGO}.aurora_avaliacao.resultados")
print(f"Salvo em {CATALOGO}.aurora_avaliacao.resultados (execucao = {EXECUCAO})")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Como ler o resultado
# MAGIC - **acuracia_pct**: acertos sobre todas as tentativas (perguntas × rodadas).
# MAGIC - **acertou_todas_as_rodadas_pct**: perguntas que o agente acertou em todas as rodadas. É a métrica mais exigente.
# MAGIC - Antes de concluir algo, abra a tabela de erros. O comparador é automático e pode errar nas duas direções: um número certo por coincidência, ou uma resposta certa num formato que ele não reconheceu.
# MAGIC - Os agentes criados aqui **não têm exemplos de SQL nem benchmarks**. Se você copiar exemplos do `genie_config.md` que se parecem com estas perguntas, a nota do agente com semântica sobe, mas mede memorização, não a camada.
