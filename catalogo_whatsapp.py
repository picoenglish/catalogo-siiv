#!/usr/bin/env python3
"""
Genera el catálogo de WhatsApp Business / Meta (CSV) con productos de SYSCOM que tienen stock,
con el precio de tu tienda y el link a cada producto en tu Minisitio.

Uso:
  python catalogo_whatsapp.py            -> crea catalogo_whatsapp.csv (súbelo en Meta Commerce Manager)

Usa de config.json: syscom_token, tienda_url_producto, tienda_margen_pct,
catalogo_busquedas (o tienda_busquedas), catalogo_ordenes, catalogo_max_productos, catalogo_stock_minimo
(existencia total de SYSCOM en todas las sucursales; 11 = más de 10) y catalogo_categorias (respaldo: normalmente se leen
de tu tienda), catalogo_destacados {categoría: cupo} para reservar lugares a una categoría y catalogo_cupo_maximo [categorías] para que
su cupo sea también el máximo (no reciben más lugares en el reparto general).
"""
import csv
import html
import os
import re
import sys

import publicar as P
import tienda_whatsapp as T

BASE = P.BASE
SALIDA = os.path.join(BASE, "catalogo_whatsapp.csv")

COLUMNAS = ["id", "title", "description", "availability", "condition", "price", "link",
            "image_link", "additional_image_link", "brand", "product_type", "quantity_to_sell_on_facebook"]


def limpiar(t, n):
    t = html.unescape(re.sub(r"<[^>]+>", " ", str(t or "")))
    t = re.sub(r"\s+", " ", t).strip()
    return t[:n].rsplit(" ", 1)[0] + "…" if len(t) > n else t


def categorias_tienda(cfg):
    """Lee de tu Minisitio las categorías principales que tienes activadas (así, si activas una nueva
    en SYSCOM, entra sola al catálogo). Si la página no responde, se usa catalogo_categorias."""
    url = cfg.get("tienda_url")
    if not url:
        return []
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        s = urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "replace").replace('\\"', '"')
        i = s.find('"categorias":{"esArbol"')
        if i < 0:
            return []
        nombres = re.findall(r'\{"id":"\d+","nombre":"([^"]+)","nivel":1,', s[i:])
        return list(dict.fromkeys(re.sub(r"\s+", " ", n).strip() for n in nombres))
    except Exception as e:
        P.log(f"No pude leer las categorías de tu tienda ({e}); uso catalogo_categorias")
        return []


def descripcion(p):
    partes = [limpiar(re.sub(r"^\s*\[[^\]]*\]\s*", "", p.get("name") or ""), 300)]
    feats = p.get("features") or []
    if feats:
        partes.append(" • ".join(feats[:6]))
    if p.get("description"):
        partes.append(limpiar(p["description"], 1500))
    partes.append(f"Marca: {p.get('brand', '')}. Modelo: {p.get('model', '')}. Producto original con garantía y factura.")
    return limpiar(" | ".join(partes), 4900)


