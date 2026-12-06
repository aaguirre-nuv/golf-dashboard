"""
probar_login.py · Fase 0: ¿se puede entrar en Arccos y en la RFEG con email y contraseña?

Comprueba si un servidor (el Worker o una GitHub Action) podría conseguir tokens por sí solo, sin
copiarlos de DevTools. NO cambia nada: solo lee, no escribe en data/ ni en secrets.json.

Ejecutar desde la raíz del repo:
    python scripts/probar_login.py            # las dos
    python scripts/probar_login.py arccos     # solo Arccos
    python scripts/probar_login.py rfeg       # solo RFEG

Credenciales, por este orden: variables de entorno ARCCOS_EMAIL, ARCCOS_PASSWORD, RFEG_EMAIL y
RFEG_PASSWORD (para la sesión de Claude en la nube); secrets.json (arccos.email / arccos.password,
rfeg.email / rfeg.password); y si no, se piden por teclado sin que se vean.

Lo que saca por pantalla y en probar_login_informe.json NO lleva contraseñas, tokens ni cookies:
solo códigos HTTP, nombres de campos, nombres de cookies y cuánto dura cada token. Ese informe es lo
que hay que pasarle a Claude (está en .gitignore igualmente, por si acaso).

Para no arriesgarse a un bloqueo de la cuenta, cada login se intenta una sola vez.
"""

import base64, getpass, json, os, re, sys, time
from pathlib import Path

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
INFORME = {"fecha": time.strftime("%Y-%m-%d %H:%M"), "arccos": {}, "rfeg": {}}
SECRETS_PATH = Path("secrets.json")
SECRETS = json.loads(SECRETS_PATH.read_text(encoding="utf-8")) if SECRETS_PATH.exists() else {}


# ── utilidades ────────────────────────────────────────────────────

def log(*a):
    print(*a, flush=True)

def credencial(servicio, campo, oculto=False):
    v = os.environ.get(f"{servicio}_{campo}".upper()) or (SECRETS.get(servicio) or {}).get(campo) or ""
    if v:
        return v
    pregunta = f"{servicio} · {campo}: "
    return getpass.getpass(pregunta) if oculto else input(pregunta).strip()

def forma(obj, prof=0):
    """Estructura de un JSON sin valores: nombres de campos y tipos."""
    if prof > 3:
        return "…"
    if isinstance(obj, dict):
        return {k: forma(v, prof + 1) for k, v in list(obj.items())[:40]}
    if isinstance(obj, list):
        return [forma(obj[0], prof + 1), f"({len(obj)} elementos)"] if obj else []
    return type(obj).__name__

def jwt_info(tok):
    """Cuánto dura un JWT (exp - iat) y qué campos lleva, sin enseñar el token."""
    try:
        cuerpo = tok.split(".")[1]
        cuerpo += "=" * (-len(cuerpo) % 4)
        p = json.loads(base64.urlsafe_b64decode(cuerpo))
        info = {"campos": sorted(p.keys())}
        if "exp" in p and "iat" in p:
            info["dura_minutos"] = round((p["exp"] - p["iat"]) / 60, 1)
        if "exp" in p:
            info["caduca"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(p["exp"]))
        return info
    except Exception:
        return {"es_jwt": False, "longitud": len(tok or "")}

def cuerpo_json(r):
    try:
        return r.json()
    except Exception:
        return None

def nombres_cookies(r):
    return sorted({c.name for c in r.cookies})

