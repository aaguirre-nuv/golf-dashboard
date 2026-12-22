/**
 * Worker «golf-personal» · actualiza los datos del dashboard de golf (Cloudflare Workers, plan gratuito).
 *
 * Fase 1: vueltas de Arccos -> data/rounds.json y data/holes.json (y las corregidas en Arccos, por
 *   data/arccos_sync.json). Fase 2: sus golpes -> data/palos.json (data/palos_rondas.json dice cuáles lleva), guardados en el repo con la API de
 * GitHub (rama main, que es la que sirve GitHub Pages). Hace lo mismo que arccos_extractor.py +
 * update_pars.py + update_holes.py + update_rounds.py, pero solo con las vueltas nuevas.
 *
 *   POST /actualizar        cabecera X-Clave = secreto CLAVE. Responde qué ha cargado y cuántas quedan.
 *   POST /actualizar-rfeg   igual, para la fase 3: vueltas oficiales de la RFEG -> data/handicap_rounds.json.
 *   GET  /estado       sin clave: última vuelta en Arccos y en el repo (sin datos personales).
 *   Tarea programada   cada noche (wrangler.toml), igual que /actualizar.
 *
 * Secretos (Cloudflare → Workers → golf-personal → Settings → Variables and Secrets):
 *   ARCCOS_EMAIL, ARCCOS_PASSWORD, RFEG_EMAIL, RFEG_PASSWORD, CLAVE y
 *   GITHUB_TOKEN (fine-grained, Contents: write solo en golf-dashboard).
 *
 * Plan gratuito: unas 50 llamadas salientes por ejecución, así que carga como mucho MAX_VUELTAS vueltas
 * cada vez (3 llamadas por vuelta); si hay más, las siguientes entran en la próxima ejecución.
 */

const REPO = 'aaguirre-nuv/golf-dashboard';
const RAMA = 'main';
const ORIGENES = ['https://aaguirre-nuv.github.io'];
const MAX_VUELTAS = 12;
const CRON_RFEG = '47 4 * * *';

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
      if ((url.pathname === '/actualizar' || url.pathname === '/actualizar-rfeg') && request.method === 'POST') {
        if (!env.CLAVE || !iguales(request.headers.get('X-Clave') || '', env.CLAVE)) throw new Fallo(401, 'clave no válida');
        const fn = url.pathname === '/actualizar' ? actualizar : actualizarRfeg;
        return json(await fn(env, repoGitHub(env)), 200, cors);
      }
      return json({ error: 'no encontrado' }, 404, cors);
    } catch (e) {
      const status = e instanceof Fallo ? e.status : 500;
      return json({ error: String((e && e.message) || e) }, status, cors);
    }
  },

  // Dos tareas nocturnas (wrangler.toml): Arccos y, media hora después, la RFEG. Cada una en su propia
  // ejecución, porque el plan gratuito limita las llamadas salientes por ejecución.
  async scheduled(event, env, ctx) {
    const fn = event.cron === CRON_RFEG ? actualizarRfeg : actualizar;
    ctx.waitUntil(fn(env, repoGitHub(env)).then(r => console.log(JSON.stringify(r)), e => console.error(String(e))));
  },
};

/* ============================== actualización ============================== */

// `repo` abstrae dónde se leen y guardan los ficheros: GitHub en el Worker, el disco en las pruebas.
// data/arccos_sync.json guarda una firma de cada vuelta cargada, tal como la da la lista de Arccos:
// «lastModifiedTime|roundVersion|noOfShots». Si cambia, la vuelta se vuelve a cargar. Ojo: al corregir
// golpes en la app, Arccos NO cambia ni la fecha ni la versión (medido el 2026-12-06 con la del 28-11),
// pero sí noOfShots. Las firmas antiguas (solo la fecha) se comparan con los golpes de rounds.json.
// La primera vez que no existe, se crea con lo que hay y se recargan las vueltas tocadas en Arccos
// después de CORTE_SEMILLA (justo antes de la primera carga del Worker, el 2026-12-06).
const CORTE_SEMILLA = '2026-12-06T23:00:00Z';
const ms = t => { const n = Date.parse(t || ''); return isNaN(n) ? 0 : n; };
const firma = v => `${v.lastModifiedTime || ''}|${v.roundVersion ?? ''}|${v.noOfShots ?? ''}`;
function cambiada(v, guardada, fila) {
  if (!guardada) return false;
  if (guardada.includes('|')) return guardada !== firma(v);
  return ms(v.lastModifiedTime) > ms(guardada) || (fila && v.noOfShots != null && v.noOfShots !== fila.shots);
}

// Llamadas a Arccos por ejecución para vueltas (plan gratuito: 50 en total, y ~16 se van en entrar,
// la lista, la bolsa y GitHub). Una vuelta nueva o corregida gasta 2 (detalle y pares); una vuelta
// que solo falta en palos.json, 1 (detalle).
const PRESUPUESTO = 34;