def main():
    cfg = P.leer_json(P.CONFIG) or P.leer_json(os.path.join(BASE, "config.catalogo.json"))
    if not cfg:
        sys.exit("Falta config.json.")
    token = (os.environ.get("SYSCOM_TOKEN") or cfg.get("syscom_token") or "").strip()  # en GitHub viene como secreto
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token or not token.isascii() or " " in token or token.count(".") != 2:
        sys.exit("ERROR: el token de SYSCOM está vacío, recortado (con '…') o mal copiado. "
                 "Pega el token COMPLETO (empieza con eyJ y tiene dos puntos '.') en el secreto SYSCOM_TOKEN.")
    sy = P.Syscom(token)
    busquedas = cfg.get("catalogo_busquedas") or cfg.get("tienda_busquedas") or []
    # Cada búsqueda de SYSCOM regresa máximo 60 productos; se repite en varios órdenes para cubrir más catálogo
    ordenes = cfg.get("catalogo_ordenes") or ["relevancia", "precio_asc", "precio_desc"]
    maximo = cfg.get("catalogo_max_productos", 5000)
    minimo = cfg.get("catalogo_stock_minimo", 11)  # existencia TOTAL de SYSCOM (todas las sucursales)
    norm = lambda t: re.sub(r"\s+", " ", str(t or "")).strip().lower()
    de_tienda = categorias_tienda(cfg)
    if de_tienda:
        P.log("Categorías activas en tu tienda: " + ", ".join(de_tienda))
    permitidas = {norm(c) for c in (de_tienda or cfg.get("catalogo_categorias") or [])}  # vacío = todas

    filas, vistos = [], set()
    fuera = 0
    for q in busquedas:
        n = 0
        for orden in ordenes:
            res = sy.tool("search_syscom_products", {"queries": [q], "maxResults": 60, "orden": orden,
                                                      "moneda": "MXN", "incluir_iva": True})
            for p in res.get("products", []):
                pid = str(p.get("id"))
                if pid in vistos or not p.get("inStock") or P.stock_num(p.get("stockQuantity")) < minimo:
                    continue
                if not p.get("image") or not p.get("price"):
                    continue
                cats = p.get("categorias") or []
                if permitidas and not (cats and norm(cats[0]) in permitidas):
                    vistos.add(pid)
                    fuera += 1
                    continue
                vistos.add(pid)
                filas.append({
                    "id": f"SYS-{pid}",
                    "title": limpiar(re.sub(r"^\s*\[[^\]]*\]\s*", "", p["name"]), 150),
                    "description": descripcion(p),
                    "availability": "in stock",
                    "condition": "new",
                    "price": f"{T.precio_tienda(cfg, float(p['price'])):.2f} MXN",
                    "link": T.link_producto(cfg, p),
                    "image_link": p["image"].replace("S160.", "S1000.").replace("http://", "https://"),
                    "additional_image_link": "",
                    "brand": (p.get("brand") or "")[:100],
                    "product_type": " > ".join(re.sub(r"\s+", " ", c).strip() for c in cats),
                    "quantity_to_sell_on_facebook": min(P.stock_num(p.get("stockQuantity")), 50),
                    "_stock": P.stock_num(p.get("stockQuantity")),
                })
                n += 1
        P.log(f"'{q}': {n} productos nuevos (total {len(filas)})")
    if fuera:
        P.log(f"{fuera} productos con existencia se omitieron por no ser de las categorías de tu tienda")

    if len(filas) > maximo:
        # Los de MÁS existencia primero. Las categorías destacadas (catalogo_destacados) tienen un cupo
        # reservado; el resto se reparte por igual entre las categorías principales de la tienda.
        filas.sort(key=lambda f: -int(f["_stock"]))
        elegidos, usados = [], set()
        for nombre, cupo in (cfg.get("catalogo_destacados") or {}).items():
            k = norm(nombre)
            sel = [f for f in filas if f["id"] not in usados
                   and any(norm(c) == k for c in f["product_type"].split(" > "))][:cupo]
            usados.update(f["id"] for f in sel)
            elegidos += sel
            P.log(f"Destacado '{nombre}': {len(sel)} productos")
        topadas = {norm(c) for c in cfg.get("catalogo_cupo_maximo") or []}
        grupos = {}
        for f in filas:
            if f["id"] not in usados and not any(norm(c) in topadas for c in f["product_type"].split(" > ")):
                grupos.setdefault(f["product_type"].split(" > ")[0], []).append(f)
        while len(elegidos) < maximo and any(grupos.values()):
            for g in grupos.values():
                if g and len(elegidos) < maximo:
                    elegidos.append(g.pop(0))
        P.log(f"Se eligieron {len(elegidos)} de {len(filas)} (límite catalogo_max_productos)")
        filas = elegidos[:maximo]
    for f in filas:
        f.pop("_stock", None)
    with open(SALIDA, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNAS)
        w.writeheader()
        w.writerows(filas)
    P.log(f"Catálogo listo: {len(filas)} productos en {SALIDA}")


if __name__ == "__main__":
    main()
