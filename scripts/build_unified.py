"""
build_unified.py
Integra Arccos + RFEG + GolfShot en un único JSON unificado.
Calcula diferencial WHS para vueltas oficiales con Vc/Vs disponible.
Genera evolución del hándicap.

Output: rfeg_data/rounds_unified.json
        rfeg_data/handicap_history.json
"""

import json, re, math
from pathlib import Path
from collections import defaultdict

DATA_DIR  = Path("rfeg_data")
ARCCOS_DIR = Path("data")

# ── CARGAR FUENTES ────────────────────────────────────────────────────────────

print("Cargando datos...")

with open(DATA_DIR / "vueltas_detalle.json", encoding="utf-8") as f:
    rfeg_rounds = json.load(f)

with open(ARCCOS_DIR / "rounds.json", encoding="utf-8") as f:
    arccos_rounds = json.load(f)

with open("golfshot_data/rounds_detail.json", encoding="utf-8") as f:
    gs_rounds = json.load(f)

with open(DATA_DIR / "campos_fedcode_map.json", encoding="utf-8") as f:
    campos_map = json.load(f)

print(f"  RFEG:     {len(rfeg_rounds)} vueltas")
print(f"  Arccos:   {len(arccos_rounds)} vueltas")
print(f"  GolfShot: {len(gs_rounds)} vueltas")
print(f"  Campos:   {len(campos_map)} con Vc/Vs")

# ── ÍNDICES ───────────────────────────────────────────────────────────────────

# Mapa fedCode → datos del campo (con Vc/Vs)
fed_to_campo = {c["fedCode"]: c for c in campos_map if c.get("fedCode")}

# Arccos por fecha
arccos_by_date = defaultdict(list)
for r in arccos_rounds:
    arccos_by_date[r.get("date","")].append(r)

# GolfShot por fecha
month_map = {"ene":1,"feb":2,"mar":3,"abr":4,"may":5,"jun":6,
             "jul":7,"ago":8,"sep":9,"oct":10,"nov":11,"dic":12}
def gs_to_iso(txt):
    m = re.match(r"(\w+)\.\s*(\d+),\s*(\d+)", txt or "")
    if m:
        mo = month_map.get(m.group(1).lower(), 0)
        return f"{m.group(3)}-{mo:02d}-{int(m.group(2)):02d}"
    return ""

gs_by_date = defaultdict(list)
for r in gs_rounds:
    d = gs_to_iso(r.get("date",""))
    if d:
        gs_by_date[d].append(r)

# Mapeo manual de campos sin fedCode en el scraper
# CMC8 y CM00 = "Liga/Torneo sin campo fijo" — el campo real está en el evento
CAMPO_EN_EVENTO = {
    "ENCIN":        "CMC8_encin",    # placeholder
    "EL FRESNILLO": "7739",
    "LAS ROZAS":    "CM00_rozas",
    "VALDELUZ":     "CM00_valdeluz",
    "EL ROBLEDAL":  "CM00_robledal",
    "CENTRO NAC":   "CM00_cnacional",
}

# ── OBTENER Vc/Vs PARA UNA VUELTA ─────────────────────────────────────────────

def get_vc_vs(club_id, tee_color):
    """Busca Vc y Vs para un campo y color de barra dados."""
    campo = fed_to_campo.get(club_id)
    if not campo:
        return None, None

    courses = campo.get("courses", [])
    if not courses:
        return None, None

    # Normalizar color de barra
    tee_map = {
        "YELLOW": ["AMARILLAS", "AMARILLA"],
        "WHITE":  ["BLANCAS", "BLANCA"],
        "RED":    ["ROJAS", "ROJA"],
        "BLUE":   ["AZULES", "AZUL"],
        "BLACK":  ["NEGRAS", "NEGRA"],
        "GREY":   ["GRISES", "GRIS", "VERDES", "VERDE"],
        "GREEN":  ["VERDES", "VERDE"],
        "ORANGE": ["NARANJAS", "NARANJA"],
    }
    candidates = tee_map.get(tee_color, [tee_color])

    # Buscar coincidencia exacta primero
    for course in courses:
        tee = course.get("tee","").upper()
        if any(c in tee for c in candidates):
            return course.get("vc"), course.get("vs")

    # Si no hay coincidencia, devolver la primera barra disponible
    # (fallback para campos con una sola barra)
    if len(courses) == 1:
        return courses[0].get("vc"), courses[0].get("vs")

    # Fallback: barra AMARILLAS si existe
    for course in courses:
        if "AMARILL" in course.get("tee","").upper():
            return course.get("vc"), course.get("vs")

    return None, None

# ── CALCULAR DIFERENCIAL WHS ──────────────────────────────────────────────────

def calc_diferencial(gross, vc, vs, asc=0):
    """
    Diferencial WHS = (RBA - Vc - ASC) * 113 / Vs
    RBA (Resultado Bruto Ajustado) = gross en este contexto
    """
    if not vc or not vs or not gross:
        return None
    return round((gross - vc - asc) * 113 / vs, 1)

# ── CONSTRUIR VUELTAS UNIFICADAS ──────────────────────────────────────────────

print("\nIntegrando vueltas...")
unified = []
rfeg_dates_used = set()

