#!/usr/bin/env python3
"""
Envía productos de Mercado Libre (con tu link de AFILIADO) a tus contactos de WhatsApp,
usando la API oficial de WhatsApp (Cloud API de Meta).

Por cada link de afiliados.csv:
  1) Resuelve el producto (ID MLM...) y trae título, precio, precio anterior y foto de Mercado Libre.
  2) Genera una imagen cuadrada 1080x1080 con foto, título, precio y descuento.
  3) La sube a WhatsApp y la envía con tu plantilla aprobada a los contactos que aceptaron recibir ofertas.

Uso:
  python whatsapp_afiliados.py grupo           -> prepara una tanda de 10 productos para tu grupo (y la publica en Telegram si está configurado)
  python whatsapp_afiliados.py estados         -> genera los Estados del día (imágenes verticales + textos) en ./estados/FECHA
  python whatsapp_afiliados.py imagenes        -> solo genera las imágenes en ./imagenes (no envía nada)
  python whatsapp_afiliados.py enviar          -> SIMULACIÓN: muestra qué se mandaría a quién
  python whatsapp_afiliados.py enviar --real   -> envía de verdad
  python whatsapp_afiliados.py prueba 5214421234567  -> envía el primer producto solo a ese número

Requiere: pip install pillow
"""
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from PIL import Image, ImageDraw, ImageFont

import publicar as P  # reutiliza config, tokens y cliente de Mercado Libre

BASE = P.BASE
AFILIADOS = os.path.join(BASE, "afiliados.csv")
CONTACTOS = os.path.join(BASE, "contactos.csv")
ENVIADOS = os.path.join(BASE, "enviados_whatsapp.json")
IMGDIR = os.path.join(BASE, "imagenes")
GRAPH = "https://graph.facebook.com/v21.0"

UA = {"User-Agent": "Mozilla/5.0 (compatible; publicador/1.0)"}


