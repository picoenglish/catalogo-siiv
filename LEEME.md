# Rutina SYSCOM → Mercado Libre (20 productos al día)

Cada día `publicar.py` hace esto:

1. Busca en tu cuenta de SYSCOM (por su servidor MCP) productos de las búsquedas de `config.json`. Descarta los que tengan poco stock, los que estén fuera de tu rango de costo y los que ya publicaste.
2. Para cada producto trae la ficha completa y todas las fotos.
3. Busca en Mercado Libre la categoría que le corresponde.
4. Calcula el precio para que, después de la comisión real de ML y del envío, te quede tu margen:
   `precio − comisión ML − envío ≥ costo SYSCOM (con IVA) × (1 + margen)`
5. Valida la publicación con Mercado Libre, la publica, le agrega la descripción y la registra en `publicados.json`, para no publicar dos veces el mismo producto.
6. Se detiene al llegar a `por_dia` publicaciones (20). Si un producto da error, pasa al siguiente. Si un producto falla 2 veces, ya no lo vuelve a intentar.

Requisito: Python 3.8 o más reciente. No necesita instalar librerías.

---

## Paso 1. Crear tu aplicación en Mercado Libre (una sola vez)

1. Entra a https://developers.mercadolibre.com.mx/devcenter con tu **cuenta vendedora** y haz clic en **Crear aplicación**.
2. Llena el formulario así:
   - **Nombre y descripción:** los que quieras (por ejemplo, "Publicador SYSCOM").
   - **URI de redirect:** `https://www.google.com/`. Debe ser exactamente la misma que `ml_redirect_uri` en `config.json`.
   - **PKCE:** actívalo.
   - **Scopes:** lectura, escritura y `offline_access` (este último sirve para renovar el token automáticamente).
   - **Tópicos:** marca **Items**. Los demás son opcionales.
3. Guarda la aplicación y copia el **App ID** y la **Secret Key**.

## Paso 2. Configurar

1. Copia `config.example.json` a `config.json`.
2. Llena estos campos:
   - `syscom_token`: tu token MCP de SYSCOM, solo la parte que empieza con `eyJ…`, sin la palabra "Bearer".
   - `ml_client_id`: el App ID de tu aplicación.
   - `ml_client_secret`: la Secret Key de tu aplicación.
3. Ajusta las búsquedas, el margen y los demás parámetros (ver la tabla de abajo).

> No compartas `config.json` ni `tokens_ml.json`: contienen tus credenciales.

## Paso 3. Autorizar tu cuenta de Mercado Libre (una sola vez)

```
python publicar.py auth
```

1. Abre el enlace que aparece y autoriza la aplicación.
2. El navegador te llevará a `https://www.google.com/?code=TG-...`. Copia esa dirección completa.
3. Ejecuta:

```
python publicar.py auth "https://www.google.com/?code=TG-...&state=..."
```

A partir de aquí el token se renueva solo cada 6 horas.

## Paso 4. Probar sin publicar nada

```
python publicar.py ejecutar
```

En la pantalla y en `logs/AAAA-MM-DD.log` verás, para cada producto: el título, el costo, el precio de venta, la categoría y si Mercado Libre lo considera **válido**. Si alguno sale "NO válido", el mensaje dice qué atributo falta.

## Paso 5. Publicar de verdad

```
python publicar.py ejecutar --real
python publicar.py estado
```

## Paso 6. Programarlo todos los días

**Windows (Programador de tareas):**
1. Abre el Programador de tareas y elige **Crear tarea básica** → **Diariamente**, por ejemplo a las 9:00.
2. En **Acción**, elige **Iniciar un programa** y llénalo así:
   - Programa: `python`
   - Argumentos: `publicar.py ejecutar --real`
   - Iniciar en: la carpeta donde está `publicar.py`

**Mac / Linux (cron):** ejecuta `crontab -e` y agrega esta línea:
```
7 9 * * * cd /ruta/a/syscom-ml && /usr/bin/python3 publicar.py ejecutar --real >> logs/cron.log 2>&1
```