export async function actualizar(env, repo, opciones = {}) {
  const max = Math.min(opciones.max || MAX_VUELTAS, Math.floor((opciones.presupuesto || PRESUPUESTO) / 2));
  const arc = await arccos(env);
  const lista = (await arc.vueltas()).filter(v => v.isEnded === 'T');

  const roundsTxt = await repo.leer('data/rounds.json');
  const holesTxt = await repo.leer('data/holes.json');
  const syncTxt = await repo.leer('data/arccos_sync.json', { opcional: true });
  const palosTxt = await repo.leer('data/palos.json', { opcional: true });
  const palosRondasTxt = await repo.leer('data/palos_rondas.json', { opcional: true });
  const rounds = JSON.parse(roundsTxt);
  const tengo = new Set(rounds.map(r => r.id));
  const sync = syncTxt ? JSON.parse(syncTxt) : {};
  const semilla = !syncTxt;
  // palos.json solo se toca si existe palos_rondas.json (qué vueltas lleva ya dentro).
  const conPalos = !!(palosTxt && palosRondasTxt);
  const palos = conPalos ? JSON.parse(palosTxt) : null;
  const enPalos = new Set(conPalos ? JSON.parse(palosRondasTxt) : []);

  // Vueltas corregidas en Arccos después de cargarlas, y vueltas que no están en el repo.
  const porId = new Map(rounds.map(r => [r.id, r]));
  const corregidas = lista.filter(v => tengo.has(v.roundId) && (semilla
    ? ms(v.lastModifiedTime) >= ms(CORTE_SEMILLA)
    : cambiada(v, sync[v.roundId], porId.get(v.roundId))));
  const nuevas = lista.filter(v => !tengo.has(v.roundId))
    .sort((a, b) => (a.startTime || '').localeCompare(b.startTime || ''));
  const lote = corregidas.concat(nuevas).slice(0, max);

  let infoClubs = null;
  const clubs = async () => infoClubs || (infoClubs = infoPalos(await arc.bolsa(env.ARCCOS_BAG_ID || BOLSA)));
  let palosCambia = false;
  const meterEnPalos = async (det, corregida) => {
    if (!conPalos) return;
    const id = det.roundId;
    if (corregida && enPalos.has(id)) quitarDePalos(palos, id, (det.startTime || '').slice(0, 10), rounds);
    anadirAPalos(palos, golpesVuelta(det, await clubs()), id);
    enPalos.add(id);
    palosCambia = true;
  };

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
    await meterEnPalos(det, tengo.has(v.roundId));
  }

  // Vueltas del repo que aún no están en palos.json (p. ej. las cargadas antes de esta fase).
  let palosPendientes = 0;
  if (conPalos) {
    const enArccos = new Set(lista.map(v => v.roundId));
    const faltan = rounds.filter(r => !r.src && enArccos.has(r.id) && !enPalos.has(r.id) && !hechas.has(r.id))
      .sort((a, b) => (a.date || '').localeCompare(b.date || ''));
    const huecos = Math.max(0, (opciones.presupuesto || PRESUPUESTO) - 2 * lote.length);
    for (const r of faltan.slice(0, huecos)) {
      const det = await arc.detalle(r.id);
      if (det) await meterEnPalos(det, false);
    }
    palosPendientes = Math.max(0, faltan.length - huecos);
  }

  // Sincronía: las procesadas, y las que ya estaban en el repo sin apuntar (salvo las que quedan por recargar).
  const nuevoSync = { ...sync };
  for (const v of lista) {
    const id = v.roundId;
    if (hechas.has(id) || (tengo.has(id) && !corregidas.includes(v) && (!(id in sync) || !String(sync[id]).includes('|')))) nuevoSync[id] = firma(v);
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
    palos: conPalos ? { vueltasEnPalos: enPalos.size, pendientes: palosPendientes } : 'sin palos_rondas.json',
  };
  if (!filas.length && !syncCambia && !palosCambia) return { ...resultado, guardado: false };

  const ficheros = {};
  if (filas.length) {
    // rounds.json: mismo formato y orden que update_rounds.py (más reciente primero, compacto).
    const fuera = new Set(filas.map(f => f.id));
    const todas = rounds.filter(r => !fuera.has(r.id)).concat(filas).sort((a, b) => (b.date || '').localeCompare(a.date || ''));
    ficheros['data/rounds.json'] = JSON.stringify(todas);
    // holes.json se toca como texto, sin reescribirlo entero (es grande y el plan gratuito da poca CPU).
    ficheros['data/holes.json'] = ampliarObjetoJson(holesTxt, hoyos);
  }
  if (syncCambia) ficheros['data/arccos_sync.json'] = JSON.stringify(nuevoSync);
  if (palosCambia) {
    ficheros['data/palos.json'] = JSON.stringify(cerrarPalos(palos, await clubs()));
    ficheros['data/palos_rondas.json'] = JSON.stringify([...enPalos].sort((a, b) => a - b));
  }

  const partes = [];
  if (cargadas.length) partes.push(`${cargadas.length} vuelta(s) nueva(s)`);
  if (actualizadas.length) partes.push(`${actualizadas.length} corregida(s) (${actualizadas.map(f => f.date).join(', ')})`);
  if (palosCambia && !filas.length) partes.push('golpes en palos.json');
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

