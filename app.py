import os
import io
import secrets
from datetime import datetime, timedelta
from urllib.parse import quote
from collections import Counter

from flask import Flask, render_template, redirect, url_for, request, session, flash, abort, send_file
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from flask_wtf import CSRFProtect
from flask_wtf.csrf import generate_csrf
from flask_mail import Mail, Message
from flask_migrate import Migrate
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from models import db, User, Brand, Product, Order, OrderItem, PriceTier, PriceHistory, Address, Settings

# TODO: reemplazar por el número real de WhatsApp del negocio
# Formato: 549 + código de área sin el 0 + número sin el 15
WHATSAPP_NUMBER = "5493446000000"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

INTENTOS_FALLIDOS = {}
MAX_INTENTOS = 5
BLOQUEO_MINUTOS = 10

MENSAJES_POR_ESTADO = {
    'pendiente': "Hola, quiero confirmar el estado de mi pedido #{id}.",
    'confirmado': "Hola, quiero coordinar la entrega de mi pedido #{id}.",
    'entregado': "Hola, tengo una consulta sobre mi pedido #{id} ya entregado.",
    'cancelado': "Hola, quiero consultar sobre mi pedido #{id} cancelado.",
}


def build_wa_link(mensaje=None):
    mensaje = mensaje or "Hola, vi la página web y quiero hacer un pedido de..."
    return f"https://wa.me/{WHATSAPP_NUMBER}?text={quote(mensaje)}"


def build_wa_mensaje_estado(order):
    plantilla = MENSAJES_POR_ESTADO.get(order.estado, MENSAJES_POR_ESTADO['pendiente'])
    return plantilla.format(id=order.id)


