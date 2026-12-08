# 🏌️ Guía de Actualización — Golf Dashboard

Carpeta de trabajo: **la raíz de este repo** (`C:\Personal\golf\golf-dashboard`). Los guiones están en
`scripts\` y **se ejecutan desde la raíz** (`python scripts\<guion>.py`), porque usan rutas relativas a la
carpeta desde la que se lanzan: `data\`, `arccos_data\`, `rfeg_data\`, `golfshot_data\`, `config.json` y
`secrets.json`.

> Hasta diciembre de 2026 todo esto vivía en `C:\Users\aagui\OneDrive - Alvaro Aguirre\Golf\Arccos Golf\Python\`.
> Esa carpeta queda como copia histórica; la buena es el repo.

---

## ¿Cuándo actualizar?

| Situación | Scripts a ejecutar |
|-----------|-------------------|
| Nueva vuelta con Arccos | `arccos_extractor` → `update_pars` → `update_holes` → `update_rounds` → `update_palos` |
| Nueva vuelta oficial RFEG | `rfeg_download` → `rfeg_games_detail` → `build_handicap_data` |
| Ambas (torneo con Arccos) | Todos los anteriores |
| Solo ver el hándicap actualizado | `build_handicap_data` |

---

## Paso 0 — Actualizar `secrets.json`

`secrets.json` está en la raíz del repo y **no se sube a git** (está en `.gitignore`). Si no existe (por
ejemplo, en un clon nuevo), cópialo de `secrets.example.json` y rellena los valores.

Los tokens caducan. Antes de ejecutar cualquier script, comprueba si el token sigue válido. Si da error 401, renuévalo.

### 🔵 Token Arccos (caduca cada ~3 horas)

1. Abre Chrome → ve a `https://dashboard.arccosgolf.com`
2. Inicia sesión si es necesario
3. Abre **DevTools** (`F12`) → pestaña **Network** → filtro **Fetch/XHR**
4. Recarga la página (`F5`)
5. Haz clic en cualquier llamada a `api.arccosgolf.com`
6. En **Request Headers** busca: `Authorization: Bearer eyJ...`
7. Copia el valor **después de "Bearer "** (solo el token, sin la palabra Bearer)
8. Pégalo en `secrets.json`:

```json
"arccos": {
    "token": "eyJhbGciOi...PEGA_AQUI...",
```

### 🟠 Token RFEG (caduca cada ~30 minutos)

1. Abre Chrome → ve a `https://app.rfegolf.es` → inicia sesión
2. Abre **DevTools** (`F12`) → pestaña **Network** → filtro **Fetch/XHR**
3. Haz clic en cualquier llamada a `api.rfegolf.es`
4. En **Request Headers** busca la cookie: `JWT=eyJ...`
5. Copia por separado los valores de `JWT` y `JWT_REFRESH_TOKEN`
6. Pégalos en `secrets.json`:

```json
"rfeg": {
    "jwt": "eyJhbGciOi...PEGA_AQUI...",
    "jwt_refresh": "eyJhbGciOi...PEGA_AQUI...",
```

### 🟢 Cookies GolfShot (duran semanas)

Solo si vas a actualizar GolfShot (poco frecuente):

1. Abre Chrome → ve a `https://play.golfshot.com` → inicia sesión
2. Abre **DevTools** (`F12`) → pestaña **Application**
3. En el panel izquierdo: **Storage** → **Cookies** → `https://play.golfshot.com`
4. Copia los valores de `auth` y `sess`
5. Pégalos en `secrets.json`:

```json
"golfshot": {
    "auth": "DB891F...PEGA_AQUI...",
    "sess": "re3ypp...PEGA_AQUI...",
```

---

## Flujo A — Nueva vuelta con Arccos

### 1. Descargar la vuelta

```powershell
python scripts\arccos_extractor.py
```