Si lo ejecutas varias veces el mismo día no pasa nada: el script solo completa lo que falte para llegar a 20.

---

## Parámetros de `config.json`

| Campo | Qué hace |
|---|---|
| `por_dia` | Publicaciones por día (20). |
| `busquedas` | Búsquedas en el catálogo de SYSCOM. Se intercalan para variar las categorías. |
| `marca_filtro` | Solo una marca, en mayúsculas (por ejemplo `HIKVISION`). Déjalo vacío para incluir todas. |
| `marcas_excluir` | Marcas que no quieres publicar. |
| `stock_minimo` | Piezas mínimas en SYSCOM para publicar un producto. |
| `costo_min` / `costo_max` | Rango de tu costo en SYSCOM, con IVA, en MXN. |
| `margen_pct` | Tu ganancia sobre el costo, después de la comisión y el envío. |
| `costo_envio_estimado` | Lo que estimas pagar de envío en productos de $299 o más, donde el envío gratis es obligatorio. |
| `tipo_publicacion` | `gold_special` = Clásica; `gold_pro` = Premium (permite meses sin intereses, con más comisión). |
| `cantidad_max_publicada` | Piezas que muestras en ML (como máximo, el stock de SYSCOM). |
| `dias_preparacion` | Días de disponibilidad que se muestran al comprador, para darte tiempo de comprar en SYSCOM. |
| `garantia_tipo` / `garantia_tiempo` | Garantía que ofreces. |

## Limitaciones a tener en cuenta

- **Precios y stock:** el script publica con el costo y el stock del día en que publica. **No actualiza** las publicaciones si SYSCOM cambia el precio o se agota el producto. Si quieres, se puede agregar un comando `sincronizar`.
- **Atributos obligatorios:** algunas categorías de ML piden datos que SYSCOM no entrega en forma estructurada (voltaje, color, etc.). Esos productos salen con error en la simulación y el script los salta. Revisa el log.
- **Código de barras:** como SYSCOM no entrega el GTIN, el script declara "El producto no tiene código registrado".
- **Reglas de Mercado Libre:** revisa que puedas revender cada marca. Algunas marcas tienen restricciones en ML o exigen ser distribuidor autorizado.

---

# WhatsApp Business: enviar productos de Mercado Libre con tu link de afiliado

`whatsapp_afiliados.py` toma tus **links de afiliado**. Por cada uno trae de Mercado Libre la foto, el título y el precio del producto. Con eso genera una imagen cuadrada (con precio anterior y % de descuento si el producto tiene descuento) y la envía a tus contactos que **aceptaron recibir ofertas**, con un mensaje que incluye tu link.

Instala una librería antes de usarlo: `pip install pillow`

## A. Afiliados de Mercado Libre

1. Inscríbete en https://www.mercadolibre.com.mx/l/afiliados y espera a que te aprueben.
2. Genera tus links desde la **Central de Afiliados y Creadores** o con la **Barra de Afiliados** mientras navegas en Mercado Libre. Mercado Libre **no tiene una API** para generar estos links, así que este paso es manual. Solo puedes generar links de productos de vendedores con reputación verde.
3. Pega los links en `afiliados.csv` (usa `afiliados.ejemplo.csv` como base):

| Columna | Qué poner |
|---|---|
| `link_afiliado` | El link que te dio Mercado Libre. |
| `id_producto` | Opcional. El `MLM…` del producto, por si el script no logra identificarlo a partir del link corto. |
| `titulo` | Opcional. Un título más corto para la imagen. |
| `activo` | `si` o `no`. |

Para traer los datos del producto, el script usa la misma aplicación y los mismos tokens de Mercado Libre que `publicar.py`.

## B. API oficial de WhatsApp (Meta)