# --------------------------------------------------------------- Mercado Libre
def resolver_id(link):
    """Devuelve ('item'|'product', ID) a partir de un link de ML (incluye links cortos de afiliado)."""
    m = _buscar_id(link)
    if m:
        return m
    try:  # links cortos (mercadolibre.com/sec/...): seguir la redirección
        req = urllib.request.Request(link, headers=UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            final = r.geturl()
            m = _buscar_id(final)
            if m:
                return m
            html = r.read(400000).decode("utf-8", "replace")
            return _buscar_id(html)
    except Exception:
        return None


def _buscar_id(texto):
    texto = urllib.parse.unquote(texto or "")
    m = re.search(r"/p/(MLM\d+)", texto)
    if m:
        return ("product", m.group(1))
    m = re.search(r"(MLM)-?(\d{6,})", texto)
    if m:
        return ("item", m.group(1) + m.group(2))
    return None


def datos_producto(ml, tipo, pid):
    if tipo == "item":
        st, b = ml.req("GET", f"/items/{pid}")
        if st != 200:
            raise ValueError(f"ML /items/{pid} -> {st}: {b}")
        fotos = b.get("pictures") or []
        return {
            "titulo": b["title"],
            "precio": b.get("price"),
            "precio_antes": b.get("original_price"),
            "foto": (fotos[0].get("secure_url") or fotos[0].get("url")) if fotos else b.get("thumbnail"),
            "envio_gratis": bool((b.get("shipping") or {}).get("free_shipping")),
        }
    st, b = ml.req("GET", f"/products/{pid}")
    if st != 200:
        raise ValueError(f"ML /products/{pid} -> {st}: {b}")
    bb = b.get("buy_box_winner") or {}
    fotos = b.get("pictures") or []
    return {
        "titulo": b.get("name"),
        "precio": bb.get("price"),
        "precio_antes": bb.get("original_price"),
        "foto": fotos[0].get("url") if fotos else None,
        "envio_gratis": bool((bb.get("shipping") or {}).get("free_shipping")),
    }


# ------------------------------------------------------------------ imagen
def _fuente(tam, negrita=False):
    nombres = (["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if negrita
               else ["arial.ttf", "Arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"])
    rutas = ["", "C:/Windows/Fonts/", "/Library/Fonts/", "/System/Library/Fonts/Supplemental/",
             "/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/truetype/liberation/"]
    for n in nombres:
        for r in rutas:
            try:
                return ImageFont.truetype(r + n, tam)
            except OSError:
                continue
    return ImageFont.load_default(size=tam)


def pesos(v):
    return f"${v:,.0f}" if float(v).is_integer() else f"${v:,.2f}"


def _descargar_foto(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return Image.open(io.BytesIO(r.read())).convert("RGBA")


def generar_estado(d, cfg, destino):
    """Imagen vertical 1080x1920 para Estado de WhatsApp."""
    W, H = 1080, 1920
    color = cfg.get("wa_color", "#2D3277")
    img = Image.new("RGB", (W, H), color)
    dr = ImageDraw.Draw(img)

    # Encabezado
    dr.text((W // 2, 150), cfg.get("estado_encabezado", "🔥 OFERTA DEL DÍA").replace("🔥 ", ""),
            font=_fuente(72, True), fill="white", anchor="mm")

    # Tarjeta blanca con la foto
    dr.rounded_rectangle((60, 260, W - 60, 1180), 50, fill="white")
    foto = _descargar_foto(d["foto"])
    foto.thumbnail((860, 820))
    fondo = Image.new("RGBA", foto.size, "white")
    fondo.alpha_composite(foto)
    img.paste(fondo.convert("RGB"), ((W - foto.width) // 2, 310 + (820 - foto.height) // 2))

    if d.get("precio_antes") and d["precio_antes"] > d["precio"]:
        desc = round(100 * (1 - d["precio"] / d["precio_antes"]))
        dr.rounded_rectangle((90, 290, 330, 390), 25, fill="#00A650")
        dr.text((210, 340), f"-{desc}%", font=_fuente(62, True), fill="white", anchor="mm")

    # Título
    y = 1250
    lineas = textwrap.wrap(d["titulo"], width=30)
    if len(lineas) > 3:
        lineas = lineas[:3]
        lineas[-1] = lineas[-1][:27] + "…"
    for l in lineas:
        dr.text((W // 2, y), l, font=_fuente(50, True), fill="white", anchor="mt")
        y += 64

    # Precios
    y += 30
    if d.get("precio_antes") and d["precio_antes"] > d["precio"]:
        f = _fuente(46)
        t = "Antes " + pesos(d["precio_antes"])
        dr.text((W // 2, y), t, font=f, fill="#C8CAE8", anchor="mt")
        ancho = dr.textlength(t, font=f)
        dr.line((W // 2 - ancho / 2, y + 27, W // 2 + ancho / 2, y + 27), fill="#C8CAE8", width=4)
        y += 66
    dr.rounded_rectangle((W // 2 - 300, y, W // 2 + 300, y + 150), 75, fill="#FFE600")
    dr.text((W // 2, y + 75), pesos(d["precio"]), font=_fuente(100, True), fill="#111111", anchor="mm")
    y += 190
    if d.get("envio_gratis"):
        dr.text((W // 2, y), "Envío gratis", font=_fuente(48, True), fill="#7CF0A6", anchor="mt")

    # Llamado a la acción (el link va en el texto del Estado)
    dr.text((W // 2, H - 70), cfg.get("estado_llamado", "Link en la descripción 👇").replace(" 👇", ""),
            font=_fuente(44), fill="white", anchor="mm")
    img.save(destino, "JPEG", quality=90)
    return destino


def texto_estado(d, link, cfg):
    precio = pesos(d["precio"])
    antes = ""
    if d.get("precio_antes") and d["precio_antes"] > d["precio"]:
        antes = f" (antes {pesos(d['precio_antes'])})"
    envio = " · Envío gratis" if d.get("envio_gratis") else ""
    return f"🔥 {d['titulo'][:80]}\n💰 {precio}{antes}{envio}\n👉 {link}"


def cmd_estados(cfg):
    """Genera los Estados del día: imágenes verticales + textos listos para copiar."""
    ml = P.ML(cfg)
    hoy = dt.date.today().isoformat()
    carpeta = os.path.join(BASE, "estados", hoy)
    os.makedirs(carpeta, exist_ok=True)
    usados = P.leer_json(os.path.join(BASE, "estados_usados.json"), {})
    fuentes = []

    # 1) Tus links de afiliado
    if os.path.exists(AFILIADOS):
        for fila in leer_csv(AFILIADOS):
            link = fila.get("link_afiliado")
            if link and fila.get("activo", "si").lower() not in ("no", "0"):
                rid = (_buscar_id(fila["id_producto"]) if fila.get("id_producto") else None) or resolver_id(link)
                if rid:
                    fuentes.append((rid, link, fila.get("titulo")))
    # 2) Tus propias publicaciones (las que subió publicar.py)
    if cfg.get("estado_incluir_mis_publicaciones", True):
        for v in P.leer_json(P.PUBLICADOS, {}).values():
            if v.get("item_id") and v.get("link"):
                fuentes.append((("item", v["item_id"]), v["link"], None))

    fuentes = [f for f in fuentes if f[0][1] not in usados][: cfg.get("estados_por_dia", 10)]
    textos = []
    for n, (rid, link, titulo) in enumerate(fuentes, 1):
        try:
            d = datos_producto(ml, *rid)
            if titulo:
                d["titulo"] = titulo
            ruta = generar_estado(d, cfg, os.path.join(carpeta, f"{n:02d}_{rid[1]}.jpg"))
            textos.append(f"--- Estado {n:02d} ({os.path.basename(ruta)}) ---\n{texto_estado(d, link, cfg)}\n")
            usados[rid[1]] = hoy
        except Exception as e:
            print(f"ERROR con {link}: {e}")
    with open(os.path.join(carpeta, "textos.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(textos))
    P.guardar_json(os.path.join(BASE, "estados_usados.json"), usados)
    print(f"{len(textos)} Estados listos en {carpeta}")


def generar_imagen(d, cfg, destino):
    W = 1080
    color = cfg.get("wa_color", "#2D3277")
    img = Image.new("RGB", (W, W), "white")
    dr = ImageDraw.Draw(img)

    # Foto del producto
    req = urllib.request.Request(d["foto"], headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        foto = Image.open(io.BytesIO(r.read())).convert("RGBA")
    foto.thumbnail((760, 560))
    fondo = Image.new("RGBA", foto.size, "white")
    fondo.alpha_composite(foto)
    img.paste(fondo.convert("RGB"), ((W - foto.width) // 2, 60 + (560 - foto.height) // 2))

    # Etiqueta de descuento
    if d.get("precio_antes") and d["precio_antes"] > d["precio"]:
        desc = round(100 * (1 - d["precio"] / d["precio_antes"]))
        dr.rounded_rectangle((40, 40, 250, 130), 20, fill="#00A650")
        dr.text((145, 85), f"-{desc}%", font=_fuente(56, True), fill="white", anchor="mm")

    # Título (máx. 2 líneas)
    y = 660
    lineas = textwrap.wrap(d["titulo"], width=34)[:2]
    if len(textwrap.wrap(d["titulo"], width=34)) > 2:
        lineas[-1] = lineas[-1][:31] + "…"
    for l in lineas:
        dr.text((W // 2, y), l, font=_fuente(42), fill="#333333", anchor="mt")
        y += 54

    # Precios
    y += 20
    if d.get("precio_antes") and d["precio_antes"] > d["precio"]:
        f = _fuente(38)
        t = pesos(d["precio_antes"])
        dr.text((W // 2, y), t, font=f, fill="#999999", anchor="mt")
        ancho = dr.textlength(t, font=f)
        dr.line((W // 2 - ancho / 2, y + 22, W // 2 + ancho / 2, y + 22), fill="#999999", width=3)
        y += 52
    dr.text((W // 2, y), pesos(d["precio"]), font=_fuente(88, True), fill="#111111", anchor="mt")

    # Franja inferior
    dr.rectangle((0, W - 90, W, W), fill=color)
    pie = cfg.get("wa_texto_imagen", "Disponible en Mercado Libre")
    if d.get("envio_gratis"):
        pie += "  ·  Envío gratis"
    dr.text((W // 2, W - 45), pie, font=_fuente(36, True), fill="white", anchor="mm")

    img.save(destino, "JPEG", quality=90)
    return destino


# ---------------------------------------------------------------- WhatsApp
class WhatsApp:
    def __init__(self, cfg):
        self.cfg = cfg
        self.tok = cfg["wa_token"]
        self.phone_id = cfg["wa_phone_number_id"]

    def subir_imagen(self, ruta):
        limite = "----" + uuid.uuid4().hex
        with open(ruta, "rb") as f:
            datos = f.read()
        cuerpo = (
            f"--{limite}\r\nContent-Disposition: form-data; name=\"messaging_product\"\r\n\r\nwhatsapp\r\n"
            f"--{limite}\r\nContent-Disposition: form-data; name=\"type\"\r\n\r\nimage/jpeg\r\n"
            f"--{limite}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"p.jpg\"\r\n"
            f"Content-Type: image/jpeg\r\n\r\n"
        ).encode() + datos + f"\r\n--{limite}--\r\n".encode()
        req = urllib.request.Request(f"{GRAPH}/{self.phone_id}/media", data=cuerpo, method="POST", headers={
            "Authorization": f"Bearer {self.tok}",
            "Content-Type": f"multipart/form-data; boundary={limite}",
        })
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())["id"]
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"WhatsApp no aceptó la imagen ({e.code}): {e.read().decode()[:400]}")

    def enviar_plantilla(self, numero, media_id, nombre, d, link):
        msg = {
            "messaging_product": "whatsapp",
            "to": numero,
            "type": "template",
            "template": {
                "name": self.cfg["wa_plantilla"],
                "language": {"code": self.cfg.get("wa_idioma", "es_MX")},
                "components": [
                    {"type": "header", "parameters": [{"type": "image", "image": {"id": media_id}}]},
                    {"type": "body", "parameters": [
                        {"type": "text", "text": nombre or "👋"},
                        {"type": "text", "text": d["titulo"][:200]},
                        {"type": "text", "text": pesos(d["precio"])},
                        {"type": "text", "text": link},
                    ]},
                ],
            },
        }
        st, b, _ = P.http("POST", f"{GRAPH}/{self.phone_id}/messages", msg,
                          {"Authorization": f"Bearer {self.tok}"})
        if st != 200:
            raise RuntimeError(f"WhatsApp rechazó el envío a {numero} ({st}): {json.dumps(b, ensure_ascii=False)[:400]}")
        return b["messages"][0]["id"]


# ------------------------------------------------------------------ datos
def leer_csv(ruta):
    if not os.path.exists(ruta):
        sys.exit(f"Falta {os.path.basename(ruta)}. Usa el archivo de ejemplo como base.")
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        return [{k.strip().lower(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]


def numero_valido(n):
    n = re.sub(r"\D", "", n)
    if len(n) == 10:  # número mexicano sin lada de país
        n = "52" + n
    return n if 11 <= len(n) <= 15 else None


def preparar(ml, cfg, limite=None):
    os.makedirs(IMGDIR, exist_ok=True)
    productos = []
    for fila in leer_csv(AFILIADOS):
        link = fila.get("link_afiliado")
        if not link or fila.get("activo", "si").lower() in ("no", "0"):
            continue
        rid = None
        if fila.get("id_producto"):
            rid = _buscar_id(fila["id_producto"]) or ("item", fila["id_producto"])
        rid = rid or resolver_id(link)
        if not rid:
            P.log(f"No pude identificar el producto de {link}. Agrega la columna id_producto (MLM...).")
            continue
        try:
            d = datos_producto(ml, *rid)
            if fila.get("titulo"):
                d["titulo"] = fila["titulo"]
            ruta = generar_imagen(d, cfg, os.path.join(IMGDIR, f"{rid[1]}.jpg"))
            productos.append({"id": rid[1], "link": link, "datos": d, "imagen": ruta})
            P.log(f"Imagen lista: {ruta} | {d['titulo'][:60]} | {pesos(d['precio'])}")
        except Exception as e:
            P.log(f"ERROR con {link}: {e}")
        if limite and len(productos) >= limite:
            break
    return productos


# --------------------------------------------------------------- comandos
def cmd_enviar(cfg, real, solo_numero=None):
    os.makedirs(P.LOGDIR, exist_ok=True)
    P.LOG_FILE = os.path.join(P.LOGDIR, f"whatsapp-{dt.date.today():%Y-%m-%d}.log")
    ml = P.ML(cfg)
    enviados = P.leer_json(ENVIADOS, {})
    hoy = dt.date.today().isoformat()

    if solo_numero:
        contactos = [{"telefono": solo_numero, "nombre": "", "acepta": "si"}]
        productos = preparar(ml, cfg, limite=1)
        real = True
    else:
        contactos = [c for c in leer_csv(CONTACTOS) if c.get("acepta", "").lower() in ("si", "sí", "1", "yes")]
        productos = [p for p in preparar(ml, cfg) if p["id"] not in enviados]
        productos = productos[: cfg.get("wa_productos_por_dia", 3)]

    P.log(f"{len(productos)} productos x {len(contactos)} contactos que aceptaron ({'REAL' if real else 'SIMULACIÓN'})")
    if not real:
        for p in productos:
            P.log(f"[sim] {p['datos']['titulo'][:60]} {pesos(p['datos']['precio'])} -> {len(contactos)} contactos | {p['imagen']}")
        return

    wa = WhatsApp(cfg)
    for p in productos:
        media = wa.subir_imagen(p["imagen"])
        ok = err = 0
        for c in contactos:
            num = numero_valido(c.get("telefono", ""))
            if not num:
                P.log(f"   Teléfono inválido: {c.get('telefono')}")
                continue
            try:
                wa.enviar_plantilla(num, media, c.get("nombre", "").split(" ")[0], p["datos"], p["link"])
                ok += 1
            except Exception as e:
                err += 1
                P.log(f"   {e}")
            time.sleep(cfg.get("wa_pausa_seg", 1))
        if not solo_numero:
            enviados[p["id"]] = {"fecha": hoy, "titulo": p["datos"]["titulo"], "link": p["link"], "ok": ok, "errores": err}
            P.guardar_json(ENVIADOS, enviados)
        P.log(f"Enviado: {p['datos']['titulo'][:60]} -> {ok} ok, {err} errores")


def fuentes_productos(cfg):
    """Links de afiliado (afiliados.csv) + tus publicaciones (publicados.json)."""
    fuentes = []
    if os.path.exists(AFILIADOS):
        for fila in leer_csv(AFILIADOS):
            link = fila.get("link_afiliado")
            if link and fila.get("activo", "si").lower() not in ("no", "0"):
                rid = (_buscar_id(fila["id_producto"]) if fila.get("id_producto") else None) or resolver_id(link)
                if rid:
                    fuentes.append((rid, link, fila.get("titulo")))
    if cfg.get("grupo_incluir_mis_publicaciones", True):
        for v in P.leer_json(P.PUBLICADOS, {}).values():
            if v.get("item_id") and v.get("link"):
                fuentes.append((("item", v["item_id"]), v["link"], None))
    return fuentes


def texto_grupo(d, link):
    precio = pesos(d["precio"])
    antes = ""
    if d.get("precio_antes") and d["precio_antes"] > d["precio"]:
        desc = round(100 * (1 - d["precio"] / d["precio_antes"]))
        antes = f"  ~{pesos(d['precio_antes'])}~  (-{desc}%)"
    envio = "\n🚚 Envío gratis" if d.get("envio_gratis") else ""
    return f"🔥 *{d['titulo'][:90]}*\n💰 *{precio}*{antes}{envio}\n👉 {link}"


def telegram_foto(cfg, ruta, texto):
    """Publica una foto con texto en tu canal o grupo de Telegram (API oficial de bots)."""
    limite = "----" + uuid.uuid4().hex
    campos = {"chat_id": cfg["telegram_chat_id"], "caption": texto.replace("*", "").replace("~", "")[:1024]}
    cuerpo = b""
    for k, v in campos.items():
        cuerpo += f"--{limite}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    with open(ruta, "rb") as f:
        cuerpo += (f"--{limite}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"p.jpg\"\r\n"
                   f"Content-Type: image/jpeg\r\n\r\n").encode() + f.read() + f"\r\n--{limite}--\r\n".encode()
    url = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/sendPhoto"
    req = urllib.request.Request(url, data=cuerpo, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={limite}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read()).get("ok")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Telegram rechazó la publicación ({e.code}): {e.read().decode()[:300]}")


def cmd_grupo(cfg):
    """Prepara una tanda de productos para tu grupo de WhatsApp (y la publica en Telegram si está configurado)."""
    os.makedirs(P.LOGDIR, exist_ok=True)
    P.LOG_FILE = os.path.join(P.LOGDIR, f"grupo-{dt.date.today():%Y-%m-%d}.log")
    ml = P.ML(cfg)
    ahora = dt.datetime.now()
    carpeta = os.path.join(cfg.get("carpeta_tandas") or os.path.join(BASE, "grupo"), f"{ahora:%Y-%m-%d_%H%M%S}")
    base, k = carpeta, 2
    while os.path.exists(carpeta):
        carpeta, k = f"{base}_{k}", k + 1
    os.makedirs(carpeta)
    reg_path = os.path.join(BASE, "grupo_usados.json")
    usados = P.leer_json(reg_path, {})
    dias = cfg.get("grupo_dias_sin_repetir", 7)
    limite_fecha = (ahora - dt.timedelta(days=dias)).date().isoformat()
    usados = {k: v for k, v in usados.items() if v >= limite_fecha}  # tras N días se pueden repetir

    usar_tg = bool(cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id"))
    meta = cfg.get("grupo_productos_por_tanda", 10)
    textos, n = [], 0
    for rid, link, titulo in fuentes_productos(cfg):
        if n >= meta:
            break
        if rid[1] in usados:
            continue
        try:
            d = datos_producto(ml, *rid)
            if not d.get("foto") or not d.get("precio"):
                continue
            if titulo:
                d["titulo"] = titulo
            n += 1
            ruta = generar_imagen(d, cfg, os.path.join(carpeta, f"{n:02d}_{rid[1]}.jpg"))
            texto = texto_grupo(d, link)
            textos.append(f"--- {n:02d} ({os.path.basename(ruta)}) ---\n{texto}\n")
            if usar_tg:
                telegram_foto(cfg, ruta, texto)
                time.sleep(3)  # Telegram limita a ~20 mensajes por minuto en canales y grupos
            usados[rid[1]] = ahora.date().isoformat()
            P.log(f"[{n}/{meta}] {d['titulo'][:60]} | {pesos(d['precio'])}" + (" | Telegram OK" if usar_tg else ""))
        except Exception as e:
            P.log(f"   ERROR con {link}: {e}")

    with open(os.path.join(carpeta, "textos.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(textos))
    P.guardar_json(reg_path, usados)
    if n < meta:
        P.log(f"Aviso: solo había {n} productos nuevos. Agrega más links a afiliados.csv.")
    P.log(f"Tanda lista: {n} productos en {carpeta}")


def main():
    cfg = P.leer_json(P.CONFIG)
    if not cfg:
        sys.exit("Falta config.json.")
    a = sys.argv[1:]
    if not a:
        print(__doc__)
    elif a[0] == "estados":
        cmd_estados(cfg)
    elif a[0] == "grupo":
        cmd_grupo(cfg)
    elif a[0] == "imagenes":
        preparar(P.ML(cfg), cfg)
    elif a[0] == "enviar":
        cmd_enviar(cfg, "--real" in a)
    elif a[0] == "prueba" and len(a) > 1:
        cmd_enviar(cfg, True, solo_numero=numero_valido(a[1]))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
