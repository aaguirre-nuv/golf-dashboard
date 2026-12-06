"""
probar_login.py · Fase 0: ¿se puede entrar en Arccos y en la RFEG con email y contraseña?

Comprueba si un servidor (el Worker o una GitHub Action) podría conseguir tokens por sí solo, sin
copiarlos de DevTools. NO cambia nada: solo lee, no escribe en data/ ni en secrets.json.

Ejecutar desde la raíz del repo:
    python scripts/probar_login.py            # las dos
    python scripts/probar_login.py arccos     # solo Arccos
    python scripts/probar_login.py rfeg       # solo RFEG

Credenciales: se leen de secrets.json (arccos.email / arccos.password, rfeg.email / rfeg.password)
y, si no están, se piden por teclado sin que se vean.

Lo que saca por pantalla y en probar_login_informe.json NO lleva contraseñas, tokens ni cookies:
solo códigos HTTP, nombres de campos, nombres de cookies y cuánto dura cada token. Ese informe es lo
que hay que pasarle a Claude (está en .gitignore igualmente, por si acaso).

Para no arriesgarse a un bloqueo de la cuenta, cada login se intenta como mucho unas pocas veces y
se para al primer éxito o al primer 401/403 claro.
"""

import base64, getpass, json, re, sys, time
from pathlib import Path
from urllib.parse import urljoin

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
INFORME = {"fecha": time.strftime("%Y-%m-%d %H:%M"), "arccos": {}, "rfeg": {}}
SECRETS_PATH = Path("secrets.json")
SECRETS = json.loads(SECRETS_PATH.read_text(encoding="utf-8")) if SECRETS_PATH.exists() else {}


# ── utilidades ────────────────────────────────────────────────────

def log(*a):
    print(*a, flush=True)

def credencial(servicio, campo, oculto=False):
    v = (SECRETS.get(servicio) or {}).get(campo) or ""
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
# No sabemos las rutas de login/refresh. Se buscan en el JavaScript público de app.rfegolf.es
# (como se hizo con golfdirecto en Cuartillos) y solo se prueban las que aparezcan ahí.

RF_APP = "https://app.rfegolf.es/"
RF_API = "https://api.rfegolf.es"
RF_CAB = {"User-Agent": UA, "Accept": "application/json, text/plain, */*", "Accept-Language": "es",
          "Origin": "https://app.rfegolf.es", "Referer": "https://app.rfegolf.es/"}
PALABRAS = re.compile(r"login|logout|signin|sign-in|refresh|token|auth|session|password|me\b|profile|federated", re.I)
PROVEEDORES = ["keycloak", "cognito", "amplify", "firebase", "auth0", "msal", "b2clogin", "okta", "oauth", "openid"]

def descubrir_rfeg():
    R = INFORME["rfeg"]
    r = requests.get(RF_APP, headers={"User-Agent": UA}, timeout=20)
    R["app_status"] = r.status_code
    html = r.text
    scripts = [urljoin(RF_APP, m) for m in re.findall(r'<script[^>]+src="([^"]+)"', html)]
    log(f"[0] app.rfegolf.es: HTTP {r.status_code}, {len(scripts)} scripts")
    textos, vistos = [], set()
    cola = list(scripts)
    while cola and len(vistos) < 40:
        u = cola.pop(0)
        if u in vistos:
            continue
        vistos.add(u)
        try:
            t = requests.get(u, headers={"User-Agent": UA}, timeout=20).text
        except Exception:
            continue
        textos.append(t)
        # trozos cargados bajo demanda (chunks de webpack / vite) del mismo origen
        for m in re.findall(r'["\']((?:\./|/)?[\w./-]*?(?:chunk|main|app|index|runtime)[\w.-]*\.js)["\']', t):
            cola.append(urljoin(u, m))
    todo = "\n".join(textos)
    cadenas = set(re.findall(r'["\'`]((?:https?://[^"\'`\s]{3,120})|(?:/?[a-zA-Z][\w-]*(?:/[\w${}:.-]+){0,6}))["\'`]', todo))
    rutas = sorted(c for c in cadenas if PALABRAS.search(c) and ("/" in c or c.startswith("http")) and len(c) < 120)
    bases = sorted(c for c in cadenas if c.startswith("http") and "rfegolf" in c)
    prov = sorted(p for p in PROVEEDORES if p in todo.lower())
    R["0_descubrimiento"] = {"scripts_leidos": len(vistos), "rutas_candidatas": rutas[:120],
                             "bases_rfegolf": bases[:40], "proveedores_auth_mencionados": prov}
    log(f"   {len(vistos)} ficheros JS, {len(rutas)} rutas candidatas, proveedores: {prov or 'ninguno'}")
    for c in rutas[:60]:
        log("     ", c)
    return rutas