1. Entra a **business.facebook.com** y crea o verifica tu portafolio comercial (Meta Business).
2. Ve a **developers.facebook.com**, entra a **Mis apps** y crea una app de tipo **Empresa**. Agrégale el producto **WhatsApp**.
3. En **WhatsApp → Configuración de la API**, agrega tu número.
   - Si tu número ya está en la app de WhatsApp Business, Meta puede ofrecerte conectarlo sin perder la app ("coexistencia"). Si no te lo ofrece, tendrás que usar un número distinto para la API.
4. Copia el **Identificador del número de teléfono** en `wa_phone_number_id` de tu `config.json`.
5. Crea un token **permanente**:
   - En business.facebook.com, ve a **Configuración del negocio → Usuarios del sistema**.
   - Crea un usuario de tipo Administrador.
   - Asígnale la app y genera un token con los permisos `whatsapp_business_messaging` y `whatsapp_business_management`.
   - Pégalo en `wa_token`.
6. Agrega un **método de pago** en WhatsApp Manager. Los mensajes de marketing tienen costo por mensaje.

### Plantilla de mensaje (WhatsApp Manager → Plantillas → Crear)

- **Categoría:** Marketing
- **Nombre:** `producto_recomendado`
- **Idioma:** Español (MEX)
- **Encabezado:** Multimedia → Imagen. Sube una imagen de ejemplo, como `ejemplo_imagen.jpg`.
- **Cuerpo:**

```
¡Hola {{1}}! Te comparto esta oferta 👇

*{{2}}*
💰 Precio: {{3}}

Cómprala aquí: {{4}}

Responde BAJA si ya no quieres recibir ofertas.
```

- **Ejemplos de variables:** `Juan` · `Cámara WiFi 2MP` · `$489` · `https://mercadolibre.com/sec/abc123`

Espera a que Meta apruebe la plantilla. Normalmente tarda de minutos a unas horas.

## C. Contactos

Crea `contactos.csv` con las columnas `telefono,nombre,acepta`. Usa `contactos.ejemplo.csv` como base.

- **Solo** se envía a los contactos que tienen `acepta = si`. WhatsApp exige que el cliente haya aceptado recibir mensajes. Si envías sin permiso, la gente te bloquea o te reporta, y Meta baja la calidad de tu número hasta suspenderlo.
- Los números de 10 dígitos se completan solos con `52`.
- Si alguien responde **BAJA**, cámbiale `acepta` a `no`.

## D. Uso

```
python whatsapp_afiliados.py imagenes                 # genera las imágenes en ./imagenes y no envía nada
python whatsapp_afiliados.py prueba 4421234567        # envía el primer producto solo a tu número
python whatsapp_afiliados.py enviar                   # simulación: qué se mandaría y a cuántos
python whatsapp_afiliados.py enviar --real            # envía de verdad
```

- Cada vez que lo ejecutas envía hasta `wa_productos_por_dia` productos (3 por defecto) que todavía no se hayan enviado. Lo enviado queda registrado en `enviados_whatsapp.json`.
- Para programarlo todos los días, sigue los mismos pasos que con `publicar.py` (Programador de tareas o cron).

**Costo aproximado:** Meta cobra cada mensaje de marketing (en México, alrededor de $0.02 USD; revisa la tarifa vigente en tu WhatsApp Manager). Por ejemplo, 3 productos × 200 contactos = 600 mensajes al día. Ajusta `wa_productos_por_dia` para que te convenga.

---

# Estados de WhatsApp

WhatsApp **no permite publicar Estados de forma automática**: la API oficial no tiene esa función, y las herramientas no oficiales pueden hacer que te bloqueen el número. Por eso la rutina te deja los Estados **listos para publicar**, y tú solo los subes.

```
python whatsapp_afiliados.py estados
```

Genera la carpeta `estados/AAAA-MM-DD/` con:
- **Imágenes verticales** de 1080×1920 (el tamaño de un Estado). Cada una lleva la foto del producto, el título, el precio, el % de descuento y si tiene envío gratis.
- **`textos.txt`** con el texto de cada Estado: título, precio y **tu link**. Ese texto se pega como descripción del Estado.

