"""
rfeg_download.py  v6
Descarga lista de vueltas oficiales RFEG.
Lee credenciales de secrets.json.
"""

import requests, json, time, math
from pathlib import Path

# ── SECRETS ───────────────────────────────────────────────────────
secrets      = json.loads(Path("secrets.json").read_text(encoding="utf-8"))
JWT          = secrets["rfeg"]["jwt"]
JWT_REFRESH  = secrets["rfeg"]["jwt_refresh"]
FEDERATED_ID = secrets["rfeg"]["federated_id"]

DATA_DIR = Path("rfeg_data")
DATA_DIR.mkdir(exist_ok=True)

HEADERS = {
    "Accept":          "application/json, text/plain, */*",
    "Accept-Language": "es",
    "Origin":          "https://app.rfegolf.es",
    "Referer":         "https://app.rfegolf.es/",
    "Cookie":          f"JWT={JWT}; JWT_REFRESH_TOKEN={JWT_REFRESH}",
    "User-Agent":      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}
BASE      = "https://api.rfegolf.es"
PAGE_SIZE = 10

def get(url, params=None):
    r = requests.get(url, headers=HEADERS, params=params, timeout=30)
    if r.status_code == 401:
        raise SystemExit("ERROR 401: Token caducado. Actualiza rfeg.jwt en secrets.json")
    if not r.ok:
        raise Exception(f"HTTP {r.status_code} | {url}")
    return r.json()

def download_games():
    print("[1] Descargando lista de vueltas oficiales...")
    url   = f"{BASE}/federated/{FEDERATED_ID}/games"
    first = get(url, params={"page": 0, "pageSize": PAGE_SIZE})
    total = first["total"]
    pages = math.ceil(total / PAGE_SIZE)
    items = first["data"]
    print(f"   Total: {total} vueltas | {pages} páginas")
    print(f"   p1/{pages}: {len(first['data'])} items")
    for page in range(1, pages):
        data = get(url, params={"page": page, "pageSize": PAGE_SIZE})
        items.extend(data["data"])
        print(f"   p{page+1}/{pages}: {len(data['data'])} items | acumulado: {len(items)}")
        time.sleep(0.25)
    path = DATA_DIR / "vueltas_oficiales.json"
    path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"   -> {path}  ({len(items)} vueltas)")
    return items

if __name__ == "__main__":
    print("=" * 60)
    print("  RFEG Vueltas Downloader")
    print("=" * 60)
    games = download_games()
    print(f"\n  Total: {len(games)} vueltas")
    print("  Ejecuta rfeg_games_detail.py para descargar el detalle.")