/* ============================== RFEG: hándicap (build_handicap_data.py) ============================== */
// Rutas leídas en el JavaScript de app.rfegolf.es (2026-12-06) y comprobadas con scripts/probar_login.py:
//   POST /auth/login?realm=FED {username, password} -> cookies JWT (30 min) y JWT_REFRESH_TOKEN
//   GET  /users/me -> federatedId
//   GET  /federated/<id>/games?page=&pageSize=  y  /federated/<id>/games/<gameId>  (rfeg_download.py)
// Estado en el repo:
//   data/handicap_whs.json  todas las vueltas WHS con diferencial (sembrado con build_handicap_data.py)
//   data/rfeg_juegos.json   gameId de las partidas ya vistas, tengan diferencial o no
// Las vueltas nuevas se calculan con la misma fórmula que build_handicap_data.py y el Vc/Vs/par de
// data/campos_simulator.json; config.json (asc_overrides, diferenciales_override) se respeta.
const RF_API = 'https://api.rfegolf.es';
const WHS_INICIO = '2020-11-01';
const NOMBRES_RFEG = {"7739": "El Fresnillo - Naturavila", "7772": "La Faisanera Golf", "8818": "Layos", "8828": "Palomarejos Golf", "CBA2": "Infinitum Golf (Lumine)", "CM05": "Real Club de Golf La Herrería", "CM81": "Olivar de la Hinojosa", "CMA5": "Golf Santander", "CM03": "Real Club de Golf de Madrid", "CM52": "El Encín Golf", "CM60": "La Moraleja Golf", "CM61": "La Moraleja Golf", "CM06": "Club de Golf Soto de Viñuelas", "CM07": "Club de Golf Retamares", "CM11": "Club de Campo Villa de Madrid", "CM02": "Club de Golf Somosaguas", "7712": "Club de Golf La Herrería (9H)", "7705": "El Fresnillo 9H", "7743": "Club Deportivo Ávila", "7752": "Golf Barberán", "7765": "Golf Segovia", "7769": "Saldaña Golf", "8816": "Cabanillas Golf", "8834": "Golf Talavera", "8845": "New Club Cabanillas", "9901": "Golf Valdecañas", "9915": "Golf Calatayud", "AM17": "Golf Alicante", "AM25": "Costa Ballena Golf", "AM85": "Golf Benalup", "AM96": "Golf El Saler", "AMC3": "La Manga Club", "AMD5": "Golf Almería", "LV51": "Real Club de Golf El Prat", "MM01": "Real Club de Golf de Sevilla", "-F01": "Real Federación Española", "CMC8": "Circuito Liga Sin Campo", "CM00": "Liga Clubes Sin Campo", "cm00": "Campeonato de Madrid", "cm04": "Golf La Razón", "AM63": "Desert Springs", "AMF8": "Aguilón Golf"};
const BARRAS = { YELLOW: ['AMARILLAS', 'AMARILLA'], WHITE: ['BLANCAS', 'BLANCA'], RED: ['ROJAS', 'ROJA'], BLACK: ['NEGRAS', 'NEGRA'],
  GREEN: ['VERDES', 'VERDE'], ORANGE: ['NARANJAS', 'NARANJA'] };
const BARRAS_PAR = { YELLOW: ['AMARILLAS', 'AMARILLA'], WHITE: ['BLANCAS', 'BLANCA'], RED: ['ROJAS', 'ROJA'], BLUE: ['AZULES', 'AZUL'] };
const MAX_PARTIDAS = 20;
// Ventana (días hacia atrás) en la que se reconcilia con la federación: se re-leen
// las partidas ya guardadas por si el campo las corrigió y se purgan las que el campo
// haya eliminado. Fuera de esta ventana no se toca nada (seguridad).
const RFEG_RECON_DIAS = 45;

