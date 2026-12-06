/**
 * Worker «golf-personal» · actualiza los datos del dashboard de golf (Cloudflare Workers, plan gratuito).
 *
 * Fase 1: vueltas de Arccos -> data/rounds.json y data/holes.json (y las corregidas en Arccos, por
 *   data/arccos_sync.json), guardados en el repo con la API de
 * GitHub (rama main, que es la que sirve GitHub Pages). Hace lo mismo que arccos_extractor.py +
 * update_pars.py + update_holes.py + update_rounds.py, pero solo con las vueltas nuevas.
 *
 *   POST /actualizar   cabecera X-Clave = secreto CLAVE. Responde qué ha cargado y cuántas quedan.
 *   GET  /estado       sin clave: última vuelta en Arccos y en el repo (sin datos personales).
 *   Tarea programada   cada noche (wrangler.toml), igual que /actualizar.
 *
 * Secretos (Cloudflare → Workers → golf-personal → Settings → Variables and Secrets):
 *   ARCCOS_EMAIL, ARCCOS_PASSWORD, GITHUB_TOKEN (fine-grained, Contents: write solo en golf-dashboard), CLAVE.
 *
 * Plan gratuito: unas 50 llamadas salientes por ejecución, así que carga como mucho MAX_VUELTAS vueltas
 * cada vez (3 llamadas por vuelta); si hay más, las siguientes entran en la próxima ejecución.
 */

const REPO = 'aaguirre-nuv/golf-dashboard';
const RAMA = 'main';
const ORIGENES = ['https://aaguirre-nuv.github.io'];
const MAX_VUELTAS = 12;

const ARC_AUTH = 'https://authentication.arccosgolf.com';
const ARC_API = 'https://api.arccosgolf.com';
const ARC_CAB = {
  Accept: 'application/json',
  'Content-Type': 'application/json;charset=utf-8',
  Origin: 'https://dashboard.arccosgolf.com',
  Referer: 'https://dashboard.arccosgolf.com/',
  'User-Agent': 'Mozilla/5.0',
};

export default {
  async fetch(request, env, ctx) {
    const origen = request.headers.get('Origin') || '';
    const cors = {
      'Access-Control-Allow-Origin': ORIGENES.includes(origen) ? origen : ORIGENES[0],
      'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, X-Clave',
      'Access-Control-Max-Age': '86400',
      Vary: 'Origin',
    };
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    const url = new URL(request.url);
    try {
      if (url.pathname === '/estado' && request.method === 'GET') {
        return json(await estado(env), 200, cors);
      }
      if (url.pathname === '/actualizar' && request.method === 'POST') {
        if (!env.CLAVE || !iguales(request.headers.get('X-Clave') || '', env.CLAVE)) throw new Fallo(401, 'clave no válida');
        return json(await actualizar(env, repoGitHub(env)), 200, cors);
      }
      return json({ error: 'no encontrado' }, 404, cors);
    } catch (e) {
      const status = e instanceof Fallo ? e.status : 500;
      return json({ error: String((e && e.message) || e) }, status, cors);
    }
  },

  async scheduled(event, env, ctx) {
    ctx.waitUntil(actualizar(env, repoGitHub(env)).then(r => console.log(JSON.stringify(r)), e => console.error(String(e))));
  },
};

/* ============================== actualización ============================== */

// `repo` abstrae dónde se leen y guardan los ficheros: GitHub en el Worker, el disco en las pruebas.
// data/arccos_sync.json guarda el lastModifiedTime de Arccos de cada vuelta cargada: si una vuelta se
// corrige en Arccos después de cargarla, cambia esa fecha y la vuelta se vuelve a cargar.
// La primera vez que no existe, se crea con lo que hay y se recargan las vueltas tocadas en Arccos
// después de CORTE_SEMILLA (justo antes de la primera carga del Worker, el 2026-12-06).
const CORTE_SEMILLA = '2026-12-06T23:00:00Z';
const ms = t => { const n = Date.parse(t || ''); return isNaN(n) ? 0 : n; };

