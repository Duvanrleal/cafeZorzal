"""Aplicación web única de Café Zorzal (Flask + Turso.tech / SQLite local)."""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from functools import wraps
from typing import Any, Deque, Dict, Optional
from urllib.parse import quote, urlparse

from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.middleware.proxy_fix import ProxyFix

from database import (
    CONTACTOS_MARCA,
    MOLIENDAS_DISPONIBLES,
    REGLAS_PUNTOS,
    actualizar_estado_pedido,
    actualizar_perfil_cliente,
    actualizar_producto,
    cambiar_password_cliente,
    confirmar_pedido,
    crear_cliente,
    crear_solicitud_pedido,
    hash_password,
    init_db,
    is_demo_mode,
    listar_productos,
    obtener_datos_admin,
    obtener_nivel_fidelidad,
    obtener_portal_cliente,
    registrar_canje_puntos,
    registrar_compra_admin,
    verify_password,
)
from db import DatabaseError, IntegrityError, get_connection, ping_database

load_dotenv()

EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class RateLimiter:
    """Limitador de intentos por ventana deslizante en memoria (thread-safe)."""

    def __init__(self, max_attempts: int = 10, window_seconds: int = 300) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)

    def is_allowed(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_attempts:
                return False
            bucket.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _is_production() -> bool:
    return os.environ.get("FLASK_ENV", "development").strip().lower() == "production"


def _get_or_create_secret_key() -> str:
    env_secret = os.environ.get("FLASK_SECRET_KEY", "").strip()
    if env_secret:
        return env_secret

    # Si no se configuró FLASK_SECRET_KEY, persistimos una clave compartida en app_config
    # con reintentos breves para evitar desincronización entre múltiples workers (Gunicorn).
    for attempt in range(3):
        try:
            with get_connection(transaction=True) as conn:
                row = conn.execute(
                    "SELECT value FROM app_config WHERE key = 'flask_secret_key'"
                ).fetchone()
                if row and row["value"]:
                    return str(row["value"])
                generated = secrets.token_hex(32)
                conn.execute(
                    "INSERT OR IGNORE INTO app_config (key, value) VALUES ('flask_secret_key', ?)",
                    (generated,),
                )
                row = conn.execute(
                    "SELECT value FROM app_config WHERE key = 'flask_secret_key'"
                ).fetchone()
                if row and row["value"]:
                    return str(row["value"])
                return generated
        except DatabaseError:
            if attempt < 2:
                time.sleep(0.15)

    # Respaldo determinístico entre workers si la BD falla momentáneamente al arrancar
    seed = "|".join(
        [
            os.environ.get("TURSO_DATABASE_URL", ""),
            os.environ.get("ADMIN_PASSCODE", ""),
            os.path.abspath(__file__),
        ]
    )
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def _safe_next_url(candidate: Optional[str], fallback: str) -> str:
    if not candidate:
        return fallback
    parsed = urlparse(candidate)
    if parsed.scheme or parsed.netloc or not candidate.startswith("/") or candidate.startswith("//"):
        return fallback
    return candidate


def _client_ip() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return forwarded or (request.remote_addr or "local")


def _format_cop(value: Any) -> str:
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError):
        num = 0
    return f"${num:,.0f}".replace(",", ".")


def _build_whatsapp_url(phone_intl: str, message: str) -> str:
    return f"https://wa.me/{phone_intl}?text={quote(message)}"


def get_admin_mode() -> str:
    if os.environ.get("ADMIN_PASSCODE", "").strip():
        return "env"
    with get_connection() as conn:
        row = conn.execute(
            "SELECT value FROM app_config WHERE key = 'admin_passcode_hash'"
        ).fetchone()
    if row:
        return "claimed"
    allow_claim = _env_bool("ALLOW_ADMIN_CLAIM", default=not _is_production())
    return "unclaimed" if allow_claim else "disabled"