def create_app():
    app = Flask(__name__)
    app.url_map.strict_slashes = False  # /admin y /admin/ (con o sin barra final) funcionan igual
    app.config['SECRET_KEY'] = 'cambiar-esta-clave-en-produccion'
    app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get(
        'DATABASE_URL', f"sqlite:///{os.path.join(BASE_DIR, 'distribuidora.db')}"
    )
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # Email: si no se configuran estas variables de entorno, el sistema sigue
    # funcionando pero en modo "de desarrollo" (los links/avisos se muestran
    # en pantalla o en la consola en vez de mandarse por mail de verdad).
    app.config['MAIL_SERVER'] = os.environ.get('MAIL_SERVER')
    app.config['MAIL_PORT'] = int(os.environ.get('MAIL_PORT', 587))
    app.config['MAIL_USE_TLS'] = os.environ.get('MAIL_USE_TLS', 'true').lower() == 'true'
    app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME')
    app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD')
    app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_DEFAULT_SENDER', app.config['MAIL_USERNAME'])
    app.config['ADMIN_EMAIL'] = os.environ.get('ADMIN_EMAIL')
    app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'static', 'uploads')
    app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024  # 5 MB por imagen
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    db.init_app(app)
    CSRFProtect(app)
    app.jinja_env.globals['csrf_token'] = generate_csrf
    mail = Mail(app)
    Migrate(app, db)

    def email_configurado():
        return bool(app.config['MAIL_SERVER'] and app.config['MAIL_USERNAME'])

    def enviar_email(destinatarios, asunto, cuerpo):
        if not email_configurado():
            print(f"[EMAIL NO CONFIGURADO] Para: {destinatarios} | Asunto: {asunto}\n{cuerpo}\n")
            return False
        try:
            msg = Message(asunto, recipients=destinatarios if isinstance(destinatarios, list) else [destinatarios])
            msg.body = cuerpo
            mail.send(msg)
            return True
        except Exception as e:
            print(f"[ERROR ENVIANDO EMAIL] {e}")
            return False

    login_manager = LoginManager()
    login_manager.login_view = 'login'
    login_manager.login_message = 'Iniciá sesión para continuar.'
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    def get_cart():
        return session.setdefault('cart', {})

    def cart_items():
        cart = get_cart()
        items, total_unidades = [], 0
        for pid, qty in cart.items():
            product = Product.query.get(int(pid))
            if product:
                precio_unit = product.precio_para_cantidad(qty)
                items.append({'product': product, 'cantidad': qty, 'precio_unitario': precio_unit})
                total_unidades += qty
        return items, total_unidades

    def cart_subtotal(items):
        return sum((it['precio_unitario'] or 0) * it['cantidad'] for it in items)

    def admin_required():
        if not current_user.is_authenticated or not current_user.is_admin:
            abort(403)

    def staff_or_admin_required():
        if not current_user.is_authenticated or not (current_user.is_admin or current_user.is_staff):
            abort(403)

    @app.context_processor
    def inject_globals():
        cart = get_cart()
        pendientes_admin = 0
        if current_user.is_authenticated and (current_user.is_admin or current_user.is_staff):
            pendientes_admin = Order.query.filter_by(estado='pendiente').count()
        return {
            'cart_count': sum(cart.values()) if cart else 0,
            'pendientes_admin': pendientes_admin,
        }

    EXTENSIONES_PERMITIDAS = {'png', 'jpg', 'jpeg', 'webp', 'gif'}

    def guardar_imagen_subida(archivo):
        if not archivo or not archivo.filename:
            return None
        ext = archivo.filename.rsplit('.', 1)[-1].lower() if '.' in archivo.filename else ''
        if ext not in EXTENSIONES_PERMITIDAS:
            flash('La imagen tiene que ser png, jpg, jpeg, webp o gif.', 'error')
            return None
        nombre = secure_filename(f"{secrets.token_hex(8)}.{ext}")
        archivo.save(os.path.join(app.config['UPLOAD_FOLDER'], nombre))
        return url_for('static', filename=f'uploads/{nombre}')

    # ---------------- Público ----------------
    @app.route('/')
    def index():
        marcas_destacadas = Brand.query.filter_by(destacada=True).all()
        otras_marcas = Brand.query.filter_by(destacada=False).all()
        ofertas = Product.query.filter_by(activo=True, oferta_activa=True).all()
        destacados = Product.query.filter_by(activo=True, destacado=True).all()
        return render_template('index.html', marcas_destacadas=marcas_destacadas, otras_marcas=otras_marcas,
                                ofertas=ofertas, destacados=destacados, wa_link=build_wa_link())

    @app.route('/catalogo')
    def catalogo():
        q = request.args.get('q', '').strip()
        marca_id = request.args.get('marca', type=int)
        categoria = request.args.get('categoria', '').strip()
        orden = request.args.get('orden', '').strip()

        marcas = Brand.query.order_by(Brand.destacada.desc()).all()
        categorias = sorted({c[0] for c in db.session.query(Product.categoria)
                              .filter(Product.categoria.isnot(None)).distinct() if c[0]})

        productos_query = Product.query.filter_by(activo=True)
        if q:
            productos_query = productos_query.filter(Product.nombre.ilike(f'%{q}%'))
        if marca_id:
            productos_query = productos_query.filter_by(brand_id=marca_id)
        if categoria:
            productos_query = productos_query.filter_by(categoria=categoria)
        productos_filtrados_qs = productos_query.all()

        conteo_pedidos = {}
        if orden == 'mas_pedidos':
            contador = Counter()
            for it in OrderItem.query.all():
                contador[it.product_id] += it.cantidad
            conteo_pedidos = dict(contador)

        if orden == 'precio_asc':
            productos_filtrados_qs.sort(key=lambda p: (p.precio_base() is None, p.precio_base() or 0))
        elif orden == 'precio_desc':
            productos_filtrados_qs.sort(key=lambda p: (p.precio_base() is None, -(p.precio_base() or 0)))
        elif orden == 'mas_pedidos':
            productos_filtrados_qs.sort(key=lambda p: conteo_pedidos.get(p.id, 0), reverse=True)

        productos_filtrados = {p.id for p in productos_filtrados_qs}
        favoritos_ids = {p.id for p in current_user.favoritos} if current_user.is_authenticated else set()

        return render_template('catalogo.html', marcas=marcas, productos_filtrados=productos_filtrados,
                                q=q, marca_id=marca_id, categoria=categoria, categorias=categorias,
                                orden=orden, productos_ordenados=productos_filtrados_qs if orden else None,
                                favoritos_ids=favoritos_ids)

    @app.route('/favoritos/toggle/<int:product_id>', methods=['POST'])
    @login_required
    def toggle_favorito(product_id):
        product = Product.query.get_or_404(product_id)
        if product in current_user.favoritos:
            current_user.favoritos.remove(product)
        else:
            current_user.favoritos.append(product)
        db.session.commit()
        return redirect(request.referrer or url_for('catalogo'))

    @app.route('/favoritos')
    @login_required
    def favoritos():
        return render_template('favoritos.html', productos=current_user.favoritos)

    # ---------------- Carrito ----------------
    @app.route('/carrito/agregar/<int:product_id>', methods=['POST'])
    def agregar_carrito(product_id):
        product = Product.query.get_or_404(product_id)
        minimo = product.cantidad_minima or 1
        cantidad = max(minimo, int(request.form.get('cantidad', minimo)))
        cart = get_cart()
        cart[str(product_id)] = cart.get(str(product_id), 0) + cantidad
        session.modified = True
        flash(f'Agregado al pedido: {product.nombre}', 'ok')
        return redirect(request.referrer or url_for('catalogo'))

    @app.route('/carrito/quitar/<int:product_id>', methods=['POST'])
    def quitar_carrito(product_id):
        cart = get_cart()
        cart.pop(str(product_id), None)
        session.modified = True
        return redirect(url_for('carrito'))

    @app.route('/carrito/actualizar/<int:product_id>', methods=['POST'])
    def actualizar_carrito(product_id):
        cart = get_cart()
        cantidad = int(request.form.get('cantidad', 1))
        if cantidad <= 0:
            cart.pop(str(product_id), None)
        else:
            cart[str(product_id)] = cantidad
        session.modified = True
        return redirect(url_for('carrito'))

    @app.route('/carrito')
    def carrito():
        items, total = cart_items()
        settings = Settings.get()
        subtotal = cart_subtotal(items)
        return render_template('carrito.html', items=items, total=total, subtotal=subtotal,
                                pedido_minimo=settings.pedido_minimo)

    # ---------------- Autenticación ----------------
    @app.route('/registro', methods=['GET', 'POST'])
    def registro():
        if request.method == 'POST':
            email = request.form['email'].strip().lower()
            if User.query.filter_by(email=email).first():
                flash('Ya existe una cuenta con ese email.', 'error')
                return redirect(url_for('registro'))
            user = User(
                nombre_comercio=request.form['nombre_comercio'].strip(),
                contacto_nombre=request.form['contacto_nombre'].strip(),
                email=email,
                telefono=request.form.get('telefono', '').strip(),
                localidad=request.form.get('localidad', '').strip(),
                password_hash=generate_password_hash(request.form['password']),
            )
            db.session.add(user)
            db.session.commit()
            login_user(user)
            flash('Cuenta creada. ¡Bienvenido!', 'ok')
            return redirect(url_for('catalogo'))
        return render_template('registro.html')

    @app.route('/ingresar', methods=['GET', 'POST'])
    def login():
        if request.method == 'POST':
            email = request.form['email'].strip().lower()
            password = request.form['password']

            intento = INTENTOS_FALLIDOS.get(email)
            if intento and intento['bloqueado_hasta'] and intento['bloqueado_hasta'] > datetime.utcnow():
                minutos = int((intento['bloqueado_hasta'] - datetime.utcnow()).total_seconds() // 60) + 1
                flash(f'Demasiados intentos fallidos. Probá de nuevo en {minutos} min.', 'error')
                return render_template('login.html')

            user = User.query.filter_by(email=email).first()
            if user and check_password_hash(user.password_hash, password):
                if not user.activo:
                    flash('Tu cuenta está desactivada. Contactanos si creés que es un error.', 'error')
                    return render_template('login.html')
                INTENTOS_FALLIDOS.pop(email, None)
                login_user(user)
                return redirect(request.args.get('next') or url_for('catalogo'))

            registro_intento = INTENTOS_FALLIDOS.setdefault(email, {'conteo': 0, 'bloqueado_hasta': None})
            registro_intento['conteo'] += 1
            if registro_intento['conteo'] >= MAX_INTENTOS:
                registro_intento['bloqueado_hasta'] = datetime.utcnow() + timedelta(minutes=BLOQUEO_MINUTOS)
                flash(f'Demasiados intentos fallidos. Cuenta bloqueada {BLOQUEO_MINUTOS} min.', 'error')
            else:
                flash('Email o contraseña incorrectos.', 'error')
        return render_template('login.html')

    @app.route('/salir')
    @login_required
    def salir():
        logout_user()
        return redirect(url_for('index'))

    @app.route('/recuperar', methods=['GET', 'POST'])
    def recuperar():
        link_reset = None
        if request.method == 'POST':
            email = request.form['email'].strip().lower()
            user = User.query.filter_by(email=email).first()
            flash('Si el email está registrado, vas a recibir un link para restablecer tu contraseña.', 'ok')
            if user:
                token = secrets.token_urlsafe(32)
                user.reset_token = token
                user.reset_token_expira = datetime.utcnow() + timedelta(hours=1)
                db.session.commit()
                link = url_for('restablecer', token=token, _external=True)
                enviado = enviar_email(
                    user.email, 'Restablecer tu contraseña',
                    f"Hola {user.contacto_nombre},\n\nPara restablecer tu contraseña, entrá a este link "
                    f"(válido por 1 hora):\n{link}\n\nSi no lo pediste vos, ignorá este mensaje."
                )
                if not enviado:
                    link_reset = link  # modo desarrollo: se muestra en pantalla
        return render_template('recuperar.html', link_reset=link_reset)

    @app.route('/restablecer/<token>', methods=['GET', 'POST'])
    def restablecer(token):
        user = User.query.filter_by(reset_token=token).first()
        if not user or not user.reset_token_expira or user.reset_token_expira < datetime.utcnow():
            flash('El link para restablecer la contraseña es inválido o venció.', 'error')
            return redirect(url_for('recuperar'))
        if request.method == 'POST':
            user.password_hash = generate_password_hash(request.form['password'])
            user.reset_token = None
            user.reset_token_expira = None
            db.session.commit()
            flash('Contraseña actualizada. Ya podés ingresar.', 'ok')
            return redirect(url_for('login'))
        return render_template('restablecer.html', token=token)

    @app.route('/mi-cuenta', methods=['GET', 'POST'])
    @login_required
    def mi_cuenta():
        if request.method == 'POST':
            if request.form.get('accion') == 'datos':
                current_user.nombre_comercio = request.form['nombre_comercio'].strip()
                current_user.contacto_nombre = request.form['contacto_nombre'].strip()
                current_user.telefono = request.form.get('telefono', '').strip()
                current_user.localidad = request.form.get('localidad', '').strip()
                db.session.commit()
                flash('Datos actualizados.', 'ok')
            elif request.form.get('accion') == 'password':
                actual = request.form.get('password_actual', '')
                nueva = request.form.get('password_nueva', '')
                if not check_password_hash(current_user.password_hash, actual):
                    flash('La contraseña actual no es correcta.', 'error')
                else:
                    current_user.password_hash = generate_password_hash(nueva)
                    db.session.commit()
                    flash('Contraseña actualizada.', 'ok')
            return redirect(url_for('mi_cuenta'))
        return render_template('mi_cuenta.html')

    @app.route('/mis-direcciones', methods=['GET', 'POST'])
    @login_required
    def mis_direcciones():
        if request.method == 'POST':
            db.session.add(Address(
                user_id=current_user.id,
                etiqueta=request.form['etiqueta'].strip(),
                direccion=request.form['direccion'].strip(),
                notas=request.form.get('notas', '').strip(),
            ))
            db.session.commit()
            flash('Dirección agregada.', 'ok')
            return redirect(url_for('mis_direcciones'))
        return render_template('mis_direcciones.html', direcciones=current_user.direcciones)

    @app.route('/mis-direcciones/<int:address_id>/eliminar', methods=['POST'])
    @login_required
    def eliminar_direccion(address_id):
        direccion = Address.query.get_or_404(address_id)
        if direccion.user_id != current_user.id:
            abort(403)
        db.session.delete(direccion)
        db.session.commit()
        return redirect(url_for('mis_direcciones'))

    # ---------------- Checkout / pedidos ----------------
    @app.route('/checkout', methods=['GET', 'POST'])
    @login_required
    def checkout():
        items, total = cart_items()
        if not items:
            flash('Tu pedido está vacío.', 'error')
            return redirect(url_for('catalogo'))

        settings = Settings.get()
        subtotal = cart_subtotal(items)

        if request.method == 'POST':
            if subtotal < (settings.pedido_minimo or 0):
                flash(f'El pedido mínimo es ${settings.pedido_minimo:,.0f}. Agregá más productos para continuar.', 'error')
                return redirect(url_for('carrito'))

            notas = request.form.get('notas', '').strip()
            address_id = request.form.get('address_id', type=int)
            order = Order(user_id=current_user.id, notas=notas, address_id=address_id or None)
            db.session.add(order)
            db.session.flush()
            lineas = []
            for it in items:
                db.session.add(OrderItem(order_id=order.id, product_id=it['product'].id,
                                          cantidad=it['cantidad'], precio_unitario=it['precio_unitario']))
                lineas.append(f"- {it['cantidad']} x {it['product'].nombre}")
            db.session.commit()
            session['cart'] = {}
            session.modified = True

            mensaje = (f"Hola, soy {current_user.nombre_comercio} ({current_user.contacto_nombre}). "
                       f"Quiero confirmar el pedido #{order.id}:\n" + "\n".join(lineas))
            if notas:
                mensaje += f"\nNotas: {notas}"

            admin_email = os.environ.get('ADMIN_EMAIL')
            if admin_email:
                enviar_email(admin_email, f'Nuevo pedido #{order.id} — {current_user.nombre_comercio}',
                             mensaje + f"\n\nTotal estimado: ${order.total:,.0f}")

            return render_template('pedido_confirmado.html', order=order, wa_link=build_wa_link(mensaje))
        return render_template('checkout.html', items=items, total=total, subtotal=subtotal,
                                pedido_minimo=settings.pedido_minimo, direcciones=current_user.direcciones)

    @app.route('/mis-pedidos')
    @login_required
    def mis_pedidos():
        orders = Order.query.filter_by(user_id=current_user.id).order_by(Order.created_at.desc()).all()
        return render_template('mis_pedidos.html', orders=orders)

    @app.route('/mis-pedidos/<int:order_id>')
    @login_required
    def pedido_detalle(order_id):
        order = Order.query.get_or_404(order_id)
        if order.user_id != current_user.id and not (current_user.is_admin or current_user.is_staff):
            abort(403)
        if order.user_id == current_user.id and order.actualizado_sin_ver:
            order.actualizado_sin_ver = False
            db.session.commit()
        wa_estado_link = build_wa_link(build_wa_mensaje_estado(order))
        productos_disponibles = Product.query.filter_by(activo=True).order_by(Product.nombre).all() \
            if (current_user.is_admin or current_user.is_staff) else []
        return render_template('pedido_detalle.html', order=order, wa_estado_link=wa_estado_link,
                                productos_disponibles=productos_disponibles)

    @app.route('/mis-pedidos/<int:order_id>/repetir', methods=['POST'])
    @login_required
    def repetir_pedido(order_id):
        order = Order.query.get_or_404(order_id)
        if order.user_id != current_user.id:
            abort(403)
        cart = get_cart()
        for it in order.items:
            if it.product.activo:
                cart[str(it.product_id)] = cart.get(str(it.product_id), 0) + it.cantidad
        session.modified = True
        flash('Agregamos los productos de ese pedido a tu carrito.', 'ok')
        return redirect(url_for('carrito'))

    @app.route('/pedidos/<int:order_id>/remito.pdf')
    @login_required
    def remito_pdf(order_id):
        order = Order.query.get_or_404(order_id)
        if order.user_id != current_user.id and not (current_user.is_admin or current_user.is_staff):
            abort(403)
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        buffer = io.BytesIO()
        c = canvas.Canvas(buffer, pagesize=A4)
        width, height = A4
        y = height - 60

        c.setFont('Helvetica-Bold', 16)
        c.drawString(50, y, f'Remito - Pedido #{order.id}')
        y -= 30
        c.setFont('Helvetica', 10)
        c.drawString(50, y, f"Fecha: {order.created_at.strftime('%d/%m/%Y %H:%M')}")
        y -= 16
        c.drawString(50, y, f"Comercio: {order.user.nombre_comercio}")
        y -= 16
        c.drawString(50, y, f"Contacto: {order.user.contacto_nombre}  ·  Tel: {order.user.telefono or '-'}")
        y -= 16
        c.drawString(50, y, f"Localidad: {order.user.localidad or '-'}")
        if order.address:
            y -= 16
            c.drawString(50, y, f"Entregar en: {order.address.etiqueta} - {order.address.direccion}")
        y -= 30

        c.setFont('Helvetica-Bold', 11)
        c.drawString(50, y, 'Cant.')
        c.drawString(100, y, 'Producto')
        c.drawString(400, y, 'Precio')
        c.drawString(470, y, 'Subtotal')
        y -= 8
        c.line(50, y, 545, y)
        y -= 16

        c.setFont('Helvetica', 10)
        for it in order.items:
            precio = it.precio_unitario or 0
            subtotal = precio * it.cantidad
            c.drawString(50, y, str(it.cantidad))
            c.drawString(100, y, it.product.nombre[:48])
            c.drawString(400, y, f"${precio:,.0f}" if it.precio_unitario else "a consultar")
            c.drawString(470, y, f"${subtotal:,.0f}" if it.precio_unitario else "-")
            y -= 16
            if y < 80:
                c.showPage()
                y = height - 60

        y -= 10
        c.line(50, y, 545, y)
        y -= 20
        c.setFont('Helvetica-Bold', 12)
        c.drawString(400, y, f"Total: ${order.total:,.0f}")

        if order.notas:
            y -= 30
            c.setFont('Helvetica', 10)
            c.drawString(50, y, f"Notas: {order.notas}")

        c.save()
        buffer.seek(0)
        return send_file(buffer, as_attachment=True, download_name=f'remito-pedido-{order.id}.pdf',
                          mimetype='application/pdf')

    # ---------------- Admin: dashboard y pedidos (admin + empleado) ----------------
    @app.route('/admin')
    @login_required
    def admin_dashboard():
        staff_or_admin_required()
        inicio_mes = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        pedidos_mes = Order.query.filter(Order.created_at >= inicio_mes).all()
        cantidad_pedidos_mes = len(pedidos_mes)
        facturado_mes = sum(o.total for o in pedidos_mes)

        contador = Counter()
        for o in pedidos_mes:
            for it in o.items:
                contador[it.product.nombre] += it.cantidad
        top_productos = contador.most_common(5)

        pendientes = Order.query.filter_by(estado='pendiente').count()

        hoy = datetime.utcnow().date()
        dias = [hoy - timedelta(days=i) for i in range(13, -1, -1)]
        pedidos_todos = Order.query.filter(Order.created_at >= datetime.combine(dias[0], datetime.min.time())).all()
        conteo_por_dia = Counter(o.created_at.date() for o in pedidos_todos)
        chart_labels = [d.strftime('%d/%m') for d in dias]
        chart_data = [conteo_por_dia.get(d, 0) for d in dias]

        productos_alerta = Product.query.filter(Product.activo == True,
                                                  Product.stock_estado.in_(['sin_stock', 'a_consultar'])).all()
        clientes_nuevos_mes = User.query.filter(User.created_at >= inicio_mes, User.is_admin == False,
                                                  User.is_staff == False).count()

        return render_template('admin_dashboard.html', cantidad_pedidos_mes=cantidad_pedidos_mes,
                                facturado_mes=facturado_mes, top_productos=top_productos, pendientes=pendientes,
                                chart_labels=chart_labels, chart_data=chart_data,
                                productos_alerta=productos_alerta, clientes_nuevos_mes=clientes_nuevos_mes)

    @app.route('/admin/pedidos')
    @login_required
    def admin_pedidos():
        staff_or_admin_required()
        estado = request.args.get('estado', '').strip()
        q = request.args.get('q', '').strip()
        query = Order.query.join(User, Order.user_id == User.id)
        if estado:
            query = query.filter(Order.estado == estado)
        if q:
            query = query.filter(User.nombre_comercio.ilike(f'%{q}%'))
        orders = query.order_by(Order.created_at.desc()).all()
        return render_template('admin_pedidos.html', orders=orders, estado=estado, q=q)

    @app.route('/admin/pedidos/<int:order_id>/estado', methods=['POST'])
    @login_required
    def admin_actualizar_estado(order_id):
        staff_or_admin_required()
        order = Order.query.get_or_404(order_id)
        order.estado = request.form['estado']
        order.actualizado_sin_ver = True
        db.session.commit()
        return redirect(request.referrer or url_for('admin_pedidos'))

    @app.route('/admin/pedidos/<int:order_id>/agregar-item', methods=['POST'])
    @login_required
    def admin_agregar_item(order_id):
        staff_or_admin_required()
        order = Order.query.get_or_404(order_id)
        if order.estado in ('entregado', 'cancelado'):
            flash('No se puede modificar un pedido entregado o cancelado.', 'error')
            return redirect(url_for('pedido_detalle', order_id=order.id))
        product = Product.query.get_or_404(request.form['product_id'])
        cantidad = max(1, int(request.form.get('cantidad', 1)))
        existente = next((it for it in order.items if it.product_id == product.id), None)
        if existente:
            existente.cantidad += cantidad
            existente.precio_unitario = product.precio_para_cantidad(existente.cantidad)
        else:
            db.session.add(OrderItem(order_id=order.id, product_id=product.id, cantidad=cantidad,
                                      precio_unitario=product.precio_para_cantidad(cantidad)))
        db.session.commit()
        flash('Producto agregado al pedido.', 'ok')
        return redirect(url_for('pedido_detalle', order_id=order.id))

    @app.route('/admin/pedidos/<int:order_id>/quitar-item/<int:item_id>', methods=['POST'])
    @login_required
    def admin_quitar_item(order_id, item_id):
        staff_or_admin_required()
        order = Order.query.get_or_404(order_id)
        if order.estado in ('entregado', 'cancelado'):
            flash('No se puede modificar un pedido entregado o cancelado.', 'error')
            return redirect(url_for('pedido_detalle', order_id=order.id))
        item = OrderItem.query.get_or_404(item_id)
        if item.order_id != order.id:
            abort(404)
        db.session.delete(item)
        db.session.commit()
        flash('Producto quitado del pedido.', 'ok')
        return redirect(url_for('pedido_detalle', order_id=order.id))

    @app.route('/admin/pedidos/exportar.xlsx')
    @login_required
    def admin_exportar_pedidos():
        staff_or_admin_required()
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = 'Pedidos'
        ws.append(['Pedido', 'Fecha', 'Comercio', 'Contacto', 'Teléfono', 'Estado', 'Producto', 'Cantidad', 'Total'])
        for o in Order.query.order_by(Order.created_at.desc()).all():
            for it in o.items:
                ws.append([o.id, o.created_at.strftime('%d/%m/%Y %H:%M'), o.user.nombre_comercio,
                           o.user.contacto_nombre, o.user.telefono, o.estado, it.product.nombre,
                           it.cantidad, o.total])
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        return send_file(buffer, as_attachment=True, download_name='pedidos.xlsx',
                          mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    # ---------------- Admin: productos, marcas, clientes, empleados, config (solo admin) ----------------
    @app.route('/admin/productos', methods=['GET', 'POST'])
    @login_required
    def admin_productos():
        admin_required()
        if request.method == 'POST':
            precio = request.form.get('precio', '').strip()
            imagen = guardar_imagen_subida(request.files.get('imagen_archivo'))
            if not imagen:
                imagen = request.form.get('imagen_url', '').strip() or None
            db.session.add(Product(
                brand_id=int(request.form['brand_id']),
                nombre=request.form['nombre'].strip(),
                descripcion=request.form.get('descripcion', '').strip(),
                categoria=request.form.get('categoria', '').strip() or None,
                unidad_venta=request.form.get('unidad_venta', '').strip(),
                precio=float(precio) if precio else None,
                cantidad_minima=int(request.form.get('cantidad_minima') or 1),
                stock_estado=request.form.get('stock_estado', 'disponible'),
                imagen_url=imagen,
                destacado=bool(request.form.get('destacado')),
            ))
            db.session.commit()
            flash('Producto agregado.', 'ok')
            return redirect(url_for('admin_productos'))
        marcas = Brand.query.all()
        q = request.args.get('q', '').strip()
        productos_query = Product.query
        if q:
            productos_query = productos_query.filter(Product.nombre.ilike(f'%{q}%'))
        productos = productos_query.all()
        return render_template('admin_productos.html', marcas=marcas, productos=productos, q=q)

    @app.route('/admin/productos/<int:product_id>/editar', methods=['GET', 'POST'])
    @login_required
    def admin_editar_producto(product_id):
        admin_required()
        product = Product.query.get_or_404(product_id)
        marcas = Brand.query.all()
        if request.method == 'POST':
            precio_nuevo_str = request.form.get('precio', '').strip()
            precio_nuevo = float(precio_nuevo_str) if precio_nuevo_str else None
            if precio_nuevo != product.precio:
                db.session.add(PriceHistory(product_id=product.id, precio_anterior=product.precio,
                                             precio_nuevo=precio_nuevo))
            product.brand_id = int(request.form['brand_id'])
            product.nombre = request.form['nombre'].strip()
            product.descripcion = request.form.get('descripcion', '').strip()
            product.categoria = request.form.get('categoria', '').strip() or None
            product.unidad_venta = request.form.get('unidad_venta', '').strip()
            product.precio = precio_nuevo
            precio_oferta_str = request.form.get('precio_oferta', '').strip()
            product.precio_oferta = float(precio_oferta_str) if precio_oferta_str else None
            product.oferta_activa = bool(request.form.get('oferta_activa'))
            product.destacado = bool(request.form.get('destacado'))
            product.cantidad_minima = int(request.form.get('cantidad_minima') or 1)
            product.stock_estado = request.form.get('stock_estado', 'disponible')
            imagen_nueva = guardar_imagen_subida(request.files.get('imagen_archivo'))
            if imagen_nueva:
                product.imagen_url = imagen_nueva
            elif request.form.get('imagen_url', '').strip():
                product.imagen_url = request.form.get('imagen_url', '').strip()
            db.session.commit()
            flash('Producto actualizado.', 'ok')
            return redirect(url_for('admin_productos'))
        return render_template('admin_editar_producto.html', product=product, marcas=marcas)

    @app.route('/admin/productos/<int:product_id>/eliminar', methods=['POST'])
    @login_required
    def admin_eliminar_producto(product_id):
        admin_required()
        product = Product.query.get_or_404(product_id)
        db.session.delete(product)
        db.session.commit()
        flash('Producto eliminado.', 'ok')
        return redirect(url_for('admin_productos'))

    @app.route('/admin/productos/<int:product_id>/toggle', methods=['POST'])
    @login_required
    def admin_toggle_producto(product_id):
        admin_required()
        product = Product.query.get_or_404(product_id)
        product.activo = not product.activo
        db.session.commit()
        return redirect(url_for('admin_productos'))

    @app.route('/admin/productos/<int:product_id>/escalas', methods=['POST'])
    @login_required
    def admin_agregar_escala(product_id):
        admin_required()
        product = Product.query.get_or_404(product_id)
        db.session.add(PriceTier(product_id=product.id,
                                  cantidad_desde=int(request.form['cantidad_desde']),
                                  precio=float(request.form['precio'])))
        db.session.commit()
        flash('Escala de precio agregada.', 'ok')
        return redirect(url_for('admin_editar_producto', product_id=product.id))

    @app.route('/admin/productos/escalas/<int:tier_id>/eliminar', methods=['POST'])
    @login_required
    def admin_eliminar_escala(tier_id):
        admin_required()
        tier = PriceTier.query.get_or_404(tier_id)
        product_id = tier.product_id
        db.session.delete(tier)
        db.session.commit()
        return redirect(url_for('admin_editar_producto', product_id=product_id))

    @app.route('/admin/marcas', methods=['GET', 'POST'])
    @login_required
    def admin_marcas():
        admin_required()
        if request.method == 'POST':
            db.session.add(Brand(
                nombre=request.form['nombre'].strip(),
                descripcion=request.form.get('descripcion', '').strip(),
                destacada=bool(request.form.get('destacada')),
            ))
            db.session.commit()
            flash('Marca agregada.', 'ok')
            return redirect(url_for('admin_marcas'))
        marcas = Brand.query.all()
        return render_template('admin_marcas.html', marcas=marcas)

    @app.route('/admin/marcas/<int:brand_id>/editar', methods=['POST'])
    @login_required
    def admin_editar_marca(brand_id):
        admin_required()
        marca = Brand.query.get_or_404(brand_id)
        marca.nombre = request.form['nombre'].strip()
        marca.descripcion = request.form.get('descripcion', '').strip()
        marca.destacada = bool(request.form.get('destacada'))
        db.session.commit()
        flash('Marca actualizada.', 'ok')
        return redirect(url_for('admin_marcas'))

    @app.route('/admin/marcas/<int:brand_id>/eliminar', methods=['POST'])
    @login_required
    def admin_eliminar_marca(brand_id):
        admin_required()
        marca = Brand.query.get_or_404(brand_id)
        db.session.delete(marca)
        db.session.commit()
        flash('Marca y sus productos eliminados.', 'ok')
        return redirect(url_for('admin_marcas'))

    @app.route('/admin/clientes')
    @login_required
    def admin_clientes():
        admin_required()
        q = request.args.get('q', '').strip()
        query = User.query.filter_by(is_admin=False, is_staff=False)
        if q:
            query = query.filter(User.nombre_comercio.ilike(f'%{q}%'))
        clientes = query.order_by(User.created_at.desc()).all()
        pedidos_por_cliente = {c.id: {'cantidad': len(c.orders), 'total': sum(o.total for o in c.orders)}
                                for c in clientes}
        return render_template('admin_clientes.html', clientes=clientes, q=q,
                                pedidos_por_cliente=pedidos_por_cliente)

    @app.route('/admin/clientes/<int:user_id>')
    @login_required
    def admin_cliente_detalle(user_id):
        admin_required()
        cliente = User.query.get_or_404(user_id)
        pedidos = Order.query.filter_by(user_id=cliente.id).order_by(Order.created_at.desc()).all()
        total_historico = sum(o.total for o in pedidos)
        return render_template('admin_cliente_detalle.html', cliente=cliente, pedidos=pedidos,
                                total_historico=total_historico)

    @app.route('/admin/clientes/<int:user_id>/toggle-activo', methods=['POST'])
    @login_required
    def admin_toggle_cliente(user_id):
        admin_required()
        cliente = User.query.get_or_404(user_id)
        cliente.activo = not cliente.activo
        db.session.commit()
        flash('Cliente actualizado.', 'ok')
        return redirect(request.referrer or url_for('admin_clientes'))

    @app.route('/admin/empleados', methods=['GET', 'POST'])
    @login_required
    def admin_empleados():
        admin_required()
        if request.method == 'POST':
            email = request.form['email'].strip().lower()
            if User.query.filter_by(email=email).first():
                flash('Ya existe una cuenta con ese email.', 'error')
                return redirect(url_for('admin_empleados'))
            db.session.add(User(
                nombre_comercio='Equipo interno',
                contacto_nombre=request.form['contacto_nombre'].strip(),
                email=email,
                password_hash=generate_password_hash(request.form['password']),
                is_staff=True,
            ))
            db.session.commit()
            flash('Empleado agregado. Ya puede ingresar con ese email y contraseña.', 'ok')
            return redirect(url_for('admin_empleados'))
        empleados = User.query.filter_by(is_staff=True).all()
        return render_template('admin_empleados.html', empleados=empleados)

    @app.route('/admin/empleados/<int:user_id>/toggle-activo', methods=['POST'])
    @login_required
    def admin_toggle_empleado(user_id):
        admin_required()
        empleado = User.query.get_or_404(user_id)
        empleado.activo = not empleado.activo
        db.session.commit()
        return redirect(url_for('admin_empleados'))

    @app.route('/admin/config', methods=['GET', 'POST'])
    @login_required
    def admin_config():
        admin_required()
        settings = Settings.get()
        if request.method == 'POST':
            settings.pedido_minimo = float(request.form.get('pedido_minimo') or 0)
            db.session.commit()
            flash('Configuración actualizada.', 'ok')
            return redirect(url_for('admin_config'))
        return render_template('admin_config.html', settings=settings,
                                email_configurado=email_configurado())

    @app.errorhandler(403)
    def forbidden(e):
        return render_template('403.html'), 403

    return app


app = create_app()

with app.app_context():
    db.create_all()
    from seed import run_seed
    run_seed(db)

if __name__ == '__main__':
    app.run(debug=True)