export async function actualizar(env, repo, opciones = {}) {
  const max = opciones.max || MAX_VUELTAS;
  const arc = await arccos(env);
  const lista = (await arc.vueltas()).filter(v => v.isEnded === 'T');

  const roundsTxt = await repo.leer('data/rounds.json');
  const holesTxt = await repo.leer('data/holes.json');
  const syncTxt = await repo.leer('data/arccos_sync.json', { opcional: true });
  const rounds = JSON.parse(roundsTxt);
  const tengo = new Set(rounds.map(r => r.id));
  const sync = syncTxt ? JSON.parse(syncTxt) : {};
  const semilla = !syncTxt;

  // Vueltas corregidas en Arccos después de cargarlas, y vueltas que no están en el repo.
  const corregidas = lista.filter(v => tengo.has(v.roundId) && (semilla
    ? ms(v.lastModifiedTime) >= ms(CORTE_SEMILLA)
    : sync[v.roundId] && ms(v.lastModifiedTime) > ms(sync[v.roundId])));
  const nuevas = lista.filter(v => !tengo.has(v.roundId))
    .sort((a, b) => (a.startTime || '').localeCompare(b.startTime || ''));
  const lote = corregidas.concat(nuevas).slice(0, max);

  const filas = [], hoyos = {}, hechas = new Set();
  for (const v of lote) {
    const det = await arc.detalle(v.roundId);
    if (!det) continue;
    const fila = filaVuelta(det);
    if (!fila) continue;
    const pares = await arc.pares(v.roundId);
    filas.push(fila);
    hechas.add(v.roundId);
    const hs = hoyosVuelta(det, pares);
    if (hs.length) hoyos[fila.id] = hs;
  }

  // Sincronía: las procesadas, y las que ya estaban en el repo sin apuntar (salvo las que quedan por recargar).
  const nuevoSync = { ...sync };
  for (const v of lista) {
    if (hechas.has(v.roundId) || (tengo.has(v.roundId) && !(v.roundId in sync) && !corregidas.includes(v))) nuevoSync[v.roundId] = v.lastModifiedTime || null;
  }
  const syncCambia = JSON.stringify(nuevoSync) !== JSON.stringify(sync);

  const cargadas = filas.filter(f => !tengo.has(f.id)), actualizadas = filas.filter(f => tengo.has(f.id));
  const resumen = f => ({ fecha: f.date, campo: f.course, golpes: f.shots });
  const resultado = {
    ultimaArccos: (lista.map(v => v.startTime || '').sort().pop() || '').slice(0, 10) || null,
    nuevasEncontradas: nuevas.length,
    cargadas: cargadas.map(resumen),
    actualizadas: actualizadas.map(resumen),
    pendientes: corregidas.length + nuevas.length - lote.length,
  };
  if (!filas.length && !syncCambia) return { ...resultado, guardado: false };

  const ficheros = {};
  if (filas.length) {
    // rounds.json: mismo formato y orden que update_rounds.py (más reciente primero, compacto).
    const fuera = new Set(filas.map(f => f.id));
    const todas = rounds.filter(r => !fuera.has(r.id)).concat(filas).sort((a, b) => (b.date || '').localeCompare(a.date || ''));
    ficheros['data/rounds.json'] = JSON.stringify(todas);
    // holes.json se toca como texto, sin reescribirlo entero (es grande y el plan gratuito da poca CPU).
    ficheros['data/holes.json'] = ampliarObjetoJson(holesTxt, hoyos);
  }
  ficheros['data/arccos_sync.json'] = JSON.stringify(nuevoSync);

  const partes = [];
  if (cargadas.length) partes.push(`${cargadas.length} vuelta(s) nueva(s)`);
  if (actualizadas.length) partes.push(`${actualizadas.length} corregida(s) (${actualizadas.map(f => f.date).join(', ')})`);
  const mensaje = partes.length ? `datos: ${partes.join(' y ')} de Arccos` : 'datos: sincronía con Arccos';
  const commit = opciones.simular ? null : await repo.guardar(ficheros, mensaje);
  return { ...resultado, guardado: !opciones.simular, commit, ficheros: opciones.simular ? ficheros : undefined };
}