def url_api(c):
    if c.startswith("http"):
        return c
    return RF_API + "/" + c.lstrip("/")

def probar_rfeg():
    R = INFORME["rfeg"]
    log("\n" + "=" * 60 + "\n  RFEG\n" + "=" * 60)
    rutas = descubrir_rfeg()
    login = [c for c in rutas if re.search(r"login|signin|sign-in", c, re.I) and "${" not in c and "logout" not in c.lower()]
    refresh = [c for c in rutas if re.search(r"refresh", c, re.I) and "${" not in c]
    R["candidatas_login"], R["candidatas_refresh"] = login, refresh
    if not login:
        R["conclusion"] = "No aparece ninguna ruta de login en el JavaScript. Mirar el informe (proveedores) y medir a mano."
        log("   ✗ " + R["conclusion"]); return

    email = credencial("rfeg", "email")
    clave = credencial("rfeg", "password", oculto=True)
    s = requests.Session(); s.headers.update(RF_CAB)

    # 1. login: como mucho 4 intentos en total, solo en rutas que salen en su JavaScript
    intentos, ok = 0, None
    cuerpos = [{"email": email, "password": clave}, {"username": email, "password": clave}]
    for c in login:
        for cuerpo in cuerpos:
            if intentos >= 4:
                break
            intentos += 1
            u = url_api(c)
            try:
                r = s.post(u, json=cuerpo, timeout=20)
            except Exception as e:
                R.setdefault("1_login", []).append({"url": u, "error": type(e).__name__}); continue
            j = cuerpo_json(r)
            reg = {"url": u, "campos_enviados": list(cuerpo.keys())[0], "status": r.status_code,
                   "cookies": nombres_cookies(r), "forma": forma(j)}
            R.setdefault("1_login", []).append(reg)
            log(f"[1] POST {u} ({reg['campos_enviados']}): HTTP {r.status_code}  cookies: {reg['cookies']}")
            if r.ok and (reg["cookies"] or buscar_token(j)):
                ok = (u, r, j); break
            if r.status_code in (401, 403, 429):
                break  # credenciales rechazadas o freno: no seguir con esta ruta
        if ok or intentos >= 4:
            break
    if not ok:
        R["conclusion"] = "Ningún login candidato dio sesión. Ver 1_login en el informe."
        log("   ✗ " + R["conclusion"]); return

    u, r, j = ok
    jwt = s.cookies.get("JWT")
    hit = buscar_token(j) if isinstance(j, dict) else None
    if jwt:
        R["jwt"] = jwt_info(jwt)
    elif hit:
        R["jwt"] = {"campo": hit[0], **jwt_info(hit[1])}
        s.headers["Authorization"] = f"Bearer {hit[1]}"
    ref = s.cookies.get("JWT_REFRESH_TOKEN")
    if ref:
        R["jwt_refresh"] = jwt_info(ref)
    log(f"   ✓ sesión. JWT: {R.get('jwt')}  refresh: {R.get('jwt_refresh', 'no hay cookie JWT_REFRESH_TOKEN')}")

    # 2. leer lo que usan los guiones
    fed = (SECRETS.get("rfeg") or {}).get("federated_id")
    if fed:
        r = s.get(f"{RF_API}/federated/{fed}/games", params={"page": 0, "pageSize": 1}, timeout=20)
        jj = cuerpo_json(r)
        R["2_games"] = {"status": r.status_code, "total": (jj or {}).get("total") if isinstance(jj, dict) else None}
        log(f"[2] games: HTTP {r.status_code}  total: {R['2_games']['total']}")
    else:
        R["2_games"] = "sin federated_id en secrets.json"
        log("[2] sin federated_id en secrets.json: no pruebo games")

    # 3. refresh: ¿da un JWT nuevo y rota el refresh?
    for c in refresh[:3]:
        u = url_api(c)
        antes = s.cookies.get("JWT_REFRESH_TOKEN")
        for metodo in ("post", "get"):
            r = getattr(s, metodo)(u, timeout=20)
            reg = {"url": u, "metodo": metodo.upper(), "status": r.status_code, "cookies": nombres_cookies(r)}
            if r.ok:
                reg["refresh_rota"] = (s.cookies.get("JWT_REFRESH_TOKEN") != antes) if antes else None
            R.setdefault("3_refresh", []).append(reg)
            log(f"[3] {metodo.upper()} {u}: HTTP {r.status_code}  cookies: {reg['cookies']}")
            if r.ok:
                break
        if any(x.get("status") == 200 for x in R.get("3_refresh", [])):
            break

    g = R.get("2_games")
    R["conclusion"] = ("OK: se entra con email y contraseña y se leen las vueltas."
                       if isinstance(g, dict) and g.get("status") == 200 else
                       "Hay sesión; falta confirmar la lectura de vueltas (ver 2_games).")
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
