"""
Backup simple de la base de datos SQLite.

Uso manual:
    python backup.py

Uso programado (recomendado): agregarlo a una tarea programada (cron en
Linux/Mac, Programador de tareas en Windows) para que corra todos los días.
Los backups quedan en la carpeta backups/, con fecha y hora en el nombre.
Este script solo sirve si usás SQLite (el archivo distribuidora.db). Si en
algún momento pasás a PostgreSQL, hay que usar el backup propio del hosting
(la mayoría de Render/Railway/etc. lo hacen automático).
"""
import os
import shutil
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'distribuidora.db')
BACKUPS_DIR = os.path.join(BASE_DIR, 'backups')


def hacer_backup():
    if not os.path.exists(DB_PATH):
        print('No se encontró distribuidora.db, no hay nada que respaldar todavía.')
        return
    os.makedirs(BACKUPS_DIR, exist_ok=True)
    marca_tiempo = datetime.now().strftime('%Y%m%d-%H%M%S')
    destino = os.path.join(BACKUPS_DIR, f'distribuidora-{marca_tiempo}.db')
    shutil.copy2(DB_PATH, destino)
    print(f'Backup creado: {destino}')

    # Mantener solo los últimos 30 backups para no llenar el disco.
    backups = sorted(
        [f for f in os.listdir(BACKUPS_DIR) if f.startswith('distribuidora-')],
        reverse=True
    )
    for viejo in backups[30:]:
        os.remove(os.path.join(BACKUPS_DIR, viejo))


if __name__ == '__main__':
    hacer_backup()