async function estado(env) {
  const arc = await arccos(env);
  const lista = await arc.vueltas();
  const r = await fetch(`https://raw.githubusercontent.com/${REPO}/${RAMA}/data/rounds.json`, { cf: { cacheTtl: 60 } });
  const rounds = r.ok ? await r.json() : [];
  const enRepo = rounds.filter(x => !x.src).map(x => x.date).sort().pop() || null;
  const tengo = new Set(rounds.map(x => x.id));
  return {
    ultimaArccos: (lista.map(v => v.startTime || '').sort().pop() || '').slice(0, 10) || null,
    ultimaRepo: enRepo,
    pendientes: lista.filter(v => v.isEnded === 'T' && !tengo.has(v.roundId)).length,
  };
}

/* ============================== Arccos ============================== */

export async function arccos(env) {
  if (!env.ARCCOS_EMAIL || !env.ARCCOS_PASSWORD) throw new Fallo(503, 'faltan ARCCOS_EMAIL y ARCCOS_PASSWORD');
  const k = await pedir(`${ARC_AUTH}/accessKeys`, {
    method: 'POST', headers: ARC_CAB,
    body: JSON.stringify({ email: env.ARCCOS_EMAIL, password: env.ARCCOS_PASSWORD, signedInByFacebook: 'F' }),
  }, 'Arccos accessKeys');
  const t = await pedir(`${ARC_AUTH}/tokens`, {
    method: 'POST', headers: ARC_CAB, body: JSON.stringify({ userId: k.userId, accessKey: k.accessKey }),
  }, 'Arccos tokens');
  const uid = k.userId;
  const cab = { ...ARC_CAB, Authorization: `Bearer ${t.token}` };
  const get = (ruta, nombre, opcional) => pedir(ARC_API + ruta, { headers: cab }, nombre, opcional);
  return {
    async vueltas() {
      const j = await get(`/users/${uid}/rounds?limit=1000&roundType=flagship`, 'Arccos rounds');
      return Array.isArray(j) ? j : (j.rounds || []);
    },
    detalle: id => get(`/users/${uid}/rounds/${id}`, 'Arccos vuelta', true),
    async pares(id) {
      const j = await get(`/sga/getDashboardAnalysis/${uid}?goalHcp=-6&roundId=${id}`, 'Arccos pares', true);
      const hs = (j && ((j.overall && j.overall.holeScores) || j.holeScores)) || [];
      const m = {};
      for (const h of hs) if (h && h.par != null) m[h.holeId] = h.par;
      return m;
    },
  };
}

// Resumen de una vuelta, como build_rounds_index (arccos_extractor.py) + update_rounds.py.
export function filaVuelta(d) {
  const fecha = (d.startTime || '').slice(0, 10);
  if (!fecha) return null;
  const hs = (d.holes || []).filter(Boolean);
  const cuenta = f => hs.filter(f).length;
  const fwH = cuenta(h => h.isFairWay === 'T'), fwR = cuenta(h => h.isFairWayRight === 'T'), fwL = cuenta(h => h.isFairWayLeft === 'T');
  return {
    id: d.roundId,
    cid: d.courseId ?? null,
    course: d.courseName || '',
    date: fecha,
    y: +fecha.slice(0, 4),
    m: +fecha.slice(5, 7),
    holes: d.noOfHoles ?? 18,
    shots: hs.reduce((s, h) => s + (h.noOfShots || 0), 0),
    ou: d.overUnder ?? null,
    putts: hs.reduce((s, h) => s + (h.putts || 0), 0),
    gir: cuenta(h => h.isGir === 'T'),
    girT: hs.length,
    fwH, fwR, fwL,
    fwT: fwH + fwR + fwL,
  };
}

// Hoyo a hoyo, como update_holes.py: par real de Arccos y, si falta, estimado por el approachShotId.
export function hoyosVuelta(d, pares) {
  const out = [];
  for (const h of d.holes || []) {
    if (!h) continue;
    let par = pares && pares[h.holeId];
    if (!par) { const a = h.approachShotId; par = a === 1 ? 3 : a === 2 ? 4 : a >= 3 ? 5 : null; }
    out.push({
      h: h.holeId,
      s: h.noOfShots || 0,
      p: h.putts || 0,
      gir: h.isGir === 'T' ? 1 : 0,
      fw: h.isFairWay === 'T' ? 1 : h.isFairWayRight === 'T' ? 2 : h.isFairWayLeft === 'T' ? 3 : 0,
      par,
    });
  }
  return out;
}

