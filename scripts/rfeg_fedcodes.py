"""
rfeg_fedcodes.py
Extrae el Código Federativo de cada ClubMicrosite para cruzar
con los clubIds de las vueltas RFEG.
No requiere autenticación.
"""

import requests
from bs4 import BeautifulSoup
import json, time, re
from pathlib import Path

DATA_DIR = Path("rfeg_data")

BASE = "https://rfegolf.es"
HDR  = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

def get_fed_code(club_id):
    url = f"{BASE}/ClubPaginas/ClubMicrosite.aspx?ClubId={club_id}"
    try:
        r = requests.get(url, headers=HDR, timeout=20)
        if r.status_code != 200: return None, None
        soup = BeautifulSoup(r.text, "html.parser")
        text = soup.get_text()
        m = re.search(r"C[oó]digo\s+Federativo[:\s]*([A-Z0-9\-]{2,8})", text)
        fed_code = m.group(1).strip() if m else ""
        title = soup.find("title")
        name  = title.get_text(strip=True).replace(" - Real Federación","").strip() if title else ""
        return fed_code, name
    except Exception:
        return None, None

if __name__ == "__main__":
    print("="*60)
    print("  RFEG FedCode Extractor")
    print("="*60)

    campos_path = DATA_DIR / "campos_vc_vs_completo.json"
    with open(campos_path, encoding="utf-8") as f:
        campos = json.load(f)

    mapping_path = DATA_DIR / "campos_fedcode_map.json"
    if mapping_path.exists():
        mapping  = json.loads(mapping_path.read_text(encoding="utf-8"))
        done_ids = {m["clubId"] for m in mapping}
    else:
        mapping  = []
        done_ids = set()

    print(f"  Campos: {len(campos)} | Ya procesados: {len(done_ids)}")

    for i, campo in enumerate(campos):
        cid = campo["clubId"]
        if cid in done_ids: continue
        fed_code, name = get_fed_code(cid)
        mapping.append({
            "clubId":  cid,
            "name":    name or campo.get("name",""),
            "fedCode": fed_code or "",
            "courses": campo.get("courses",[]),
        })
        done_ids.add(cid)
        status = f"fed={fed_code}" if fed_code else "sin fedCode"
        print(f"   [{i+1:3d}/{len(campos)}] {cid:4d} | {(name or '')[:35]:35s} | {status}")
        if (i+1) % 30 == 0:
            mapping_path.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
        time.sleep(0.3)

    mapping_path.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    with_code = [m for m in mapping if m["fedCode"]]
    print(f"\n  Con fedCode: {len(with_code)} / {len(mapping)}")
    print(f"  -> {mapping_path}")
