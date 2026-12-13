"""Suite de pruebas automatizadas para Café Zorzal (Flask + SQLite + Turso Hrana HTTP v2)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest

import app as app_module
import database
import db


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', html)
    assert match, "No se encontró el token CSRF en el formulario"
    return match.group(1)


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_cafe_zorzal.db"
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("CAFE_ZORZAL_DB", str(db_file))
    monkeypatch.setenv("FLASK_ENV", "development")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("ADMIN_PASSCODE", "AdminClaveSegura2026!")
    monkeypatch.setenv("COOKIE_SECURE", "false")

    flask_app = app_module.create_app({"TESTING": True, "RATELIMIT_ENABLED": False})
    with flask_app.test_client() as test_client:
        yield test_client


def test_health_and_catalog_render(client):
    res_health = client.get("/health")
    assert res_health.status_code == 200
    payload = res_health.get_json()
    assert payload["ok"] is True
    assert payload["backend"] == "sqlite"

    res_home = client.get("/")
    assert res_home.status_code == 200
    html = res_home.get_data(as_text=True)
    # Catálogo actualizado de python_app
    assert "500 g (Molido)" in html
    assert "400 g (Molido)" in html
    assert "$35.000" in html
    assert "$30.000" in html
    assert "Próximamente" in html
    # Cabeceras de seguridad y no-store en páginas dinámicas
    assert res_home.headers.get("X-Content-Type-Options") == "nosniff"
    assert res_home.headers.get("X-Frame-Options") == "DENY"
    assert "Content-Security-Policy" in res_home.headers
    assert "no-store" in (res_home.headers.get("Cache-Control") or "")
    # Sin enlace público al panel admin en el footer
    assert 'href="/admin"' not in html

    # Un POST a /admin/auth sin CSRF válido rechaza con 403 con vista amigable en español
    res_bad_csrf = client.post("/admin/auth", data={"passcode": "AdminClaveSegura2026!"})
    assert res_bad_csrf.status_code == 403
    assert "Sesión de seguridad expirada" in res_bad_csrf.get_data(as_text=True)


def test_register_login_and_pending_order_workflow(client):
    # 1. Registro de nuevo cliente
    reg_page = client.get("/registro").get_data(as_text=True)
    csrf = _extract_csrf(reg_page)
    res_reg = client.post(
        "/registro",
        data={
            "_csrf_token": csrf,
            "nombre": "Sofía Torres",
            "email": "sofia@ejemplo.com",
            "telefono": "3125550199",
            "ciudad": "Manizales",
            "tipo_cliente": "detal",
            "password": "MiPasswordSeguro1!",
        },
        follow_redirects=True,
    )
    assert res_reg.status_code == 200
    html_portal = res_reg.get_data(as_text=True)
    assert "Hola, Sofía Torres" in html_portal
    assert "25" in html_portal  # Bono de bienvenida

    # 2. Intento inválido: pedir producto Próximamente (250g)
    csrf_portal = _extract_csrf(html_portal)
    res_unavail = client.post(
        "/portal/comprar",
        data={
            "_csrf_token": csrf_portal,
            "producto_id": "zorzal-tradicional-250g",
            "modalidad": "detal",
            "molienda": database.MOLIENDAS_DISPONIBLES[0],
            "cantidad": "1",
        },
        follow_redirects=True,
    )
    assert "próximamente" in res_unavail.get_data(as_text=True).lower()

    # 3. Intento inválido: tarifa mayorista sin cumplir mínimo (mínimo 12 para 500g)
    res_min = client.post(
        "/portal/comprar",
        data={
            "_csrf_token": csrf_portal,
            "producto_id": "zorzal-tradicional-500g",
            "modalidad": "mayorista",
            "molienda": database.MOLIENDAS_DISPONIBLES[0],
            "cantidad": "2",
        },
        follow_redirects=True,
    )
    assert "mínimo 12" in res_min.get_data(as_text=True).lower()

    # 4. Solicitud válida al detal: debe quedar PENDIENTE y NO sumar puntos todavía
    res_order = client.post(
        "/portal/comprar",
        data={
            "_csrf_token": csrf_portal,
            "producto_id": "zorzal-tradicional-500g",
            "modalidad": "detal",
            "molienda": "Molido fino (Greca / Espresso)",
            "cantidad": "2",
            "notas": "Entrega portería",
        },
        follow_redirects=True,
    )
    html_after = res_order.get_data(as_text=True)
    assert "estado pendiente" in html_after.lower()
    assert "Confirmar por WhatsApp" in html_after

    # Verificar en BD que el saldo sigue siendo 25 (solo bono de bienvenida)
    with db.get_connection() as conn:
        cliente = conn.execute("SELECT id FROM clientes WHERE email = ?", ("sofia@ejemplo.com",)).fetchone()
        compra = conn.execute(
            "SELECT id, estado, valor_total, puntos_ganados FROM compras WHERE cliente_id = ?",
            (cliente["id"],),
        ).fetchone()
    assert compra["estado"] == "pendiente"
    assert compra["valor_total"] == 70000
    assert compra["puntos_ganados"] == 0
    portal_data = database.obtener_portal_cliente(cliente["id"])
    assert portal_data["puntos_totales"] == 25

    # 5. Admin inicia sesión y confirma el pedido -> acredita +70 pts (saldo total 95 pts)
    admin_page = client.get("/admin").get_data(as_text=True)
    csrf_admin = _extract_csrf(admin_page)
    res_adm_login = client.post(
        "/admin/auth",
        data={"_csrf_token": csrf_admin, "passcode": "AdminClaveSegura2026!"},
        follow_redirects=True,
    )
    assert res_adm_login.status_code == 200
    csrf_adm_logged = _extract_csrf(res_adm_login.get_data(as_text=True))

    res_confirm = client.post(
        f"/admin/pedidos/{compra['id']}/confirmar",
        data={"_csrf_token": csrf_adm_logged},
        follow_redirects=True,
    )
    assert res_confirm.status_code == 200
    assert "+70 pts acreditados" in res_confirm.get_data(as_text=True)

    portal_after_confirm = database.obtener_portal_cliente(cliente["id"])
    assert portal_after_confirm["puntos_totales"] == 95


def test_level_discount_and_points_redemption(client):
    # Carlos Ramírez es Zorzal Maestro (>= 600 pts -> 10% descuento automático)
    with db.get_connection() as conn:
        carlos = conn.execute(
            "SELECT id FROM clientes WHERE email = ?", ("carlos.ramirez@tiendaelroble.com",)
        ).fetchone()
    carlos_id = int(carlos["id"])
    saldo_inicial = database.obtener_portal_cliente(carlos_id)["puntos_totales"]
    assert saldo_inicial >= 600

    # Compra directa admin: 1 Caja x 12 ($360.000 mayorista) con 10% descuento = $324.000
    venta = database.registrar_compra_admin(
        cliente_id=carlos_id,
        producto_id="zorzal-caja-mayorista-12x500g",
        cantidad=1,
        modalidad="mayorista",
    )
    assert venta["descuento_porcentaje"] == 10
    assert venta["valor_total"] == 324000
    assert venta["puntos_ganados"] == int((324000 / 1000.0) * 1.5)  # 486 pts

    # Canje de puntos válido
    canje = database.registrar_canje_puntos(carlos_id, 150, "Canje bolsa 500 g cortesía")
    assert canje["puntos_canjeados"] == 150
    assert canje["nuevo_saldo"] == venta["nuevo_saldo"] - 150

    # Canje excediendo saldo debe fallar
    with pytest.raises(ValueError, match="Saldo insuficiente"):
        database.registrar_canje_puntos(carlos_id, 50000, "Exceso")


def test_admin_catalog_update_and_csv_export(client):
    admin_page = client.get("/admin").get_data(as_text=True)
    csrf = _extract_csrf(admin_page)
    res_login = client.post(
        "/admin/auth",
        data={"_csrf_token": csrf, "passcode": "AdminClaveSegura2026!"},
        follow_redirects=True,
    )
    csrf_logged = _extract_csrf(res_login.get_data(as_text=True))

    # Habilitar presentación 250g con nuevo precio
    res_upd = client.post(
        "/admin/productos/zorzal-tradicional-250g",
        data={
            "_csrf_token": csrf_logged,
            "precio_detal": "18000",
            "precio_mayorista": "15500",
            "minimo_mayorista": "20",
            "disponible": "1",
        },
        follow_redirects=True,
    )
    assert res_upd.status_code == 200
    prod = database.obtener_producto("zorzal-tradicional-250g")
    assert prod["precio_detal"] == 18000
    assert prod["disponible"] == 1

    # Exportar CSV
    res_csv = client.get("/admin/export/clientes.csv")
    assert res_csv.status_code == 200
    assert "text/csv" in res_csv.content_type
    assert "camila.mendoza@ejemplo.com" in res_csv.get_data(as_text=True)


def test_rate_limit_blocks_brute_force(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.setenv("CAFE_ZORZAL_DB", str(tmp_path / "rl.db"))
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("ADMIN_PASSCODE", "SecretAdmin123!")

    flask_app = app_module.create_app({"TESTING": True, "RATELIMIT_ENABLED": True})
    flask_app.extensions["rate_limiter"].max_attempts = 2
    with flask_app.test_client() as test_client:
        csrf = _extract_csrf(test_client.get("/login").get_data(as_text=True))
        assert test_client.post(
            "/login", data={"_csrf_token": csrf, "email": "x@x.com", "password": "bad"}
        ).status_code == 401
        assert test_client.post(
            "/login", data={"_csrf_token": csrf, "email": "x@x.com", "password": "bad"}
        ).status_code == 401
        assert test_client.post(
            "/login", data={"_csrf_token": csrf, "email": "x@x.com", "password": "bad"}
        ).status_code == 429


def test_turso_hrana_v2_pipeline_protocol():
    """Verifica codificación/decodificación, baton y transacciones sobre Hrana HTTP v2."""
    captured_requests: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v2/pipeline"
        assert request.headers["Authorization"] == "Bearer test-token"
        body = json.loads(request.content.decode("utf-8"))
        captured_requests.append(body)

        reqs = body["requests"]
        results = []
        for r in reqs:
            if r["type"] == "close":
                results.append({"type": "ok", "response": {"type": "close"}})
            elif "INSERT" in r["stmt"]["sql"]:
                results.append(
                    {
                        "type": "ok",
                        "response": {
                            "type": "execute",
                            "result": {
                                "cols": [],
                                "rows": [],
                                "affected_row_count": 1,
                                "last_insert_rowid": "42",
                            },
                        },
                    }
                )
            elif "SELECT" in r["stmt"]["sql"]:
                results.append(
                    {
                        "type": "ok",
                        "response": {
                            "type": "execute",
                            "result": {
                                "cols": [
                                    {"name": "id", "decltype": "INTEGER"},
                                    {"name": "nombre", "decltype": "TEXT"},
                                ],
                                "rows": [
                                    [
                                        {"type": "integer", "value": "42"},
                                        {"type": "text", "value": "Café Zorzal"},
                                    ]
                                ],
                                "affected_row_count": 0,
                                "last_insert_rowid": None,
                            },
                        },
                    }
                )
            else:
                results.append(
                    {
                        "type": "ok",
                        "response": {
                            "type": "execute",
                            "result": {"cols": [], "rows": [], "affected_row_count": 0, "last_insert_rowid": None},
                        },
                    }
                )

        next_baton = None if reqs[-1]["type"] == "close" else "baton-abc"
        return httpx.Response(200, json={"baton": next_baton, "results": results})

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    with db.TursoConnection(
        "libsql://cafe-zorzal-demo.turso.io",
        "test-token",
        transaction=True,
        http_client=mock_client,
    ) as conn:
        ins = conn.execute("INSERT INTO clientes (nombre) VALUES (?)", ("Café Zorzal",))
        assert ins.lastrowid == 42
        assert ins.rowcount == 1
        row = conn.execute("SELECT id, nombre FROM clientes WHERE id = ?", (42,)).fetchone()
        assert row == {"id": 42, "nombre": "Café Zorzal"}

    # Secuencia esperada: BEGIN -> INSERT -> SELECT -> COMMIT -> close
    sql_sequence = [
        req["requests"][0]["stmt"]["sql"]
        if req["requests"][0]["type"] == "execute"
        else req["requests"][0]["type"]
        for req in captured_requests
    ]
    assert sql_sequence == ["BEGIN", "INSERT INTO clientes (nombre) VALUES (?)", "SELECT id, nombre FROM clientes WHERE id = ?", "COMMIT", "close"]
    # El baton se propagó tras BEGIN
    assert captured_requests[0]["baton"] is None
    assert captured_requests[1]["baton"] == "baton-abc"
