#!/usr/bin/env python3
"""
Rutina diaria: publica N productos de SYSCOM en Mercado Libre (México, MLM).

Uso:
  python publicar.py auth                 -> muestra el enlace para autorizar tu cuenta de Mercado Libre
  python publicar.py auth "<URL pegada>"  -> guarda los tokens a partir de la URL a la que te redirigió ML
  python publicar.py ejecutar             -> SIMULACIÓN: arma las publicaciones del día sin publicar nada
  python publicar.py ejecutar --real      -> publica de verdad (hasta "por_dia" productos)
  python publicar.py estado               -> resumen de lo publicado

Solo usa la biblioteca estándar de Python 3.8+.
"""
import base64
import datetime as dt
import hashlib
import json
import math
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(BASE, "config.json")
TOKENS = os.path.join(BASE, "tokens_ml.json")
PUBLICADOS = os.path.join(BASE, "publicados.json")
PKCE = os.path.join(BASE, ".pkce.json")
LOGDIR = os.path.join(BASE, "logs")

ML_API = "https://api.mercadolibre.com"
ML_AUTH = "https://auth.mercadolibre.com.mx/authorization"
SITE = "MLM"
SYSCOM_MCP = "https://www.syscom.mx/api/mcp"

LOG_FILE = None


# ----------------------------------------------------------------- utilidades
def log(msg):
    linea = f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(linea)
    if LOG_FILE:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(linea + "\n")


def leer_json(path, defecto=None):
    if not os.path.exists(path):
        return defecto
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def guardar_json(path, data, privado=False):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    if privado:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def http(method, url, data=None, headers=None, form=False, timeout=60):
    """Devuelve (status, body_dict_o_texto, headers)."""
    headers = dict(headers or {})
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers.setdefault("Content-Type", "application/json")
    headers.setdefault("Accept", "application/json")
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    for intento in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
                return r.status, _parse(raw), r.headers
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            if e.code in (429, 500, 502, 503, 504) and intento < 3:
                time.sleep(2 ** intento * 2)
                continue
            return e.code, _parse(raw), e.headers
        except (urllib.error.URLError, TimeoutError) as e:
            if intento < 3:
                time.sleep(2 ** intento * 2)
                continue
            raise RuntimeError(f"Error de red con {url}: {e}")


def _parse(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return raw


# ------------------------------------------------------------------- SYSCOM
class Syscom:
    """Cliente mínimo del servidor MCP de SYSCOM (Streamable HTTP, JSON-RPC)."""

    def __init__(self, token):
        self.h = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        self.sid = None
        self.n = 0
        self._rpc("initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "syscom-ml-rutina", "version": "1.0"},
        })
        self._rpc("notifications/initialized", None, notificacion=True)

    def _rpc(self, method, params, notificacion=False):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notificacion:
            self.n += 1
            msg["id"] = self.n
        h = dict(self.h)
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(SYSCOM_MCP, data=json.dumps(msg).encode(), headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                sid = r.headers.get("Mcp-Session-Id")
                if sid:
                    self.sid = sid
                raw = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"SYSCOM respondió {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")
        if notificacion:
            return None
        # La respuesta puede venir como JSON o como eventos SSE ("data: {...}")
        for linea in [raw] + raw.splitlines():
            linea = linea.strip()
            if linea.startswith("data:"):
                linea = linea[5:].strip()
            if linea.startswith("{"):
                try:
                    obj = json.loads(linea)
                except ValueError:
                    continue
                if obj.get("id") == msg["id"]:
                    if "error" in obj:
                        raise RuntimeError(f"SYSCOM error: {obj['error']}")
                    return obj.get("result")
        raise RuntimeError(f"Respuesta inesperada de SYSCOM: {raw[:300]}")

    def tool(self, nombre, args):
        res = self._rpc("tools/call", {"name": nombre, "arguments": args})
        textos = [c.get("text", "") for c in res.get("content", []) if c.get("type") == "text"]
        texto = "\n".join(textos)
        try:
            return json.loads(texto)
        except ValueError:
            return {"_texto": texto}


