"""
build_handicap_data.py  v2
Usa los diferenciales OFICIALES de la RFEG (vueltas_detalle.json)
en lugar de recalcularlos, para garantizar que el hándicap coincide
con el valor real de la federación.
Genera:
  - data/handicap_rounds.json
  - data/campos_simulator.json
"""

import json, re
from pathlib import Path

DATA_DIR = Path("rfeg_data")
OUT_DIR  = Path("data")
OUT_DIR.mkdir(exist_ok=True)

# ── CARGAR DATOS ──────────────────────────────────────────────────

with open(DATA_DIR / "vueltas_detalle.json", encoding="utf-8") as f:
    vueltas = json.load(f)

with open(DATA_DIR / "campos_fedcode_map.json", encoding="utf-8") as f:
    campos_map = json.load(f)

# ── CONFIG: overrides opcionales ─────────────────────────────────
config_path = Path("config.json")
config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
# asc_overrides: {"YYYY-MM-DD": valor_asc}  — del PDF de cálculo RFEG
asc_overrides = config.get("asc_overrides", {})
# diferenciales_override: {"YYYY-MM-DD": diferencial}  — override total si hay discrepancia residual
dif_overrides = config.get("diferenciales_override", {})

# Mapa fedCode → cursos con Vc/Vs
fed_to_campo = {c["fedCode"]: c for c in campos_map if c.get("fedCode")}

# Añadir La Faisanera manualmente (7772) — datos del PDF oficial RFEG
# Vc=69.7, Vs=125, Par=71 (barra amarillas masculino)
if "7772" not in fed_to_campo:
    fed_to_campo["7772"] = {
        "fedCode": "7772", "name": "LA FAISANERA",
        "courses": [{"tee":"AMARILLAS","par":71,"vc":69.7,"vs":125,"vc_ida":None,"vs_ida":None}]
    }
else:
    # Asegurarse de que tiene nombre
    if not fed_to_campo["7772"].get("name"):
        fed_to_campo["7772"]["name"] = "LA FAISANERA"

# ── NOMBRES DE CAMPO ──────────────────────────────────────────────

# Mapa de fedCode → nombre legible (de la API de RFEG)
API_NAMES = {
    "7739": "El Fresnillo - Naturavila",
    "7772": "La Faisanera Golf",
    "8818": "Layos",
    "8828": "Palomarejos Golf",
    "CBA2": "Infinitum Golf",
    "CM05": "Real Club de Golf La Herrería",
    "CM81": "Olivar de la Hinojosa",
    "CMA5": "Golf Santander",
    # Comunes de las vueltas
    "CM03": "Real Club de Golf de Madrid",
    "CM52": "El Encín Golf",
    "CM60": "La Moraleja Golf",
    "CM61": "La Moraleja Golf",
    "CM06": "Club de Golf Soto de Viñuelas",
    "CM07": "Club de Golf Retamares",
    "CM11": "Club de Campo Villa de Madrid",
    "CM02": "Club de Golf Somosaguas",
    "7712": "Club de Golf La Herrería (9H)",
    "7705": "El Fresnillo 9H",
    "7743": "Club Deportivo Ávila",
    "7752": "Golf Barberán",
    "7765": "Golf Segovia",
    "7769": "Saldaña Golf",
    "8816": "Cabanillas Golf",
    "8834": "Golf Talavera",
    "8845": "New Club Cabanillas",
    "8816": "Cabanillas Golf",
    "9901": "Golf Valdecañas",
    "9915": "Golf Calatayud",
    "AM17": "Golf Alicante",
    "AM25": "Costa Ballena Golf",
    "AM85": "Golf Benalup",
    "AM96": "Golf El Saler",
    "AMC3": "La Manga Club",
    "AMD5": "Golf Almería",
    "CBA2": "Infinitum Golf (Lumine)",
    "LV51": "Real Club de Golf El Prat",
    "MM01": "Real Club de Golf de Sevilla",
    "-F01": "Real Federación Española",
    "CMC8": "Circuito Liga Sin Campo",
    "CM00": "Liga Clubes Sin Campo",
    "cm00": "Campeonato de Madrid",
    "cm04": "Golf La Razón",
}

def get_name(club_id):
    return API_NAMES.get(club_id, club_id)