Toma los productos de `afiliados.csv` y de tus propias publicaciones (`publicados.json`), hasta `estados_por_dia` (10 por defecto). No repite productos que ya usaste.

### Cómo pasarlos al celular
La forma más cómoda es guardar la carpeta `syscom-ml` dentro de **Google Drive para escritorio** o de **OneDrive**. Así las imágenes aparecen solas en la app de Drive o OneDrive de tu celular.

### Publicar cada Estado (unos 20 segundos)
1. En la app de Drive, abre la imagen y toca **Compartir → WhatsApp Business → Mi estado**.
2. En **Añade un comentario**, pega el texto de `textos.txt` que corresponde a esa imagen.
3. Toca **Enviar**.

### Programarlo
Programa `python whatsapp_afiliados.py estados` todos los días, por ejemplo a las 7:00, igual que `publicar.py`. Cuando abras tu celular, los Estados del día ya estarán listos.

---

# Grupo de WhatsApp: 10 productos, 2 veces al día

WhatsApp **no permite publicar en grupos de forma automática**. La API de Grupos de Meta solo sirve para grupos de hasta 8 personas creados por la propia API, y los bots no oficiales hacen que bloqueen tu número. Por eso la rutina te prepara cada tanda lista, y tú solo la reenvías al grupo (unos 2 minutos).

```
python whatsapp_afiliados.py grupo
```

Cada vez que lo ejecutas crea la carpeta `grupo/AAAA-MM-DD_HHMMSS/` con:
- **10 imágenes cuadradas**, cada una con la foto, el título, el precio, el % de descuento y si tiene envío gratis.
- **`textos.txt`** con el texto de cada producto y tu link, ya con formato de WhatsApp (*negritas* y ~precio tachado~).

Toma los productos de `afiliados.csv` y de tus publicaciones, y no repite un producto durante `grupo_dias_sin_repetir` días (7). Si no alcanzan los productos nuevos, el log te avisa para que agregues más links. Con 20 productos al día, conviene tener al menos 140 links para no repetir en una semana.

## Programarlo 2 veces al día

**Windows (Programador de tareas):** crea una tarea igual que la de `publicar.py`, con dos desencadenadores (*Diariamente* a las 10:00 y a las 18:00). Los datos de la acción son:
- Programa: `python`
- Argumentos: `whatsapp_afiliados.py grupo`
- Iniciar en: la carpeta de la rutina

**Mac / Linux (cron):**
```
3 10,18 * * * cd /ruta/a/syscom-ml && /usr/bin/python3 whatsapp_afiliados.py grupo >> logs/cron.log 2>&1
```

Guarda la carpeta en Google Drive u OneDrive para que las imágenes lleguen a tu celular.

## Reenviar la tanda al grupo (desde el celular)
1. En la app de Drive, abre la carpeta de la tanda y selecciona las 10 imágenes.
2. Toca **Compartir → WhatsApp Business** y elige tu grupo.
3. Copia el texto de cada producto desde `textos.txt` y pégalo como pie de su imagen. Si prefieres hacerlo más rápido, manda primero las 10 imágenes y después todo el texto en un solo mensaje.

## Opcional: publicar también en Telegram, 100 % automático

Telegram sí permite publicar automáticamente con su API oficial y gratuita.
1. En Telegram, habla con **@BotFather**, escribe `/newbot` y copia el **token** que te da en `telegram_bot_token`.
2. Crea un **canal** (o grupo) y agrega tu bot como **administrador** con permiso para publicar.
3. En `telegram_chat_id` pon `@nombre_de_tu_canal` si es público. Si es privado, pon su ID numérico, que empieza con `-100`.

Con eso, cada tanda se publica sola en Telegram, y en WhatsApp solo tienes que reenviarla. Puedes anunciar el canal en tu grupo de WhatsApp.

