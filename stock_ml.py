#!/usr/bin/env python3
"""
Revisión diaria de stock: deja ACTIVAS en Mercado Libre solo las publicaciones cuyo
producto tiene MÁS de N piezas en SYSCOM (N = ml_stock_minimo_activo, 20 por defecto).

  - Activa con N piezas o menos en SYSCOM      -> la PAUSA
  - Pausada por esta rutina y vuelve a tener > N -> la REACTIVA
  - Pausada por ti (a mano) u otra causa         -> no la toca
  - Sin SKU "SYS-<id>" (no viene de SYSCOM)      -> no la toca

Uso:
  python stock_ml.py revisar            -> SIMULACIÓN: muestra qué pausaría/reactivaría
  python stock_ml.py revisar --real     -> aplica los cambios
  python stock_ml.py auth               -> autorización aparte para GitHub (no toca tokens_ml.json)
  python stock_ml.py auth "<URL>"       -> muestra el refresh token para el secreto ML_REFRESH_TOKEN

En GitHub Actions lee los secretos de variables de entorno:
  SYSCOM_TOKEN, ML_CLIENT_ID, ML_CLIENT_SECRET, ML_REFRESH_TOKEN
y escribe el refresh token nuevo en el archivo indicado por ML_REFRESH_OUT
(Mercado Libre entrega uno nuevo en cada renovación y el anterior deja de servir).
"""
import base64
import datetime as dt
import hashlib
import json
import os
import secrets
import sys
import time
import urllib.parse

import publicar as P

ESTADO = os.path.join(P.BASE, "pausados_stock.json")   # publicaciones que pausó esta rutina
PKCE_GH = os.path.join(P.BASE, ".pkce_github.json")


# ------------------------------------------------------------------ config
def cargar_config():
    cfg = P.leer_json(P.CONFIG) or {}
    base = P.leer_json(os.path.join(P.BASE, "config.catalogo.json")) or {}
    for k, v in base.items():
        cfg.setdefault(k, v)
    env = {
        "syscom_token": "SYSCOM_TOKEN",
        "ml_client_id": "ML_CLIENT_ID",
        "ml_client_secret": "ML_CLIENT_SECRET",
    }
    for k, var in env.items():
        if os.environ.get(var):
            cfg[k] = os.environ[var].strip()
    cfg.setdefault("ml_redirect_uri", "https://www.google.com/")
    cfg.setdefault("ml_stock_minimo_activo", 20)
    return cfg


def token_syscom(cfg):
    t = (cfg.get("syscom_token") or "").strip()
    if t.lower().startswith("bearer "):
        t = t[7:].strip()
    if not t or t.count(".") != 2 or " " in t:
        sys.exit("ERROR: falta el token de SYSCOM o está mal copiado (secreto SYSCOM_TOKEN).")
    return t


# ------------------------------------------------- Mercado Libre (GitHub)
class MLEnv(P.ML):
    """Igual que publicar.ML, pero con el refresh token del secreto ML_REFRESH_TOKEN."""

    def __init__(self, cfg):
        self.cfg = cfg
        rt = (os.environ.get("ML_REFRESH_TOKEN") or "").strip()
        if not rt:
            sys.exit("ERROR: falta el secreto ML_REFRESH_TOKEN. Ver LEEME (Revisión diaria de stock).")
        self.tok = {"refresh_token": rt, "expira": 0}

    def _refrescar(self):
        st, body, _ = P.http("POST", f"{P.ML_API}/oauth/token", {
            "grant_type": "refresh_token",
            "client_id": self.cfg["ml_client_id"],
            "client_secret": self.cfg["ml_client_secret"],
            "refresh_token": self.tok["refresh_token"],
        }, form=True)
        if st != 200:
            sys.exit(f"ERROR: Mercado Libre no renovó el token ({st}): {body}. "
                     "Genera uno nuevo con: python stock_ml.py auth")
        self.tok = {
            "access_token": body["access_token"],
            "refresh_token": body.get("refresh_token") or self.tok["refresh_token"],
            "user_id": body.get("user_id"),
            "expira": time.time() + int(body.get("expires_in", 21600)),
        }
        salida = os.environ.get("ML_REFRESH_OUT")
        if salida:  # el workflow lo guarda de vuelta como secreto
            with open(salida, "w", encoding="utf-8") as f:
                f.write(self.tok["refresh_token"])
        P.log("Token de Mercado Libre renovado.")