async function rfeg(env) {
  if (!env.RFEG_EMAIL || !env.RFEG_PASSWORD) throw new Fallo(503, 'faltan RFEG_EMAIL y RFEG_PASSWORD');
  const cab = { 'User-Agent': 'Mozilla/5.0', Accept: 'application/json, text/plain, */*', 'Accept-Language': 'es',
    Origin: 'https://app.rfegolf.es', Referer: 'https://app.rfegolf.es/' };
  // redirect manual: si la RFEG pone las cookies en una redirección, fetch las perdería al seguirla.
  const r = await fetch(`${RF_API}/auth/login?realm=FED`, { method: 'POST', headers: { ...cab, 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: env.RFEG_EMAIL.trim(), password: env.RFEG_PASSWORD.trim() }), redirect: 'manual' });
  const crudas = typeof r.headers.getSetCookie === 'function' ? r.headers.getSetCookie() : (r.headers.get('Set-Cookie') || '').split(/,(?=\s*[A-Za-z_]+=)/);
  const galletas = crudas.map(c => c.split(';')[0].trim()).filter(c => /^(JWT|JWT_REFRESH_TOKEN)=/.test(c));
  if (!galletas.length) {
    // Diagnóstico sin datos personales: estado, tipo, nombres de cookies y de cabeceras, y el principio del cuerpo.
    const cuerpo = (await r.text().catch(() => '')).replace(/eyJ[\w.-]+/g, '***').slice(0, 160);
    const info = { status: r.status, tipo: r.headers.get('Content-Type'), cookies: crudas.map(c => c.split('=')[0].trim()),
      cabeceras: [...r.headers.keys()], location: r.headers.get('Location'), cuerpo };
    console.log('RFEG login sin JWT', JSON.stringify(info));
    // La RFEG contesta así (200 vacío, sin cookies) cuando el email o la contraseña no cuadran (medido el 2026-12-06).
    throw new Fallo(502, `la RFEG no acepta el email o la contraseña de los secretos RFEG_EMAIL / RFEG_PASSWORD (el email del secreto tiene ${env.RFEG_EMAIL.trim().length} caracteres). Detalle: ` + JSON.stringify(info));
  }
  const con = { headers: { ...cab, Cookie: galletas.join('; ') } };
  const me = await pedir(`${RF_API}/users/me`, con, 'RFEG users/me');
  const fid = me && me.federatedId;
  if (!fid) throw new Fallo(502, 'RFEG: users/me sin federatedId');
  return {
    pagina: n => pedir(`${RF_API}/federated/${fid}/games?page=${n}&pageSize=10`, con, 'RFEG games'),
    partida: id => pedir(`${RF_API}/federated/${fid}/games/${id}`, con, 'RFEG partida', true),
  };
}

// Una partida de la RFEG -> fila WHS, como el bucle de build_handicap_data.py. null si no tiene diferencial.
export function filaWhs(r, campos, config) {
  const fecha = r.date || '';
  if (fecha < WHS_INICIO) return null;
  const sum = r.summary || {};
  const bruto = sum.grossTotal, club = r.clubId || '', barra = r.teeColorType || 'YELLOW';
  const campo = campos[club];
  const tees = (campo && campo.tees) || [];
  const busca = (mapa, defecto) => { const c = mapa[barra] || [barra]; return tees.find(t => c.some(x => (t.tee || '').toUpperCase().includes(x))) || defecto; };
  const t = busca(BARRAS, tees.length === 1 ? tees[0] : tees.find(x => (x.tee || '').toUpperCase().includes('AMARILL')));
  const vc = t ? t.vc : null, vs = t ? t.vs : null;
  const tp = busca(BARRAS_PAR, null);
  const par = tp ? tp.par : (tees.length ? tees[0].par : null);
  const par9 = sum.parTotalAtHole9 || 0, par18 = sum.parTotalAtHole18 || 0;
  const nueve = (par9 > 0 && par18 === 0) || (bruto && bruto < 45);
  const stb = sum.scoreTotal, hj = r.playerHcp;
  const asc = (config.asc_overrides || {})[fecha] || 0;
  let dif;
  if (fecha in (config.diferenciales_override || {})) dif = config.diferenciales_override[fecha];
  else {
    const rba = (par == null || hj == null || stb == null) ? null : par + hj + 36 - stb;
    dif = (rba && vc && vs) ? redondeo1((rba - vc) * 113 / vs - asc) : null;
  }
  if (dif == null || dif < -3 || dif > 35) return null;
  return { gameId: r.gameId, date: fecha, event: r.event || '', campo: NOMBRES_RFEG[club] || (campo && campo.name) || club, clubId: club,
    tee: barra, gross: bruto, stableford: stb, playerHcp: hj, vc, vs, par, asc, diferencial: dif, hcpAfter: r.handicap, is_9holes: !!nueve };
}

// Una partida de la RFEG -> apunte de data/handicap_torneos.json (historial torneo a torneo, sembrado con
// scripts/build_handicap_torneos.py). Entra toda partida oficial, tenga diferencial o no; sin detalle, con nota.
// hcpIni es el hándicap del último apunte con hándicap.
// organizador: la primera regla de data/organizadores.json cuyo patrón case con el nombre del torneo.
export function filaTorneo(g, det, fWhs, campos, hcpPrevio, reglas = []) {
  const club = (det && det.clubId) || g.clubId || null;
  const campo = club ? (NOMBRES_RFEG[club] || (campos[club] && campos[club].name) || club) : null;
  const sum = (det && det.summary) || {};
  const hcpFin = det && det.handicap != null ? det.handicap : null;
  const fila = { fecha: g.date || '', tipo: 'vuelta', evento: (g.event || '').trim(), clubId: club, campo,
    sistema: 'WHS', hcpIni: det ? hcpPrevio : null, hcpFin, stb: sum.scoreTotal ?? null, bruto: sum.grossTotal ?? null,
    hcpJ: det ? (det.playerHcp ?? null) : null, diferencial: fWhs ? fWhs.diferencial : null, gameId: g.gameId };
  fila.variacion = fila.hcpIni != null && hcpFin != null ? redondeo1(hcpFin - fila.hcpIni) : null;
  const regla = reglas.find(r => new RegExp(r.patron, 'i').test(fila.evento));
  fila.organizador = regla ? regla.organizador : null;
  if (regla) fila.organizadorOrigen = 'regla';
  if (!det) fila.nota = 'la RFEG no dio el detalle de la partida';
  return fila;
}

