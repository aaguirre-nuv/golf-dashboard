"""
extraer_torneos_excel.py
Saca de la hoja «Torneos» del Excel personal «2010-2020 Vueltas Golf.xlsx» (OneDrive, carpeta Golf\\Arccos Golf)
el organizador y el campo de cada torneo de 2008 a 2020 -> rfeg_data/torneos_excel_2008_2020.json.
Lo usa build_handicap_torneos.py para el organizador de cada torneo y el nombre de campos que la RFEG solo da
por código.

Columnas leídas (fila 2 de cabeceras): C Fecha, D Prueba, O Campo (código RFEG), S Organiz; y de la tabla de la
derecha, X Fecha, AA Prueba, AC Campo (nombre puesto a mano; «Pdte» = sin poner).
Sin dependencias: lee el .xlsx como zip.

Uso, desde la raíz del repo:
    python scripts/extraer_torneos_excel.py "<ruta al Excel>"
"""
import datetime
import html
import json
import re
import sys
import zipfile
from pathlib import Path

SALIDA = Path("rfeg_data") / "torneos_excel_2008_2020.json"


def hoja(path, nombre):
    z = zipfile.ZipFile(path)
    ss = []
    if "xl/sharedStrings.xml" in z.namelist():
        x = z.read("xl/sharedStrings.xml").decode("utf-8")
        for si in re.findall(r"<si>(.*?)</si>", x, re.S):
            ss.append(html.unescape("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S))))
    wb = z.read("xl/workbook.xml").decode("utf-8")
    rid = dict((html.unescape(n), r) for n, r in re.findall(r'<sheet [^>]*name="([^"]*)"[^>]*r:id="([^"]*)"', wb))[nombre]
    rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    destino = re.search(r'<Relationship [^>]*Id="%s"[^>]*Target="([^"]*)"' % rid, rels) or \
        re.search(r'<Relationship [^>]*Target="([^"]*)"[^>]*Id="%s"' % rid, rels)
    t = destino.group(1).lstrip("/")
    t = t if t.startswith("xl/") else "xl/" + t
    filas = []
    for r in re.findall(r"<row[^>]*>(.*?)</row>", z.read(t).decode("utf-8"), re.S):
        fila = {}
        for ref, attrs, body in re.findall(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(.*?)</c>)', r, re.S):
            v = re.search(r"<v>(.*?)</v>", body or "")
            isv = re.search(r"<t[^>]*>(.*?)</t>", body or "", re.S)
            if 't="s"' in attrs and v:
                fila[ref] = ss[int(v.group(1))]
            elif isv:
                fila[ref] = html.unescape(isv.group(1))
            elif v:
                fila[ref] = v.group(1)
        filas.append(fila)
    return filas


def fecha(v):
    try:
        return (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(v)))).isoformat()
    except (TypeError, ValueError):
        return None


filas = hoja(sys.argv[1], "Torneos")
campo_der = {}
for r in filas[1:]:
    f = fecha(r.get("X"))
    if f and r.get("AA"):
        campo_der.setdefault(f, []).append(((r.get("AA") or "").strip(), (r.get("AC") or "").strip()))

torneos = []
for r in filas[2:]:
    f = fecha(r.get("C"))
    if not f or not r.get("D"):
        continue
    prueba = (r.get("D") or "").strip()
    nombres = [c for p, c in campo_der.get(f, []) if p[:20] == prueba[:20]] or [c for _, c in campo_der.get(f, [])]
    campo = nombres[0] if len(set(nombres)) == 1 and nombres[0] not in ("", "Pdte") else None
    torneos.append({"fecha": f, "prueba": prueba, "clubId": (r.get("O") or "").strip() or None,
                    "organizador": (r.get("S") or "").strip() or None, "campo": campo})

SALIDA.write_text(json.dumps(torneos, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"{len(torneos)} torneos | {torneos[0]['fecha']} -> {torneos[-1]['fecha']} | "
      f"con organizador {sum(1 for t in torneos if t['organizador'])} | con campo {sum(1 for t in torneos if t['campo'])}")
print(f"-> {SALIDA}")