Descarga las vueltas nuevas desde el último checkpoint (`arccos_data\.checkpoint.json`). Si es la primera vez tarda más (~10 min para el historial completo). Las siguientes son instantáneas.

**Si da error 401** → renueva el token Arccos en `secrets.json` y repite.

### 2. Actualizar pars por hoyo

```powershell
python scripts\update_pars.py
```

Descarga el par real de cada hoyo desde la API de Arccos a `arccos_data\hole_pars.json`. Necesita token fresco.

> Al final intenta además inyectar los pars en una línea `const HOLES_DATA = …` del HTML. El dashboard actual
> ya no tiene esa línea (lee `data\holes.json`), así que esa parte solo avisa «No se encuentra HOLES_DATA» y
> no toca nada. Es normal: los pars llegan al dashboard en el paso 3.

### 3. Generar holes.json

```powershell
python scripts\update_holes.py
```

No necesita token. Lee los ficheros locales y genera `data/holes.json`.

### 4. Generar rounds.json

```powershell
python scripts\update_rounds.py
```

No necesita token. Combina las vueltas de Arccos con las históricas que ya estén en `data/rounds.json` (las que vinieron en su día del Excel) y regenera `data/rounds.json`.

### 5. Actualizar distancias de palos

```powershell
python scripts\update_palos.py
```

No necesita token. Genera `data/palos.json` con Smart Distances actualizadas.

### 6. Subir a GitHub

```powershell
git add data/ arccos_data/
git commit -m "Vuelta nueva - [FECHA] [CAMPO]"
git push
```

El dashboard en GitHub Pages se actualiza automáticamente en ~2 minutos.

---

## Flujo B — Nueva vuelta oficial RFEG

### 1. Descargar lista de vueltas actualizada

```powershell
python scripts\rfeg_download.py
```

Descarga los gameIds de todas las vueltas oficiales. Necesita JWT de RFEG fresco.

**Si da error 401** → renueva el JWT de RFEG en `secrets.json` y repite.

> ⚠️ El token RFEG caduca en ~30 minutos. Si el script tarda más, puede caducar a mitad. Si pasa, renueva el token y vuelve a ejecutar — el checkpoint evita redescargar lo ya procesado.

### 2. Descargar detalle de las vueltas nuevas

```powershell
python scripts\rfeg_games_detail.py
```

Descarga el scorecard hoyo a hoyo de cada vuelta nueva. El checkpoint guarda el progreso.

### 3. Regenerar datos de hándicap

```powershell
python scripts\build_handicap_data.py
```

No necesita token. Genera `data/handicap_rounds.json` y `data/campos_simulator.json`.

### 4. Subir a GitHub

```powershell
git add data/ rfeg_data/
git commit -m "Vueltas RFEG actualizadas - [FECHA]"
git push
```

---

## Flujo C — Torneo oficial jugado con Arccos

Ejecuta ambos flujos en orden:

```powershell
# Arccos primero
python scripts\arccos_extractor.py
python scripts\update_pars.py
python scripts\update_holes.py
python scripts\update_rounds.py
python scripts\update_palos.py

# Luego RFEG
python scripts\rfeg_download.py
python scripts\rfeg_games_detail.py
python scripts\build_handicap_data.py

# Subir todo
git add data/ arccos_data/ rfeg_data/
git commit -m "Torneo oficial - [FECHA] [CAMPO]"
git push
```

---

## Referencia rápida de scripts

| Script | Token necesario | Tiempo aprox. | Output |
|--------|----------------|---------------|--------|
| `arccos_extractor.py` | Arccos Bearer | 1-2 min (incremental) | `arccos_data/` |
| `update_pars.py` | Arccos Bearer | 2-5 min | `arccos_data/hole_pars.json` |
| `update_holes.py` | Ninguno | <30 seg | `data/holes.json` |
| `update_rounds.py` | Ninguno | <30 seg | `data/rounds.json` |
| `update_palos.py` | Ninguno | <30 seg | `data/palos.json` |
| `rfeg_download.py` | RFEG JWT | <1 min | `rfeg_data/vueltas_oficiales.json` |
| `rfeg_games_detail.py` | RFEG JWT | 5-10 min (incremental) | `rfeg_data/vueltas_detalle.json` |
| `build_handicap_data.py` | Ninguno | <30 seg | `data/handicap_rounds.json` + `campos_simulator.json` |