def create_app(test_config: Optional[Dict[str, Any]] = None) -> Flask:
    app = Flask(__name__)
    # Confiar en cabeceras X-Forwarded-* de proxies inversos (Nginx, Cloudflare, Render, Railway, Traefik)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)  # type: ignore[method-assign]

    init_db()

    app.config["SECRET_KEY"] = _get_or_create_secret_key()
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = _env_bool("COOKIE_SECURE", default=_is_production())
    app.config["RATELIMIT_ENABLED"] = True

    if test_config:
        app.config.update(test_config)

    limiter = RateLimiter(max_attempts=12, window_seconds=300)
    app.extensions["rate_limiter"] = limiter

    @app.template_filter("cop")
    def format_cop_filter(value: Any) -> str:
        return _format_cop(value)

    @app.template_filter("wa_link")
    def wa_link_filter(phone_intl: str, message: str = "") -> str:
        return _build_whatsapp_url(phone_intl, message)

    def get_csrf_token() -> str:
        if "_csrf_token" not in session:
            session["_csrf_token"] = secrets.token_urlsafe(32)
        return str(session["_csrf_token"])

    def verify_csrf() -> None:
        token = request.form.get("_csrf_token", "")
        expected = str(session.get("_csrf_token", ""))
        if not token or not expected or not hmac.compare_digest(token, expected):
            abort(403)

    app.jinja_env.globals["csrf_token"] = get_csrf_token
    app.jinja_env.globals["demo_mode"] = is_demo_mode
    app.jinja_env.globals["contactos_marca"] = CONTACTOS_MARCA

    @app.after_request
    def add_security_headers(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "style-src 'self' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data:; "
            "script-src 'self'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'",
        )
        # Evitar que proxies/CDNs (como Cloudflare) cacheen páginas con tokens CSRF o sesiones
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
            response.headers["Pragma"] = "no-cache"
            response.vary.add("Cookie")
        return response

    @app.errorhandler(403)
    def handle_forbidden(_err: Any):
        is_admin_path = request.path.startswith("/admin")
        return (
            render_template(
                "error.html",
                codigo=403,
                titulo="Sesión de seguridad expirada o acceso no autorizado",
                mensaje=(
                    "No pudimos validar tu sesión para esta acción (puede ocurrir si la página llevaba "
                    "abierta mucho tiempo, el servidor se reinició o tu navegador bloquea cookies). "
                    "Vuelve a cargar el formulario e intenta nuevamente."
                ),
                volver_url=url_for("admin" if is_admin_path else "login"),
                volver_texto="Volver al acceso admin" if is_admin_path else "Volver a iniciar sesión",
            ),
            403,
        )

    def check_rate_limit(bucket: str) -> bool:
        if not app.config.get("RATELIMIT_ENABLED", True):
            return True
        return limiter.is_allowed(f"{bucket}:{_client_ip()}")

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "cliente_id" not in session:
                next_url = request.full_path.rstrip("?")
                return redirect(url_for("login", next=next_url))
            return view(*args, **kwargs)

        return wrapped

    def admin_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("is_admin"):
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    # ------------------------------------------------------------------
    # Rutas públicas y salud
    # ------------------------------------------------------------------

    @app.route("/health")
    def health():
        try:
            status = ping_database()
            return jsonify(status), 200 if status["ok"] else 503
        except DatabaseError:
            return jsonify({"ok": False, "error": "Base de datos no disponible"}), 503

    @app.route("/")
    def index():
        productos = listar_productos(solo_disponibles=False)
        niveles = [
            obtener_nivel_fidelidad(0),
            obtener_nivel_fidelidad(200),
            obtener_nivel_fidelidad(600),
        ]
        return render_template(
            "index.html",
            productos=productos,
            contactos=CONTACTOS_MARCA,
            reglas=REGLAS_PUNTOS,
            niveles=niveles,
        )

    # ------------------------------------------------------------------
    # Autenticación de clientes
    # ------------------------------------------------------------------

    @app.route("/login", methods=["GET", "POST"])
    def login():
        next_url = _safe_next_url(request.values.get("next"), url_for("portal"))
        if "cliente_id" in session:
            return redirect(next_url)

        if request.method == "POST":
            verify_csrf()
            if not check_rate_limit("cliente_login"):
                flash("Demasiados intentos fallidos. Espera unos minutos e intenta nuevamente.", "error")
                return render_template("login.html", next_url=next_url), 429

            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")

            with get_connection() as conn:
                cliente = conn.execute(
                    "SELECT id, password_hash FROM clientes WHERE email = ?", (email,)
                ).fetchone()

            if not cliente or not verify_password(password, cliente["password_hash"]):
                flash("Correo o contraseña incorrectos.", "error")
                return render_template("login.html", next_url=next_url), 401

            session["cliente_id"] = int(cliente["id"])
            return redirect(next_url)

        return render_template("login.html", next_url=next_url)

    @app.route("/registro", methods=["GET", "POST"])
    def registro():
        next_url = _safe_next_url(request.values.get("next"), url_for("portal"))
        if "cliente_id" in session:
            return redirect(next_url)

        if request.method == "POST":
            verify_csrf()
            if not check_rate_limit("cliente_registro"):
                flash("Demasiadas solicitudes de registro. Intenta de nuevo en unos minutos.", "error")
                return render_template("registro.html", next_url=next_url), 429

            nombre = request.form.get("nombre", "").strip()
            email = request.form.get("email", "").strip().lower()
            telefono = request.form.get("telefono", "").strip()
            ciudad = request.form.get("ciudad", "").strip() or "Colombia"
            tipo_cliente = "mayorista" if request.form.get("tipo_cliente") == "mayorista" else "detal"
            password = request.form.get("password", "")

            if len(nombre) < 3 or len(nombre) > 80:
                flash("Ingresa tu nombre completo o negocio (entre 3 y 80 caracteres).", "error")
                return render_template("registro.html", next_url=next_url), 400
            if not EMAIL_REGEX.match(email):
                flash("Ingresa un correo electrónico válido.", "error")
                return render_template("registro.html", next_url=next_url), 400
            if len(telefono) < 7 or len(telefono) > 20:
                flash("Ingresa un teléfono o WhatsApp válido (entre 7 y 20 caracteres).", "error")
                return render_template("registro.html", next_url=next_url), 400
            if len(ciudad) > 60:
                flash("El nombre de la ciudad es demasiado largo.", "error")
                return render_template("registro.html", next_url=next_url), 400
            if len(password) < 8:
                flash("La contraseña debe tener al menos 8 caracteres.", "error")
                return render_template("registro.html", next_url=next_url), 400

            try:
                cliente_id = crear_cliente(nombre, email, telefono, ciudad, tipo_cliente, password)
            except IntegrityError:
                flash("Ya existe una cuenta registrada con ese correo.", "error")
                return render_template("registro.html", next_url=next_url), 409

            session["cliente_id"] = cliente_id
            flash("Cuenta creada con éxito. Recibiste 25 puntos de bienvenida.", "success")
            return redirect(next_url)

        return render_template("registro.html", next_url=next_url)

    @app.route("/logout", methods=["POST"])
    def logout():
        verify_csrf()
        session.pop("cliente_id", None)
        session.pop("ultimo_pedido_whatsapp", None)
        return redirect(url_for("index"))

    # ------------------------------------------------------------------
    # Portal personal del cliente
    # ------------------------------------------------------------------

    @app.route("/portal")
    @login_required
    def portal():
        portal_data = obtener_portal_cliente(int(session["cliente_id"]))
        if not portal_data:
            session.pop("cliente_id", None)
            return redirect(url_for("login"))

        productos = listar_productos(solo_disponibles=True)
        pre_producto = request.args.get("producto", "").strip()
        pre_modalidad = request.args.get("modalidad", "").strip()
        if pre_modalidad not in {"detal", "mayorista"}:
            pre_modalidad = portal_data["cliente"]["tipo_cliente"]

        ultimo_pedido_wa = session.pop("ultimo_pedido_whatsapp", None)

        return render_template(
            "portal.html",
            portal=portal_data,
            productos=productos,
            moliendas=MOLIENDAS_DISPONIBLES,
            reglas=REGLAS_PUNTOS,
            pre_producto=pre_producto,
            pre_modalidad=pre_modalidad,
            ultimo_pedido_wa=ultimo_pedido_wa,
        )

    @app.route("/portal/comprar", methods=["POST"])
    @login_required
    def portal_comprar():
        verify_csrf()
        producto_id = request.form.get("producto_id", "").strip()
        modalidad = request.form.get("modalidad", "detal").strip()
        molienda = request.form.get("molienda", "").strip()
        notas = request.form.get("notas", "")

        try:
            cantidad = int(request.form.get("cantidad", "1"))
            res = crear_solicitud_pedido(
                cliente_id=int(session["cliente_id"]),
                producto_id=producto_id,
                cantidad=cantidad,
                modalidad=modalidad,
                molienda=molienda,
                notas=notas,
            )
            contacto_principal = CONTACTOS_MARCA[0]
            msg_wa = (
                f"Hola {contacto_principal['nombre']}, soy {res['cliente_nombre']}. "
                f"Acabo de solicitar el pedido #{res['compra_id']} en Café Zorzal: "
                f"{res['cantidad']}x {res['presentacion']} ({res['modalidad']}, {res['molienda']}) "
                f"por {_format_cop(res['valor_total'])}. Quisiera coordinar pago y entrega."
            )
            session["ultimo_pedido_whatsapp"] = {
                "compra_id": res["compra_id"],
                "contacto": contacto_principal["nombre"],
                "url": _build_whatsapp_url(contacto_principal["whatsapp"], msg_wa),
                "puntos_estimados": res["puntos_estimados"],
                "valor_total": res["valor_total"],
            }
            descuento_txt = (
                f" (incluye {res['descuento_porcentaje']}% de descuento por tu nivel)"
                if res["descuento_porcentaje"] > 0
                else ""
            )
            flash(
                f"Solicitud #{res['compra_id']} registrada por {_format_cop(res['valor_total'])}{descuento_txt}. "
                f"Al confirmar el pago sumarás +{res['puntos_estimados']} pts Zorzal.",
                "success",
            )
        except ValueError as err:
            flash(str(err), "error")
        return redirect(url_for("portal"))

    @app.route("/portal/perfil", methods=["POST"])
    @login_required
    def portal_perfil():
        verify_csrf()
        try:
            actualizar_perfil_cliente(
                cliente_id=int(session["cliente_id"]),
                telefono=request.form.get("telefono", ""),
                ciudad=request.form.get("ciudad", ""),
                tipo_cliente=request.form.get("tipo_cliente", "detal"),
            )
            flash("Tus datos de contacto se actualizaron correctamente.", "success")
        except ValueError as err:
            flash(str(err), "error")
        return redirect(url_for("portal"))

    @app.route("/portal/password", methods=["POST"])
    @login_required
    def portal_password():
        verify_csrf()
        try:
            cambiar_password_cliente(
                cliente_id=int(session["cliente_id"]),
                password_actual=request.form.get("password_actual", ""),
                password_nueva=request.form.get("password_nueva", ""),
            )
            flash("Tu contraseña ha sido actualizada.", "success")
        except ValueError as err:
            flash(str(err), "error")
        return redirect(url_for("portal"))

    # ------------------------------------------------------------------
    # Consola administrativa
    # ------------------------------------------------------------------

    @app.route("/admin", methods=["GET"])
    def admin():
        mode = get_admin_mode()
        if not session.get("is_admin"):
            return render_template("admin.html", is_admin=False, mode=mode)

        busqueda = request.args.get("q", "").strip()
        datos = obtener_datos_admin(busqueda=busqueda)
        return render_template(
            "admin.html",
            is_admin=True,
            mode=mode,
            busqueda=busqueda,
            moliendas=MOLIENDAS_DISPONIBLES,
            **datos,
        )

    @app.route("/admin/auth", methods=["POST"])
    def admin_auth():
        verify_csrf()
        if not check_rate_limit("admin_login"):
            flash("Demasiados intentos de acceso administrativo. Espera unos minutos.", "error")
            return redirect(url_for("admin")), 429

        mode = get_admin_mode()
        if mode == "disabled":
            flash(
                "El acceso administrativo requiere configurar ADMIN_PASSCODE en las variables de entorno.",
                "error",
            )
            return redirect(url_for("admin"))

        passcode = request.form.get("passcode", "").strip()

        if mode == "unclaimed":
            if len(passcode) < 8:
                flash("Define una clave administrativa de al menos 8 caracteres.", "error")
                return redirect(url_for("admin"))
            with get_connection(transaction=True) as conn:
                res = conn.execute(
                    "INSERT OR IGNORE INTO app_config (key, value) VALUES ('admin_passcode_hash', ?)",
                    (hash_password(passcode),),
                )
                if res.rowcount != 1:
                    flash("La clave administrativa ya fue configurada previamente.", "error")
                    return redirect(url_for("admin"))
            session["is_admin"] = True
            flash("Clave administrativa configurada correctamente.", "success")
            return redirect(url_for("admin"))

        env_passcode = os.environ.get("ADMIN_PASSCODE", "").strip()
        if env_passcode:
            if hmac.compare_digest(passcode, env_passcode):
                session["is_admin"] = True
                return redirect(url_for("admin"))
            flash("Clave administrativa incorrecta.", "error")
            return redirect(url_for("admin"))

        with get_connection() as conn:
            row = conn.execute(
                "SELECT value FROM app_config WHERE key = 'admin_passcode_hash'"
            ).fetchone()
        if row and verify_password(passcode, row["value"]):
            session["is_admin"] = True
            return redirect(url_for("admin"))

        flash("Clave administrativa incorrecta.", "error")
        return redirect(url_for("admin"))

    @app.route("/admin/comprar", methods=["POST"])
    @admin_required
    def admin_comprar():
        verify_csrf()
        try:
            cliente_id = int(request.form.get("cliente_id", "0"))
            producto_id = request.form.get("producto_id", "").strip()
            cantidad = int(request.form.get("cantidad", "1"))
            modalidad = request.form.get("modalidad", "detal").strip()
            molienda = request.form.get("molienda", "").strip()
            notas = request.form.get("notas", "")
            res = registrar_compra_admin(cliente_id, producto_id, cantidad, modalidad, molienda, notas)
            flash(
                f"Venta confirmada para {res['cliente_nombre']} por {_format_cop(res['valor_total'])}: "
                f"+{res['puntos_ganados']} pts (nuevo saldo: {res['nuevo_saldo']} pts).",
                "success",
            )
        except ValueError as err:
            flash(str(err), "error")
        return redirect(url_for("admin"))

    @app.route("/admin/pedidos/<int:compra_id>/<accion>", methods=["POST"])
    @admin_required
    def admin_pedido_accion(compra_id: int, accion: str):
        verify_csrf()
        try:
            if accion == "confirmar":
                res = confirmar_pedido(compra_id)
                flash(
                    f"Pedido #{compra_id} de {res['cliente_nombre']} confirmado: "
                    f"+{res['puntos_ganados']} pts acreditados (saldo: {res['nuevo_saldo']} pts).",
                    "success",
                )
            elif accion in {"despachado", "cancelado"}:
                actualizar_estado_pedido(compra_id, accion)
                flash(f"Pedido #{compra_id} marcado como {accion}.", "success")
            else:
                flash("Acción no reconocida.", "error")
        except ValueError as err:
            flash(str(err), "error")
        return redirect(url_for("admin"))

    @app.route("/admin/canjear", methods=["POST"])
    @admin_required
    def admin_canjear():
        verify_csrf()
        try:
            cliente_id = int(request.form.get("cliente_id", "0"))
            puntos = int(request.form.get("puntos", "0"))
            descripcion = request.form.get("descripcion", "")
            res = registrar_canje_puntos(cliente_id, puntos, descripcion)
            flash(
                f"Canje de -{res['puntos_canjeados']} pts aplicado a {res['cliente_nombre']} "
                f"(saldo restante: {res['nuevo_saldo']} pts).",
                "success",
            )
        except ValueError as err:
            flash(str(err), "error")
        return redirect(url_for("admin"))

    @app.route("/admin/productos/<producto_id>", methods=["POST"])
    @admin_required
    def admin_actualizar_producto(producto_id: str):
        verify_csrf()
        try:
            precio_detal = int(request.form.get("precio_detal", "0"))
            precio_mayorista = int(request.form.get("precio_mayorista", "0"))
            minimo_mayorista = int(request.form.get("minimo_mayorista", "1"))
            disponible = request.form.get("disponible") == "1"
            prod = actualizar_producto(
                producto_id, precio_detal, precio_mayorista, minimo_mayorista, disponible
            )
            flash(f"Presentación '{prod['presentacion']}' actualizada correctamente.", "success")
        except ValueError as err:
            flash(str(err), "error")
        return redirect(url_for("admin"))

    @app.route("/admin/export/clientes.csv")
    @admin_required
    def admin_export_clientes():
        datos = obtener_datos_admin()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            ["ID", "Nombre", "Correo", "Telefono", "Ciudad", "Modalidad", "Nivel", "Compras", "Invertido COP", "Puntos"]
        )
        for c in datos["clientes"]:
            writer.writerow(
                [
                    c["id"],
                    c["nombre"],
                    c["email"],
                    c["telefono"],
                    c["ciudad"],
                    c["tipo_cliente"],
                    c["nivel"],
                    c["total_compras"],
                    c["total_invertido"],
                    c["puntos_totales"],
                ]
            )
        return Response(
            output.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=cafe_zorzal_clientes.csv"},
        )

    @app.route("/admin/logout", methods=["POST"])
    def admin_logout():
        verify_csrf()
        session.pop("is_admin", None)
        return redirect(url_for("index"))

    return app


app = create_app()


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "false").strip().lower() in {"1", "true"}
    app.run(host=host, port=port, debug=debug)
