# Databricks notebook source
# MAGIC %md
# MAGIC # Rede Aurora · 01 · Gerar dados sintéticos
# MAGIC
# MAGIC Cria as tabelas **cruas** da Rede Aurora (rede de escolas fictícia) em `<catalogo>.aurora_bruto`.
# MAGIC
# MAGIC - Nomes e códigos propositalmente "de sistema legado" (`tp_mat = 'N'/'R'`, `st_ped = 'F'/'C'/'E'`).
# MAGIC - **Sem comentários nem constraints**: é a base do agente "sem semântica".
# MAGIC - Dados determinísticos (seed fixa): rodar de novo gera os mesmos números.
# MAGIC
# MAGIC Rode em compute **serverless** (ou qualquer cluster com Unity Catalog).

# COMMAND ----------

dbutils.widgets.text("catalogo", "workspace", "Catálogo (Unity Catalog)")
CATALOGO = dbutils.widgets.get("catalogo").strip()
SCHEMA = "aurora_bruto"
spark.sql(f"CREATE SCHEMA IF NOT EXISTS `{CATALOGO}`.`{SCHEMA}`")
print(f"Destino: {CATALOGO}.{SCHEMA}")

# COMMAND ----------

# --- gerador (puro pandas/numpy) ---
import numpy as np
import pandas as pd

SEED = 2027

UNIDADES = [
    (1, "Aurora Ponta Verde", "Maceió", 0.36),
    (2, "Aurora Farol", "Maceió", 0.31),
    (3, "Aurora Jatiúca", "Maceió", 0.34),
    (4, "Aurora Pajuçara", "Maceió", 0.29),
    (5, "Aurora Mangabeiras", "Maceió", 0.33),
    (6, "Aurora Serraria", "Maceió", 0.27),
    (7, "Aurora Benedito Bentes", "Maceió", 0.23),
    (8, "Aurora Tabuleiro", "Maceió", 0.25),
    (9, "Aurora Cruz das Almas", "Maceió", 0.30),
    (10, "Aurora Antares", "Maceió", 0.26),
    (11, "Aurora Arapiraca Centro", "Arapiraca", 0.28),
    (12, "Aurora Rio Largo", "Rio Largo", 0.22),
]
CAMPANHAS = [
    (2026, "Campanha de Matrículas 2026", "2025-08-01", "2026-02-28", 8800, 6400),
    (2027, "Campanha de Matrículas 2027", "2026-08-01", "2027-02-28", 9600, 6900),
]
SEGMENTOS = ["EI", "EF1", "EF2", "EM"]
SEG_P = [0.22, 0.30, 0.27, 0.21]
SEG_VALOR = {"EI": 980.0, "EF1": 1450.0, "EF2": 1680.0, "EM": 1890.0}
CANAIS = ["SITE", "INDICACAO", "EVENTO", "REDES"]
CANAL_P = [0.38, 0.22, 0.15, 0.25]
CANAL_FATOR = {"SITE": 1.0, "INDICACAO": 1.45, "EVENTO": 1.15, "REDES": 0.75}


def _datas(rng, ini, fim, n, pico=None):
    ini, fim = pd.Timestamp(ini), pd.Timestamp(fim)
    dias = (fim - ini).days
    if pico is None:
        off = rng.integers(0, dias + 1, n)
    else:  # concentra perto do pico (fração do período)
        off = np.clip(rng.normal(pico * dias, dias * 0.22, n), 0, dias).astype(int)
    return ini + pd.to_timedelta(off, unit="D")