---

# Solo afiliado: los 10 más vendidos de Mercado Libre, 2 veces al día

`mas_vendidos.py` **no usa SYSCOM**. En cada tanda:
1. Consulta el ranking oficial de **Más vendidos** de Mercado Libre (API `/highlights`) en tus categorías. Esa API da el top 20 por categoría; no existe un top general de todo Mercado Libre.
2. Intercala los rankings: primero el #1 de cada categoría, luego el #2, y así sucesivamente. No repite productos durante `mv_dias_sin_repetir` días (3) y respeta tu rango de precios.
3. Genera 10 imágenes y `textos.txt` con tu link de afiliado, igual que el comando `grupo`.

## 1. Configurar (una vez)

1. Crea tu aplicación de Mercado Libre y autorízala con `python publicar.py auth` (pasos 1 a 3 del inicio de este documento). En `config.json` solo necesitas `ml_client_id`, `ml_client_secret` y `ml_redirect_uri`; `syscom_token` puede quedar vacío.
2. Busca las categorías que te interesan, por ejemplo:
   ```
   python mas_vendidos.py categorias "audifonos bluetooth"
   python mas_vendidos.py categorias "freidora de aire"
   ```
3. Pon los IDs en `config.json`, por ejemplo: `"mv_categorias": ["MLM1234", "MLM5678", ...]`. Con 5 a 10 categorías, cada tanda sale variada.

## 2. Tu código de afiliado

- **Si tu link de afiliado lleva un código fijo** (por ejemplo, termina en `?matt_tool=…` o algo parecido), copia esa parte en `afiliado_parametros`, por ejemplo `"matt_tool=12345678&matt_word=tunombre"`. La rutina se lo agrega a cada producto y queda 100 % automática. **Haz una compra de prueba** para confirmar que la comisión aparece en tu Central de Afiliados.
- **Si tu link es corto** (`mercadolibre.com/sec/…`), deja `afiliado_parametros` vacío. La rutina crea en cada tanda un archivo `LINKS_PARA_AFILIAR.txt` con los 10 productos. Generas tu link de cada uno con la Barra de Afiliados y lo reemplazas en `textos.txt`. Sin ese paso **no cobras comisión**.

## 3. Ejecutar y programar

```
python mas_vendidos.py tanda
```

Prográmalo 2 veces al día, por ejemplo a las 10:00 y a las 18:00, como el comando `grupo` (Programador de tareas o cron). Después reenvías la tanda a tu grupo de WhatsApp desde Drive, como se explica en "Reenviar la tanda al grupo". Si tienes Telegram configurado y `afiliado_parametros` lleno, la tanda también se publica sola en tu canal.

**Nota:** algunos más vendidos son de tipo `USER_PRODUCT` y a veces no se pueden convertir en una publicación pública. En ese caso, la rutina los salta y toma el siguiente del ranking.

---

# Instalación rápida en Windows: tandas a las 10:00 y 18:00 en tu Google Drive

