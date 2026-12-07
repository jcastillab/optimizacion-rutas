"""El arranque de la app deja la base en la versión de esquema vigente."""

from app.db.migraciones import version_esperada


def test_la_app_arranca_con_la_base_en_la_version_de_esquema_vigente(api):
    with api.db() as db:
        assert db.connection().exec_driver_sql("PRAGMA user_version").scalar() == version_esperada()
