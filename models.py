from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin

db = SQLAlchemy()

favoritos_table = db.Table(
    'favoritos',
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('product_id', db.Integer, db.ForeignKey('product.id'), primary_key=True),
)


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    nombre_comercio = db.Column(db.String(120), nullable=False)
    contacto_nombre = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    telefono = db.Column(db.String(40))
    localidad = db.Column(db.String(80))
    is_admin = db.Column(db.Boolean, default=False)
    is_staff = db.Column(db.Boolean, default=False)  # empleado: gestiona pedidos, no productos/precios/clientes
    activo = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    reset_token = db.Column(db.String(180))
    reset_token_expira = db.Column(db.DateTime)

    orders = db.relationship('Order', backref='user', lazy=True, foreign_keys='Order.user_id')
    direcciones = db.relationship('Address', backref='user', lazy=True, cascade='all, delete-orphan')
    favoritos = db.relationship('Product', secondary=favoritos_table, lazy='subquery',
                                 backref=db.backref('favoritado_por', lazy=True))

    @property
    def rol(self):
        if self.is_admin:
            return 'admin'
        if self.is_staff:
            return 'empleado'
        return 'cliente'


class Address(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    etiqueta = db.Column(db.String(60), nullable=False)
    direccion = db.Column(db.String(255), nullable=False)
    notas = db.Column(db.String(255))


class Brand(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    destacada = db.Column(db.Boolean, default=False)
    descripcion = db.Column(db.String(255))
    products = db.relationship('Product', backref='brand', lazy=True, cascade='all, delete-orphan')


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    brand_id = db.Column(db.Integer, db.ForeignKey('brand.id'), nullable=False)
    nombre = db.Column(db.String(120), nullable=False)
    descripcion = db.Column(db.String(255))
    categoria = db.Column(db.String(60))
    unidad_venta = db.Column(db.String(60))
    precio = db.Column(db.Float)
    precio_oferta = db.Column(db.Float)
    oferta_activa = db.Column(db.Boolean, default=False)
    destacado = db.Column(db.Boolean, default=False)
    cantidad_minima = db.Column(db.Integer, default=1)
    stock_estado = db.Column(db.String(20), default='disponible')  # disponible | a_consultar | sin_stock
    imagen_url = db.Column(db.String(300))
    icono = db.Column(db.String(20), default='generico')
    activo = db.Column(db.Boolean, default=True)

    price_tiers = db.relationship('PriceTier', backref='product', lazy=True,
                                   cascade='all, delete-orphan', order_by='PriceTier.cantidad_desde')
    historial_precios = db.relationship('PriceHistory', backref='product', lazy=True,
                                         cascade='all, delete-orphan', order_by='PriceHistory.fecha.desc()')

    @property
    def en_oferta(self):
        return bool(self.oferta_activa and self.precio_oferta)

    def precio_base(self):
        return self.precio_oferta if self.en_oferta else self.precio

    def precio_para_cantidad(self, cantidad):
        """Devuelve el precio unitario aplicable: primero busca escala por cantidad,
        si no hay escala aplicable usa el precio de oferta (si está activa) o el precio normal."""
        mejor_tier = None
        for tier in self.price_tiers:
            if cantidad >= tier.cantidad_desde:
                if mejor_tier is None or tier.cantidad_desde > mejor_tier.cantidad_desde:
                    mejor_tier = tier
        if mejor_tier:
            return mejor_tier.precio
        return self.precio_base()


class PriceTier(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    cantidad_desde = db.Column(db.Integer, nullable=False)
    precio = db.Column(db.Float, nullable=False)


class PriceHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    precio_anterior = db.Column(db.Float)
    precio_nuevo = db.Column(db.Float)
    fecha = db.Column(db.DateTime, default=datetime.utcnow)


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    address_id = db.Column(db.Integer, db.ForeignKey('address.id'))
    estado = db.Column(db.String(20), default='pendiente')
    notas = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    actualizado_sin_ver = db.Column(db.Boolean, default=False)
    items = db.relationship('OrderItem', backref='order', lazy=True, cascade='all, delete-orphan')
    address = db.relationship('Address')

    @property
    def total(self):
        return sum((it.precio_unitario or 0) * it.cantidad for it in self.items)


class OrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    cantidad = db.Column(db.Integer, default=1)
    precio_unitario = db.Column(db.Float)  # precio congelado al momento del pedido
    product = db.relationship('Product')


class Settings(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    pedido_minimo = db.Column(db.Float, default=0)

    @staticmethod
    def get():
        s = Settings.query.get(1)
        if not s:
            s = Settings(id=1, pedido_minimo=0)
            db.session.add(s)
            db.session.commit()
        return s