1. Instala **Python** desde https://www.python.org/downloads/. Al instalar, marca **"Add python.exe to PATH"**.
2. Instala **Google Drive para computadora** (https://www.google.com/drive/download/) e inicia sesión con la misma cuenta que usas en tu celular. Te aparecerá una unidad, normalmente `G:\Mi unidad`.
3. Descomprime esta carpeta en tu computadora, por ejemplo en `C:\ofertas-ml`. **No la pongas dentro de Drive**, porque `config.json` y `tokens_ml.json` tienen tus credenciales.
4. Haz doble clic en **`instalar_windows.bat`**. Hace tres cosas:
   - instala la librería de imágenes;
   - crea `config.json`;
   - programa la rutina todos los días a las **10:00** y a las **18:00**.
5. Abre `config.json` con el Bloc de notas y llena:
   - `ml_client_id` y `ml_client_secret`: los datos de tu aplicación de Mercado Libre.
   - `mv_categorias`: tus categorías.
   - `afiliado_parametros`: tu código de afiliado, si tu link tiene uno.
   - `carpeta_tandas`: la carpeta de Drive donde quieres las tandas. Escribe las diagonales dobles, así: `"G:\\Mi unidad\\Ofertas"`.
6. Abre una terminal en la carpeta y autoriza tu cuenta de Mercado Libre:
   ```
   python publicar.py auth
   ```
7. Haz una tanda de prueba:
   ```
   python mas_vendidos.py tanda
   ```
   En unos segundos, la carpeta debe aparecer en la app de Drive de tu celular.

Desde ese momento, todos los días a las 10:00 y a las 18:00 se crea sola una carpeta nueva en Drive con las 10 imágenes y `textos.txt`. **La computadora tiene que estar encendida a esas horas.** Si estaba apagada, la tanda no se crea, pero puedes ejecutarla a mano en cualquier momento.

Si algo falla, revisa `logs\tareas.log`.

---

# WhatsApp para tu tienda SIIV Tecnologías (Minisitio SYSCOM)

`tienda_whatsapp.py` comparte productos de **tu tienda**, no de Mercado Libre. **No necesita Mercado Libre**: solo tu token de SYSCOM.

En cada tanda:
1. Busca productos de SYSCOM con buen stock en `tienda_busquedas` (cámaras, redes y control de acceso) e intercala las búsquedas para que la tanda salga variada.
2. Calcula el precio de tu tienda: costo SYSCOM con IVA + `tienda_margen_pct` (28 %), terminado en 9.
3. Genera 10 imágenes con el nombre de tu tienda, y `textos.txt` con el link a cada producto **en tu tienda**.
4. No repite productos en 7 días.

```
python tienda_whatsapp.py grupo      # 10 imágenes cuadradas + textos (grupo o lista de difusión)
python tienda_whatsapp.py estados    # 10 imágenes verticales para Estados
python tienda_whatsapp.py link 197091   # muestra el link que se generaría para un producto
```

## Configurar el link de producto (importante, una sola vez)

1. Abre tu tienda, entra a cualquier producto y copia el link de la barra de direcciones.
2. Busca dentro de ese link el número del producto. Es el mismo ID que usa SYSCOM; por ejemplo, la cámara Hikvision DS-2CE16D0T-ITF(C) tiene el ID `197091`.
3. En `tienda_url_producto`, pon ese link cambiando el número por `{id}`. Por ejemplo:
   `"https://www.productos-info.com/tienda/siiv-tecnologias/productos/{id}"` (ya viene así en config.example.json)
   Si el link usa el modelo en lugar del número, usa `{modelo}`.
4. Revisa que funcione con `python tienda_whatsapp.py link 197091` y abre el link que te muestra.

Mientras `tienda_url_producto` esté vacío, los links llevan a una búsqueda del modelo dentro de tu tienda.

## El precio de la imagen

El precio de la imagen es un **cálculo aproximado** con tu margen general. Si en tu tienda configuras márgenes por categoría, precios fijos o promociones, o si se aplica el piso (MAP), **el precio real puede ser distinto**. Pon en `tienda_margen_pct` el mismo margen general que tienes en la tienda.

## Programarlo

`instalar_windows.bat` programa `tanda_tienda.bat` todos los días a las **10:00** y a las **18:00**. La tanda se guarda en `carpeta_tandas`, que debe ser tu carpeta de Google Drive, y desde ahí la reenvías al grupo como se explica en "Reenviar la tanda al grupo".

---

# Catálogo de WhatsApp Business con productos de tu tienda

```
python catalogo_whatsapp.py
```

Crea `catalogo_whatsapp.csv` en el formato de catálogos de Meta. Cada producto lleva:
- título y descripción;
- precio de tu tienda (costo + 28 %);
- foto de SYSCOM;
- marca;
- **link al producto en tu tienda SIIV**.

Solo incluye productos con 10 piezas o más en SYSCOM, repartidos entre las búsquedas de `catalogo_busquedas` (12 por búsqueda, máximo 200).

## Subirlo a Meta y conectarlo a WhatsApp Business

1. Entra a **business.facebook.com/commerce** (Commerce Manager) con tu portafolio "Ofertas MercadoLibre" o el de tu negocio.
2. Toca **Crear catálogo**, elige **Comercio electrónico** y ponle de nombre "SIIV Tecnologías".
3. Dentro del catálogo, ve a **Catálogo → Fuentes de datos → Agregar artículos → Carga de datos (Data feed)**.
4. Sube `catalogo_whatsapp.csv`. Moneda: **MXN**.
5. Espera a que Meta revise los productos. Puede tardar desde minutos hasta 24 horas. Revisa en **Problemas** si rechazó alguno.
6. Conecta el catálogo a tu WhatsApp:
   - Si usas la **app WhatsApp Business**, ve a **Configuración → Herramientas para la empresa → Catálogo**. Si tu número está vinculado al mismo portafolio de Meta, ahí aparece la opción de usar el catálogo de Commerce Manager.
   - Si usas la **API de WhatsApp**, ve a **WhatsApp Manager → Catálogo → Conectar catálogo**.

Si la app de WhatsApp Business no te deja conectarlo, puedes agregar los productos a mano en **Catálogo → Agregar producto**, usando los datos del CSV. Es más lento; conviene subir solo los 30 a 50 más vendibles.

## Mantenerlo al día

Los precios y el stock de SYSCOM cambian. Vuelve a generar el archivo cada semana y súbelo de nuevo, o en Commerce Manager programa una **carga automática** desde una URL donde publiques el CSV.

**Importante:** el precio del CSV es un cálculo aproximado con tu margen general. Si tu tienda aplica márgenes por categoría o promociones, el precio en el link puede ser distinto.

---

# Actualización automática del catálogo de WhatsApp (GitHub Actions + Meta)

Todos los días a las **4:17 am**, GitHub genera `catalogo_whatsapp.csv` con los precios y el stock del día y lo publica en un link fijo. Meta Commerce Manager lee ese link cada día con su **carga programada**. No necesitas tener la PC encendida.

## 1. Crear el repositorio (una vez)
1. Crea una cuenta en **github.com** si no tienes.
2. Toca **New repository**:
   - Nombre: `catalogo-siiv`
   - Visibilidad: **Public**. Meta necesita leer el archivo sin contraseña. Tu token **no** se publica: va como secreto (paso 2), y `.gitignore` impide subir `config.json` y los tokens.
3. Toca **Add file → Upload files** y sube **todo el contenido** de esta carpeta, incluidas las carpetas `.github` y el archivo `.gitignore`.
   - Para ver `.github` en Windows, en el Explorador de archivos activa **Vista → Elementos ocultos**.

## 2. Guardar tu token de SYSCOM como secreto
1. En el repositorio ve a **Settings → Secrets and variables → Actions → New repository secret**.
2. Llénalo así:
   - Nombre: `SYSCOM_TOKEN`
   - Valor: tu token de SYSCOM, solo la parte `eyJ…`, sin "Bearer".

## 3. Probarlo
1. Ve a **Actions → Actualizar catálogo de WhatsApp → Run workflow**.
2. En 1 a 2 minutos debe quedar en verde ✅, con un archivo `catalogo_whatsapp.csv` nuevo.
3. Tu link fijo para Meta es:
   `https://raw.githubusercontent.com/TU_USUARIO/catalogo-siiv/main/catalogo_whatsapp.csv`

## 4. Conectarlo en Meta Commerce Manager
1. Entra a tu catálogo y ve a **Fuentes de datos → Agregar artículos → Carga de datos → Carga programada**.
2. Pega el link del paso 3.
3. Elige frecuencia **Diaria** a las **6:00 am** (después de que GitHub lo actualiza) y moneda **MXN**.

Desde ahí, los productos agotados salen del archivo y Meta los quita, los productos con stock entran, y los precios se actualizan solos.

## Importante: tu token de SYSCOM caduca cada 30 días
El token actual **vence el 9 de enero de 2027**. Antes de esa fecha:
1. Genera un token nuevo en **syscom.mx/mcp**.
2. Actualízalo en **Settings → Secrets → SYSCOM_TOKEN**.

Si se te pasa, GitHub te avisa por correo que el proceso falló, y el catálogo se queda con los datos del último día bueno.

Para cambiar las categorías o el margen del catálogo, edita `config.catalogo.json` en GitHub.

---

# Revisión diaria de stock en Mercado Libre (GitHub Actions)

Todos los días a las **6:41 am**, `stock_ml.py` revisa tus publicaciones de Mercado Libre y deja **activas solo las que tienen más de 20 piezas en SYSCOM**:

- Si una publicación activa tiene **20 piezas o menos** en SYSCOM, se **pausa**.
- Si una publicación que **pausó la rutina** vuelve a tener **más de 20**, se **reactiva** sola.
- No se tocan las publicaciones que pausaste tú a mano, ni las que no vienen de SYSCOM (las que no tienen el SKU `SYS-<id>`).
- La lista de publicaciones que pausó la rutina se guarda en `pausados_stock.json`.

Para cambiar el número de piezas, edita `ml_stock_minimo_activo` en `config.catalogo.json`.

## Configurarlo (una sola vez)

En el repositorio, ve a **Settings → Secrets and variables → Actions** y agrega estos secretos (`SYSCOM_TOKEN` ya lo tienes):

| Secreto | Qué poner |
|---|---|
| `ML_CLIENT_ID` | El App ID de tu aplicación de Mercado Libre (el mismo de `config.json`). |
| `ML_CLIENT_SECRET` | La Secret Key de tu aplicación. |
| `ML_REFRESH_TOKEN` | El token que te da `python stock_ml.py auth` (ver abajo). |
| `GH_PAT` | Un token de GitHub para que la rutina guarde el token renovado de Mercado Libre (ver abajo). |

### Obtener `ML_REFRESH_TOKEN`
En tu PC, en la carpeta de la rutina (donde está tu `config.json`):
```
python stock_ml.py auth
```
Abre el enlace, autoriza, copia la dirección a la que te llevó y ejecuta:
```
python stock_ml.py auth "https://www.google.com/?code=TG-...&state=..."
```
Pega el valor que aparece en el secreto `ML_REFRESH_TOKEN`. Esta autorización es aparte: no cambia el `tokens_ml.json` que usa `publicar.py` en tu PC.

### Crear `GH_PAT`
Mercado Libre entrega un token nuevo cada vez que se renueva y el anterior deja de servir, así que la rutina tiene que guardarlo de vuelta.
1. En GitHub ve a **Settings (tu perfil) → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. **Repository access:** solo `catalogo-siiv`.
3. **Permissions → Repository permissions → Secrets:** *Read and write*.
4. Elige la fecha de expiración más larga que te deje, genera el token y pégalo en el secreto `GH_PAT`.

## Probarlo
1. Ve a **Actions → Revisión diaria de stock en Mercado Libre → Run workflow**. Deja marcada la casilla **"Solo simular"**.
2. Abre la ejecución y revisa el paso "Revisar stock": muestra qué publicaciones **pausaría** o **reactivaría** y el stock de SYSCOM de cada una. No cambia nada.
3. Si todo se ve bien, no hagas nada más: la ejecución diaria de las 6:41 am ya aplica los cambios de verdad.

## Si algo falla
- **"Mercado Libre no renovó el token"**: vuelve a ejecutar `python stock_ml.py auth` y actualiza `ML_REFRESH_TOKEN`.
- **"sin dato de stock"**: SYSCOM no devolvió existencia para ese producto; la publicación no se toca ese día.
- GitHub te avisa por correo cuando la rutina falla.