def gerar():
    rng = np.random.default_rng(SEED)
    unid = pd.DataFrame(UNIDADES, columns=["id_unid", "nm_unid", "nm_cidade", "_taxa"])
    camp = pd.DataFrame(
        [(i + 1, d, a, pd.Timestamp(ini).date(), pd.Timestamp(fim).date()) for i, (a, d, ini, fim, _, _) in enumerate(CAMPANHAS)],
        columns=["id_camp", "ds_camp", "ano_ref", "dt_ini", "dt_fim"],
    )
    leads, mats, peds = [], [], []
    id_lead = id_mat = id_ped = 0
    id_aluno = 100000
    for i, (ano, _, ini, fim, n_leads, n_remat) in enumerate(CAMPANHAS):
        id_camp = i + 1
        fim_ts = pd.Timestamp(fim)
        # leads
        u = rng.choice(unid["id_unid"].to_numpy(), n_leads)
        seg = rng.choice(SEGMENTOS, n_leads, p=SEG_P)
        canal = rng.choice(CANAIS, n_leads, p=CANAL_P)
        dt = _datas(rng, ini, fim, n_leads, pico=0.45)
        ids = np.arange(id_lead + 1, id_lead + n_leads + 1)
        id_lead += n_leads
        leads.append(pd.DataFrame({"id_lead": ids, "id_camp": id_camp, "id_unid": u, "dt_lead": dt.date, "cd_canal": canal, "cd_seg": seg}))
        # matrículas novas (convertem a partir do lead)
        taxa = unid.set_index("id_unid")["_taxa"].reindex(u).to_numpy() * np.array([CANAL_FATOR[c] for c in canal])
        conv = rng.random(n_leads) < np.clip(taxa, 0, 0.95)
        n_nov = int(conv.sum())
        dt_m = pd.to_datetime(dt[conv]) + pd.to_timedelta(rng.integers(0, 41, n_nov), unit="D")
        dt_m = dt_m.where(dt_m <= fim_ts, fim_ts)
        alunos = np.arange(id_aluno + 1, id_aluno + n_nov + 1)
        id_aluno += n_nov
        mid = np.arange(id_mat + 1, id_mat + n_nov + 1)
        id_mat += n_nov
        mats.append(pd.DataFrame({"id_mat": mid, "id_aluno": alunos, "id_unid": u[conv], "id_camp": id_camp, "dt_mat": dt_m.date, "tp_mat": "N", "cd_seg": seg[conv], "id_lead": ids[conv]}))
        # rematrículas (alunos da casa, sem lead) — concentradas set→dez do ano anterior ao letivo
        ur = rng.choice(unid["id_unid"].to_numpy(), n_remat)
        sr = rng.choice(SEGMENTOS, n_remat, p=[0.15, 0.32, 0.30, 0.23])
        dr = _datas(rng, f"{ano - 1}-09-15", f"{ano - 1}-12-20", n_remat)
        ar = np.arange(id_aluno + 1, id_aluno + n_remat + 1)
        id_aluno += n_remat
        mr = np.arange(id_mat + 1, id_mat + n_remat + 1)
        id_mat += n_remat
        mats.append(pd.DataFrame({"id_mat": mr, "id_aluno": ar, "id_unid": ur, "id_camp": id_camp, "dt_mat": dr.date, "tp_mat": "R", "cd_seg": sr, "id_lead": pd.array([pd.NA] * n_remat, dtype="Int64")}))
    mat = pd.concat(mats, ignore_index=True)
    # pedidos de material: 1 kit principal por matrícula + 20% com pedido complementar
    n = len(mat)
    base = mat["cd_seg"].map(SEG_VALOR).to_numpy() * rng.uniform(0.93, 1.07, n)
    st = rng.choice(["F", "C", "E"], n, p=[0.84, 0.10, 0.06])
    dtp = pd.to_datetime(mat["dt_mat"]) + pd.to_timedelta(rng.integers(0, 61, n), unit="D")
    peds.append(pd.DataFrame({"id_mat": mat["id_mat"], "id_aluno": mat["id_aluno"], "id_unid": mat["id_unid"], "dt_ped": dtp.dt.date, "vl_ped": np.round(base, 2), "st_ped": st}))
    comp = rng.random(n) < 0.20
    k = int(comp.sum())
    peds.append(pd.DataFrame({
        "id_mat": mat["id_mat"][comp].to_numpy(), "id_aluno": mat["id_aluno"][comp].to_numpy(), "id_unid": mat["id_unid"][comp].to_numpy(),
        "dt_ped": (dtp[comp] + pd.to_timedelta(rng.integers(5, 45, k), unit="D")).dt.date.to_numpy(),
        "vl_ped": np.round(rng.uniform(250, 450, k), 2), "st_ped": rng.choice(["F", "C", "E"], k, p=[0.84, 0.10, 0.06]),
    }))
    ped = pd.concat(peds, ignore_index=True)
    ped.insert(0, "id_ped", np.arange(1, len(ped) + 1))
    ped = ped[["id_ped", "id_aluno", "id_mat", "id_unid", "dt_ped", "vl_ped", "st_ped"]]
    return {
        "tb_unidade": unid.drop(columns="_taxa"),
        "tb_campanha": camp,
        "tb_lead": pd.concat(leads, ignore_index=True),
        "tb_matricula": mat[["id_mat", "id_aluno", "id_unid", "id_camp", "dt_mat", "tp_mat", "cd_seg", "id_lead"]],
        "tb_pedido_mat": ped,
    }

# COMMAND ----------

# --- grava no Unity Catalog ---
from pyspark.sql import functions as F

TIPOS = {
    "dt_ini": "date", "dt_fim": "date", "dt_lead": "date", "dt_mat": "date", "dt_ped": "date",
    "vl_ped": "decimal(12,2)", "id_lead": "bigint",
}

for nome, pdf in gerar().items():
    sdf = spark.createDataFrame(pdf)
    for col, tipo in TIPOS.items():
        if col in sdf.columns:
            sdf = sdf.withColumn(col, F.col(col).cast(tipo))
    alvo = f"`{CATALOGO}`.`{SCHEMA}`.`{nome}`"
    sdf.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(alvo)
    print(f"{alvo}: {sdf.count():,} linhas")

# COMMAND ----------

# MAGIC %md
# MAGIC Pronto. Próximo passo: notebook **02_camada_semantica**.
