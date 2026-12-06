"""
enrich_unified.py
Corrige diferenciales extremos y enriquece rounds_unified.json:
- Detecta vueltas de 9 hoyos y ajusta Vc/Vs
- Añade flag is_9holes
- Anula diferenciales irrecuperables
- Añade campos auxiliares para el dashboard
"""

import json
from pathlib import Path

DATA_DIR = Path("rfeg_data")

with open(DATA_DIR / "rounds_unified.json", encoding="utf-8") as f:
    rounds = json.load(f)

with open(DATA_DIR / "campos_fedcode_map.json", encoding="utf-8") as f:
    campos_map = json.load(f)

fed_to_campo = {c["fedCode"]: c for c in campos_map if c.get("fedCode")}

# ── HELPERS ───────────────────────────────────────────────────────────────────

def get_vc_vs_for_holes(club_id, tee_color, n_holes):
    """Obtiene Vc/Vs correctos según número de hoyos jugados."""
    campo = fed_to_campo.get(club_id)
    if not campo:
        return None, None

    courses = campo.get("courses", [])
    if not courses:
        return None, None

    tee_map = {
        "YELLOW": ["AMARILLAS","AMARILLA"],
        "WHITE":  ["BLANCAS","BLANCA"],
        "RED":    ["ROJAS","ROJA"],
        "BLUE":   ["AZULES","AZUL"],
        "BLACK":  ["NEGRAS","NEGRA"],
        "GREEN":  ["VERDES","VERDE"],
        "ORANGE": ["NARANJAS","NARANJA"],
    }
    candidates = tee_map.get(tee_color, [tee_color])

    # Encontrar la barra correcta
    matched = None
    for course in courses:
        tee = course.get("tee","").upper()
        if any(c in tee for c in candidates):
            matched = course
            break
    if not matched:
        if len(courses) == 1:
            matched = courses[0]
        else:
            for course in courses:
                if "AMARILL" in course.get("tee","").upper():
                    matched = course
                    break

    if not matched:
        return None, None

    vc = matched.get("vc")
    vs = matched.get("vs")
    vc_ida = matched.get("vc_ida")
    vs_ida = matched.get("vs_ida")

    if n_holes == 9:
        # Vuelta de 9 hoyos: usar Vc/Vs de ida si disponible
        if vc_ida and vs_ida:
            return vc_ida, vs_ida
        elif vc and vs:
            # Aproximar mitad del recorrido
            return round(vc / 2, 1), vs  # Vs no cambia por ser porcentaje
    else:
        # 18 hoyos: si el campo solo tiene Vc de 9 hoyos, doblar
        if vc and vc < 55:  # Vc < 55 → campo de 9 hoyos
            return round(vc * 2, 1), vs
        return vc, vs

    return vc, vs

def calc_diferencial(gross, vc, vs, n_holes=18):
    """Calcula diferencial WHS."""
    if not vc or not vs or not gross:
        return None
    if n_holes == 9:
        # Para 9 hoyos: ajuste de escala
        dif = (gross - vc) * 113 / vs
    else:
        dif = (gross - vc) * 113 / vs
    return round(dif, 1)

def detect_holes(r):
    """Detecta si una vuelta es de 9 o 18 hoyos."""
    summary = r.get("summary", {})
    par9  = summary.get("parTotalAtHole9", 0) or 0
    par18 = summary.get("parTotalAtHole18", 0) or 0
    gross = r.get("gross") or 0
    holes = r.get("holes", [])

    # Si parTotalAtHole18 = 0 pero parTotalAtHole9 > 0 → 9 hoyos
    if par9 > 0 and par18 == 0:
        return 9
    # Si el gross es imposible para 18 hoyos (< 40)
    if 0 < gross < 40:
        return 9
    # Si solo hay 9 hoyos en el detalle
    if len(holes) == 9:
        return 9
    return 18

# ── PROCESAR ──────────────────────────────────────────────────────────────────

corregidos = 0
anulados   = 0
enriquecidos = 0

for r in rounds:
    if not r.get("official"):
        continue

    club_id = r.get("clubId","")
    tee     = r.get("teeColorType") or r.get("tee","YELLOW")
    gross   = r.get("gross")
    n_holes = detect_holes(r)

    # Marcar si es vuelta de 9 hoyos
    r["is_9holes"] = (n_holes == 9)

    # Recalcular Vc/Vs con número de hoyos correcto
    vc, vs = get_vc_vs_for_holes(club_id, tee, n_holes)

    # Calcular diferencial corregido
    if vc and vs and gross:
        nuevo_dif = calc_diferencial(gross, vc, vs, n_holes)
        viejo_dif = r.get("diferencial")

        # Aplicar solo si está en rango razonable
        if nuevo_dif is not None and -3 <= nuevo_dif <= 35:
            if viejo_dif != nuevo_dif:
                corregidos += 1
            r["vc"]          = vc
            r["vs"]          = vs
            r["diferencial"] = nuevo_dif
            r["n_holes"]     = n_holes
        else:
            # Diferencial irrecuperable → anular
            r["diferencial"]      = None
            r["diferencial_raw"]  = nuevo_dif
            r["diferencial_error"]= "fuera_de_rango"
            anulados += 1
    elif r.get("diferencial") is not None:
        # Verificar el existente
        dif = r["diferencial"]
        if dif < -3 or dif > 35:
            r["diferencial_raw"]  = dif
            r["diferencial"]      = None
            r["diferencial_error"]= "fuera_de_rango"
            anulados += 1

    r["n_holes"] = n_holes

    # Enriquecer con campos auxiliares para el dashboard
    summary = r.get("summary", {})
    r["birdies"]      = summary.get("birdies", 0)
    r["pars"]         = summary.get("par", 0)
    r["bogeys"]       = summary.get("bogeys", 0)
    r["doubleBogeys"] = summary.get("doubleBogeys", 0)
    r["triplePlus"]   = summary.get("tripleBogeys", 0)

    enriquecidos += 1

# ── ESTADÍSTICAS ──────────────────────────────────────────────────────────────

oficiales = [r for r in rounds if r.get("official")]
con_dif   = [r for r in oficiales if r.get("diferencial") is not None]
nine_hole = [r for r in oficiales if r.get("is_9holes")]

print(f"Vueltas procesadas: {enriquecidos}")
print(f"Diferenciales corregidos: {corregidos}")
print(f"Diferenciales anulados:   {anulados}")
print(f"Vueltas de 9 hoyos:       {len(nine_hole)}")
print(f"\nDiferenciales válidos: {len(con_dif)} / {len(oficiales)}")

if con_dif:
    difs = [r["diferencial"] for r in con_dif]
    print(f"Media diferencial: {sum(difs)/len(difs):.1f}")
    print(f"Min: {min(difs):.1f} | Max: {max(difs):.1f}")

# Verificar extremos restantes
extremos = [r for r in con_dif if r["diferencial"] < 0 or r["diferencial"] > 25]
if extremos:
    print(f"\nExtremos restantes ({len(extremos)}):")
    for r in sorted(extremos, key=lambda x: abs(x["diferencial"]), reverse=True)[:5]:
        print(f"  {r['date']} {r.get('event','')[:35]:35s} dif={r['diferencial']} gross={r.get('gross')} vc={r.get('vc')} vs={r.get('vs')} 9h={r.get('is_9holes')}")

# ── GUARDAR ───────────────────────────────────────────────────────────────────

out = DATA_DIR / "rounds_unified.json"
out.write_text(json.dumps(rounds, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n-> {out}  ({len(rounds)} vueltas)")