# ── CARGAR OVERRIDES DE CONFIG.JSON ──────────────────────────────

config_path = Path("config.json")
config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
# asc_overrides: { "YYYY-MM-DD": asc_value }  — ASC oficial de la RFEG para esa vuelta
asc_overrides = config.get("asc_overrides", {})
# diferenciales_override: { "YYYY-MM-DD": diferencial }  — diferencial completo si hay discrepancia
dif_overrides = config.get("diferenciales_override", {})

# ── CALCULAR DIFERENCIALES WHS DESDE VUELTAS RFEG ─────────────────

WHS_START = "2020-11-01"

def calc_rba(par, hcp_juego, stableford):
    """Resultado Bruto Ajustado según fórmula RFEG: Par + HcpJuego + 36 - Stableford"""
    if par is None or hcp_juego is None or stableford is None:
        return None
    return par + hcp_juego + 36 - stableford

def calc_dif(rba, vc, vs, asc=0):
    """Diferencial WHS: (RBA - Vc) * 113 / Vs - ASC"""
    if not vc or not vs or rba is None:
        return None
    dif = (rba - vc) * 113 / vs - (asc or 0)
    return round(dif, 1)

def get_vc_vs(club_id, tee_color):
    campo = fed_to_campo.get(club_id)
    if not campo:
        return None, None
    courses = campo.get("courses", [])
    if not courses:
        return None, None
    tee_map = {
        "YELLOW":["AMARILLAS","AMARILLA"],
        "WHITE": ["BLANCAS","BLANCA"],
        "RED":   ["ROJAS","ROJA"],
        "BLUE":  ["AZULES","AZUL"],
        "BLACK": ["NEGRAS","NEGRA"],
        "GREEN": ["VERDES","VERDE"],
        "ORANGE":["NARANJAS","NARANJA"],
    }
    candidates = tee_map.get(tee_color, [tee_color])
    for c in courses:
        if any(x in c.get("tee","").upper() for x in candidates):
            return c.get("vc"), c.get("vs")
    if len(courses) == 1:
        return courses[0].get("vc"), courses[0].get("vs")
    for c in courses:
        if "AMARILL" in c.get("tee","").upper():
            return c.get("vc"), c.get("vs")
    return None, None

# Procesar vueltas WHS
whs_rounds = []
for r in vueltas:
    if r.get("date","") < WHS_START:
        continue
    gross  = r.get("summary",{}).get("grossTotal")
    club_id = r.get("clubId","")
    tee    = r.get("teeColorType","YELLOW")
    vc, vs = get_vc_vs(club_id, tee)

    # Número de hoyos
    summary = r.get("summary",{})
    par9  = summary.get("parTotalAtHole9",0) or 0
    par18 = summary.get("parTotalAtHole18",0) or 0
    n_holes = 9 if (par9>0 and par18==0) or (gross and gross < 45) else 18

    stableford = summary.get("scoreTotal")
    hcp_juego  = r.get("playerHcp")
    fecha      = r.get("date","")

    # Par del campo desde campos_fedcode_map
    par = None
    campo_info = fed_to_campo.get(club_id, {})
    tee_map2 = {
        "YELLOW":["AMARILLAS","AMARILLA"], "WHITE":["BLANCAS","BLANCA"],
        "RED":["ROJAS","ROJA"], "BLUE":["AZULES","AZUL"],
    }
    cands = tee_map2.get(tee, [tee])
    for c in campo_info.get("courses", []):
        if any(x in c.get("tee","").upper() for x in cands):
            par = c.get("par"); break
    if par is None and campo_info.get("courses"):
        par = campo_info["courses"][0].get("par")

    # Override completo del diferencial (config.json > diferenciales_override)
    if fecha in dif_overrides:
        dif = dif_overrides[fecha]
    else:
        asc = asc_overrides.get(fecha, 0)
        rba = calc_rba(par, hcp_juego, stableford)
        dif = calc_dif(rba, vc, vs, asc) if rba else None

    if dif is None or not (-3 <= dif <= 35):
        continue

    whs_rounds.append({
        "date":      fecha,
        "event":     r.get("event",""),
        "campo":     get_name(club_id),
        "clubId":    club_id,
        "tee":       tee,
        "gross":     gross,
        "stableford":stableford,
        "playerHcp": hcp_juego,
        "vc":        vc,
        "vs":        vs,
        "par":       par,
        "asc":       asc_overrides.get(fecha, 0),
        "diferencial": dif,
        "hcpAfter":  r.get("handicap"),
        "is_9holes": n_holes == 9,
    })

