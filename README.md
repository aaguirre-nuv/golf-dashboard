# golf-dashboard

Vueltas de golf personales: un dashboard estático (`golf_dashboard.html`, publicado en GitHub Pages) que
lee los JSON de `data/`, y los guiones que generan esos JSON a partir de Arccos Golf, la RFEG y GolfShot.

## Estructura

| Carpeta / fichero | Qué es | Quién lo escribe |
|---|---|---|
| `golf_dashboard.html` | El dashboard | A mano |
| `data/` | Lo que lee el dashboard | Los guiones, salvo `campos.json` y `excluded.json` (a mano) |
| `scripts/` | Guiones Python de descarga y transformación | — |
| `arccos_data/` | Datos en bruto de la API de Arccos (índice, palos, pares, un JSON por vuelta en `rounds_detail/`) | `arccos_extractor.py`, `update_pars.py` |
| `rfeg_data/` | Datos de la RFEG (vueltas oficiales, detalle, campos con valor de campo y slope) y el Excel histórico de torneos 2008-2018 | `rfeg_*.py`, `build_*.py` |
| `golfshot_data/` | Vueltas antiguas de GolfShot | `golfshot_scraper.py` |
| `config.json` | Ajustes manuales del cálculo de hándicap (diferenciales y ajustes oficiales de la RFEG) | A mano |
| `secrets.json` | Tokens de Arccos, RFEG y GolfShot. **No está en git**; plantilla en `secrets.example.json` | A mano |
| `docs/` | Guías de actualización | — |

## Actualizar después de jugar

Ver [docs/GUIA_ACTUALIZACION.md](docs/GUIA_ACTUALIZACION.md). Los guiones se ejecutan siempre desde la raíz
del repo: `python scripts\<guion>.py`.

## Origen

Hasta diciembre de 2026 los guiones y los datos en bruto vivían en
`C:\Users\aagui\OneDrive - Alvaro Aguirre\Golf\Arccos Golf\Python\`; esa carpeta queda como copia histórica.
