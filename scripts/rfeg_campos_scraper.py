"""
rfeg_campos_scraper.py  v4
Escaneo directo ClubId 1-700 para obtener Vc/Vs de campos españoles.
No requiere autenticación (web pública rfegolf.es).
"""

import requests
from bs4 import BeautifulSoup
import json, time, re
from pathlib import Path

DATA_DIR = Path("rfeg_data")
DATA_DIR.mkdir(exist_ok=True)

BASE = "https://rfegolf.es"
HDR  = {
    "User-Agent":      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept":          "text/html,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9",
}

def scrape_club(club_id):
    url = f"{BASE}/ClubPaginas/ClubMicrosite.aspx?ClubId={club_id}"
    try:
        r = requests.get(url, headers=HDR, timeout=20)
        if r.status_code != 200: return None
        soup = BeautifulSoup(r.text, "html.parser")
    except Exception:
        return None

    tables = soup.find_all("table", class_="grid_GridOlympus")
    if not tables: return None

    courses = []
    for tbl in tables:
        rows = tbl.find_all("tr")
        if len(rows) < 3: continue
        h_cells = [td.get_text(strip=True) for td in rows[0].find_all(["td","th"])]
        tee = h_cells[1] if len(h_cells) > 1 else ""
        if not tee: continue
        par_row = None
        for row in rows:
            cells = [td.get_text(strip=True) for td in row.find_all(["td","th"])]
            if len(cells) > 1 and cells[1].lower() == "par":
                par_row = cells; break
        if not par_row: continue
        n = len(par_row)
        try:
            def f(v): return float(v.replace(",",".")) if v else None
            def iv(v): return int(float(v)) if v else None
            if n >= 29:
                courses.append({"tee":tee,"par":iv(par_row[26]),
                    "vc":f(par_row[27]),"vs":iv(par_row[28]),
                    "vc_ida":f(par_row[12]),"vs_ida":iv(par_row[13]),
                    "vc_vuelta":f(par_row[24]),"vs_vuelta":iv(par_row[25])})
            elif n >= 14:
                courses.append({"tee":tee,"par":iv(par_row[11]),
                    "vc":f(par_row[12]),"vs":iv(par_row[13]),
                    "vc_ida":None,"vs_ida":None,"vc_vuelta":None,"vs_vuelta":None})
        except Exception:
            continue

    if not courses: return None

    # Extraer código federativo
    fed_code = ""
    m = re.search(r"C[oó]digo\s+Federativo[:\s]*([A-Z0-9\-]{2,8})", soup.get_text())
    if m: fed_code = m.group(1).strip()

    return {"clubId": club_id, "fedCode": fed_code, "name": "", "courses": courses}

if __name__ == "__main__":
    print("="*60)
    print("  RFEG Campos Scraper  — escaneo ClubId 1-700")
    print("="*60)

    results  = []
    ckpt     = DATA_DIR / "campos_vc_vs_completo.json"
    SCAN_MAX = 700
    done_ids = set()

    if ckpt.exists():
        prev     = json.loads(ckpt.read_text(encoding="utf-8"))
        results  = prev
        done_ids = {c["clubId"] for c in prev}
        print(f"   Checkpoint: {len(done_ids)} ya procesados")

    for cid in range(1, SCAN_MAX + 1):
        if cid in done_ids: continue
        club = scrape_club(cid)
        if club:
            results.append(club)
            tees = [c["tee"] for c in club["courses"]]
            print(f"   [{cid:3d}] fed={club['fedCode']:6s} | {tees}")
        else:
            print(f"   [{cid:3d}] sin datos", end="\r")

        if cid % 50 == 0:
            ckpt.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"\n   -- Checkpoint {cid}/{SCAN_MAX}: {len(results)} campos --\n")
        time.sleep(0.3)

    ckpt.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n  Listo. {len(results)} campos con Vc/Vs -> {ckpt}")
