"""
golfshot_scraper.py
Descarga todas las rondas de GolfShot.
Lee credenciales de secrets.json.
"""

import requests
from bs4 import BeautifulSoup
import json, time, re, urllib3
from pathlib import Path

urllib3.disable_warnings()

# ── SECRETS ───────────────────────────────────────────────────────
secrets = json.loads(Path("secrets.json").read_text(encoding="utf-8"))
PROFILE = secrets["golfshot"]["profile"]
COOKIES = {
    "auth": secrets["golfshot"]["auth"],
    "sess": secrets["golfshot"]["sess"],
}

BASE     = "https://play.golfshot.com"
DATA_DIR = Path("golfshot_data")
DATA_DIR.mkdir(exist_ok=True)

HDR = {
    "User-Agent":      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept":          "text/html,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Referer":         f"{BASE}/profiles/{PROFILE}/rounds",
}

session = requests.Session()
session.cookies.update(COOKIES)
session.verify = False

def parse_score(txt):
    m = re.match(r"(\d+)\(([+-]?\d+|E)\)", txt.replace(" ",""))
    if m:
        return {"gross": int(m.group(1)),
                "toPar": 0 if m.group(2)=="E" else int(m.group(2))}
    return {"raw": txt}

def parse_page(html):
    soup   = BeautifulSoup(html, "html.parser")
    div    = soup.find("div", class_="profile-rounds")
    if not div: return []
    table  = div.find("table")
    if not table: return []
    rounds = []
    seen   = set()
    for row in table.find_all("tr")[1:]:
        href = row.get("data-href","")
        if not href or href in seen: continue
        seen.add(href)
        def cell(cls): el=row.find("td",class_=cls); return el.get_text(strip=True) if el else ""
        score = parse_score(cell("score"))
        rounds.append({
            "url":     href,
            "date":    cell("date"),
            "course":  cell("course-name"),
            "gross":   score.get("gross"),
            "toPar":   score.get("toPar"),
            "fairway": cell("fairway"),
            "gir":     cell("gir"),
            "putts":   cell("putts"),
        })
    return rounds

def get_all_rounds():
    print("[1] Descargando lista de rondas...")
    all_rounds, page = [], 1
    while True:
        params = {"sb":"Date","sd":"Descending","p":page}
        r = session.get(f"{BASE}/profiles/{PROFILE}/rounds",
                        params=params, headers=HDR, timeout=30)
        print(f"   Página {page}: HTTP {r.status_code} | {len(r.text)} chars")
        if r.status_code != 200: break
        if page == 1:
            (DATA_DIR/"rounds_page1.html").write_text(r.text, encoding="utf-8")
        rounds = parse_page(r.text)
        if not rounds: break
        all_rounds.extend(rounds)
        print(f"   Rondas acumuladas: {len(all_rounds)}")
        if len(rounds) < 50: break
        page += 1
        time.sleep(0.4)
    return all_rounds

def get_round_detail(url):
    r = session.get(f"{BASE}{url}", headers=HDR, timeout=30)
    if r.status_code != 200: return None
    html = r.text
    import re as _re
    idx = html.find("Golfshot.Applications.Scorecard,")
    if idx < 0: return None
    chunk      = html[idx:idx+100000]
    json_start = chunk.find("{")
    depth = 0
    for i, c in enumerate(chunk[json_start:]):
        if c=="{": depth+=1
        elif c=="}": depth-=1
        if depth==0:
            try:
                data  = json.loads(chunk[json_start:json_start+i+1])
                model = data["model"]
                detail = model.get("detail",{})
                month_map = {"ene":1,"feb":2,"mar":3,"abr":4,"may":5,"jun":6,
                             "jul":7,"ago":8,"sep":9,"oct":10,"nov":11,"dic":12}
                def gs_date(txt):
                    m2 = _re.match(r"(\w+)\.\s*(\d+),\s*(\d+)", txt or "")
                    if m2:
                        mo = month_map.get(m2.group(1).lower(),0)
                        return f"{m2.group(3)}-{mo:02d}-{int(m2.group(2)):02d}"
                    return ""
                return {
                    "date":       gs_date(detail.get("formattedStartTime","")),
                    "course":     detail.get("courseName",""),
                    "facility":   detail.get("facilityName",""),
                    "rating":     detail.get("rating"),
                    "slope":      detail.get("slope"),
                    "courseHcp":  detail.get("formattedCourseHandicap"),
                    "tee":        detail.get("formattedTeeboxName",""),
                    "par":        model.get("par",{}).get("formattedValues",[]),
                    "score":      model.get("roundScore",{}).get("formattedValues",[]),
                    "putts":      model.get("putting",{}).get("formattedValues",[]),
                    "yardage":    model.get("yardage",{}).get("yardages",[]),
                }
            except Exception:
                return None
    return None

if __name__ == "__main__":
    print("="*60)
    print("  GolfShot Scraper")
    print("="*60)

    rounds = get_all_rounds()
    (DATA_DIR/"rounds_list.json").write_text(
        json.dumps(rounds, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n  Total rondas: {len(rounds)}")

    if not rounds:
        print("  Sin rondas. Comprueba cookies en secrets.json.")
    else:
        print(f"\n[2] Descargando detalle de {len(rounds)} rondas...")
        ckpt = DATA_DIR / "rounds_detail.json"
        done = set()
        results = []
        if ckpt.exists():
            prev    = json.loads(ckpt.read_text(encoding="utf-8"))
            results = prev
            done    = {r["url"] for r in prev if r.get("url")}
            print(f"   Checkpoint: {len(done)} ya descargadas")

        for i, rnd in enumerate(rounds):
            url = rnd.get("url","")
            if not url or url in done: continue
            detail = get_round_detail(url)
            entry  = {**rnd}
            if detail: entry["detail"] = detail
            results.append(entry)
            done.add(url)
            if (i+1) % 20 == 0:
                ckpt.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"   {i+1}/{len(rounds)}...")
            time.sleep(0.3)

        ckpt.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n  -> {ckpt}  ({len(results)} rondas)")
        print("  Listo.")
