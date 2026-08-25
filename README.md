# Distribuidora mayorista — sitio completo con backend, login, pedidos y panel admin

Sistema en Flask: sitio público con catálogo, ofertas y destacados + carrito +
cuentas de cliente (con favoritos, direcciones y edición de datos) + panel de
administración con roles (admin/empleado), precios por escala, historial de
precios, edición de pedidos, dashboard con gráfico, export a Excel, remitos en
PDF, y bases para email real y backups.

## Instalación

```bash
python3 -m venv venv
source venv/bin/activate        # en Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Abrí http://127.0.0.1:5000 en el navegador. La base de datos SQLite
(`distribuidora.db`) se crea sola la primera vez, con datos de ejemplo
(incluye una oferta y dos productos destacados de muestra).

## Si venís de una versión anterior del proyecto

Volví a ampliar el modelo de datos (ofertas, destacados, escalas de precio,
favoritos, direcciones, empleados, etc). Borrá el archivo `distribuidora.db`
antes de arrancar de nuevo. A partir de esta versión el proyecto ya tiene
migraciones (Flask-Migrate) conectadas, así que los próximos cambios de
esquema ya no van a requerir borrar la base — se van a poder aplicar con:

```bash
flask db migrate -m "descripción del cambio"
flask db upgrade
```

## Antes de publicarlo

1. En `app.py`, cambiá `WHATSAPP_NUMBER` por el número real.
2. En `app.py`, cambiá `app.config['SECRET_KEY']` por una clave propia y secreta.
3. En `seed.py`, reemplazá "Marca B" y "Marca C" por los nombres reales de las
   otras marcas, y ajustá productos, precios, ofertas y destacados de New Pel.
4. Borrá el usuario admin de ejemplo o cambiale la contraseña en producción.
5. Configurá el email real (ver abajo) para que la recuperación de contraseña
   y el aviso de pedido nuevo funcionen de verdad, no solo en modo desarrollo.

## Email real (recuperar contraseña + aviso de pedido nuevo)

Por defecto el sistema funciona sin conexión a ningún servidor de email
("modo desarrollo"): el link para restablecer contraseña se muestra en
pantalla, y no hay aviso automático de pedidos nuevos.

Para activarlo de verdad, definí estas variables de entorno antes de correr
`python app.py` (o en la configuración de tu hosting):

```bash
export MAIL_SERVER=smtp.gmail.com       # o el de tu proveedor de email
export MAIL_PORT=587
export MAIL_USE_TLS=true
export MAIL_USERNAME=tu-email@gmail.com
export MAIL_PASSWORD=tu-contraseña-de-aplicación
export MAIL_DEFAULT_SENDER=tu-email@gmail.com
export ADMIN_EMAIL=email-donde-quieras-recibir-avisos@gmail.com
```

Con Gmail hace falta generar una "contraseña de aplicación" desde la
configuración de seguridad de la cuenta de Google (no la contraseña normal).
También podés usar SendGrid, Amazon SES, o el SMTP que te dé tu hosting.

Podés ver si el email está activo o no desde **Panel de administración →
Configuración**.

## Usuario administrador de ejemplo

- Email: `admin@distribuidora.com`
- Contraseña: `admin123`

## Roles de usuario

- **Cliente**: se registra solo, ve catálogo, favoritos, hace pedidos, ve su
  historial, edita sus datos y direcciones.
- **Empleado**: lo crea el admin desde el panel. Ve el resumen y gestiona
  pedidos (cambiar estado, agregar/quitar productos del pedido, exportar,
  generar remitos). No puede tocar productos, precios, marcas ni clientes.
- **Admin**: acceso total.

## Qué incluye

**Catálogo y home**
- Buscador, filtro por marca y por categoría, orden por precio o por más pedidos.
- Ofertas (precio tachado + precio con descuento) con sección propia en la home.
- Destacados elegidos por el admin, con sección propia en la home.
- Escala de precios por cantidad (ej: desde 10 unidades, otro precio) — se
  aplica sola al carrito según la cantidad que pida el cliente.
- Favoritos: el cliente marca productos con la estrella y los encuentra en
  "Favoritos".

**Cuenta de cliente**
- Registro, login (con bloqueo tras 5 intentos fallidos), recuperar
  contraseña, editar datos y contraseña desde "Mi cuenta".
- Direcciones de entrega guardadas, seleccionables al confirmar el pedido.
- Carrito con subtotal, respetando un pedido mínimo configurable.
- Historial de pedidos con indicador de novedades, "Repetir pedido", remito
  en PDF propio, y botón de WhatsApp con mensaje distinto según el estado
  del pedido.

**Seguridad**
- CSRF en todos los formularios (Flask-WTF).
- Límite de intentos de login (5 intentos, bloqueo de 10 min).
- Cuentas de cliente desactivables por el admin.
- Migraciones con Flask-Migrate para cambios de esquema futuros sin perder datos.

**Panel de administración**
- Navegación consistente, con permisos distintos para admin y empleado.
- Dashboard: pedidos del mes, facturado estimado, pendientes, clientes
  nuevos, gráfico de pedidos de los últimos 14 días, top de productos, y
  alertas de stock.
- Pedidos: filtrar por estado y por comercio, cambiar estado, agregar o
  quitar productos de un pedido ya creado (mientras no esté entregado ni
  cancelado), exportar todo a Excel, generar remito en PDF.
- Productos: agregar/editar/eliminar, precio, oferta, destacado, categoría,
  stock, cantidad mínima, escalas de precio por cantidad, historial de
  cambios de precio, y **foto subida directamente desde la compu** (o, si
  se prefiere, pegar una URL de imagen).
- Marcas: agregar, editar, marcar como destacada, eliminar.
- Clientes: listado con buscador, historial y total por cliente, activar/
  desactivar cuentas.
- Empleados: crear cuentas de empleado y activarlas/desactivarlas.
- Configuración: pedido mínimo, y estado de la conexión de email.

**Backups**
- `backup.py`: copia `distribuidora.db` a la carpeta `backups/` con fecha y
  hora, y conserva solo los últimos 30 backups. Corré `python backup.py`
  manualmente o programalo con cron (Linux/Mac) o el Programador de tareas
  de Windows para que corra todos los días. Ejemplo de cron diario a las
  3 AM:
  ```
  0 3 * * * cd /ruta/al/proyecto && /ruta/al/venv/bin/python backup.py
  ```
  Esto solo aplica si usás SQLite. Si pasás a PostgreSQL en producción, usá
  el backup automático que ofrezca tu hosting.

**Tests automáticos**
- `tests.py`: cubre home, catálogo, registro/login, carrito y checkout
  completo (incluyendo que respete el pedido mínimo y aplique la escala de
  precio), favoritos, control de acceso admin/empleado/cliente, bloqueo de
  login y cuentas desactivadas. Correr con:
  ```bash
  pytest tests.py -v
  ```
  Usan una base de datos en memoria, así que no afectan `distribuidora.db`.

## Para producción

Este servidor (`python app.py`) es para desarrollo. Para publicarlo hace
falta un hosting que corra Python (Render, Railway, PythonAnywhere, etc.) y
correrlo con un servidor de producción (`gunicorn app:app`).

La app ya está lista para PostgreSQL: definí la variable de entorno
`DATABASE_URL` (por ejemplo `postgresql://usuario:clave@host:5432/basededatos`)
y agregá `psycopg2-binary` a `requirements.txt`. Si no se define, sigue
usando SQLite local.

Para HTTPS y dominio propio, eso lo resuelve el hosting elegido.