def cliente_ml(cfg):
    if os.environ.get("ML_REFRESH_TOKEN"):
        return MLEnv(cfg)
    return P.ML(cfg)  # uso local: tokens_ml.json de publicar.py


# ------------------------------------------------------------- consultas
def mis_publicaciones(ml):
    st, me = ml.req("GET", "/users/me")
    if st != 200:
        sys.exit(f"ERROR: no se pudo leer tu usuario de ML ({st}): {me}")
    uid = me["id"]
    ids = []
    for estado in ("active", "paused"):
        offset = 0
        while True:
            st, body = ml.req("GET", f"/users/{uid}/items/search?status={estado}&offset={offset}&limit=50")
            if st != 200:
                sys.exit(f"ERROR al listar publicaciones ({st}): {body}")
            res = body.get("results", [])
            ids += res
            offset += len(res)
            if not res or offset >= body.get("paging", {}).get("total", 0) or offset >= 1000:
                break
    items = []
    for i in range(0, len(ids), 20):
        lote = ",".join(ids[i:i + 20])
        st, body = ml.req("GET", f"/items?ids={lote}&attributes=id,title,status,sub_status,"
                                 f"seller_custom_field,attributes,available_quantity,permalink")
        if st != 200:
            sys.exit(f"ERROR al leer publicaciones ({st}): {body}")
        items += [x["body"] for x in body if x.get("code") == 200]
    return items


def syscom_id(item):
    sku = ""
    for a in item.get("attributes") or []:
        if a.get("id") == "SELLER_SKU":
            sku = a.get("value_name") or ""
    sku = sku or item.get("seller_custom_field") or ""
    sku = sku.strip().upper()
    if sku.startswith("SYS-") and sku[4:].isdigit():
        return sku[4:]
    return None


def _buscar_stock(obj):
    """Busca un campo de existencia en la respuesta de SYSCOM, venga como venga."""
    claves = ("stockQuantity", "total_existencia", "existencia", "stock", "existencias")
    if isinstance(obj, dict):
        for k in claves:
            if k in obj and not isinstance(obj[k], (dict, list)):
                return P.stock_num(obj[k])
        for k in claves:
            v = obj.get(k)
            if isinstance(v, dict):  # p. ej. {"nuevo": 25, ...}
                nums = [P.stock_num(x) for x in v.values() if not isinstance(x, (dict, list))]
                if nums:
                    return sum(nums)
    return None


def stock_syscom(sy, pid, cache):
    if pid in cache:
        return cache[pid]
    det = sy.tool("detalle_producto", {"product_id": pid})
    st = _buscar_stock(det)
    if st is None:
        modelo = det.get("model") or det.get("modelo") if isinstance(det, dict) else None
        if modelo:
            res = sy.tool("search_syscom_products", {"queries": [modelo], "maxResults": 20})
            for p in res.get("products", []):
                if str(p.get("id")) == pid:
                    st = P.stock_num(p.get("stockQuantity")) if p.get("inStock", True) else 0
    cache[pid] = st
    return st


