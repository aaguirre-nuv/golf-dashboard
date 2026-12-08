"""
build_handicap_torneos.py
Historial del hándicap torneo a torneo, de 2008 a hoy -> data/handicap_torneos.json (lo lee la app).

Une, sin llamar a la RFEG:
  1. rfeg_data/handicap_history.json   308 apuntes 2008-07-12 -> 2026-05-14 (build_handicap_history.py:
                                        Excel 2008-2018 + RFEG), con hándicap antes y después.
  2. data/handicap_whs.json            vueltas WHS con diferencial (las mantiene el Worker cada noche);
                                        aporta el diferencial y las vueltas posteriores al punto 1.
  3. rfeg_data/vueltas_oficiales.json  la lista de partidas oficiales de la RFEG: las que no estén en 1
                                        ni en 2 entran con lo que haya (fecha, torneo, campo) y una nota.
  4. rfeg_data/vueltas_detalle.json    detalle de la partida (stableford, bruto, hándicap de juego y
                                        hándicap después) para las del punto 3 que lo tengan.

Se ejecuta una vez para sembrar el fichero. Después lo mantiene el Worker (worker.js, actualizarRfeg),
que añade cada partida oficial nueva. Volver a ejecutarlo rehace el fichero entero desde estas fuentes.

Uso, desde la raíz del repo:  python scripts/build_handicap_torneos.py
"""
import json
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RFEG = RAIZ / "rfeg_data"
DATA = RAIZ / "data"


def leer(p):
    return json.loads(p.read_text(encoding="utf-8"))


# Nombres de campo: los del Worker (NOMBRES_RFEG) y, si no, los de campos_simulator.json
m = re.search(r"const NOMBRES_RFEG = (\{.*?\});", (RAIZ / "worker" / "worker.js").read_text(encoding="utf-8"))
NOMBRES = json.loads(m.group(1)) if m else {}
for c in leer(DATA / "campos_simulator.json"):
    if c.get("fedCode") and c.get("name"):
        NOMBRES.setdefault(c["fedCode"], c["name"])


def nombre_campo(club):
    return NOMBRES.get(club, club) if club else None


def clave(evento):
    """Nombre del torneo comparable: sin espacios repetidos y recortado (el Excel antiguo corta a 30)."""
    return " ".join((evento or "").split())[:25].upper()


def ya_esta(filas, fecha, evento):
    return any(f["fecha"] == fecha and f["tipo"] == "vuelta" and clave(f["evento"]) == clave(evento) for f in filas)


historia = leer(RFEG / "handicap_history.json")
whs = leer(DATA / "handicap_whs.json")
oficiales = leer(RFEG / "vueltas_oficiales.json")
detalle = {d["gameId"]: d for d in leer(RFEG / "vueltas_detalle.json")}
errores = {e["gameId"] for e in leer(RFEG / "vueltas_errores.json")}

whs_por_id = {w["gameId"]: w for w in whs}
whs_por_fecha_evento = {(w["date"], w["event"].strip()): w for w in whs}

filas = []
ids = set()
for h in historia:
    gid = h.get("gameId")
    w = whs_por_id.get(gid) if gid else whs_por_fecha_evento.get((h["fecha"], h["evento"].strip()))
    if w:
        gid = w["gameId"]
    fila = {
        "fecha": h["fecha"],
        "tipo": h["tipo"],
        "evento": h["evento"].strip(),
        "clubId": h.get("campo"),
        "campo": nombre_campo(h.get("campo")),
        "sistema": h["sistema"],
        "hcpIni": h.get("hcp_ini"),
        "hcpFin": h.get("hcp_fin"),
        "stb": h.get("stb"),
        "bruto": h.get("bruto"),
        "hcpJ": h.get("hcpJ"),
        "diferencial": w["diferencial"] if w else h.get("diferencial"),
        "gameId": gid,
    }
    if w:
        fila["campo"] = w["campo"] or fila["campo"]
    filas.append(fila)
    if gid:
        ids.add(gid)


