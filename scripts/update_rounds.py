"""
update_rounds.py
================
Regenera data/rounds.json a partir de:
  - arccos_data/rounds_index.json  (vueltas de Arccos)
  - las vueltas históricas de Excel que ya estén en data/rounds.json

No necesita token. Ejecutar después de arccos_extractor.py.

Ejecutar desde la carpeta Python:
    python update_rounds.py
"""

import json
import os

ROUNDS_INDEX = "./arccos_data/rounds_index.json"
OUTPUT       = "./data/rounds.json"


def main():
    if not os.path.exists(ROUNDS_INDEX):
        print(f"No se encuentra {ROUNDS_INDEX}")
        print("Ejecuta primero arccos_extractor.py")
        return

    os.makedirs('./data', exist_ok=True)

    # ── 1. Cargar vueltas legacy (Excel) del rounds.json existente ──
    legacy = []
    if os.path.exists(OUTPUT):
        with open(OUTPUT, encoding='utf-8') as f:
            existing = json.load(f)
        legacy = [r for r in existing if r.get('src') == 'xls']
        arccos_prev = len(existing) - len(legacy)
        print(f"Existente: {len(existing)} vueltas ({arccos_prev} Arccos + {len(legacy)} Excel)")
    else:
        print("No existe rounds.json previo — solo se incluirán vueltas de Arccos")

    # ── 2. Cargar rounds_index.json (Arccos) ────────────────────────
    with open(ROUNDS_INDEX, encoding='utf-8') as f:
        index = json.load(f)
    print(f"rounds_index.json: {len(index)} vueltas Arccos")

    # ── 3. Convertir al formato compacto del dashboard ──────────────
    arccos = []
    for r in index:
        date_str = (r.get('startTime') or '')[:10]
        if not date_str:
            continue
        parts = date_str.split('-')
        arccos.append({
            'id':   r['roundId'],
            'cid':  r.get('courseId'),
            'course': r.get('courseName', ''),
            'date': date_str,
            'y':    int(parts[0]),
            'm':    int(parts[1]),
            'holes': r.get('noOfHoles', 18),
            'shots': r.get('noOfShots', 0),
            'ou':   r.get('overUnder'),
            'putts': r.get('totalPutts'),
            'gir':  r.get('gir'),
            'girT': r.get('girTotal'),
            'fwH':  r.get('fairwayHit'),
            'fwR':  r.get('fairwayRight'),
            'fwL':  r.get('fairwayLeft'),
            'fwT':  r.get('fairwayTotal'),
        })

    # ── 4. Combinar y ordenar ───────────────────────────────────────
    all_rounds = arccos + legacy
    all_rounds.sort(key=lambda x: x.get('date', ''), reverse=True)

    # ── 5. Guardar ──────────────────────────────────────────────────
    with open(OUTPUT, 'w', encoding='utf-8') as f:
        json.dump(all_rounds, f, separators=(',', ':'), ensure_ascii=False)

    size_kb = os.path.getsize(OUTPUT) // 1024
    print(f"\nGuardado en {OUTPUT} ({size_kb}KB)")
    print(f"  {len(arccos)} Arccos + {len(legacy)} Excel = {len(all_rounds)} total")
    print("Listo. Sube data/rounds.json a GitHub para actualizar el dashboard.")


if __name__ == '__main__':
    main()
