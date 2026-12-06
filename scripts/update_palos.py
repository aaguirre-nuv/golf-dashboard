"""
update_palos.py
===============
Lee todos los rounds_detail/*.json y genera data/palos.json
con las Smart Distances por palo.

Ejecutar desde la carpeta Python:
    uv run python update_palos.py
"""

import json
import os
from collections import defaultdict

DETAIL_DIR = "./arccos_data/rounds_detail"
CLUBS_FILE = "./arccos_data/clubs.json"
OUTPUT     = "./data/palos.json"

# ── MAPEO DE TIPOS ────────────────────────────────────────────────
# Arccos clubType → nombre display
# NOTA: los hierros van del 5 al 11, donde 11 = PW (no 9-Hierro)
CLUB_TYPE_NAME = {
    1:  "Driver",
    2:  "3M",       # 3-Madera
    3:  "5M",       # 5-Madera
    35: "3H",       # 3-Híbrido
    47: "50°",      # MG4 50° (Arccos lo marca como type 47)
    5:  "4i",       # 4-Hierro (palo antiguo, no en set actual)
    6:  "5i",
    7:  "6i",
    8:  "7i",
    9:  "8i",
    10: "9i",
    11: "PW",       # Pitching Wedge (type 11, no 9-Hierro)
    42: "PW",       # también PW en algunos sets
    43: "AW",       # Approach/Gap Wedge
    52: "55°",      # MG4 55°
    44: "55°",      # TaylorMade 55° antiguo (combinar con 52)
    56: "55°",      # TaylorMade 56° antiguo (combinar con 52)
    45: "60°",
    12: "Putter",   # siempre excluido de distancias
}

# Tipos que se fusionan bajo un mismo nombre canónico
# key = tipo canónico, value = lista de tipos a absorber
MERGE_INTO = {
    52: [52, 44, 56],   # todos los 55° bajo type 52
    11: [11, 42],       # todos los PW bajo type 11
}

# Construir mapa inverso: type → tipo canónico
CANONICAL_TYPE = {}
for canon, types in MERGE_INTO.items():
    for t in types:
        CANONICAL_TYPE[t] = canon

# Orden lógico de presentación
DISPLAY_ORDER = {
    "Driver":1, "3M":2, "5M":3, "3H":4,
    "5i":5, "6i":6, "7i":7, "8i":8, "9i":9, "PW":10,
    "AW":11, "50°":12, "55°":13, "60°":14,
    "4i":15,  # viejo, al final
}


def smart_distance(distances):
    """Media del 70% central (elimina 15% inferior y 15% superior)."""
    if not distances:
        return None
    s = sorted(distances)
    n = len(s)
    if n < 5:
        return round(sum(s) / n, 1)
    cut = max(1, int(n * 0.15))
    trimmed = s[cut: n - cut]
    if not trimmed:
        return round(sum(s) / n, 1)
    return round(sum(trimmed) / len(trimmed), 1)