# Vueltas WHS posteriores (o que no estén en la historia)
for w in sorted(whs, key=lambda x: x["date"]):
    if w["gameId"] in ids:
        continue
    if ya_esta(filas, w["date"], w["event"]):
        continue
    filas.append({
        "fecha": w["date"], "tipo": "vuelta", "evento": w["event"].strip(), "clubId": w["clubId"],
        "campo": w["campo"], "sistema": "WHS", "hcpIni": None, "hcpFin": w["hcpAfter"],
        "stb": w["stableford"], "bruto": w["gross"], "hcpJ": w["playerHcp"],
        "diferencial": w["diferencial"], "gameId": w["gameId"],
    })
    ids.add(w["gameId"])

# Partidas oficiales que no están en ninguna de las dos
for o in oficiales:
    if o["gameId"] in ids:
        continue
    if ya_esta(filas, o["date"], o["event"]):
        for f in filas:  # es la misma vuelta: se le pone su gameId
            if f["fecha"] == o["date"] and f["tipo"] == "vuelta" and clave(f["evento"]) == clave(o["event"]) and not f["gameId"]:
                f["gameId"] = o["gameId"]
        ids.add(o["gameId"])
        continue
    d = detalle.get(o["gameId"])
    # Una «posible apreciación» que build_handicap_history.py dedujo porque le faltaba esta vuelta: si la
    # vuelta deja el mismo hándicap ese día, la vuelta lo explica y la apreciación deducida sobra.
    posible = next((f for f in filas if f["fecha"] == o["date"] and f["tipo"] == "apreciacion_posible"
                    and d and f["hcpFin"] == d.get("handicap")), None)
    if posible:
        s = d.get("summary") or {}
        posible.update({"tipo": "vuelta", "evento": o["event"].strip(), "clubId": o.get("clubId"),
                        "campo": nombre_campo(o.get("clubId")), "stb": s.get("scoreTotal"),
                        "bruto": s.get("grossTotal"), "hcpJ": d.get("playerHcp"), "gameId": o["gameId"]})
        ids.add(o["gameId"])
        continue
    s = (d or {}).get("summary") or {}
    fila = {
        "fecha": o["date"], "tipo": "vuelta", "evento": o["event"].strip(), "clubId": o.get("clubId"),
        "campo": nombre_campo(o.get("clubId")), "sistema": "WHS" if o["date"] >= "2020-11-02" else "EGA",
        "hcpIni": None, "hcpFin": (d or {}).get("handicap"), "stb": s.get("scoreTotal"),
        "bruto": s.get("grossTotal"), "hcpJ": (d or {}).get("playerHcp"), "diferencial": None,
        "gameId": o["gameId"],
    }
    if not d:
        fila["nota"] = ("la RFEG dio error al descargar el detalle" if o["gameId"] in errores
                        else "sin detalle de la RFEG")
    else:
        fila["nota"] = "no figura en el listado de hándicap de esa época"
    filas.append(fila)
    ids.add(o["gameId"])

# El mismo día, la apreciación va antes que la vuelta (así encadenan hcpIni -> hcpFin, como en el origen)
orden_tipo = {"apreciacion": 0, "apreciacion_posible": 0, "vuelta": 1}
filas.sort(key=lambda f: (f["fecha"], orden_tipo.get(f["tipo"], 0)))

# Hándicap antes de cada vuelta añadida: el último hándicap conocido. La variación solo cuando hay los dos.
ultimo = None
for f in filas:
    if f["hcpIni"] is None and f.get("nota") is None:
        f["hcpIni"] = ultimo
    if f["hcpIni"] is not None and f["hcpFin"] is not None:
        f["variacion"] = round(f["hcpFin"] - f["hcpIni"], 1)
    else:
        f["variacion"] = None
    if f["hcpFin"] is not None and f.get("nota") is None:
        ultimo = f["hcpFin"]

(DATA / "handicap_torneos.json").write_text(json.dumps(filas, ensure_ascii=False, indent=1), encoding="utf-8")

con_nota = [f for f in filas if f.get("nota")]
print(f"{len(filas)} apuntes | {filas[0]['fecha']} -> {filas[-1]['fecha']} | último hándicap {ultimo}")
print(f"vueltas {sum(f['tipo'] == 'vuelta' for f in filas)} | apreciaciones {sum(f['tipo'] != 'vuelta' for f in filas)}"
      f" | con diferencial {sum(f['diferencial'] is not None for f in filas)} | con nota {len(con_nota)}")
for f in con_nota:
    print("  nota:", f["fecha"], f["evento"][:45], "-", f["nota"])
