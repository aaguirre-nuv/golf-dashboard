"""
build_handicap_history.py
Genera el historial completo del hándicap desde 2008 hasta hoy
uniendo Excel (2008-2018) + RFEG (2010-2026).
Incluye ajustes por apreciación detectados.
"""

import pandas as pd
import numpy as np
import json
from pathlib import Path

DATA_DIR = Path("rfeg_data")

# ── 1. CARGAR EXCEL (2008-2018) ───────────────────────────────────────────────

df_raw = pd.read_excel(
    DATA_DIR / "Copia_de_Listado_Torneos_Oficiales.xlsx", header=None)

# Encontrar fila de headers
for i, row in df_raw.iterrows():
    if "Fecha" in row.values:
        header_row = i
        break

df_data = df_raw.iloc[header_row+1:].copy()
df_data.columns = range(len(df_data.columns))
df_filt = df_data[df_data[3].notna() & (df_data[3] != "Fecha")].copy()

excel_hcp = pd.DataFrame({
    "fecha":   pd.to_datetime(df_filt[3], errors="coerce").dt.strftime("%Y-%m-%d"),
    "evento":  df_filt[4].astype(str),
    "formato": df_filt[5].astype(str),
    "hcp_ini": pd.to_numeric(df_filt[7], errors="coerce"),
    "stb":     pd.to_numeric(df_filt[9], errors="coerce"),
    "dif":     pd.to_numeric(df_filt[12], errors="coerce"),
    "hcp_fin": pd.to_numeric(df_filt[13], errors="coerce"),
    "dif_hcp": pd.to_numeric(df_filt[14], errors="coerce"),
    "campo":   df_filt[15].astype(str),
}).dropna(subset=["fecha"]).sort_values("fecha").reset_index(drop=True)

print(f"Excel: {len(excel_hcp)} vueltas | {excel_hcp['fecha'].min()} → {excel_hcp['fecha'].max()}")

# ── 2. CARGAR RFEG (2010-2026) ────────────────────────────────────────────────

with open(DATA_DIR / "vueltas_detalle.json", encoding="utf-8") as f:
    rfeg_rounds = json.load(f)

rfeg_hcp = []
for r in sorted(rfeg_rounds, key=lambda x: x.get("date","")):
    if not r.get("handicap"):
        continue
    rfeg_hcp.append({
        "fecha":   r["date"],
        "evento":  r.get("event",""),
        "hcp_ini": None,  # lo calculamos después
        "stb":     r.get("summary",{}).get("scoreTotal"),
        "bruto":   r.get("summary",{}).get("grossTotal"),
        "hcpJ":    r.get("playerHcp"),
        "hcp_fin": r["handicap"],
        "campo":   r.get("clubId",""),
        "tee":     r.get("teeColorType",""),
        "gameId":  r.get("gameId"),
    })

print(f"RFEG:  {len(rfeg_hcp)} vueltas | {rfeg_hcp[0]['fecha']} → {rfeg_hcp[-1]['fecha']}")

# ── 3. CONSTRUIR HISTORIAL UNIFICADO ─────────────────────────────────────────

history = []

# Procesar Excel (sistema EGA, pre-WHS)
prev_hcp = None
for i, row in excel_hcp.iterrows():
    fecha   = row["fecha"]
    hcp_ini = row["hcp_ini"]
    hcp_fin = row["hcp_fin"]

    # Detectar ajuste por apreciación ANTES de esta vuelta
    if prev_hcp is not None and pd.notna(hcp_ini):
        salto = round(hcp_ini - prev_hcp, 2)
        if abs(salto) > 0.1:
            # Añadir línea de ajuste
            history.append({
                "fecha":      fecha,
                "tipo":       "apreciacion",
                "evento":     f"Ajuste por apreciación ({'+' if salto>0 else ''}{salto})",
                "hcp_ini":    prev_hcp,
                "hcp_fin":    hcp_ini,
                "variacion":  salto,
                "stb":        None,
                "bruto":      None,
                "hcpJ":       None,
                "diferencial":None,
                "campo":      None,
                "sistema":    "EGA",
                "oficial":    True,
            })

    dif_hcp = row["dif_hcp"] if pd.notna(row["dif_hcp"]) else None
    history.append({
        "fecha":      fecha,
        "tipo":       "vuelta",
        "evento":     row["evento"],
        "hcp_ini":    float(hcp_ini) if pd.notna(hcp_ini) else None,
        "hcp_fin":    float(hcp_fin) if pd.notna(hcp_fin) else None,
        "variacion":  float(dif_hcp) if dif_hcp else None,
        "stb":        int(row["stb"]) if pd.notna(row["stb"]) and row["stb"] > 0 else None,
        "bruto":      int(row.get("bruto", 0)) if pd.notna(row.get("bruto", 0)) and row.get("bruto", 0) > 0 else None,
        "hcpJ":       None,
        "diferencial":None,
        "campo":      str(row["campo"]) if pd.notna(row["campo"]) else None,
        "sistema":    "EGA",
        "oficial":    True,
    })
    prev_hcp = float(hcp_fin) if pd.notna(hcp_fin) else prev_hcp