def stock_num(v):
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v or "0").replace("+", "").replace(",", "").strip()
    return int(s) if s.isdigit() else 0


# ----------------------------------------------------------- Mercado Libre
class ML:
    def __init__(self, cfg):
        self.cfg = cfg
        self.tok = leer_json(TOKENS)
        if not self.tok:
            sys.exit("No hay tokens de Mercado Libre. Ejecuta primero: python publicar.py auth")

    def _token(self):
        if time.time() > self.tok.get("expira", 0) - 300:
            self._refrescar()
        return self.tok["access_token"]

    def _refrescar(self):
        st, body, _ = http("POST", f"{ML_API}/oauth/token", {
            "grant_type": "refresh_token",
            "client_id": self.cfg["ml_client_id"],
            "client_secret": self.cfg["ml_client_secret"],
            "refresh_token": self.tok["refresh_token"],
        }, form=True)
        if st != 200:
            sys.exit(f"No se pudo renovar el token de ML ({st}): {body}. Vuelve a ejecutar: python publicar.py auth")
        guardar_tokens(body)
        self.tok = leer_json(TOKENS)
        log("Token de Mercado Libre renovado.")

    def req(self, method, path, data=None):
        h = {"Authorization": f"Bearer {self._token()}"}
        url = path if path.startswith("http") else ML_API + path
        st, body, _ = http(method, url, data, h)
        if st == 401:
            self._refrescar()
            h = {"Authorization": f"Bearer {self.tok['access_token']}"}
            st, body, _ = http(method, url, data, h)
        return st, body

    def categoria(self, titulo):
        q = urllib.parse.quote(titulo)
        st, body = self.req("GET", f"/sites/{SITE}/domain_discovery/search?limit=1&q={q}")
        if st == 200 and isinstance(body, list) and body:
            return body[0].get("category_id"), body[0].get("category_name")
        return None, None

    def atributos_requeridos(self, cat):
        st, body = self.req("GET", f"/categories/{cat}/attributes")
        if st != 200 or not isinstance(body, list):
            return []
        return [a for a in body if (a.get("tags") or {}).get("required") or (a.get("tags") or {}).get("catalog_required")]

    def comision(self, precio, cat, tipo):
        st, body = self.req("GET", f"/sites/{SITE}/listing_prices?price={precio}&listing_type_id={tipo}&category_id={cat}")
        if st == 200:
            if isinstance(body, list):
                body = body[0] if body else {}
            return float(body.get("sale_fee_amount") or 0)
        return precio * 0.18  # estimación conservadora si la API falla


# ------------------------------------------------------------------- auth
def guardar_tokens(body):
    guardar_json(TOKENS, {
        "access_token": body["access_token"],
        "refresh_token": body.get("refresh_token"),
        "user_id": body.get("user_id"),
        "expira": time.time() + int(body.get("expires_in", 21600)),
    }, privado=True)


def cmd_auth(cfg, args):
    if not args:
        ver = secrets.token_urlsafe(64)[:96]
        ch = base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).decode().rstrip("=")
        state = secrets.token_hex(12)
        guardar_json(PKCE, {"verifier": ver, "state": state}, privado=True)
        url = ML_AUTH + "?" + urllib.parse.urlencode({
            "response_type": "code",
            "client_id": cfg["ml_client_id"],
            "redirect_uri": cfg["ml_redirect_uri"],
            "state": state,
            "code_challenge": ch,
            "code_challenge_method": "S256",
        })
        print("\n1) Abre este enlace, inicia sesión con tu cuenta VENDEDORA de Mercado Libre y autoriza:\n")
        print(url)
        print("\n2) Copia la dirección completa a la que te redirige y ejecuta:")
        print('   python publicar.py auth "<dirección copiada>"\n')
        return
    pk = leer_json(PKCE)
    if not pk:
        sys.exit("Primero ejecuta: python publicar.py auth")
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(args[0]).query)
    if qs.get("state", [""])[0] != pk["state"]:
        sys.exit("El 'state' no coincide. Genera un enlace nuevo con: python publicar.py auth")
    code = qs.get("code", [""])[0]
    st, body, _ = http("POST", f"{ML_API}/oauth/token", {
        "grant_type": "authorization_code",
        "client_id": cfg["ml_client_id"],
        "client_secret": cfg["ml_client_secret"],
        "code": code,
        "redirect_uri": cfg["ml_redirect_uri"],
        "code_verifier": pk["verifier"],
    }, form=True)
    if st != 200:
        sys.exit(f"Mercado Libre rechazó el código ({st}): {body}")
    guardar_tokens(body)
    os.remove(PKCE)
    print(f"Listo. Cuenta de Mercado Libre autorizada (user_id {body.get('user_id')}).")