// handicap_rounds.json a partir de todas las filas WHS, como el final de build_handicap_data.py.
export function calcularHandicap(filas, hoy) {
  const whs = filas.map((f, i) => [f, i]).sort((a, b) => (a[0].date < b[0].date ? 1 : a[0].date > b[0].date ? -1 : a[1] - b[1])).map(x => x[0]);
  const cuentan = whs.slice(0, 20), resto = whs.slice(20);
  const orden = cuentan.map((_, i) => i).sort((a, b) => cuentan[a].diferencial - cuentan[b].diferencial || a - b);
  const mejores = new Set(orden.slice(0, 8));
  const difs8 = [...mejores].sort((a, b) => a - b).map(i => cuentan[i].diferencial);
  const base = difs8.length === 8 ? Number((difs8.reduce((a, b) => a + b, 0) / 8).toFixed(3)) : null;
  const corte = new Date(Date.parse(hoy) - 365 * 864e5).toISOString().slice(0, 10);
  const recientes = whs.filter(r => r.hcpAfter && r.date >= corte).map(r => r.hcpAfter);
  const limpia = ({ gameId, ...r }) => r;
  return {
    currentHcp: base ? redondeo1(base) : null,
    hcpBase: base,
    lowest12m: recientes.length ? Math.min(...recientes) : null,
    nCounting: cuentan.length,
    nWithDif: whs.length,
    best8Avg: base,
    best8Difs: [...difs8].sort((a, b) => a - b),
    rounds: cuentan.map((r, i) => ({ ...limpia(r), n: i + 1, inBest8: mejores.has(i), ranking: orden.indexOf(i) + 1, counting: true }))
      .concat(resto.slice(0, 20).map((r, i) => ({ ...limpia(r), n: i + 21, inBest8: false, ranking: null, counting: false }))),
  };
}

