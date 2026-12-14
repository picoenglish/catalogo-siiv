#!/usr/bin/env python3
"""
Genera el catálogo de WhatsApp Business / Meta (CSV) con productos de SYSCOM que tienen stock,
con el precio de tu tienda y el link a cada producto en tu Minisitio.

Uso:
  python catalogo_whatsapp.py            -> crea catalogo_whatsapp.csv (súbelo en Meta Commerce Manager)

Usa de config.json: syscom_token, tienda_url_producto, tienda_margen_pct,
catalogo_busquedas (o tienda_busquedas), catalogo_max_productos, catalogo_por_busqueda, tienda_stock_minimo.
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


def descripcion(p):
    partes = []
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
    por_busqueda = cfg.get("catalogo_por_busqueda", 12)
    maximo = cfg.get("catalogo_max_productos", 200)
    minimo = cfg.get("tienda_stock_minimo", 10)

    filas, vistos = [], set()
    for q in busquedas:
        res = sy.tool("search_syscom_products", {"queries": [q], "maxResults": 20,
                                                  "moneda": "MXN", "incluir_iva": True})
        n = 0
        for p in res.get("products", []):
            pid = str(p.get("id"))
            if pid in vistos or not p.get("inStock") or P.stock_num(p.get("stockQuantity")) < minimo:
                continue
            if not p.get("image") or not p.get("price"):
                continue
            vistos.add(pid)
            cats = p.get("categorias") or []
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
                "product_type": " > ".join(cats),
                "quantity_to_sell_on_facebook": min(P.stock_num(p.get("stockQuantity")), 50),
            })
            n += 1
            if n >= por_busqueda:
                break
        P.log(f"'{q}': {n} productos")
        if len(filas) >= maximo:
            break

    filas = filas[:maximo]
    with open(SALIDA, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNAS)
        w.writeheader()
        w.writerows(filas)
    P.log(f"Catálogo listo: {len(filas)} productos en {SALIDA}")


if __name__ == "__main__":
    main()