# --------------------------------------------------------------- revisar
def cmd_revisar(cfg, real):
    P.LOG_FILE = None
    minimo = int(cfg["ml_stock_minimo_activo"])
    modo = "REAL" if real else "SIMULACIÓN"
    P.log(f"=== Revisión de stock ({modo}) — activas solo con más de {minimo} piezas en SYSCOM ===")

    ml = cliente_ml(cfg)
    sy = P.Syscom(token_syscom(cfg))
    pausados = set(P.leer_json(ESTADO, []))
    cache = {}
    res = {"pausar": [], "reactivar": [], "sin_sku": [], "sin_dato": [], "errores": []}

    for it in mis_publicaciones(ml):
        iid, titulo, status = it["id"], it.get("title", "")[:60], it.get("status")
        pid = syscom_id(it)
        if not pid:
            res["sin_sku"].append(iid)
            continue
        try:
            st = stock_syscom(sy, pid, cache)
        except Exception as e:  # un producto con error no detiene la revisión
            res["errores"].append(f"{iid} SYS-{pid}: {e}")
            continue
        if st is None:
            res["sin_dato"].append(f"{iid} SYS-{pid}")
            continue

        if status == "active" and st <= minimo:
            accion, nuevo = "pausar", "paused"
        elif status == "paused" and iid in pausados and st > minimo:
            accion, nuevo = "reactivar", "active"
        else:
            continue

        P.log(f"{accion.upper():9} {iid}  SYSCOM={st:>4}  {titulo}")
        if real:
            body = {"status": nuevo}
            if nuevo == "active" and not it.get("available_quantity"):
                body["available_quantity"] = max(1, min(st, int(cfg.get("cantidad_max_publicada", 5))))
            code, resp = ml.req("PUT", f"/items/{iid}", body)
            if code != 200:
                res["errores"].append(f"{iid} ({accion}) ML {code}: {json.dumps(resp, ensure_ascii=False)[:300]}")
                continue
            (pausados.add if nuevo == "paused" else pausados.discard)(iid)
        res[accion].append(iid)

    if real:
        P.guardar_json(ESTADO, sorted(pausados))

    P.log(f"Resumen: {len(res['pausar'])} pausadas, {len(res['reactivar'])} reactivadas, "
          f"{len(res['sin_sku'])} sin SKU de SYSCOM (no se tocan), "
          f"{len(res['sin_dato'])} sin dato de stock, {len(res['errores'])} errores.")
    for k in ("sin_dato", "errores"):
        for x in res[k]:
            P.log(f"  {k}: {x}")
    if res["errores"]:
        sys.exit(1)


# ------------------------------------------------------------------ auth
def cmd_auth(cfg, args):
    """Autorización aparte para GitHub: no sobrescribe tokens_ml.json de tu PC."""
    if not args:
        ver = secrets.token_urlsafe(64)[:96]
        ch = base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).decode().rstrip("=")
        state = secrets.token_hex(12)
        P.guardar_json(PKCE_GH, {"verifier": ver, "state": state}, privado=True)
        url = P.ML_AUTH + "?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": cfg["ml_client_id"],
            "redirect_uri": cfg["ml_redirect_uri"], "state": state,
            "code_challenge": ch, "code_challenge_method": "S256",
        })
        print("1) Abre este enlace y autoriza la aplicación:\n\n" + url)
        print('\n2) Copia la dirección a la que te llevó y ejecuta:\n   python stock_ml.py auth "<URL>"')
        return
    q = urllib.parse.parse_qs(urllib.parse.urlparse(args[0]).query)
    pk = P.leer_json(PKCE_GH) or {}
    if q.get("state", [""])[0] != pk.get("state"):
        sys.exit("El 'state' no coincide. Vuelve a empezar con: python stock_ml.py auth")
    st, body, _ = P.http("POST", f"{P.ML_API}/oauth/token", {
        "grant_type": "authorization_code", "client_id": cfg["ml_client_id"],
        "client_secret": cfg["ml_client_secret"], "code": q["code"][0],
        "redirect_uri": cfg["ml_redirect_uri"], "code_verifier": pk["verifier"],
    }, form=True)
    if st != 200 or not body.get("refresh_token"):
        sys.exit(f"Mercado Libre no entregó el token ({st}): {body}")
    os.remove(PKCE_GH)
    print("\nListo. Pega este valor en GitHub como secreto ML_REFRESH_TOKEN (y no lo compartas):\n")
    print(body["refresh_token"])


def main():
    cfg = cargar_config()
    a = sys.argv[1:]
    if not a:
        print(__doc__)
    elif a[0] == "revisar":
        cmd_revisar(cfg, real="--real" in a)
    elif a[0] == "auth":
        cmd_auth(cfg, a[1:])
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
