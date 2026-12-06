"""
rfeg_games_detail.py
Descarga el detalle (scorecard hoyo a hoyo) de todas las vueltas oficiales.
Lee credenciales de secrets.json.
"""

import requests, json, time
from pathlib import Path

# ── SECRETS ───────────────────────────────────────────────────────
secrets      = json.loads(Path("secrets.json").read_text(encoding="utf-8"))
JWT          = secrets["rfeg"]["jwt"]
JWT_REFRESH  = secrets["rfeg"]["jwt_refresh"]
FEDERATED_ID = secrets["rfeg"]["federated_id"]

DATA_DIR = Path("rfeg_data")

HEADERS = {
    "Accept":          "application/json, text/plain, */*",
    "Accept-Language": "es",
    "Origin":          "https://app.rfegolf.es",
    "Referer":         "https://app.rfegolf.es/",
    "Cookie":          f"JWT={JWT}; JWT_REFRESH_TOKEN={JWT_REFRESH}",
    "User-Agent":      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}
BASE = "https://api.rfegolf.es"

def get(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    if r.status_code == 401:
        raise SystemExit("ERROR 401: Token caducado. Actualiza rfeg.jwt en secrets.json")
    if not r.ok:
        raise Exception(f"HTTP {r.status_code} | {url}")
    return r.json()

def download_all_details():
    input_file = DATA_DIR / "vueltas_oficiales.json"
    if not input_file.exists():
        raise SystemExit("No encuentro vueltas_oficiales.json. Ejecuta rfeg_download.py primero.")

    games = json.loads(input_file.read_text(encoding="utf-8"))
    total = len(games)
    print(f"Vueltas a descargar: {total}")

    checkpoint_file = DATA_DIR / "vueltas_detalle.json"
    if checkpoint_file.exists():
        already = {g["gameId"]: g for g in json.loads(checkpoint_file.read_text(encoding="utf-8"))}
        print(f"Checkpoint: {len(already)} ya descargadas")
    else:
        already = {}

    results = list(already.values())
    errors  = []

    for i, game in enumerate(games):
        game_id = game.get("gameId")
        if not game_id or game_id in already:
            continue
        try:
            detail = get(f"{BASE}/federated/{FEDERATED_ID}/games/{game_id}")
            results.append(detail)
            if len(results) % 10 == 0:
                checkpoint_file.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"  [{i+1}/{total}] Descargadas: {len(results)} | Errores: {len(errors)}")
        except Exception as e:
            errors.append({"gameId": game_id, "error": str(e)})
            print(f"  [{i+1}/{total}] ERROR {game_id}: {e}")
        time.sleep(0.25)

    checkpoint_file.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nTotal: {len(results)} | Errores: {len(errors)}")
    if errors:
        (DATA_DIR / "vueltas_errores.json").write_text(
            json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")

    # Stats rápidas
    dates = sorted(g["date"] for g in results if g.get("date"))
    stbs  = [g["summary"]["scoreTotal"] for g in results if g.get("summary",{}).get("scoreTotal")]
    if dates:
        print(f"Desde: {dates[-1]}  Hasta: {dates[0]}")
    if stbs:
        print(f"Stableford medio: {sum(stbs)/len(stbs):.1f} | Mejor: {max(stbs)}")

    return results

if __name__ == "__main__":
    print("=" * 60)
    print("  RFEG Games Detail Downloader")
    print("=" * 60)
    download_all_details()
    print("\nListo. Archivo: rfeg_data/vueltas_detalle.json")