export async function actualizarRfeg(env, repo, opciones = {}) {
  const fed = opciones.rfeg || await rfeg(env);
  const whsRaw = await repo.leer('data/handicap_whs.json');
  const filas = JSON.parse(whsRaw);
  const vistosRaw = await repo.leer('data/rfeg_juegos.json');
  const vistos = new Set(JSON.parse(vistosRaw));
  const hoy = opciones.hoy || new Date().toISOString().slice(0, 10);
  const corteRecon = new Date(Date.parse(hoy) - (opciones.reconDias ?? RFEG_RECON_DIAS) * 864e5).toISOString().slice(0, 10);
  // Partidas nuevas (hacia atrás) y, dentro de la ventana de reconciliación, la lista
  // actual de la federación: sirve para corregir y purgar lo que el campo haya cambiado.
  const nuevas = [];
  const fedWin = [];            // resúmenes de la federación con date >= corteRecon
  const fedWinIds = new Set();
  for (let n = 0; n < 5; n++) {
    const pg = await fed.pagina(n);
    const datos = (pg && pg.data) || [];
    if (!datos.length) break;
    for (const g of datos) {
      if (!vistos.has(g.gameId)) nuevas.push(g);
      if ((g.date || '') >= corteRecon) { fedWin.push(g); fedWinIds.add(g.gameId); }
    }
    const masAntigua = datos.reduce((m, g) => ((g.date || '') < m ? (g.date || '') : m), '9999');
    const algoNuevo = datos.some(g => !vistos.has(g.gameId));
    // paramos cuando la página ya es toda anterior a la ventana y sin nada nuevo
    if (masAntigua < corteRecon && !algoNuevo) break;
    if (datos.length < 10) break;
  }
  const resultado = { nuevasEncontradas: nuevas.length, pendientes: 0, cargadas: [], corregidas: [], eliminadas: [] };

  const campos = Object.fromEntries(JSON.parse(await repo.leer('data/campos_simulator.json')).map(c => [c.fedCode, c]));
  const config = JSON.parse((await repo.leer('config.json', { opcional: true })) || '{}');
  const conFila = new Set(filas.map(f => f.gameId));
  const torneosRaw = (await repo.leer('data/handicap_torneos.json', { opcional: true })) || '[]';
  const torneos = JSON.parse(torneosRaw);
  const enTorneos = new Set(torneos.map(t => t.gameId).filter(Boolean));
  const reglas = (JSON.parse((await repo.leer('data/organizadores.json', { opcional: true })) || '{}').reglas) || [];
  const apuntaTorneo = (g, det, f) => {
    if (enTorneos.has(g.gameId)) return;
    const previo = [...torneos].reverse().find(t => t.hcpFin != null && !t.nota && t.fecha <= (g.date || ''));
    torneos.push(filaTorneo(g, det, f, campos, previo ? previo.hcpFin : null, reglas));
    enTorneos.add(g.gameId);
  };
  const quitaTorneo = (gameId) => {
    const i = torneos.findIndex(t => t.gameId === gameId);
    if (i >= 0) torneos.splice(i, 1);
    enTorneos.delete(gameId);
  };
  // Purga: vueltas guardadas dentro de la ventana que la federación ya no lista
  // (el campo las eliminó). Fuera de la ventana no se toca nada. Al salir de 'vistos'
  // se auto-corrige si fue un falso positivo: se recargaría en la próxima ejecución.
  if (fedWin.length) {
    for (let i = filas.length - 1; i >= 0; i--) {
      const f = filas[i];
      if ((f.date || '') >= corteRecon && !fedWinIds.has(f.gameId)) {
        filas.splice(i, 1); conFila.delete(f.gameId); vistos.delete(f.gameId); quitaTorneo(f.gameId);
        resultado.eliminadas.push({ fecha: f.date, evento: f.event, diferencial: f.diferencial });
      }
    }
  }

  // A guardar: partidas de la ventana que aún no están en filas. Cubre tanto las nuevas
  // como las "vistas pero no guardadas" por un fallo anterior (p. ej. una barra/campo que
  // entonces no se reconoció): se reintenta su detalle. Además, las nuevas más antiguas
  // que la ventana (backlog de una importación hacia atrás).
  const budget = opciones.max || MAX_PARTIDAS;
  const porId = new Map();
  for (const g of fedWin) if (!conFila.has(g.gameId)) porId.set(g.gameId, g);
  for (const g of nuevas) if ((g.date || '') < corteRecon && !conFila.has(g.gameId)) porId.set(g.gameId, g);
  const aAnadir = [...porId.values()].sort((a, b) => (a.date || '').localeCompare(b.date || '')).slice(0, budget);
  resultado.pendientes = porId.size - aAnadir.length;
  const recheck = fedWin.filter(g => conFila.has(g.gameId))
    .sort((a, b) => (b.date || '').localeCompare(a.date || '')).slice(0, Math.max(0, budget - aAnadir.length));

  for (const g of aAnadir) {
    const det = await fed.partida(g.gameId);
    vistos.add(g.gameId);
    if (!det) { apuntaTorneo(g, null, null); resultado.cargadas.push({ fecha: g.date, evento: g.event, diferencial: null, nota: 'sin detalle' }); continue; }
    const f = filaWhs({ ...det, gameId: g.gameId }, campos, config);
    if (f && !conFila.has(f.gameId)) { filas.push(f); conFila.add(f.gameId); }
    apuntaTorneo(g, det, f);
    resultado.cargadas.push({ fecha: g.date, evento: g.event, diferencial: f ? f.diferencial : null,
      nota: f ? undefined : (campos[det.clubId] ? 'sin diferencial' : `campo ${det.clubId} sin valor de campo/slope en campos_simulator.json`) });
  }
  // Correcciones in situ: re-leer el detalle de partidas ya guardadas de la ventana y
  // sustituir la fila si cambió (mismo gameId). Si ya no da diferencial válido, se quita.
  for (const g of recheck) {
    const det = await fed.partida(g.gameId);
    if (!det) continue;
    const f = filaWhs({ ...det, gameId: g.gameId }, campos, config);
    const idx = filas.findIndex(x => x.gameId === g.gameId);
    if (idx < 0) continue;
    if (!f) {
      filas.splice(idx, 1); conFila.delete(g.gameId); vistos.delete(g.gameId); quitaTorneo(g.gameId);
      resultado.eliminadas.push({ fecha: g.date, evento: g.event, diferencial: null, nota: 'sin diferencial tras corrección' });
    } else if (JSON.stringify(f) !== JSON.stringify(filas[idx])) {
      const antes = filas[idx].diferencial;
      filas[idx] = f;
      quitaTorneo(g.gameId); apuntaTorneo(g, det, f);   // refresca también el torneo
      resultado.corregidas.push({ fecha: g.date, evento: g.event, diferencial: f.diferencial, anterior: antes });
    }
  }

  // ¿Cambió algo realmente? Se compara el contenido final con lo leído, así un reintento
  // que vuelve a fallar (ya estaba en 'vistos') no provoca un commit vacío.
  const whsNuevo = JSON.stringify(filas);
  const torneosNuevo = JSON.stringify(torneos.sort((a, b) => a.fecha.localeCompare(b.fecha)), null, 1);
  const vistosNuevo = JSON.stringify([...vistos].sort((a, b) => a - b));
  const huboCambios = whsNuevo !== whsRaw || torneosNuevo !== torneosRaw || vistosNuevo !== vistosRaw;
  if (!huboCambios) return { ...resultado, guardado: false };
  const hcp = calcularHandicap(filas, hoy);
  resultado.handicap = hcp.currentHcp;
  // Serie histórica del hándicap (slim [{date, hcp}]): conserva los puntos antiguos
  // sembrados y añade/actualiza los de cada vuelta WHS por fecha.
  const histPrev = JSON.parse((await repo.leer('data/handicap_history.json', { opcional: true })) || '[]');
  const histMap = new Map(histPrev.map(p => [p.date, p.hcp]));
  for (const f of filas) {
    if (f.date && f.hcpAfter != null) histMap.set(f.date, f.hcpAfter);
  }
  // Quita de la serie los puntos recientes que quedan huérfanos al eliminar una vuelta
  // (dentro de la ventana; los puntos antiguos sembrados no se tocan).
  for (const e of resultado.eliminadas) {
    if (e.fecha && e.fecha >= corteRecon && !filas.some(f => f.date === e.fecha)) histMap.delete(e.fecha);
  }
  const historia = [...histMap.entries()]
    .map(([date, hcp]) => ({ date, hcp }))
    .sort((a, b) => a.date.localeCompare(b.date));
  const ficheros = {
    'data/handicap_rounds.json': JSON.stringify(hcp, null, 2),
    'data/handicap_whs.json': whsNuevo,
    'data/handicap_history.json': JSON.stringify(historia),
    'data/handicap_torneos.json': torneosNuevo,
    'data/rfeg_juegos.json': vistosNuevo,
  };
  const partes = [];
  if (resultado.cargadas.length) partes.push(`${resultado.cargadas.length} nueva(s)`);
  if (resultado.corregidas.length) partes.push(`${resultado.corregidas.length} corregida(s)`);
  if (resultado.eliminadas.length) partes.push(`${resultado.eliminadas.length} eliminada(s)`);
  const mensaje = `datos RFEG: ${partes.join(', ') || 'sin cambios'} (hándicap ${hcp.currentHcp})`;
  const commit = opciones.simular ? null : await repo.guardar(ficheros, mensaje);
  return { ...resultado, guardado: !opciones.simular, commit, ficheros: opciones.simular ? ficheros : undefined };
}

