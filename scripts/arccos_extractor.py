"""
arccos_extractor.py
Descarga vueltas y palos de Arccos Golf.
Lee credenciales de secrets.json — solo actualiza el token ahí cuando caduque.

Output (carpeta ./arccos_data/):
  clubs.json            — catálogo de palos
  rounds_index.json     — lista de todas las vueltas
  rounds_detail/<id>.json — detalle golpe a golpe
  .checkpoint.json      — control de ejecución
"""

import requests, json, time, os
from datetime import datetime, timezone
from pathlib import Path

# ── SECRETS ───────────────────────────────────────────────────────
secrets = json.loads(Path("secrets.json").read_text(encoding="utf-8"))
TOKEN   = secrets["arccos"]["token"]
USER_ID = secrets["arccos"]["user_id"]
BAG_ID  = secrets["arccos"]["bag_id"]

BASE       = "https://api.arccosgolf.com"
OUT_DIR    = "./arccos_data"
DETAIL_DIR = os.path.join(OUT_DIR, "rounds_detail")
CHECKPOINT = os.path.join(OUT_DIR, ".checkpoint.json")

os.makedirs(DETAIL_DIR, exist_ok=True)

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/json",
    "Content-Type": "application/json;charset=utf-8",
    "Origin": "https://dashboard.arccosgolf.com",
    "Referer": "https://dashboard.arccosgolf.com/",
}

session = requests.Session()
session.headers.update(HEADERS)

# ── UTILIDADES ────────────────────────────────────────────────────