Guiones de uso puntual (no forman parte de los flujos):

| Script | Para qué | Output |
|--------|----------|--------|
| `rfeg_campos_scraper.py` | Valor de campo y slope de cada campo (web pública RFEG) | `rfeg_data/campos_vc_vs_completo.json` |
| `rfeg_fedcodes.py` | Código federativo de cada campo (web pública RFEG) | `rfeg_data/campos_fedcode_map.json` |
| `build_handicap_history.py` | Historial de hándicap desde 2008 (Excel `rfeg_data/Copia_de_Listado_Torneos_Oficiales.xlsx` + RFEG) | `rfeg_data/handicap_history.json` |
| `build_handicap_torneos.py` | Historial **torneo a torneo** que enseña la pantalla de hándicap: une el anterior con `data/handicap_whs.json` y las partidas oficiales de `rfeg_data/`, sin llamar a la RFEG. Se ejecutó una vez para sembrarlo (2026-12-08); desde entonces lo mantiene el Worker, que añade cada partida oficial nueva. Volver a ejecutarlo rehace el fichero entero | `data/handicap_torneos.json` |
| `golfshot_scraper.py` | Vueltas antiguas de GolfShot (cookies) | `golfshot_data/` |
| `build_unified.py`, `enrich_unified.py` | Cruce Arccos + RFEG + GolfShot | `rfeg_data/rounds_unified.json` |
| `debug_rfeg.py`, `debug_golfshot.py`, `rfeg_retry_test.py` | Pruebas de depuración; los HTML que dejan están en `.gitignore` | — |
| `extraer_torneos_excel.py` | Organizador y campo de cada torneo 2008-2020, sacados de la hoja «Torneos» del Excel personal `2010-2020 Vueltas Golf.xlsx` (OneDrive, `Golf\Arccos Golf`). Ruta del Excel como argumento. Después, `build_handicap_torneos.py` | `rfeg_data/torneos_excel_2008_2020.json` |
| `probar_historial_torneos.mjs` | Prueba de pantalla del historial en Chromium sin ventana, a 390 y 1280 px (instrucciones en su cabecera) | Capturas, si se pide carpeta |
| `worker/probar-torneos.mjs` | Prueba en local de cómo el Worker añade partidas al historial, sin llamar a la RFEG ni a GitHub | — |

`data/campos.json`, `data/excluded.json` y `data/organizadores.json` no los genera ningún guion: se editan a mano.
En `organizadores.json` están las reglas (nombre del torneo → organizador) para los torneos que no salen en el
Excel 2008-2020; si un torneo queda «Sin organizador», se añade una regla y se vuelve a ejecutar
`build_handicap_torneos.py`. El Worker aplica las mismas reglas a los torneos nuevos.

---

## Solución de problemas frecuentes

### Error 401 — Token expirado
Renueva el token correspondiente en `secrets.json` y repite el script.

### El hándicap calculado no coincide con el de la RFEG
Edita `config.json` → sección `diferenciales_override` → añade la vuelta con el diferencial oficial que muestra la RFEG en el PDF de cálculo.

### Una vuelta aparece duplicada
Puede ser que Arccos y RFEG tienen la misma vuelta. El cruce por fecha las unifica automáticamente. Si persiste, revisa `data/excluded.json`.

### El dashboard no se actualiza en GitHub Pages
Espera 2-3 minutos tras el push. Si sigue igual, comprueba que los ficheros están en la carpeta `data/` y no en otra ubicación.

---

*Última actualización: diciembre de 2026 (traída al repo desde OneDrive).*