# --------------------------------------------------------- armado de items
def titulo_ml(p, det=None, maxlen=60):
    """Tipo de producto + specs clave + marca + modelo, máximo 60 caracteres."""
    fuente = (det or {}).get("titulo") or p["name"]
    fuente = re.sub(r"\[.*?\]|\(.*?\)", " ", fuente)
    segs = [x.strip() for x in re.split(r"[/,]", fuente) if x.strip()]
    marca = (p.get("brand") or "").split(" by ")[0].strip()
    modelo = p.get("model") or ""
    for sufijo in (f" {marca} {modelo}", f" {modelo}"):
        t = ""
        for sg in segs:
            prueba = (t + " " + sg).strip()
            if len(prueba + sufijo) <= maxlen:
                t = prueba
            else:
                break
        if t:
            return re.sub(r"\s+", " ", t + sufijo).strip()
    return re.sub(r"\s+", " ", (segs[0] if segs else fuente))[: maxlen - len(modelo) - 1].strip() + " " + modelo


def precio_venta(ml, costo, cat, cfg):
    """Precio tal que: precio - comisión ML - envío >= costo * (1 + margen)."""
    objetivo = costo * (1 + cfg["margen_pct"] / 100.0)
    p = (objetivo + cfg["costo_envio_estimado"]) / 0.80
    for _ in range(4):
        envio = cfg["costo_envio_estimado"] if p >= cfg["umbral_envio_gratis"] else 0
        p = objetivo + ml.comision(math.ceil(p), cat, cfg["tipo_publicacion"]) + envio
    p = math.ceil(p)
    if cfg.get("terminar_en_9"):
        p = p + (9 - p % 10) if p % 10 != 9 else p
    return p


def descripcion(det, cfg):
    partes = [det.get("titulo_catalogo") or det.get("titulo", ""), ""]
    carac = det.get("caracteristicas") or []
    if carac:
        partes.append("CARACTERÍSTICAS")
        partes += [f"- {c}" for c in carac]
        partes.append("")
    if det.get("descripcion"):
        partes += ["DESCRIPCIÓN", det["descripcion"], ""]
    partes += [f"Marca: {det.get('marca', '')}", f"Modelo: {det.get('modelo', '')}", ""]
    if cfg.get("texto_pie"):
        partes.append(cfg["texto_pie"])
    texto = "\n".join(partes)
    # ML solo acepta texto plano en la descripción
    return texto.replace("<", "").replace(">", "")[:49000]


