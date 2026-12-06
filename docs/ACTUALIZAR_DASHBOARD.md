> **SUPERADO (diciembre de 2026).** La guía vigente es [GUIA_ACTUALIZACION.md](GUIA_ACTUALIZACION.md).
> Esta es la versión anterior (solo Arccos): pegaba el token dentro de cada guion, se ejecutaba con `uv`
> desde la carpeta de OneDrive y daba por hecho que el dashboard llevaba los datos dentro del HTML. Hoy el
> token va en `secrets.json`, los guiones están en `scripts\` y el dashboard lee los ficheros de `data\`.
> Se conserva como historia.

# Cómo actualizar el dashboard después de jugar

## Resumen rápido

Cada vez que juegas una vuelta nueva necesitas:
1. Conseguir un **token** de Arccos
2. Ejecutar **arccos_extractor.py** (descarga las vueltas nuevas)
3. Ejecutar **update_holes.py** (añade el detalle hoyo a hoyo)
4. Ejecutar **update_pars.py** (añade el par por hoyo) ← opcional, ya lo tienes
5. Recargar el dashboard en Chrome

Todo se hace desde VS Code en la carpeta `Arccos Golf\Python`.

---

## Paso 1 — Conseguir el token

El token de Arccos expira cada ~3 horas. Necesitas uno fresco cada vez.

1. Abre **Chrome** y entra en [dashboard.arccosgolf.com](https://dashboard.arccosgolf.com)
2. Pulsa **F12** para abrir DevTools
3. Ve a la pestaña **Network** → activa el filtro **Fetch/XHR**
4. Recarga la página con **Ctrl+R**
5. Haz clic en cualquier llamada que aparezca a `api.arccosgolf.com`
6. En el panel derecho → pestaña **Headers** → busca **Authorization**
7. Copia el texto largo que empieza por `eyJ...` (**sin** el prefijo `Bearer `)

---

## Paso 2 — Descargar las vueltas nuevas

Abre VS Code, abre el terminal (**Ctrl + `**) y edita `arccos_extractor.py`:

```python
TOKEN = "pega aquí tu token nuevo"
```

Guarda (**Ctrl+S**) y ejecuta:

```
uv run --with requests python arccos_extractor.py
```

El script detecta automáticamente que ya tienes las vueltas anteriores (gracias al `.checkpoint.json`) y solo descarga las nuevas. Si jugaste el jueves, descargará solo esa vuelta — tardará unos segundos.

Verás algo así:

```
📋 Descargando índice de vueltas...
   → 611 vueltas en total en la API...
   → 1 vueltas nuevas desde 2026-04-30
⛳ Descargando detalle de 1 vueltas...
   [1/1] ✓ 2026-05-15  La Faisanera Golf  (id: 27500000)
✅ Completado — 606 vueltas en total
```

---

## Paso 3 — Actualizar el detalle de hoyos

```
uv run python update_holes.py
```

Tardará menos de un minuto. Lee los ficheros nuevos y actualiza el dashboard.

---

## Paso 4 — Actualizar los pars (opcional)

Solo necesario si quieres ver el par correcto en el scorecard de la vuelta nueva.

Edita `update_pars.py` con el token fresco y ejecuta:

```
uv run --with requests python update_pars.py
```

Como ya tiene los pars de las vueltas anteriores guardados en `arccos_data/hole_pars.json`, solo descargará la vuelta nueva. Tardará unos segundos.

---

## Paso 5 — Ver el resultado

Abre (o recarga) `golf_dashboard.html` en Chrome con **Ctrl+R**.

La vuelta nueva aparecerá en la parte superior de la tabla de Vueltas, y los gráficos de Tendencias y Resumen se actualizarán solos.

---

## Estructura de ficheros

```
📁 Arccos Golf/
  📁 Python/
    📄 arccos_extractor.py   ← descarga vueltas de la API
    📄 update_holes.py       ← genera datos hoyo a hoyo
    📄 update_pars.py        ← descarga par oficial por hoyo
    📄 golf_dashboard.html   ← el dashboard (autocontenido)
    📁 arccos_data/
      📄 clubs.json          ← tus palos (se actualiza solo)
      📄 rounds_index.json   ← resumen de todas las vueltas
      📄 hole_pars.json      ← par por hoyo de cada vuelta
      📄 .checkpoint.json    ← registro de la última descarga
      📁 rounds_detail/      ← un JSON por vuelta con hoyos y golpes
```

---

## Si el token expira a mitad de la descarga

El script para automáticamente con el mensaje `❌ Token expirado`.

1. Vuelve a DevTools y copia un token nuevo
2. Pégalo en el script correspondiente
3. Vuelve a ejecutar — retomará desde donde se quedó

---

## Excluir una vuelta de las estadísticas

Si jugaste un Scramble o Match Play y no quieres que esa vuelta afecte a tus promedios, abre `golf_dashboard.html` con VS Code, busca esta línea (está cerca del principio del script):

```javascript
const EXCLUDED_IDS = new Set([
  // Ejemplo: 12345678, 87654321
]);
```

Y añade el ID de la vuelta (lo ves en la tabla de Vueltas entre paréntesis si activas el modo debug, o buscando en `rounds_index.json`):

```javascript
const EXCLUDED_IDS = new Set([
  27304903,  // Scramble La Faisanera 30-04-2026
]);
```

---

## Preguntas frecuentes

**¿Tengo que reinstalar Python o uv cada vez?**
No. Solo la primera vez. Una vez instalados, `uv run python script.py` funciona siempre.

**¿Pierdo los datos si actualizo el dashboard?**
No. Los scripts actualizan el `golf_dashboard.html` inyectando los datos nuevos, no lo borran.

**¿Puedo abrir el dashboard sin internet?**
Sí. Todo está embebido en el HTML. Solo necesitas internet para descargar nuevas vueltas de Arccos.

**¿Y si juego fuera de España y el token expira?**
Puedes conseguir el token desde cualquier dispositivo que tenga Chrome — incluso el móvil (aunque es más incómodo). Lo importante es tener acceso a `dashboard.arccosgolf.com`.