def get(path, params=None):
    url = f"{BASE}{path}"
    for attempt in range(3):
        try:
            r = session.get(url, params=params, timeout=15)
            if r.status_code == 401:
                print("\nERROR 401: Token expirado.")
                print("  Ve a DevTools > Network > copia el Authorization Bearer")
                print("  y pégalo en secrets.json > arccos > token")
                exit(1)
            if r.status_code == 429:
                wait = int(r.headers.get("Retry-After", 15))
                print(f"   Rate limit, esperando {wait}s...")
                time.sleep(wait); continue
            if r.status_code == 404:
                print(f"   404: {url}"); return None
            if not r.ok:
                print(f"   HTTP {r.status_code}: {url}"); return None
            return r.json()
        except requests.RequestException as e:
            if attempt < 2:
                time.sleep(3)
            else:
                print(f"   Fallo tras 3 intentos: {e}"); return None

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_json(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return None

def load_checkpoint():
    cp = load_json(CHECKPOINT)
    if cp:
        print(f"Checkpoint: {cp.get('last_run','?')} | {cp.get('rounds_downloaded',0)} vueltas")
    return cp or {}

def save_checkpoint(data):
    data["last_run"] = datetime.now(timezone.utc).isoformat()
    save_json(CHECKPOINT, data)

# ── PASO 1: PALOS ─────────────────────────────────────────────────

def fetch_clubs():
    clubs_file = os.path.join(OUT_DIR, "clubs.json")
    if os.path.exists(clubs_file):
        print("Catalogo de palos: usando cache.")
        return load_json(clubs_file)
    print("Descargando catalogo de palos...")
    data = get(f"/users/{USER_ID}/bags/{BAG_ID}")
    if not data:
        print("  No se pudo descargar."); return {}
    lookup = {}
    for club in data.get("clubs", []):
        lookup[str(club["clubId"])] = {
            "clubId":    club["clubId"],
            "clubType":  club["clubType"],
            "make":      club.get("clubMakeOther") or f"Make#{club.get('clubMakeId')}",
            "model":     club.get("clubModelOther") or f"Model#{club.get('clubModelId')}",
            "startDate": club.get("startDate"),
            "endDate":   club.get("endDate"),
        }
    result = {"bag_id": BAG_ID, "clubs_by_id": lookup, "raw": data}
    save_json(clubs_file, result)
    print(f"  {len(lookup)} palos guardados.")
    return result

# ── PASO 2: ÍNDICE DE VUELTAS ─────────────────────────────────────

def fetch_rounds_index(since_date=None):
    print("Descargando indice de vueltas...")
    if since_date:
        print(f"  Solo vueltas nuevas desde {since_date[:10]}")
    data = get(f"/users/{USER_ID}/rounds", params={"limit": 1000, "roundType": "flagship"})
    if not data:
        print("  No se pudo obtener el indice."); return []
    all_raw = data if isinstance(data, list) else data.get("rounds", [])
    print(f"  {len(all_raw)} vueltas en la API")
    if since_date:
        all_raw = [r for r in all_raw
                   if (r.get("startTime") or r.get("date") or "") > since_date]
        print(f"  {len(all_raw)} vueltas nuevas")
    return all_raw

# ── PASO 3: DETALLE DE VUELTAS ────────────────────────────────────

def fetch_round_detail(round_id):
    detail_file = os.path.join(DETAIL_DIR, f"{round_id}.json")
    if os.path.exists(detail_file):
        return True, "cached"
    data = get(f"/users/{USER_ID}/rounds/{round_id}")
    if not data:
        return False, "error"
    save_json(detail_file, data)
    return True, "downloaded"

def fetch_all_details(rounds):
    total = len(rounds)
    print(f"Descargando detalle de {total} vueltas...")
    downloaded = cached = 0
    errors = []
    for i, r in enumerate(rounds):
        round_id = r.get("roundId") or r.get("round_id") or r.get("id")
        if not round_id: continue
        ok, status = fetch_round_detail(round_id)
        if ok:
            if status == "downloaded":
                downloaded += 1
                date = (r.get("startTime") or "")[:10]
                print(f"  [{i+1}/{total}] {date}  {r.get('courseName','')}  ({round_id})")
                time.sleep(0.4)
            else:
                cached += 1
        else:
            errors.append(round_id)
    print(f"\n  Nuevas: {downloaded} | Cache: {cached} | Errores: {len(errors)}")
    return downloaded, errors

# ── PASO 4: ÍNDICE CONSOLIDADO ────────────────────────────────────

def build_rounds_index():
    print("Construyendo indice consolidado...")
    index = []
    for fname in sorted(os.listdir(DETAIL_DIR)):
        if not fname.endswith(".json"): continue
        data = load_json(os.path.join(DETAIL_DIR, fname))
        if not data: continue
        holes       = [h for h in (data.get("holes") or []) if h]
        total_shots = sum(h.get("noOfShots", 0) for h in holes)
        total_putts = sum(h.get("putts", 0) for h in holes)
        girs        = sum(1 for h in holes if h.get("isGir") == "T")
        fw_hit      = sum(1 for h in holes if h.get("isFairWay") == "T")
        fw_right    = sum(1 for h in holes if h.get("isFairWayRight") == "T")
        fw_left     = sum(1 for h in holes if h.get("isFairWayLeft") == "T")
        index.append({
            "roundId":    data.get("roundId"),
            "courseId":   data.get("courseId"),
            "courseName": data.get("courseName"),
            "startTime":  data.get("startTime"),
            "noOfHoles":  data.get("noOfHoles"),
            "noOfShots":  total_shots,
            "overUnder":  data.get("overUnder"),
            "teeId":      data.get("teeId"),
            "totalPutts": total_putts,
            "gir":        girs,
            "girTotal":   len(holes),
            "fairwayHit": fw_hit,
            "fairwayRight": fw_right,
            "fairwayLeft":  fw_left,
            "fairwayTotal": fw_hit + fw_right + fw_left,
        })
    index.sort(key=lambda x: x.get("startTime") or "", reverse=True)
    save_json(os.path.join(OUT_DIR, "rounds_index.json"), index)
    print(f"  {len(index)} vueltas en rounds_index.json")
    return index

# ── MAIN ──────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("  ARCCOS GOLF — Extractor de datos")
    print("=" * 60)

    if TOKEN == "PEGA_AQUI_EL_BEARER_TOKEN":
        print("ERROR: Actualiza arccos.token en secrets.json")
        exit(1)

    checkpoint = load_checkpoint()
    since_date = checkpoint.get("last_round_date")

    fetch_clubs()
    new_rounds = fetch_rounds_index(since_date=since_date)

    if not new_rounds:
        print("No hay vueltas nuevas desde la ultima ejecucion.")
    else:
        downloaded, errors = fetch_all_details(new_rounds)
        latest = max((r.get("startTime") or "" for r in new_rounds), default=None)
        checkpoint["rounds_downloaded"] = checkpoint.get("rounds_downloaded", 0) + downloaded
        if latest: checkpoint["last_round_date"] = latest
        checkpoint["last_errors"] = errors
        save_checkpoint(checkpoint)

    index = build_rounds_index()

    print("=" * 60)
    print(f"  Completado — {len(index)} vueltas en total")
    print(f"  Datos en: {os.path.abspath(OUT_DIR)}")
    print("=" * 60)