def armar_item(ml, sy, p, cfg):
    det = sy.tool("detalle_producto", {"product_id": p["id"]})
    imgs = sy.tool("imagenes_producto", {"product_id": p["id"]})
    fotos = [{"source": i.get("alta_resolucion") or i["url"]} for i in (imgs.get("imagenes") or [])][:10]
    if not fotos and p.get("image"):
        fotos = [{"source": p["image"].replace("S160.", "S1000.")}]

    titulo = titulo_ml(p, det)
    cat, cat_nombre = ml.categoria(titulo)
    if not cat:
        raise ValueError("No se encontró categoría en Mercado Libre")

    costo = float(det.get("price") or p["price"])
    precio = precio_venta(ml, costo, cat, cfg)

    attrs = [
        {"id": "BRAND", "value_name": p["brand"]},
        {"id": "MODEL", "value_name": p["model"]},
        {"id": "SELLER_SKU", "value_name": f"SYS-{p['id']}"},
    ]
    ya = {a["id"] for a in attrs}
    for a in ml.atributos_requeridos(cat):
        if a["id"] in ya:
            continue
        if a["id"] == "GTIN":
            # SYSCOM no entrega el código de barras: se declara el motivo
            attrs.append({"id": "EMPTY_GTIN_REASON", "value_id": "17055160"})
            ya.add("EMPTY_GTIN_REASON")
        # Los demás atributos obligatorios los reporta ML al validar; ver logs.

    item = {
        "title": titulo,
        "category_id": cat,
        "price": precio,
        "currency_id": "MXN",
        "available_quantity": max(1, min(stock_num(p.get("stockQuantity")), cfg["cantidad_max_publicada"])),
        "buying_mode": "buy_it_now",
        "condition": "new",
        "listing_type_id": cfg["tipo_publicacion"],
        "pictures": fotos,
        "attributes": attrs,
        "sale_terms": [
            {"id": "WARRANTY_TYPE", "value_name": cfg["garantia_tipo"]},
            {"id": "WARRANTY_TIME", "value_name": cfg["garantia_tiempo"]},
        ],
    }
    if cfg.get("dias_preparacion"):
        item["sale_terms"].append({"id": "MANUFACTURING_TIME", "value_name": f"{cfg['dias_preparacion']} días"})
    return item, descripcion(det, cfg), costo, cat_nombre


def publicar(ml, item, desc):
    st, body = ml.req("POST", "/items/validate", item)
    if st not in (200, 204):
        causa = json.dumps(body, ensure_ascii=False)
        # Cuentas con "User Products": ML pide family_name en lugar de title
        if "family_name" in causa:
            item = dict(item)
            item["family_name"] = item.pop("title")
            st, body = ml.req("POST", "/items/validate", item)
        if st not in (200, 204):
            raise ValueError(f"Validación ML ({st}): {json.dumps(body, ensure_ascii=False)[:800]}")
    st, body = ml.req("POST", "/items", item)
    if st not in (200, 201):
        raise ValueError(f"Publicación ML ({st}): {json.dumps(body, ensure_ascii=False)[:800]}")
    item_id = body["id"]
    st2, b2 = ml.req("POST", f"/items/{item_id}/description", {"plain_text": desc})
    if st2 not in (200, 201):
        log(f"   Aviso: no se pudo agregar la descripción a {item_id} ({st2}): {b2}")
    return item_id, body.get("permalink")


# ------------------------------------------------------------ candidatos
def candidatos(sy, cfg, publicados):
    excluir = {m.upper() for m in cfg.get("marcas_excluir", [])}
    vistos, listas = set(), []
    for q in cfg["busquedas"]:
        args = {"queries": [q], "maxResults": 60, "moneda": "MXN", "incluir_iva": True}
        if cfg.get("marca_filtro"):
            args["brandFilter"] = cfg["marca_filtro"]
        res = sy.tool("search_syscom_products", args)
        lista = []
        for p in res.get("products", []):
            pid = str(p["id"])
            reg = publicados.get(pid, {})
            if pid in vistos or reg.get("item_id") or reg.get("descartado"):
                continue
            if not p.get("inStock") or stock_num(p.get("stockQuantity")) < cfg["stock_minimo"]:
                continue
            if (p.get("brand") or "").upper() in excluir:
                continue
            precio = float(p.get("price") or 0)
            if not (cfg["costo_min"] <= precio <= cfg["costo_max"]):
                continue
            vistos.add(pid)
            lista.append(p)
        log(f"Búsqueda '{q}': {len(lista)} candidatos nuevos")
        listas.append(lista)
    # Intercala las búsquedas para variar las categorías del día
    mezcla = []
    while any(listas):
        for l in listas:
            if l:
                mezcla.append(l.pop(0))
    return mezcla