/* ============================== Arccos ============================== */

export async function arccos(env) {
  if (!env.ARCCOS_EMAIL || !env.ARCCOS_PASSWORD) throw new Fallo(503, 'faltan ARCCOS_EMAIL y ARCCOS_PASSWORD');
  const k = await pedir(`${ARC_AUTH}/accessKeys`, {
    method: 'POST', headers: ARC_CAB,
    body: JSON.stringify({ email: env.ARCCOS_EMAIL.trim(), password: env.ARCCOS_PASSWORD.trim(), signedInByFacebook: 'F' }),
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
    bolsa: bag => get(`/users/${uid}/bags/${bag}`, 'Arccos bolsa'),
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

/* ============================== palos (update_palos.py) ============================== */
// Bolsa de Arccos de la que salen los palos (la de arccos_data/clubs.json). Se puede cambiar con ARCCOS_BAG_ID.
const BOLSA = '9486';
// clubType de Arccos -> nombre; los hierros van del 5 al 11, donde 11 = PW.
const NOMBRE_PALO = { 1: 'Driver', 2: '3M', 3: '5M', 35: '3H', 47: '50°', 5: '4i', 6: '5i', 7: '6i', 8: '7i', 9: '8i', 10: '9i',
  11: 'PW', 42: 'PW', 43: 'AW', 52: '55°', 44: '55°', 56: '55°', 45: '60°', 12: 'Putter' };
const CANONICO = { 52: 52, 44: 52, 56: 52, 11: 11, 42: 11 };
const ORDEN_PALO = { Driver: 1, '3M': 2, '5M': 3, '3H': 4, '5i': 5, '6i': 6, '7i': 7, '8i': 8, '9i': 9, PW: 10,
  AW: 11, '50°': 12, '55°': 13, '60°': 14, '4i': 15 };

// round(x, 1) de Python: al decimal más próximo y, en empate exacto, al par.
// Solo hay empate exacto si x acaba en ,25 o ,75 (los únicos ,x5 que existen tal cual en binario);
// en el resto, toFixed redondea con el valor exacto, como Python.
export function redondeo1(x) {
  if (Number.isInteger(x * 4) && !Number.isInteger(x * 2)) { const f = Math.floor(x * 10); return (f % 2 === 0 ? f : f + 1) / 10; }
  return Number(x.toFixed(1));
}

// Smart Distance: media del 70 % central (quita el 15 % de abajo y el de arriba).
export function smartDistance(ds) {
  if (!ds.length) return null;
  const s = [...ds].sort((a, b) => a - b), n = s.length;
  const media = v => redondeo1(v.reduce((a, b) => a + b, 0) / v.length);
  if (n < 5) return media(s);
  const corte = Math.max(1, Math.floor(n * 0.15));
  const t = s.slice(corte, n - corte);
  return t.length ? media(t) : media(s);
}

export function infoPalos(bolsa) {
  const info = {};
  for (const c of (bolsa && bolsa.clubs) || []) {
    const tipo = CANONICO[c.clubType] ?? c.clubType;
    const nombre = NOMBRE_PALO[tipo] || `T${tipo}`;
    const make = c.clubMakeOther || `Make#${c.clubMakeId}`, model = c.clubModelOther || `Model#${c.clubModelId}`;
    const fin = (c.endDate || '').slice(0, 10) || null;
    info[String(c.clubId)] = { type: tipo, name: nombre, make, model, startDate: (c.startDate || '').slice(0, 10), endDate: fin,
      active: !c.endDate, order: ORDEN_PALO[nombre] ?? 99, key: `${tipo}_${make}_${model}`.replace(/ /g, '_') };
  }
  return info;
}

// Golpes válidos de una vuelta: no ignorados, de 60 m o más, sin putter y con palo de la bolsa.
export function golpesVuelta(det, info) {
  const fecha = (det.startTime || '').slice(0, 10), out = [];
  if (!fecha) return out;
  for (const h of det.holes || []) {
    if (!h) continue;
    for (const g of h.shots || []) {
      if (g.shouldIgnore === 'T' || !g.distance || g.distance < 60 || g.clubType === 12) continue;
      const c = info[String(g.clubId)];
      if (c) out.push({ club: c, dist: redondeo1(g.distance), fecha });
    }
  }
  return out;
}

// Palos a los que se han añadido o quitado golpes: solo esos se reordenan y recalculan (poca CPU).
const TOCADOS = new WeakSet();

// Los golpes nuevos llevan el id de la vuelta como tercer elemento ([distancia, fecha, id]), para poder
// quitarlos si la vuelta se corrige. El dashboard solo lee los dos primeros.
export function anadirAPalos(palos, golpes, id) {
  for (const g of golpes) {
    const p = palos[g.club.key] || (palos[g.club.key] = { clubKey: g.club.key, shots: [] });
    p.shots.push([g.dist, g.fecha, id]);
    TOCADOS.add(p);
  }
}

// Quita los golpes de una vuelta. Los antiguos (sin id) se quitan por fecha solo si ese día no hay
// otra vuelta de Arccos, para no llevarse golpes de otra.
export function quitarDePalos(palos, id, fecha, rounds) {
  const solaEseDia = rounds.filter(r => !r.src && r.date === fecha).length <= 1;
  for (const p of Object.values(palos)) {
    const antes = p.shots.length;
    p.shots = p.shots.filter(s => !(s[2] === id || (s.length < 3 && solaEseDia && s[1] === fecha)));
    if (p.shots.length !== antes) TOCADOS.add(p);
  }
}

const ordenados = v => { for (let i = 1; i < v.length; i++) if (v[i - 1][1] > v[i][1]) return false; return true; };

// Recalcula nShots y smartAll, pone los datos del palo que da la bolsa y ordena como update_palos.py.
export function cerrarPalos(palos, info) {
  const meta = {};
  for (const c of Object.values(info)) if (!meta[c.key] || c.startDate > meta[c.key].startDate) meta[c.key] = c;
  const out = [];
  for (const [k, p] of Object.entries(palos)) {
    if (!p.shots.length) continue;
    const m = meta[k];
    const tocado = TOCADOS.has(p) || p.nShots == null;
    const shots = !tocado || ordenados(p.shots) ? p.shots
      : p.shots.map((s, i) => [s, i]).sort((a, b) => (a[0][1] < b[0][1] ? -1 : a[0][1] > b[0][1] ? 1 : a[1] - b[1])).map(x => x[0]);
    const base = m ? { type: m.type, name: m.name, make: m.make, model: m.model, startDate: m.startDate, endDate: m.endDate, active: m.active, order: m.order }
      : { type: p.type, name: p.name, make: p.make, model: p.model, startDate: p.startDate, endDate: p.endDate, active: p.active, order: p.order };
    out.push([k, { clubKey: k, ...base, nShots: shots.length, smartAll: tocado ? smartDistance(shots.map(s => s[0])) : p.smartAll, shots }]);
  }
  out.sort((a, b) => (a[1].order ?? 99) - (b[1].order ?? 99) || (a[1].active ? 0 : 1) - (b[1].active ? 0 : 1) ||
    ((a[1].startDate || '') < (b[1].startDate || '') ? -1 : (a[1].startDate || '') > (b[1].startDate || '') ? 1 : 0));
  return Object.fromEntries(out);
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
