"""
Tests básicos del sistema. Correr con: pytest tests.py -v

Usan una base de datos SQLite en memoria, así que no tocan distribuidora.db.
"""
import re
import os
import tempfile
import pytest

os.environ['DATABASE_URL'] = 'sqlite://'  # en memoria, solo para los tests

from app import app as flask_app
from models import db, User, Order


@pytest.fixture
def client():
    flask_app.config['TESTING'] = True
    flask_app.config['WTF_CSRF_ENABLED'] = True
    with flask_app.test_client() as c:
        yield c


def get_csrf(html):
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, "No se encontró el token CSRF en la página"
    return m.group(1)


def registrar_cliente(client, email='cliente@test.com'):
    r = client.get('/registro')
    token = get_csrf(r.get_data(as_text=True))
    return client.post('/registro', data={
        'csrf_token': token, 'nombre_comercio': 'Kiosco Test', 'contacto_nombre': 'Juan',
        'email': email, 'telefono': '123', 'localidad': 'Gualeguaychú', 'password': '1234',
    }, follow_redirects=True)


def login(client, email, password):
    r = client.get('/ingresar')
    token = get_csrf(r.get_data(as_text=True))
    return client.post('/ingresar', data={'csrf_token': token, 'email': email, 'password': password},
                        follow_redirects=True)


def test_home_carga():
    with flask_app.test_client() as c:
        r = c.get('/')
        assert r.status_code == 200
        assert 'New Pel' in r.get_data(as_text=True)


def test_catalogo_carga_y_filtra(client):
    r = client.get('/catalogo')
    assert r.status_code == 200
    r = client.get('/catalogo?q=papel')
    assert r.status_code == 200
    r = client.get('/catalogo?orden=precio_asc')
    assert r.status_code == 200


def test_registro_y_login(client):
    r = registrar_cliente(client)
    assert r.status_code == 200
    client.get('/salir')
    r = login(client, 'cliente@test.com', '1234')
    assert r.status_code == 200
    assert 'Mis pedidos' in r.get_data(as_text=True)


def test_carrito_y_checkout_completo(client):
    registrar_cliente(client, email='comprador@test.com')
    r = client.get('/catalogo')
    token = get_csrf(r.get_data(as_text=True))
    r = client.post('/carrito/agregar/1', data={'csrf_token': token, 'cantidad': 2}, follow_redirects=True)
    assert r.status_code == 200

    r = client.get('/checkout')
    token = get_csrf(r.get_data(as_text=True))
    r = client.post('/checkout', data={'csrf_token': token, 'notas': 'entregar a la tarde'},
                     follow_redirects=True)
    assert r.status_code == 200
    assert 'registrado' in r.get_data(as_text=True)

    r = client.get('/mis-pedidos')
    assert 'Pedido #1' in r.get_data(as_text=True)


def test_pedido_minimo_bloquea_checkout(client):
    with flask_app.app_context():
        from models import Settings
        s = Settings.get()
        s.pedido_minimo = 999999999
        db.session.commit()

    registrar_cliente(client, email='minimo@test.com')
    r = client.get('/catalogo')
    token = get_csrf(r.get_data(as_text=True))
    client.post('/carrito/agregar/1', data={'csrf_token': token, 'cantidad': 1}, follow_redirects=True)

    r = client.get('/checkout')
    token = get_csrf(r.get_data(as_text=True))
    r = client.post('/checkout', data={'csrf_token': token}, follow_redirects=True)
    assert 'pedido mínimo' in r.get_data(as_text=True)

    with flask_app.app_context():
        from models import Settings
        s = Settings.get()
        s.pedido_minimo = 0
        db.session.commit()


def test_favoritos(client):
    registrar_cliente(client, email='fan@test.com')
    r = client.get('/catalogo')
    token = get_csrf(r.get_data(as_text=True))
    r = client.post('/favoritos/toggle/1', data={'csrf_token': token}, follow_redirects=True)
    assert r.status_code == 200
    r = client.get('/favoritos')
    assert r.status_code == 200


def test_admin_solo_admin_puede_ver_productos(client):
    registrar_cliente(client, email='noadmin@test.com')
    r = client.get('/admin/productos')
    assert r.status_code == 403

    client.get('/salir')
    login(client, 'admin@distribuidora.com', 'admin123')
    r = client.get('/admin/productos')
    assert r.status_code == 200
    r = client.get('/admin/clientes')
    assert r.status_code == 200
    r = client.get('/admin/empleados')
    assert r.status_code == 200


def test_empleado_ve_pedidos_pero_no_productos(client):
    with flask_app.app_context():
        from werkzeug.security import generate_password_hash
        empleado = User(nombre_comercio='Equipo interno', contacto_nombre='Pedro',
                         email='pedro@distribuidora.com', is_staff=True,
                         password_hash=generate_password_hash('pedro123'))
        db.session.add(empleado)
        db.session.commit()

    login(client, 'pedro@distribuidora.com', 'pedro123')
    r = client.get('/admin')
    assert r.status_code == 200
    r = client.get('/admin/pedidos')
    assert r.status_code == 200
    r = client.get('/admin/productos')
    assert r.status_code == 403
    r = client.get('/admin/clientes')
    assert r.status_code == 403


def test_login_bloquea_tras_intentos_fallidos(client):
    registrar_cliente(client, email='bloqueo@test.com')
    client.get('/salir')
    for _ in range(5):
        r = client.get('/ingresar')
        token = get_csrf(r.get_data(as_text=True))
        r = client.post('/ingresar', data={'csrf_token': token, 'email': 'bloqueo@test.com', 'password': 'mala'},
                         follow_redirects=True)
    assert 'bloqueada' in r.get_data(as_text=True) or 'Probá de nuevo' in r.get_data(as_text=True)


def test_cuenta_desactivada_no_puede_loguear(client):
    registrar_cliente(client, email='desactivar@test.com')
    with flask_app.app_context():
        u = User.query.filter_by(email='desactivar@test.com').first()
        u.activo = False
        db.session.commit()
    client.get('/salir')
    r = login(client, 'desactivar@test.com', '1234')
    assert 'desactivada' in r.get_data(as_text=True)