# ---------------------------------------------------------------- comandos
def cmd_ejecutar(cfg, real):
    global LOG_FILE
    os.makedirs(LOGDIR, exist_ok=True)
    LOG_FILE = os.path.join(LOGDIR, f"{dt.date.today():%Y-%m-%d}.log")
    log(f"=== Inicio ({'REAL' if real else 'SIMULACIÓN'}) ===")

    publicados = leer_json(PUBLICADOS, {})
    hoy = dt.date.today().isoformat()
    hechos_hoy = sum(1 for v in publicados.values() if v.get("fecha") == hoy and v.get("item_id"))
    meta = cfg["por_dia"] - hechos_hoy if real else cfg["por_dia"]
    if meta <= 0:
        log(f"Ya se publicaron {hechos_hoy} productos hoy. Nada que hacer.")
        return

    sy = Syscom(cfg["syscom_token"])
    ml = ML(cfg)
    lista = candidatos(sy, cfg, publicados)
    log(f"{len(lista)} candidatos; meta de hoy: {meta}")

    ok = errores = 0
    for p in lista:
        if ok >= meta or errores >= cfg["max_errores"]:
            break
        pid = str(p["id"])
        try:
            item, desc, costo, cat_nombre = armar_item(ml, sy, p, cfg)
            resumen = f"{p['model']} | costo ${costo:,.2f} -> ML ${item['price']:,.0f} | {cat_nombre} | {item['title']}"
            if not real:
                st, body = ml.req("POST", "/items/validate", item)
                estado = "válido" if st in (200, 204) else f"NO válido: {json.dumps(body, ensure_ascii=False)[:300]}"
                log(f"[sim] {resumen} | {estado}")
                ok += 1
                continue
            item_id, link = publicar(ml, item, desc)
            publicados[pid] = {"item_id": item_id, "link": link, "fecha": hoy, "modelo": p["model"],
                               "costo": costo, "precio": item["price"]}
            guardar_json(PUBLICADOS, publicados)
            ok += 1
            log(f"[{ok}/{meta}] Publicado {item_id} | {resumen} | {link}")
        except Exception as e:  # sigue con el siguiente producto
            errores += 1
            if real:
                publicados.setdefault(pid, {})
                publicados[pid].update({"error": str(e)[:500], "fecha_error": hoy, "modelo": p.get("model")})
                if errores_previos(publicados[pid]) >= 2:
                    publicados[pid]["descartado"] = True
                guardar_json(PUBLICADOS, publicados)
            log(f"   ERROR con {p.get('model')} ({pid}): {e}")
    log(f"=== Fin: {ok} {'publicados' if real else 'simulados'}, {errores} errores ===")


def errores_previos(reg):
    reg["intentos"] = reg.get("intentos", 0) + 1
    return reg["intentos"]


def cmd_estado():
    pub = leer_json(PUBLICADOS, {})
    ok = [v for v in pub.values() if v.get("item_id")]
    print(f"Publicados en total: {len(ok)}")
    por_dia = {}
    for v in ok:
        por_dia[v["fecha"]] = por_dia.get(v["fecha"], 0) + 1
    for f in sorted(por_dia)[-10:]:
        print(f"  {f}: {por_dia[f]}")
    malos = [v for v in pub.values() if v.get("descartado")]
    print(f"Descartados por errores repetidos: {len(malos)}")


def main():
    cfg = leer_json(CONFIG)
    if not cfg:
        sys.exit("Falta config.json. Copia config.example.json a config.json y llénalo.")
    a = sys.argv[1:]
    if not a:
        print(__doc__)
    elif a[0] == "auth":
        cmd_auth(cfg, a[1:])
    elif a[0] == "ejecutar":
        cmd_ejecutar(cfg, real="--real" in a)
    elif a[0] == "estado":
        cmd_estado()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