# Punto de transición Excel → RFEG (2018-2020)
# El Excel termina en jun 2018 con hcp 5.1
# El RFEG empieza con su primera entrada que tengamos
excel_end_hcp = history[-1]["hcp_fin"]
rfeg_start    = rfeg_hcp[0]["hcp_fin"] if rfeg_hcp else None

print(f"\nTransición:")
print(f"  Excel termina: {history[-1]['fecha']} hcp={excel_end_hcp}")
print(f"  RFEG empieza:  {rfeg_hcp[0]['fecha']} hcp={rfeg_hcp[0]['hcp_fin']}")

# Procesar RFEG — solo vueltas posteriores al Excel
excel_last_date = excel_hcp["fecha"].max()
rfeg_filtered   = [r for r in rfeg_hcp if r["fecha"] > excel_last_date]
print(f"  Vueltas RFEG post-Excel: {len(rfeg_filtered)}")

prev_hcp = excel_end_hcp
for r in rfeg_filtered:
    hcp_fin = r["hcp_fin"]
    variacion = round(hcp_fin - prev_hcp, 1) if prev_hcp is not None else 0

    # Detectar posible apreciación (salto sin vuelta entre medias)
    # En RFEG no tenemos señal directa — lo marcamos si la variación > 1.0
    # y no es la primera vuelta de la temporada (enero)
    if abs(variacion) > 1.0 and prev_hcp is not None:
        history.append({
            "fecha":      r["fecha"],
            "tipo":       "apreciacion_posible",
            "evento":     f"Posible ajuste por apreciación ({'+' if variacion>0 else ''}{variacion:.1f})",
            "hcp_ini":    prev_hcp,
            "hcp_fin":    hcp_fin,
            "variacion":  variacion,
            "stb":        None,
            "bruto":      None,
            "hcpJ":       None,
            "diferencial":None,
            "campo":      None,
            "sistema":    "WHS" if r["fecha"] >= "2020-11-01" else "EGA",
            "oficial":    True,
        })
        prev_hcp = hcp_fin
        continue

    history.append({
        "fecha":      r["fecha"],
        "tipo":       "vuelta",
        "evento":     r["evento"],
        "hcp_ini":    prev_hcp,
        "hcp_fin":    hcp_fin,
        "variacion":  variacion,
        "stb":        r.get("stb"),
        "bruto":      r.get("bruto"),
        "hcpJ":       r.get("hcpJ"),
        "diferencial":None,  # calculado en build_unified
        "campo":      r.get("campo"),
        "sistema":    "WHS" if r["fecha"] >= "2020-11-01" else "EGA",
        "oficial":    True,
        "gameId":     r.get("gameId"),
    })
    prev_hcp = hcp_fin

# ── 4. ESTADÍSTICAS ──────────────────────────────────────────────────────────

vueltas     = [h for h in history if h["tipo"] == "vuelta"]
apreciacion = [h for h in history if "apreciacion" in h["tipo"]]
whs_vueltas = [h for h in vueltas if h.get("sistema") == "WHS"]
ega_vueltas = [h for h in vueltas if h.get("sistema") == "EGA"]

print(f"\n{'='*50}")
print(f"HISTORIAL COMPLETO")
print(f"{'='*50}")
print(f"  Total entradas:        {len(history)}")
print(f"  Vueltas EGA (2008-20): {len(ega_vueltas)}")
print(f"  Vueltas WHS (2020-26): {len(whs_vueltas)}")
print(f"  Ajustes apreciación:   {len(apreciacion)}")
print(f"  Hcp inicial:           {history[0]['hcp_ini']}")
print(f"  Hcp final:             {history[-1]['hcp_fin']}")
print(f"  Hcp mínimo histórico:  {min(h['hcp_fin'] for h in history if h.get('hcp_fin')):.1f}")
print(f"  Hcp máximo histórico:  {max(h['hcp_fin'] for h in history if h.get('hcp_fin')):.1f}")

print(f"\nAjustes detectados:")
for a in apreciacion:
    print(f"  {a['fecha']}: {a['evento']} (sistema {a['sistema']})")

# ── 5. GUARDAR ────────────────────────────────────────────────────────────────

out = DATA_DIR / "handicap_history.json"
out.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n  -> {out}  ({len(history)} entradas)")
