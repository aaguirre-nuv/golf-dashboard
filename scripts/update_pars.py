"""
update_pars.py
Descarga el par por hoyo desde el endpoint de analíticas de Arccos
y actualiza el dashboard HTML.
Lee credenciales de secrets.json.
"""

import requests, json, os, time
from pathlib import Path

# ── SECRETS ───────────────────────────────────────────────────────
secrets = json.loads(Path("secrets.json").read_text(encoding="utf-8"))
TOKEN   = secrets["arccos"]["token"]
USER_ID = secrets["arccos"]["user_id"]

BASE       = "https://api.arccosgolf.com"
DETAIL_DIR = "./arccos_data/rounds_detail"
PARS_FILE  = "./arccos_data/hole_pars.json"
DASHBOARD  = "./golf_dashboard.html"

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/json",
    "Content-Type": "application/json;charset=utf-8",
    "Origin": "https://dashboard.arccosgolf.com",
    "Referer": "https://dashboard.arccosgolf.com/",
}

session = requests.Session()
session.headers.update(HEADERS)

def fetch_hole_pars(round_id):
    endpoints = [
        (f"{BASE}/sga/getDashboardAnalysis/{USER_ID}", {"goalHcp": -6, "roundId": round_id}),
        (f"{BASE}/sga/getDashboardAnalysis/{USER_ID}", {"goalHcp": 0,  "roundId": round_id}),
    ]
    for url, params in endpoints:
        try:
            r = session.get(url, params=params, timeout=15)
            if r.status_code == 401:
                print("ERROR 401: Token expirado. Actualiza arccos.token en secrets.json")
                exit(1)
            if r.status_code == 429:
                time.sleep(15); continue
            if not r.ok: continue
            data = r.json()
            hole_scores = (data.get("overall", {}).get("holeScores")
                        or data.get("holeScores") or [])
            if hole_scores:
                return {h["holeId"]: h["par"] for h in hole_scores if "par" in h}
        except Exception:
            continue
    return None

def update_dashboard(all_pars):
    if not os.path.exists(DASHBOARD):
        print(f"No se encuentra {DASHBOARD}"); return
    print("Actualizando dashboard con pars reales...")
    with open(DASHBOARD, encoding="utf-8") as f:
        lines = f.readlines()
    holes_line_idx = None
    for i, line in enumerate(lines):
        if line.strip().startswith("const HOLES_DATA ="):
            holes_line_idx = i; break
    if holes_line_idx is None:
        print("No se encuentra HOLES_DATA. Ejecuta primero update_holes.py"); return
    line  = lines[holes_line_idx]
    start = line.index("{")
    end   = line.rindex("}") + 1
    try:
        holes_data = json.loads(line[start:end])
    except Exception as e:
        print(f"Error parseando HOLES_DATA: {e}"); return
    updated = 0
    for rid_str, holes in holes_data.items():
        pars = all_pars.get(rid_str, {})
        if not pars: continue
        for hole in holes:
            hole_id = hole.get("h")
            if hole_id is None: continue
            par = pars.get(str(hole_id)) or pars.get(hole_id)
            if par:
                hole["par"] = par
                updated += 1
    new_json = json.dumps(holes_data, separators=(",", ":"))
    lines[holes_line_idx] = f"const HOLES_DATA = {new_json}; // {len(holes_data)} vueltas\n"
    with open(DASHBOARD, "w", encoding="utf-8") as f:
        f.writelines(lines)
    print(f"  {updated} hoyos actualizados. Recarga el dashboard.")

if __name__ == "__main__":
    print("=" * 60)
    print("  ARCCOS — Actualizar pars por hoyo")
    print("=" * 60)

    if TOKEN == "PEGA_AQUI_EL_BEARER_TOKEN":
        print("ERROR: Actualiza arccos.token en secrets.json")
        exit(1)

    if not os.path.exists(DETAIL_DIR):
        print(f"No se encuentra {DETAIL_DIR}"); exit(1)

    all_pars = {}
    if os.path.exists(PARS_FILE):
        with open(PARS_FILE, encoding="utf-8") as f:
            all_pars = json.load(f)
        print(f"Checkpoint: {len(all_pars)} vueltas ya tienen pars")

    files     = [f for f in os.listdir(DETAIL_DIR) if f.endswith(".json")]
    round_ids = []
    for fname in files:
        try: round_ids.append(int(fname.replace(".json", "")))
        except ValueError: pass

    pending = [rid for rid in round_ids if str(rid) not in all_pars]
    print(f"Pendientes: {len(pending)}/{len(round_ids)}")

    errors = 0
    for i, rid in enumerate(pending):
        pars = fetch_hole_pars(rid)
        if pars:
            all_pars[str(rid)] = pars
        else:
            errors += 1
        if (i+1) % 50 == 0 or i+1 == len(pending):
            print(f"  [{i+1}/{len(pending)}] {len(all_pars)} con pars, {errors} sin datos")
            with open(PARS_FILE, "w", encoding="utf-8") as f:
                json.dump(all_pars, f, separators=(",", ":"))
        time.sleep(0.35)

    with open(PARS_FILE, "w", encoding="utf-8") as f:
        json.dump(all_pars, f, separators=(",", ":"))
    print(f"Pars guardados en {PARS_FILE}")
    update_dashboard(all_pars)
