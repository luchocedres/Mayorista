from werkzeug.security import generate_password_hash
from models import Brand, Product, User, PriceTier, Settings


def run_seed(db):
    if Brand.query.count() > 0:
        return

    new_pel = Brand(nombre='New Pel', destacada=True,
                     descripcion='Nuestra marca estrella: calidad pareja, gramaje real y stock permanente.')
    marca_b = Brand(nombre='Marca B', destacada=False,
                     descripcion='Reemplazar por el nombre real de otra marca que manejás.')
    marca_c = Brand(nombre='Marca C', destacada=False,
                     descripcion='Reemplazar por el nombre real de otra marca que manejás.')
    db.session.add_all([new_pel, marca_b, marca_c])
    db.session.flush()

    p1 = Product(brand_id=new_pel.id, nombre='Papel higiénico New Pel hoja doble',
                 descripcion='Alta absorción, para reventa por bulto.', categoria='Papel higiénico',
                 unidad_venta='Bulto x 48 rollos', precio=18500, cantidad_minima=1,
                 stock_estado='disponible', destacado=True, icono='rollo')
    p2 = Product(brand_id=new_pel.id, nombre='Servilletas New Pel',
                 descripcion='Interfoliadas y de mesa, para gastronomía.', categoria='Servilletas',
                 unidad_venta='Caja x 5000 u.', precio=22000, precio_oferta=18900, oferta_activa=True,
                 cantidad_minima=1, stock_estado='disponible', icono='servilleta')
    p3 = Product(brand_id=new_pel.id, nombre='Rollo de cocina New Pel',
                 descripcion='Alta absorción, doble hoja.', categoria='Rollo de cocina',
                 unidad_venta='Pack x 12 u.', precio=9800, cantidad_minima=2,
                 stock_estado='disponible', destacado=True, icono='bobina')
    p4 = Product(brand_id=marca_b.id, nombre='Papel higiénico hoja simple',
                 descripcion='Buena relación precio-calidad para alto consumo.', categoria='Papel higiénico',
                 unidad_venta='Bulto x 48 rollos', precio=15200, cantidad_minima=1,
                 stock_estado='disponible', icono='rollo')
    p5 = Product(brand_id=marca_b.id, nombre='Bobina industrial',
                 descripcion='Para dispensadores de baños comerciales.', categoria='Rollo de cocina',
                 unidad_venta='Unidad', precio=6400, cantidad_minima=3,
                 stock_estado='a_consultar', icono='bobina')
    p6 = Product(brand_id=marca_c.id, nombre='Jabón líquido para manos',
                 descripcion='Para recarga de dispensadores.', categoria='Limpieza',
                 unidad_venta='Bidón x 5L', precio=7300, cantidad_minima=1,
                 stock_estado='disponible', icono='jabon')
    p7 = Product(brand_id=marca_c.id, nombre='Bolsas para residuos',
                 descripcion='Varios tamaños, en rollo o bulto.', categoria='Limpieza',
                 unidad_venta='Rollo', precio=None, cantidad_minima=1,
                 stock_estado='a_consultar', icono='bolsa')
    db.session.add_all([p1, p2, p3, p4, p5, p6, p7])
    db.session.flush()

    # Escala de precios por cantidad, a modo de ejemplo, para el producto estrella
    db.session.add_all([
        PriceTier(product_id=p1.id, cantidad_desde=10, precio=17800),
        PriceTier(product_id=p1.id, cantidad_desde=30, precio=16900),
    ])

    admin = User(
        nombre_comercio='Distribuidora (panel admin)',
        contacto_nombre='Admin',
        email='admin@distribuidora.com',
        telefono='',
        localidad='Gualeguaychú',
        password_hash=generate_password_hash('admin123'),
        is_admin=True,
    )
    db.session.add(admin)
    db.session.add(Settings(id=1, pedido_minimo=0))
    db.session.commit()