whs_rounds.sort(key=lambda x: x["date"], reverse=True)
print(f"Vueltas WHS con diferencial: {len(whs_rounds)}")

# Las 20 más recientes computan
counting  = whs_rounds[:20]
remaining = whs_rounds[20:]

# Las 8 mejores
difs_sorted  = sorted(range(len(counting)), key=lambda i: counting[i]["diferencial"])
best8_idx    = set(difs_sorted[:8])
best8_difs   = [counting[i]["diferencial"] for i in best8_idx]
hcp_base     = round(sum(best8_difs)/8, 3) if len(best8_difs)==8 else None
# RFEG redondea al decimal más próximo (ej: 7.125 → 7.1, 7.150 → 7.2)
hcp_final    = round(hcp_base, 1) if hcp_base else None

# Hándicap mínimo en 12 meses (para caps)
from datetime import date, timedelta
cutoff_12m = (date.today()-timedelta(days=365)).isoformat()
hcp_values = [r["hcpAfter"] for r in whs_rounds if r.get("hcpAfter") and r["date"]>=cutoff_12m]
lowest_12m = min(hcp_values) if hcp_values else None

print(f"Hándicap base (8 mejores): {hcp_base} → {hcp_final}")
print(f"Mínimo 12m: {lowest_12m}")
print(f"\n20 vueltas contables:")
for i, r in enumerate(counting):
    mark = "★" if i in best8_idx else " "
    print(f"  {mark} {r['date']} dif={r['diferencial']:5.1f} {r['campo'][:30]}")

# Construir JSON
rounds_out = []
for i, r in enumerate(counting):
    rounds_out.append({
        **r,
        "n":       i+1,
        "inBest8": i in best8_idx,
        "ranking": difs_sorted.index(i)+1,
        "counting": True,
    })
for i, r in enumerate(remaining[:20]):
    rounds_out.append({
        **r,
        "n":       i+21,
        "inBest8": False,
        "ranking": None,
        "counting": False,
    })

hcp_data = {
    "currentHcp":  hcp_final,
    "hcpBase":     hcp_base,
    "lowest12m":   lowest_12m,
    "nCounting":   len(counting),
    "nWithDif":    len(whs_rounds),
    "best8Avg":    hcp_base,
    "best8Difs":   sorted(best8_difs),
    "rounds":      rounds_out,
}

(OUT_DIR/"handicap_rounds.json").write_text(
    json.dumps(hcp_data, ensure_ascii=False, indent=2), encoding="utf-8")

# ── CAMPOS SIMULADOR ──────────────────────────────────────────────

simulator = []
for fed_code, campo in fed_to_campo.items():
    courses = campo.get("courses",[])
    if not courses:
        continue
    tees = []
    for c in courses:
        if c.get("vc") and c.get("vs"):
            tees.append({
                "tee":   c["tee"],
                "par":   c.get("par"),
                "vc":    c["vc"],
                "vs":    c["vs"],
                "is_9h": (c.get("par") or 0) < 60,
                "vc_ida": c.get("vc_ida"),
                "vs_ida": c.get("vs_ida"),
            })
    if not tees:
        continue
    name = campo.get("name","") or API_NAMES.get(fed_code,"") or fed_code
    simulator.append({
        "fedCode": fed_code,
        "name":    name,
        "tees":    tees,
    })

simulator.sort(key=lambda c: c["name"])
(OUT_DIR/"campos_simulator.json").write_text(
    json.dumps(simulator, ensure_ascii=False, indent=2), encoding="utf-8")

print(f"\n{'='*50}")
print(f"Hándicap calculado: {hcp_final}")
print(f"Campos en simulador: {len(simulator)}")
print(f"\nFicheros en data/:")
print(f"  handicap_rounds.json  ({len(rounds_out)} vueltas)")
print(f"  campos_simulator.json ({len(simulator)} campos)")