# 1. Procesar todas las vueltas RFEG (fuente principal para torneos)
for r in rfeg_rounds:
    date    = r.get("date","")
    club_id = r.get("clubId","")
    tee     = r.get("teeColorType","YELLOW")
    gross   = r.get("summary",{}).get("grossTotal")
    stb     = r.get("summary",{}).get("scoreTotal")
    hcp_after = r.get("handicap")
    player_hcp = r.get("playerHcp")

    # Obtener Vc/Vs
    vc, vs = get_vc_vs(club_id, tee)

    # Calcular diferencial
    diferencial = calc_diferencial(gross, vc, vs) if gross else None

    # Buscar datos de Arccos para esa fecha (scorecard más detallado)
    arccos_data = arccos_by_date.get(date, [])
    arccos_round = arccos_data[0] if arccos_data else None

    entry = {
        "date":         date,
        "source":       "rfeg",
        "official":     True,
        "event":        r.get("event",""),
        "clubId":       club_id,
        "tee":          tee,
        "playerHcp":    player_hcp,
        "gross":        gross,
        "stableford":   stb,
        "hcpAfter":     hcp_after,
        "vc":           vc,
        "vs":           vs,
        "diferencial":  diferencial,
        "holes":        r.get("holes", []),
        "summary":      r.get("summary", {}),
        "gameId_rfeg":  r.get("gameId"),
    }

    # Enriquecer con datos Arccos si disponible
    if arccos_round:
        entry["arccos_id"]  = arccos_round.get("id")
        entry["putts"]      = arccos_round.get("putts")
        entry["gir"]        = arccos_round.get("gir")
        entry["fwH"]        = arccos_round.get("fwH")
        entry["fwT"]        = arccos_round.get("fwT")

    unified.append(entry)
    rfeg_dates_used.add(date)

# 2. Agregar vueltas solo-Arccos (no oficiales)
arccos_official_dates = set(r.get("date","") for r in rfeg_rounds)
arccos_only = 0
for r in arccos_rounds:
    date = r.get("date","")
    if date in arccos_official_dates:
        continue  # Ya procesada como RFEG

    unified.append({
        "date":       date,
        "source":     "arccos",
        "official":   False,
        "event":      None,
        "clubId":     None,
        "course":     r.get("course",""),
        "playerHcp":  None,
        "gross":      r.get("shots"),
        "stableford": None,
        "hcpAfter":   None,
        "vc":         None,
        "vs":         None,
        "diferencial":None,
        "holes":      r.get("holes_detail", []),
        "putts":      r.get("putts"),
        "gir":        r.get("gir"),
        "fwH":        r.get("fwH"),
        "fwT":        r.get("fwT"),
        "arccos_id":  r.get("id"),
    })
    arccos_only += 1

# Ordenar por fecha descendente
unified.sort(key=lambda x: x.get("date",""), reverse=True)

print(f"  Vueltas RFEG oficiales: {len(rfeg_rounds)}")
print(f"  Vueltas solo Arccos:    {arccos_only}")
print(f"  TOTAL unificado:        {len(unified)}")

# ── EVOLUCIÓN DEL HÁNDICAP ────────────────────────────────────────────────────

print("\nCalculando evolución del hándicap...")

# Solo vueltas oficiales con hcpAfter
hcp_history = []
prev_hcp = None
for r in sorted(unified, key=lambda x: x.get("date","")):
    if not r.get("official") or not r.get("hcpAfter"):
        continue

    hcp_after = r["hcpAfter"]
    variacion = round(hcp_after - prev_hcp, 1) if prev_hcp is not None else 0

    hcp_history.append({
        "date":        r["date"],
        "event":       r.get("event",""),
        "campo":       r.get("event",""),
        "gross":       r.get("gross"),
        "stableford":  r.get("stableford"),
        "diferencial": r.get("diferencial"),
        "hcpBefore":   prev_hcp,
        "variacion":   variacion,
        "hcpAfter":    hcp_after,
    })
    prev_hcp = hcp_after

print(f"  Entradas en historial hándicap: {len(hcp_history)}")
print(f"  Hándicap inicial: {hcp_history[0]['hcpAfter'] if hcp_history else 'N/A'}")
print(f"  Hándicap actual:  {hcp_history[-1]['hcpAfter'] if hcp_history else 'N/A'}")

# ── GUARDAR ───────────────────────────────────────────────────────────────────

out_unified = DATA_DIR / "rounds_unified.json"
out_hcp     = DATA_DIR / "handicap_history.json"

out_unified.write_text(json.dumps(unified, ensure_ascii=False, indent=2), encoding="utf-8")
out_hcp.write_text(json.dumps(hcp_history, ensure_ascii=False, indent=2), encoding="utf-8")

print(f"\nGuardado:")
print(f"  {out_unified}  ({len(unified)} vueltas)")
print(f"  {out_hcp}  ({len(hcp_history)} entradas)")

# ── ESTADÍSTICAS FINALES ──────────────────────────────────────────────────────

print("\n" + "="*50)
print("RESUMEN FINAL")
print("="*50)
oficiales   = [r for r in unified if r.get("official")]
con_dif     = [r for r in oficiales if r.get("diferencial") is not None]
solo_arccos = [r for r in unified if not r.get("official")]

print(f"  Vueltas oficiales:          {len(oficiales)}")
print(f"  Con diferencial calculado:  {len(con_dif)}")
print(f"  Sin diferencial:            {len(oficiales)-len(con_dif)}")
print(f"  Vueltas recreativas:        {len(solo_arccos)}")
print(f"  Total:                      {len(unified)}")
print(f"\n  Rango hándicap: {min(h['hcpAfter'] for h in hcp_history):.1f} — {max(h['hcpAfter'] for h in hcp_history):.1f}")
print(f"  Mejor diferencial: {min((r['diferencial'] for r in con_dif), default=0):.1f}")
print(f"  Peor diferencial:  {max((r['diferencial'] for r in con_dif), default=0):.1f}")
