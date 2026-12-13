#!/usr/bin/env python3
"""
Rutina de WhatsApp para TU TIENDA SYSCOM (Minisitio).

Toma productos de SYSCOM con stock (de tus búsquedas en config.json), calcula el precio
con el margen de tu tienda y prepara una tanda de imágenes + textos con el link a TU tienda.
No usa Mercado Libre: solo tu token de SYSCOM.

Uso:
  python tienda_whatsapp.py grupo      -> tanda de imágenes cuadradas + textos para grupo / difusión
  python tienda_whatsapp.py estados    -> tanda de imágenes verticales (1080x1920) para Estados
  python tienda_whatsapp.py link 197091 -> muestra el link que se generaría para ese producto (para revisar)

Requiere: pip install pillow
"""
import datetime as dt
import math
import os
import sys
import urllib.parse

import publicar as P
import whatsapp_afiliados as W

BASE = P.BASE
REGISTRO = os.path.join(BASE, "tienda_usados.json")


def link_producto(cfg, p):
    """Arma el link al producto en tu tienda con la plantilla de config (tienda_url_producto)."""
    plantilla = cfg.get("tienda_url_producto") or ""
    if not plantilla:
        # Sin plantilla: link a la búsqueda del modelo dentro de tu tienda
        base = cfg.get("tienda_url", "").rstrip("/")
        return f"{base}?q={urllib.parse.quote(p['model'])}" if base else ""
    return plantilla.format(id=p["id"], modelo=urllib.parse.quote(p["model"]),
                            modelo_url=urllib.parse.quote(p["model"].replace(" ", "-")))


def precio_tienda(cfg, costo):
    """Precio aproximado de tu tienda: costo SYSCOM (con IVA) + tu margen general."""
    precio = costo * (1 + cfg.get("tienda_margen_pct", 28) / 100.0)
    if cfg.get("terminar_en_9", True):
        precio = math.ceil(precio)
        precio = precio + (9 - precio % 10) if precio % 10 != 9 else precio
    return float(precio)


def candidatos(sy, cfg, usados):
    """Productos de SYSCOM con stock, intercalando tus búsquedas."""
    busquedas = cfg.get("tienda_busquedas") or cfg.get("busquedas") or []
    minimo = cfg.get("tienda_stock_minimo", cfg.get("stock_minimo", 10))
    cmin, cmax = cfg.get("tienda_costo_min", 150), cfg.get("tienda_costo_max", 20000)
    listas, vistos = [], set()
    for q in busquedas:
        res = sy.tool("search_syscom_products", {"queries": [q], "maxResults": 40,
                                                  "moneda": "MXN", "incluir_iva": True})
        lista = []
        for p in res.get("products", []):
            pid = str(p.get("id"))
            if pid in vistos or pid in usados or not p.get("inStock"):
                continue
            if P.stock_num(p.get("stockQuantity")) < minimo:
                continue
            if not (cmin <= float(p.get("price") or 0) <= cmax):
                continue
            vistos.add(pid)
            lista.append(p)
        P.log(f"Búsqueda '{q}': {len(lista)} productos nuevos con stock")
        listas.append(lista)
    mezcla = []
    while any(listas):
        for l in listas:
            if l:
                mezcla.append(l.pop(0))
    return mezcla


def titulo_corto(p):
    """Tipo + specs clave + marca + modelo (máx. 70 caracteres)."""
    return P.titulo_ml(p, maxlen=70)


def texto(cfg, d, link):
    lineas = [f"🔥 *{d['titulo'][:90]}*",
              f"💰 *{W.pesos(d['precio'])}*  ·  Paga a meses sin intereses o en OXXO"]
    lineas.append("✅ Original, con garantía y factura")
    lineas.append(f"👉 {link}")
    return "\n".join(lineas)


def cmd_tanda(cfg, modo):
    os.makedirs(P.LOGDIR, exist_ok=True)
    P.LOG_FILE = os.path.join(P.LOGDIR, f"tienda-{dt.date.today():%Y-%m-%d}.log")
    ahora = dt.datetime.now()
    raiz = cfg.get("carpeta_tandas") or os.path.join(BASE, "grupo")
    carpeta = os.path.join(raiz, f"{ahora:%Y-%m-%d_%H%M%S}_{modo}")
    base, k = carpeta, 2
    while os.path.exists(carpeta):
        carpeta, k = f"{base}_{k}", k + 1
    os.makedirs(carpeta)

    dias = cfg.get("tienda_dias_sin_repetir", 7)
    corte = (ahora - dt.timedelta(days=dias)).date().isoformat()
    usados = {k: v for k, v in P.leer_json(REGISTRO, {}).items() if v >= corte}

    # Imagen con el nombre de tu tienda en la franja inferior
    cfg_img = dict(cfg)
    cfg_img["wa_texto_imagen"] = cfg.get("tienda_texto_imagen", "SIIV Tecnologías · Garantía y factura")
    cfg_img["estado_encabezado"] = cfg.get("tienda_encabezado", "SIIV TECNOLOGÍAS")
    cfg_img["estado_llamado"] = cfg.get("tienda_llamado_estado", "Compra en el link de la descripción")
    if cfg.get("tienda_color"):
        cfg_img["wa_color"] = cfg["tienda_color"]

    sy = P.Syscom(cfg["syscom_token"])
    meta = cfg.get("tienda_productos_por_tanda", 10)
    textos, n = [], 0
    for p in candidatos(sy, cfg, usados):
        if n >= meta:
            break
        try:
            imgs = sy.tool("imagenes_producto", {"product_id": p["id"]}).get("imagenes") or []
            foto = (imgs[0].get("alta_resolucion") or imgs[0].get("url")) if imgs else \
                (p.get("image") or "").replace("S160.", "S1000.")
            if not foto:
                continue
            d = {"titulo": titulo_corto(p), "precio": precio_tienda(cfg, float(p["price"])),
                 "precio_antes": None, "envio_gratis": cfg.get("tienda_envio_gratis", False), "foto": foto}
            link = link_producto(cfg, p)
            n += 1
            nombre = os.path.join(carpeta, f"{n:02d}_{p['model'].replace('/', '-')}.jpg")
            if modo == "estados":
                W.generar_estado(d, cfg_img, nombre)
            else:
                W.generar_imagen(d, cfg_img, nombre)
            textos.append(f"--- {n:02d} ({os.path.basename(nombre)}) ---\n{texto(cfg, d, link)}\n")
            usados[str(p["id"])] = ahora.date().isoformat()
            P.log(f"[{n}/{meta}] {p['model']} | costo {W.pesos(float(p['price']))} -> tienda {W.pesos(d['precio'])}")
        except Exception as e:
            P.log(f"   Omitido {p.get('model')}: {e}")

    with open(os.path.join(carpeta, "textos.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(textos))
    P.guardar_json(REGISTRO, usados)
    P.log(f"Tanda lista: {n} productos en {carpeta}")


def main():
    cfg = P.leer_json(P.CONFIG)
    if not cfg:
        sys.exit("Falta config.json.")
    a = sys.argv[1:]
    if a[:1] in (["grupo"], ["estados"]):
        cmd_tanda(cfg, a[0])
    elif a[:1] == ["link"] and len(a) > 1:
        sy = P.Syscom(cfg["syscom_token"])
        det = sy.tool("detalle_producto", {"product_id": a[1]})
        p = {"id": a[1], "model": det.get("modelo", "")}
        print(link_producto(cfg, p))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