def main():
    if not os.path.exists(DETAIL_DIR):
        print(f"No se encuentra {DETAIL_DIR}")
        return
    if not os.path.exists(CLUBS_FILE):
        print(f"No se encuentra {CLUBS_FILE}")
        return

    os.makedirs('./data', exist_ok=True)

    # Cargar info de palos
    with open(CLUBS_FILE, encoding='utf-8') as f:
        clubs_raw = json.load(f)
    clubs_by_id = clubs_raw.get('clubs_by_id', {})

    # Construir info por club_id
    club_info = {}
    for cid, c in clubs_by_id.items():
        raw_type = c.get('clubType')
        canon_type = CANONICAL_TYPE.get(raw_type, raw_type)
        name = CLUB_TYPE_NAME.get(canon_type, f'T{canon_type}')
        club_info[str(cid)] = {
            'clubId':    str(cid),
            'rawType':   raw_type,
            'type':      canon_type,
            'name':      name,
            'make':      c.get('make', ''),
            'model':     c.get('model', ''),
            'startDate': (c.get('startDate') or '')[:10],
            'endDate':   (c.get('endDate') or '')[:10] or None,
            'active':    not bool(c.get('endDate')),
            'order':     DISPLAY_ORDER.get(name, 99),
        }

    # ── RECOPILAR SHOTS ──────────────────────────────────────────
    # Agrupar por (canon_type, make+model) para fusionar palos del mismo tipo
    # Key: (canon_type, display_make_model)
    shots_by_key = defaultdict(list)
    meta_by_key  = {}   # guardamos la info del palo más reciente para cada key

    files = sorted(f for f in os.listdir(DETAIL_DIR) if f.endswith('.json'))
    print(f"Leyendo {len(files)} vueltas...")

    total = 0
    valid = 0

    for fname in files:
        try:
            with open(os.path.join(DETAIL_DIR, fname), encoding='utf-8') as f:
                rdata = json.load(f)
        except Exception:
            continue

        round_date = (rdata.get('startTime') or '')[:10]
        if not round_date:
            continue

        for hole in rdata.get('holes', []):
            if not hole:
                continue
            for shot in hole.get('shots', []):
                total += 1
                if shot.get('shouldIgnore') == 'T':
                    continue
                dist = shot.get('distance')
                if not dist or dist < 60:
                    continue
                raw_type = shot.get('clubType')
                if raw_type == 12:      # Putter siempre excluido
                    continue
                club_id = str(shot.get('clubId', ''))
                if not club_id or club_id == 'None':
                    continue

                info = club_info.get(club_id)
                if not info:
                    continue

                canon_type = info['type']
                key = (canon_type, info['make'], info['model'])

                shots_by_key[key].append((round(dist, 1), round_date))

                # Guardar meta del palo más reciente (mayor startDate)
                if key not in meta_by_key or info['startDate'] > meta_by_key[key]['startDate']:
                    meta_by_key[key] = info

                valid += 1

    print(f"   Total shots: {total}")
    print(f"   Shots válidos (≥60m): {valid}")
    print(f"   Grupos de palo: {len(shots_by_key)}")

    # ── CONSTRUIR OUTPUT ─────────────────────────────────────────
    result = {}
    for key, shots in shots_by_key.items():
        info = meta_by_key[key]
        shots_sorted = sorted(shots, key=lambda x: x[1])
        distances    = [s[0] for s in shots_sorted]

        canon_type, make, model = key
        result_key = f"{canon_type}_{make}_{model}".replace(' ', '_')

        result[result_key] = {
            'clubKey':   result_key,
            'type':      canon_type,
            'name':      info['name'],
            'make':      make,
            'model':     model,
            'startDate': info['startDate'],
            'endDate':   info['endDate'],
            'active':    info['active'],
            'order':     DISPLAY_ORDER.get(info['name'], 99),
            'nShots':    len(shots_sorted),
            'smartAll':  smart_distance(distances),
            'shots':     [[s[0], s[1]] for s in shots_sorted],
        }

    # Ordenar por orden lógico
    result_sorted = dict(sorted(result.items(), key=lambda x: (
        x[1].get('order', 99),
        '' if x[1]['active'] else '1',   # activos primero
        x[1].get('startDate', '')
    )))

    with open(OUTPUT, 'w', encoding='utf-8') as f:
        json.dump(result_sorted, f, separators=(',', ':'), ensure_ascii=False)

    size_kb = os.path.getsize(OUTPUT) // 1024
    print(f"\nGuardado en {OUTPUT} ({size_kb}KB)")

    # ── RESUMEN ──────────────────────────────────────────────────
    print("\nResumen Smart Distance:")
    print(f"  {'Palo':<6} {'Make+Model':<22} {'Smart':>6} {'Golpes':>7}  Estado")
    print("  " + "-"*55)
    for key, d in result_sorted.items():
        estado = "activo" if d['active'] else f"hasta {d['endDate']}"
        print(f"  {d['name']:<6} {(d['make']+' '+d['model']):<22} {d['smartAll']:>5.0f}m {d['nShots']:>7}  {estado}")


if __name__ == '__main__':
    main()
