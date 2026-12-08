// Prueba del historial torneo a torneo en el Worker, sin llamar a la RFEG ni a GitHub: simula dos partidas nuevas
// (una con detalle, copia de la de Saldaña con otra fecha, y otra sin detalle) y enseña lo que escribiría.
// Uso, desde la raíz del repo:  node worker/probar-torneos.mjs
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
const raiz = process.argv[2] || process.cwd();
const { actualizarRfeg } = await import(pathToFileURL(raiz + '/worker/worker.js'));
const disco = { leer: (p, o) => readFile(raiz + '/' + p, 'utf8').catch(e => { if (o && o.opcional && e.code === 'ENOENT') return null; throw e; }) };
const det = JSON.parse(await readFile(raiz + '/rfeg_data/vueltas_detalle.json', 'utf8')).find(d => d.gameId === 17054355);
const nueva = { gameId: 99000001, date: '2026-12-06', event: 'CUARTILLOS LIGA 2027 - PRUEBA LOCAL', clubId: det.clubId };
const rota = { gameId: 99000002, date: '2026-12-07', event: 'PRUEBA SIN DETALLE', clubId: '8818' };
const fed = { pagina: async n => ({ data: n === 0 ? [rota, nueva] : [] }),
  partida: async id => id === 99000001 ? { ...det, date: nueva.date, event: nueva.event, handicap: 7.5 } : null };
const r = await actualizarRfeg({}, disco, { rfeg: fed, simular: true, hoy: '2026-12-08' });
const t = JSON.parse(r.ficheros['data/handicap_torneos.json']);
const antes = JSON.parse(await readFile(raiz + '/data/handicap_torneos.json', 'utf8'));
console.log('apuntes antes', antes.length, 'después', t.length);
console.log(JSON.stringify(t.slice(-3), null, 0));
console.log('cargadas', JSON.stringify(r.cargadas));
