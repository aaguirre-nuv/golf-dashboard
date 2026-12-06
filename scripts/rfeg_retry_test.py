import requests, json
from pathlib import Path

# El token se lee de secrets.json (fuera de git), igual que en rfeg_download.py
secrets = json.loads(Path("secrets.json").read_text(encoding="utf-8"))
JWT = secrets["rfeg"]["jwt"]

headers = {
    "Cookie": f"JWT={JWT}",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://app.rfegolf.es",
    "Referer": "https://app.rfegolf.es/",
}

# Los 2 post-WHS con error + reintento de todos los 44
ids_2023 = [2523796, 2579641]

print("=== Prueba 2 vueltas de 2023 ===")
for gid in ids_2023:
    r = requests.get(f"https://api.rfegolf.es/federated/335357/games/{gid}", headers=headers)
    print(f"\n{gid}: HTTP {r.status_code}")
    if r.ok:
        print(json.dumps(r.json(), indent=2, ensure_ascii=False)[:800])
    else:
        print(f"  Error: {r.text[:200]}")