def buscar_token(obj):
    """Primer valor que parezca un token (JWT o campo token/accessToken) en una respuesta."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and (v.startswith("eyJ") or re.search(r"token", k, re.I)) and len(v) > 20:
                return k, v
        for v in obj.values():
            hit = buscar_token(v)
            if hit:
                return hit
    return None


# ── ARCCOS ────────────────────────────────────────────────────────
# Flujo de la app móvil (según proyectos de la comunidad, sin confirmar):
#   1. POST authentication.arccosgolf.com/accessKeys {email, password} -> {userId, accessKey}
#   2. POST authentication.arccosgolf.com/tokens     {userId, accessKey} -> {token}
#   3. GET  api.arccosgolf.com/users/<userId>/rounds con Authorization: Bearer <token>

ARC_AUTH = "https://authentication.arccosgolf.com"
ARC_API = "https://api.arccosgolf.com"
ARC_CAB = {"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json;charset=utf-8",
           "Origin": "https://dashboard.arccosgolf.com", "Referer": "https://dashboard.arccosgolf.com/"}

def probar_arccos():
    R = INFORME["arccos"]
    log("\n" + "=" * 60 + "\n  ARCCOS\n" + "=" * 60)
    email = credencial("arccos", "email")
    clave = credencial("arccos", "password", oculto=True)
    s = requests.Session(); s.headers.update(ARC_CAB)

    # 1. accessKey
    r = s.post(f"{ARC_AUTH}/accessKeys", json={"email": email, "password": clave, "signedInByFacebook": "F"}, timeout=20)
    j = cuerpo_json(r)
    R["1_accessKeys"] = {"status": r.status_code, "forma": forma(j)}
    log(f"[1] accessKeys: HTTP {r.status_code}  campos: {list(j.keys()) if isinstance(j, dict) else type(j).__name__}")
    if not r.ok or not isinstance(j, dict) or not j.get("accessKey"):
        R["conclusion"] = "No se consigue accessKey con email y contraseña."
        log("   ✗ No hay accessKey. Paro aquí (no reintento para no bloquear la cuenta).")
        return
    user_id, access_key = j.get("userId"), j["accessKey"]
    previsto = (SECRETS.get("arccos") or {}).get("user_id")
    R["userId_coincide_con_secrets"] = (str(user_id) == str(previsto)) if previsto else "sin user_id en secrets"
    log(f"   ✓ accessKey recibido (userId coincide con secrets.json: {R['userId_coincide_con_secrets']})")

    # 2. token
    r = s.post(f"{ARC_AUTH}/tokens", json={"userId": user_id, "accessKey": access_key}, timeout=20)
    j = cuerpo_json(r)
    R["2_tokens"] = {"status": r.status_code, "forma": forma(j)}
    hit = buscar_token(j) if isinstance(j, dict) else None
    log(f"[2] tokens: HTTP {r.status_code}  campos: {list(j.keys()) if isinstance(j, dict) else type(j).__name__}")
    if not r.ok or not hit:
        R["conclusion"] = "Hay accessKey pero no se consigue token."
        log("   ✗ Sin token."); return
    token = hit[1]
    R["token"] = {"campo": hit[0], **jwt_info(token)}
    log(f"   ✓ token en '{hit[0]}': {R['token']}")

    # 3. lecturas que usan los guiones
    s.headers["Authorization"] = f"Bearer {token}"
    pruebas = {
        "rounds": (f"/users/{user_id}/rounds", {"limit": 3, "roundType": "flagship"}),
        "bag": (f"/users/{user_id}/bags/{(SECRETS.get('arccos') or {}).get('bag_id', '')}", None),
    }
    ultima = None
    for nombre, (ruta, params) in pruebas.items():
        if nombre == "bag" and ruta.endswith("/"):
            R["3_bag"] = "sin bag_id en secrets.json"; continue
        r = s.get(ARC_API + ruta, params=params, timeout=20)
        j = cuerpo_json(r)
        R[f"3_{nombre}"] = {"status": r.status_code, "forma": forma(j)}
        log(f"[3] {nombre}: HTTP {r.status_code}")
        if nombre == "rounds" and r.ok:
            lista = j if isinstance(j, list) else (j or {}).get("rounds", [])
            if lista:
                ultima = lista[0]
                R["ultima_vuelta"] = {"fecha": (ultima.get("startTime") or "")[:10], "roundId": ultima.get("roundId")}
                log(f"   última vuelta en Arccos: {R['ultima_vuelta']}")
    # 4. pares por hoyo (update_pars.py)
    if ultima and ultima.get("roundId"):
        r = s.get(f"{ARC_API}/sga/getDashboardAnalysis/{user_id}", params={"goalHcp": -6, "roundId": ultima["roundId"]}, timeout=20)
        R["4_pares"] = {"status": r.status_code}
        log(f"[4] pares (sga): HTTP {r.status_code}")
    R["conclusion"] = "OK: se entra con email y contraseña y se leen las vueltas." if R.get("3_rounds", {}).get("status") == 200 else "Token conseguido pero la lectura falla."
    log("   → " + R["conclusion"])


# ── RFEG ──────────────────────────────────────────────────────────
# Rutas leídas en el JavaScript de app.rfegolf.es (2026-12-06):
#   POST api.rfegolf.es/auth/login?realm=FED  {username: <email>, password}  -> cookies JWT y JWT_REFRESH_TOKEN
#   POST api.rfegolf.es/auth/oauth/access_token (sin cuerpo, con las cookies) -> JWT nuevo
#   GET  api.rfegolf.es/users/me                                              -> perfil
#   GET  api.rfegolf.es/federated/<id>/games                                  -> vueltas (rfeg_download.py)

RF_API = "https://api.rfegolf.es"
RF_CAB = {"User-Agent": UA, "Accept": "application/json, text/plain, */*", "Accept-Language": "es",
          "Origin": "https://app.rfegolf.es", "Referer": "https://app.rfegolf.es/"}

def probar_rfeg():
    R = INFORME["rfeg"]
    log("\n" + "=" * 60 + "\n  RFEG\n" + "=" * 60)
    email = credencial("rfeg", "email")
    clave = credencial("rfeg", "password", oculto=True)
    s = requests.Session(); s.headers.update(RF_CAB)

    # 1. login (un solo intento)
    r = s.post(f"{RF_API}/auth/login", params={"realm": "FED"}, json={"username": email, "password": clave}, timeout=20)
    R["1_login"] = {"status": r.status_code, "cookies": nombres_cookies(r), "forma": forma(cuerpo_json(r))}
    log(f"[1] login: HTTP {r.status_code}  cookies: {R['1_login']['cookies']}")
    if not r.ok or not s.cookies.get("JWT"):
        R["conclusion"] = "No se consigue sesión con email y contraseña."
        log("   ✗ " + R["conclusion"]); return
    R["jwt"] = jwt_info(s.cookies.get("JWT"))
    if s.cookies.get("JWT_REFRESH_TOKEN"):
        R["jwt_refresh"] = jwt_info(s.cookies.get("JWT_REFRESH_TOKEN"))
    log(f"   ✓ JWT: {R['jwt']}\n     refresh: {R.get('jwt_refresh', 'sin cookie JWT_REFRESH_TOKEN')}")

    # 2. perfil: ¿de dónde sale el federated_id?
    r = s.get(f"{RF_API}/users/me", timeout=20)
    me = cuerpo_json(r)
    R["2_me"] = {"status": r.status_code, "forma": forma(me)}
    log(f"[2] users/me: HTTP {r.status_code}  campos: {list(me.keys()) if isinstance(me, dict) else type(me).__name__}")

    # 3. vueltas
    fed = (SECRETS.get("rfeg") or {}).get("federated_id") or os.environ.get("RFEG_FEDERATED_ID")
    if fed:
        R["federated_id_en_me"] = bool(isinstance(me, dict) and str(fed) in json.dumps(me))
        r = s.get(f"{RF_API}/federated/{fed}/games", params={"page": 0, "pageSize": 1}, timeout=20)
        jj = cuerpo_json(r)
        R["3_games"] = {"status": r.status_code, "total": jj.get("total") if isinstance(jj, dict) else None,
                        "forma": forma(jj)}
        if isinstance(jj, dict) and jj.get("data"):
            R["ultima_vuelta"] = {"fecha": jj["data"][0].get("date"), "gameId": jj["data"][0].get("gameId")}
        log(f"[3] games: HTTP {r.status_code}  total: {R['3_games']['total']}  última: {R.get('ultima_vuelta')}")
    else:
        R["3_games"] = "sin federated_id (ni en secrets.json ni en RFEG_FEDERATED_ID)"
        log("[3] " + R["3_games"])

    # 4. refresh: ¿da un JWT nuevo y rota el refresh?
    antes_jwt, antes_ref = s.cookies.get("JWT"), s.cookies.get("JWT_REFRESH_TOKEN")
    r = s.post(f"{RF_API}/auth/oauth/access_token", timeout=20)
    R["4_refresh"] = {"status": r.status_code, "cookies": nombres_cookies(r),
                      "jwt_nuevo": s.cookies.get("JWT") != antes_jwt,
                      "refresh_rota": s.cookies.get("JWT_REFRESH_TOKEN") != antes_ref}
    log(f"[4] refresh: {R['4_refresh']}")

    g = R.get("3_games")
    R["conclusion"] = ("OK: se entra con email y contraseña y se leen las vueltas."
                       if isinstance(g, dict) and g.get("status") == 200 else
                       "Hay sesión; falta confirmar la lectura de vueltas (ver 3_games).")
    log("   → " + R["conclusion"])


# ── MAIN ──────────────────────────────────────────────────────────

if __name__ == "__main__":
    cuales = sys.argv[1:] or ["arccos", "rfeg"]
    for nombre, fn in (("arccos", probar_arccos), ("rfeg", probar_rfeg)):
        if nombre in cuales:
            try:
                fn()
            except Exception as e:
                INFORME[nombre]["error"] = f"{type(e).__name__}: {e}"
                log(f"   ✗ Error en {nombre}: {type(e).__name__}: {e}")
    Path("probar_login_informe.json").write_text(json.dumps(INFORME, ensure_ascii=False, indent=2), encoding="utf-8")
    log("\nInforme (sin claves ni tokens) en probar_login_informe.json — pásaselo a Claude.")