// Añade o sustituye claves de un objeto JSON compacto sin parsearlo entero. Sirve para holes.json,
// cuyos valores son listas de objetos planos (sin corchetes dentro).
export function ampliarObjetoJson(txt, nuevos) {
  const trozos = [];
  for (const [k, v] of Object.entries(nuevos)) {
    const clave = JSON.stringify(String(k)), valor = JSON.stringify(v);
    const re = new RegExp(clave.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ':\\[[^\\]]*\\]');
    if (re.test(txt)) txt = txt.replace(re, () => `${clave}:${valor}`);
    else trozos.push(`${clave}:${valor}`);
  }
  if (!trozos.length) return txt;
  const fin = txt.lastIndexOf('}');
  const cuerpo = txt.slice(0, fin).trimEnd();
  return cuerpo + (cuerpo.endsWith('{') ? '' : ',') + trozos.join(',') + '}';
}

/* ============================== GitHub ============================== */

// Lee de la rama y guarda varios ficheros en un solo commit (API de Git Data).
function repoGitHub(env) {
  const API = `https://api.github.com/repos/${REPO}`;
  const cab = () => {
    if (!env.GITHUB_TOKEN) throw new Fallo(503, 'falta GITHUB_TOKEN');
    return { Authorization: `Bearer ${env.GITHUB_TOKEN}`, Accept: 'application/vnd.github+json', 'User-Agent': 'golf-personal-worker', 'X-GitHub-Api-Version': '2022-11-28' };
  };
  let base = null; // commit desde el que se lee y sobre el que se guarda
  const gh = (ruta, init, nombre) => pedir(API + ruta, { ...init, headers: { ...cab(), ...(init && init.headers) } }, nombre);
  return {
    async leer(path, { opcional } = {}) {
      if (!base) base = (await gh(`/git/ref/heads/${RAMA}`, {}, 'GitHub ref')).object.sha;
      const r = await fetch(`${API}/contents/${path}?ref=${base}`, { headers: { ...cab(), Accept: 'application/vnd.github.raw' } });
      if (r.status === 404 && opcional) return null;
      if (!r.ok) throw new Fallo(502, `GitHub ${path}: HTTP ${r.status}`);
      return r.text();
    },
    async guardar(ficheros, mensaje) {
      const commit = await gh(`/git/commits/${base}`, {}, 'GitHub commit');
      const arbol = await gh('/git/trees', {
        method: 'POST',
        body: JSON.stringify({ base_tree: commit.tree.sha, tree: Object.entries(ficheros).map(([path, content]) => ({ path, mode: '100644', type: 'blob', content })) }),
      }, 'GitHub tree');
      const nuevo = await gh('/git/commits', {
        method: 'POST', body: JSON.stringify({ message: mensaje, tree: arbol.sha, parents: [base] }),
      }, 'GitHub nuevo commit');
      // Sin force: si alguien ha subido algo entretanto, falla y se reintenta en la próxima ejecución.
      await gh(`/git/refs/heads/${RAMA}`, { method: 'PATCH', body: JSON.stringify({ sha: nuevo.sha, force: false }) }, 'GitHub ref');
      return nuevo.sha;
    },
  };
}

/* ============================== utilidades ============================== */

class Fallo extends Error {
  constructor(status, mensaje) { super(mensaje); this.status = status; }
}

async function pedir(url, init, nombre, opcional) {
  const r = await fetch(url, init);
  if (!r.ok) {
    if (opcional && (r.status === 404 || r.status >= 500)) return null;
    throw new Fallo(502, `${nombre}: HTTP ${r.status}`);
  }
  return r.json();
}

function json(obj, status, cab) {
  return new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...cab } });
}

function iguales(a, b) {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}
