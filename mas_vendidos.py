#!/usr/bin/env python3
"""
Rutina de AFILIADO: busca los productos MÁS VENDIDOS de Mercado Libre México y prepara
una tanda de 10 (imágenes + textos con link) para tu grupo de WhatsApp.
Si configuras Telegram, también la publica sola en tu canal.

Uso:
  python mas_vendidos.py categorias "audifonos"   -> busca el ID de categoría para una palabra
  python mas_vendidos.py tanda                     -> prepara la tanda (10 productos) en ./grupo/FECHA_HORA

No necesita SYSCOM: solo tu aplicación de Mercado Libre (python publicar.py auth).
Requiere: pip install pillow
"""
import datetime as dt
import os
import sys
import time
import urllib.parse

import publicar as P
import whatsapp_afiliados as W

BASE = P.BASE
REGISTRO = os.path.join(BASE, "mas_vendidos_usados.json")
SITE = "MLM"


def link_afiliado(url, cfg):
    """Agrega tu código de afiliado al link si lo configuraste (afiliado_parametros)."""
    extra = (cfg.get("afiliado_parametros") or "").strip().lstrip("?&")
    if not extra:
        return url
    return url + ("&" if "?" in url else "?") + extra


def mas_vendidos_categoria(ml, cat):
    st, b = ml.req("GET", f"/highlights/{SITE}/category/{cat}")
    if st != 200:
        P.log(f"   Categoría {cat}: sin ranking ({st}). Usa una categoría 'hoja' (sin subcategorías).")
        return []
    return b.get("content") or []


def datos(ml, elem):
    """Devuelve datos del producto + link público, según el tipo del ranking."""
    tipo, pid = elem.get("type"), elem["id"]
    if tipo == "PRODUCT":
        d = W.datos_producto(ml, "product", pid)
        st, b = ml.req("GET", f"/products/{pid}")
        d["url"] = (b.get("permalink") if st == 200 else None) or f"https://www.mercadolibre.com.mx/p/{pid}"
        return d
    if tipo == "ITEM":
        d = W.datos_producto(ml, "item", pid)
        st, b = ml.req("GET", f"/items/{pid}")
        d["url"] = b.get("permalink") if st == 200 else f"https://articulo.mercadolibre.com.mx/{pid[:3]}-{pid[3:]}"
        return d
    # USER_PRODUCT: buscar la publicación activa que lo representa
    st, b = ml.req("GET", f"/user-products/{pid}")
    if st == 200 and b.get("user_id"):
        st2, b2 = ml.req("GET", f"/users/{b['user_id']}/items/search?user_product_id={pid}")
        items = (b2.get("results") or []) if st2 == 200 else []
        if items:
            return datos(ml, {"type": "ITEM", "id": items[0]})
    raise ValueError(f"No pude resolver {pid} ({tipo})")


def cmd_categorias(cfg, palabra):
    ml = P.ML(cfg)
    st, b = ml.req("GET", f"/sites/{SITE}/domain_discovery/search?limit=5&q={urllib.parse.quote(palabra)}")
    if st != 200:
        sys.exit(f"Error {st}: {b}")
    for r in b:
        print(f"{r['category_id']:<12} {r['category_name']}  ({r.get('domain_name', '')})")


def cmd_tanda(cfg):
    os.makedirs(P.LOGDIR, exist_ok=True)
    P.LOG_FILE = os.path.join(P.LOGDIR, f"mas-vendidos-{dt.date.today():%Y-%m-%d}.log")
    ml = P.ML(cfg)
    ahora = dt.datetime.now()
    carpeta = os.path.join(cfg.get("carpeta_tandas") or os.path.join(BASE, "grupo"), f"{ahora:%Y-%m-%d_%H%M%S}")
    base, k = carpeta, 2
    while os.path.exists(carpeta):
        carpeta, k = f"{base}_{k}", k + 1
    os.makedirs(carpeta)

    dias = cfg.get("mv_dias_sin_repetir", 3)
    corte = (ahora - dt.timedelta(days=dias)).date().isoformat()
    usados = {k: v for k, v in P.leer_json(REGISTRO, {}).items() if v >= corte}

    cats = cfg.get("mv_categorias") or []
    if not cats:
        sys.exit("Configura 'mv_categorias' en config.json (usa: python mas_vendidos.py categorias \"palabra\").")
    meta = cfg.get("mv_productos_por_tanda", 10)
    pmin, pmax = cfg.get("mv_precio_min", 0), cfg.get("mv_precio_max", 10 ** 9)

    # Ranking por categoría y luego intercalado: el #1 de cada categoría, después el #2, etc.
    rankings = []
    for c in cats:
        r = [e for e in mas_vendidos_categoria(ml, c) if e["id"] not in usados]
        P.log(f"Categoría {c}: {len(r)} más vendidos disponibles")
        rankings.append(r)
    candidatos = []
    while any(rankings):
        for r in rankings:
            if r:
                candidatos.append(r.pop(0))

    usar_tg = bool(cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id"))
    textos, pendientes, n = [], [], 0
    for e in candidatos:
        if n >= meta:
            break
        try:
            d = datos(ml, e)
            if not d.get("foto") or not d.get("precio") or not (pmin <= d["precio"] <= pmax):
                continue
            n += 1
            link = link_afiliado(d["url"], cfg)
            ruta = W.generar_imagen(d, cfg, os.path.join(carpeta, f"{n:02d}_{e['id']}.jpg"))
            texto = W.texto_grupo(d, link)
            textos.append(f"--- {n:02d} ({os.path.basename(ruta)}) ---\n{texto}\n")
            if not cfg.get("afiliado_parametros"):
                pendientes.append(f"{n:02d}  {d['url']}")
            if usar_tg and cfg.get("afiliado_parametros"):
                W.telegram_foto(cfg, ruta, texto)
                time.sleep(3)
            usados[e["id"]] = ahora.date().isoformat()
            P.log(f"[{n}/{meta}] #{e.get('position')} {d['titulo'][:60]} | {W.pesos(d['precio'])}")
        except Exception as ex:
            P.log(f"   Omitido {e.get('id')}: {ex}")

    with open(os.path.join(carpeta, "textos.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(textos))
    if pendientes:
        with open(os.path.join(carpeta, "LINKS_PARA_AFILIAR.txt"), "w", encoding="utf-8") as f:
            f.write("Genera tu link de afiliado de cada producto (Barra de Afiliados) y reemplázalo en textos.txt:\n\n")
            f.write("\n".join(pendientes) + "\n")
        P.log("Aviso: sin 'afiliado_parametros' los links NO llevan tu código. Revisa LINKS_PARA_AFILIAR.txt.")
    P.guardar_json(REGISTRO, usados)
    P.log(f"Tanda lista: {n} productos en {carpeta}")


def main():
    cfg = P.leer_json(P.CONFIG)
    if not cfg:
        sys.exit("Falta config.json.")
    a = sys.argv[1:]
    if a[:1] == ["tanda"]:
        cmd_tanda(cfg)
    elif a[:1] == ["categorias"] and len(a) > 1:
        cmd_categorias(cfg, " ".join(a[1:]))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
