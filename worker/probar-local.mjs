// Prueba del Worker en local, sin tocar GitHub: lee data/ del disco y escribe el resultado en otra carpeta.
// Uso (desde la raíz del repo, con ARCCOS_EMAIL y ARCCOS_PASSWORD en el entorno):
//   node worker/probar-local.mjs <carpeta-de-salida>
// 1. Comprueba que el Worker reproduce una vuelta que ya está en el repo (la más reciente de Arccos).
// 2. Simula la actualización y deja rounds.json y holes.json nuevos en la carpeta de salida.
// No imprime credenciales ni tokens.
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { actualizar, arccos, filaVuelta, hoyosVuelta } from './worker.js';

const salida = process.argv[2];
if (!salida) { console.error('Falta la carpeta de salida'); process.exit(1); }
const env = { ARCCOS_EMAIL: process.env.ARCCOS_EMAIL, ARCCOS_PASSWORD: process.env.ARCCOS_PASSWORD };
const disco = { leer: (p, o) => readFile(p, 'utf8').catch(e => { if (o && o.opcional && e.code === 'ENOENT') return null; throw e; }), guardar: async () => { throw new Error('no se guarda en la prueba'); } };

// 1. Reproducir una vuelta ya cargada
const rounds = JSON.parse(await disco.leer('data/rounds.json'));
const holes = JSON.parse(await disco.leer('data/holes.json'));
const ref = rounds.find(r => !r.src);
const arc = await arccos(env);
const det = await arc.detalle(ref.id);
const fila = filaVuelta(det), hs = hoyosVuelta(det, await arc.pares(ref.id));
const difs = Object.keys(ref).filter(k => JSON.stringify(ref[k]) !== JSON.stringify(fila[k]));
const difsHoyos = JSON.stringify(holes[ref.id]) === JSON.stringify(hs) ? 'idénticos' : 'DISTINTOS';
console.log(`[1] vuelta ${ref.id} (${ref.date}): campos distintos de rounds.json: ${difs.length ? difs.map(k => `${k}: ${ref[k]} -> ${fila[k]}`).join(', ') : 'ninguno'}; hoyos: ${difsHoyos}`);
if (difsHoyos !== 'idénticos') { console.log('    repo  :', JSON.stringify(holes[ref.id])); console.log('    worker:', JSON.stringify(hs)); }

// 2. Simular la actualización (como mucho 50 vueltas, para ver todo lo pendiente)
const t0 = Date.now();
const r = await actualizar(env, disco, { simular: true, max: Number(process.env.MAX || 50) });
console.log(`[2] ${Date.now() - t0} ms`);
await mkdir(salida, { recursive: true });
for (const [p, txt] of Object.entries(r.ficheros || {})) {
  await writeFile(`${salida}/${p.split('/').pop()}`, txt);
  JSON.parse(txt); // que siga siendo JSON válido
}
delete r.ficheros;
console.log(JSON.stringify(r, null, 2));
