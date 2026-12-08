// Prueba de pantalla del historial torneo a torneo, en Chromium sin ventana, a tamaño de móvil y de escritorio.
// No toca nada fuera de la máquina: la app se sirve en local.
// Uso, desde la raíz del repo, con la app servida en http://localhost:8765 (python -m http.server 8765):
//   node scripts/probar_historial_torneos.mjs <ruta de playwright-core> [carpeta para capturas]
import { createRequire } from 'node:module';
const [pw, capturas] = process.argv.slice(2);
if (!pw) { console.error('Falta la ruta de playwright-core'); process.exit(2); }
const { chromium } = createRequire(import.meta.url)(pw);
const URL = process.env.URL_APP || 'http://localhost:8765/golf_dashboard.html';

const nav = await chromium.launch();
let fallos = 0;
for (const [nombre, vp] of [['movil', { width: 390, height: 844 }], ['escritorio', { width: 1280, height: 900 }]]) {
  const p = await nav.newPage({ viewport: vp });
  const errores = [];
  p.on('pageerror', e => errores.push(e.message));
  p.on('console', m => { if (m.type() === 'error') errores.push(m.text()); });
  await p.goto(URL, { waitUntil: 'networkidle' });
  // Desde la portada: tocar la curva tiene que llevar al historial
  await p.waitForSelector('.pt-spark', { timeout: 15000 });
  await p.click('.pt-spark');
  await p.waitForSelector('#ht-body details', { timeout: 15000 });
  await p.waitForTimeout(800);
  const r = await p.evaluate(() => {
    const pag = document.getElementById('page-handicap');
    const caja = document.getElementById('hcp-historial').getBoundingClientRect();
    const anios = [...document.querySelectorAll('#ht-body details')];
    const abierto = anios.filter(d => d.open).map(d => d.querySelector('.ht-y').textContent);
    const filas = document.querySelectorAll('#ht-body .ht-row').length;
    const desbordan = [...document.querySelectorAll('#ht-body .ht-row')].filter(f => f.scrollWidth > f.clientWidth + 1).length;
    return { paginaActiva: pag.classList.contains('active'), historialVisible: caja.top < innerHeight && caja.bottom > 0,
      sub: document.getElementById('ht-sub').textContent, anios: anios.length, abierto,
      primerAnio: anios[0] && anios[0].querySelector('summary').innerText.replace(/\s+/g, ' '),
      ultimoAnio: anios.at(-1) && anios.at(-1).querySelector('summary').innerText.replace(/\s+/g, ' '),
      filas, desbordan, anchoPagina: document.documentElement.scrollWidth };
  });
  // Filtro por organizador: las filas tienen que ser exactamente las de ese organizador en el JSON
  const datos = await (await fetch(URL.replace(/[^/]*$/, 'data/handicap_torneos.json'))).json();
  for (const org of ['Cuartillos', '__sin']) {
    await p.selectOption('#ht-org', org);
    const esperado = datos.filter(f => f.tipo === 'vuelta' && (org === '__sin' ? !f.organizador : f.organizador === org)).length;
    const visto = await p.evaluate(() => ({ filas: document.querySelectorAll('#ht-body .ht-row').length, sub: document.getElementById('ht-sub').textContent,
      opciones: document.querySelectorAll('#ht-org option').length }));
    console.log(`[${nombre}] filtro ${org}: ${visto.filas} filas (esperadas ${esperado}) · ${visto.sub} · ${visto.opciones} opciones`);
    if (visto.filas !== esperado) fallos++;
  }
  await p.selectOption('#ht-org', '');
  console.log(`[${nombre}]`, JSON.stringify(r));
  if (!r.paginaActiva || !r.historialVisible || r.anios < 19 || r.filas !== 328 || r.desbordan || r.anchoPagina > vp.width + 1) fallos++;
  if (errores.length) { console.log(`[${nombre}] errores de consola:`, errores); fallos++; }
  if (capturas) {
    await p.selectOption('#ht-org', 'Cuartillos');
    await p.evaluate(() => document.getElementById('hcp-historial').scrollIntoView());
    await p.screenshot({ path: `${capturas}/historial-${nombre}.png` });
  }
  await p.close();
}
await nav.close();
console.log(fallos ? `FALLOS: ${fallos}` : 'Todo bien');
process.exit(fallos ? 1 : 0);
