"""
update_holes.py
===============
Lee los ficheros de detalle de vueltas y genera data/holes.json
con el resumen hoyo a hoyo (+ pars desde hole_pars.json si existe).

Ejecutar desde la carpeta Python:
    uv run python update_holes.py
"""

import json
import os

DETAIL_DIR = "./arccos_data/rounds_detail"
PARS_FILE  = "./arccos_data/hole_pars.json"
OUTPUT     = "./data/holes.json"


def get_par_from_approach(hole):
    approach = hole.get('approachShotId')
    if approach == 1:   return 3
    elif approach == 2: return 4
    elif approach and approach >= 3: return 5
    return None


def main():
    if not os.path.exists(DETAIL_DIR):
        print(f"No se encuentra {DETAIL_DIR}")
        return

    os.makedirs('./data', exist_ok=True)

    # Cargar pars reales si existen
    hole_pars = {}
    if os.path.exists(PARS_FILE):
        with open(PARS_FILE, encoding='utf-8') as f:
            hole_pars = json.load(f)
        print(f"Pars cargados: {len(hole_pars)} vueltas")
    else:
        print("Nota: sin hole_pars.json - usando estimacion de par")

    print("Leyendo ficheros de detalle...")
    holes_data = {}
    files = [f for f in os.listdir(DETAIL_DIR) if f.endswith('.json')]
    print(f"   {len(files)} ficheros encontrados")

    par_real = 0
    par_est  = 0

    for fname in files:
        try:
            round_id = int(fname.replace('.json', ''))
        except ValueError:
            continue
        try:
            with open(os.path.join(DETAIL_DIR, fname), encoding='utf-8') as f:
                data = json.load(f)

            holes_raw = data.get('holes', [])
            summary   = []
            pars_r    = hole_pars.get(str(round_id), {})

            for h in holes_raw:
                if not h:
                    continue
                hole_id = h.get('holeId')
                # Par: real > estimado
                par = pars_r.get(str(hole_id)) if hole_id and pars_r else None
                if par:
                    par_real += 1
                else:
                    par = get_par_from_approach(h)
                    par_est += 1

                summary.append({
                    'h':   hole_id,
                    's':   h.get('noOfShots', 0),
                    'p':   h.get('putts', 0),
                    'gir': 1 if h.get('isGir') == 'T' else 0,
                    'fw':  1 if h.get('isFairWay') == 'T'
                           else (2 if h.get('isFairWayRight') == 'T'
                           else (3 if h.get('isFairWayLeft') == 'T' else 0)),
                    'par': par,
                })

            if summary:
                holes_data[round_id] = summary

        except Exception:
            pass

    print(f"   OK - {len(holes_data)} vueltas")
    print(f"   Pars reales: {par_real} | Estimados: {par_est}")

    with open(OUTPUT, 'w', encoding='utf-8') as f:
        json.dump(holes_data, f, separators=(',', ':'))

    size_kb = os.path.getsize(OUTPUT) // 1024
    print(f"\nGuardado en {OUTPUT} ({size_kb}KB)")
    print("Listo. Sube la carpeta data/ a GitHub para actualizar el dashboard.")


if __name__ == '__main__':
    main()
