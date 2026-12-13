"""Esquema, migraciones, catálogo en base de datos y reglas de negocio de Café Zorzal."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db import IntegrityError, get_connection, get_db_backend_info

CATALOGO_INICIAL: List[Dict[str, Any]] = [
    {
        "id": "zorzal-tradicional-500g",
        "nombre": "Café Tostado Tradicional Zorzal",
        "presentacion": "500 g (Molido)",
        "descripcion": (
            "Nuestra presentación insignia nacida en las montañas colombianas. "
            "Aroma intenso, taza limpia y dulzor natural para el día a día."
        ),
        "tostion": "Media / Alta",
        "notas": "Cacao y panela · Acidez suave · Cuerpo medio",
        "precio_detal": 35000,
        "precio_mayorista": 30000,
        "minimo_mayorista": 12,
        "destacado": 1,
        "disponible": 1,
        "orden": 1,
    },
    {
        "id": "zorzal-tradicional-400g",
        "nombre": "Café Tostado Tradicional Zorzal",
        "presentacion": "400 g (Molido)",
        "descripcion": (
            "Formato ideal para consumo semanal en casa u oficina, con el mismo perfil "
            "equilibrado de montaña y aroma recién tostado."
        ),
        "tostion": "Media / Alta",
        "notas": "Cacao y panela · Acidez suave · Cuerpo medio",
        "precio_detal": 30000,
        "precio_mayorista": 25000,
        "minimo_mayorista": 12,
        "destacado": 1,
        "disponible": 1,
        "orden": 2,
    },
    {
        "id": "zorzal-tradicional-250g",
        "nombre": "Café Tostado Tradicional Zorzal",
        "presentacion": "250 g (Presentación Hogar)",
        "descripcion": (
            "Empaque práctico con válvula desgasificadora que conserva intacto "
            "el aroma de finca desde la primera hasta la última cucharada."
        ),
        "tostion": "Media / Alta",
        "notas": "Cacao y panela · Acidez suave · Cuerpo medio",
        "precio_detal": 17500,
        "precio_mayorista": 15000,
        "minimo_mayorista": 24,
        "destacado": 0,
        "disponible": 0,
        "orden": 3,
    },
    {
        "id": "zorzal-caja-mayorista-12x500g",
        "nombre": "Caja Aliado Comercial Coonab",
        "presentacion": "Caja x 12 bolsas de 500 g (6 kg)",
        "descripcion": (
            "Lote comercial listo para exhibición en tiendas de barrio, "
            "minimercados y distribuidores regionales con respaldo Coonab."
        ),
        "tostion": "Media / Alta",
        "notas": "Cacao y panela · Rendimiento comercial garantizado",
        "precio_detal": 420000,
        "precio_mayorista": 360000,
        "minimo_mayorista": 1,
        "destacado": 0,
        "disponible": 1,
        "orden": 4,
    },
]

MOLIENDAS_DISPONIBLES: List[str] = [
    "Molido medio (Cafetera / Filtro)",
    "Molido fino (Greca / Espresso)",
    "Molido grueso (Prensa francesa)",
    "Grano entero",
]

CONTACTOS_MARCA: List[Dict[str, str]] = [
    {
        "nombre": "Deicy Leal",
        "telefono": "3143141205",
        "whatsapp": "573143141205",
        "rol": "Atención comercial y pedidos al detal y por mayor",
    },
    {
        "nombre": "Breiner Rodríguez",
        "telefono": "3132379607",
        "whatsapp": "573132379607",
        "rol": "Alianzas Coonab, distribuidores y despachos",
    },
]

REGLAS_PUNTOS: Dict[str, Any] = {
    "bono_bienvenida": 25,
    "puntos_por_mil_detal": 1.0,
    "puntos_por_mil_mayorista": 1.5,
    "resumen": (
        "Acumulas 1 punto por cada $1.000 COP en compras confirmadas al detal y "
        "1.5 puntos por cada $1.000 COP al por mayor, además de 25 puntos de "
        "bienvenida al registrarte."
    ),
}


def utc_now_str() -> str:
    """Devuelve la fecha/hora actual en UTC en formato ISO uniforme."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def is_demo_mode() -> bool:
    """Determina si el modo demo está activo según variables de entorno."""
    raw = os.environ.get("DEMO_MODE")
    if raw is not None:
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    return os.environ.get("FLASK_ENV", "development").strip().lower() != "production"


def hash_password(password: str) -> str:
    iterations = 120000
    salt = secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations, dklen=32
    ).hex()
    return f"pbkdf2_sha256${iterations}${salt}${derived}"


def verify_password(password: str, stored_hash: str) -> bool:
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
    except ValueError:
        return False
    salt = parts[2]
    expected_hex = parts[3]
    if iterations < 10000 or not salt or not expected_hex:
        return False

    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations, dklen=32
    ).hex()
    return hmac.compare_digest(derived, expected_hex)


def calcular_puntos_compra(valor_total: int, modalidad: str) -> int:
    miles = valor_total / 1000.0
    if modalidad == "mayorista":
        return int(miles * REGLAS_PUNTOS["puntos_por_mil_mayorista"])
    return int(miles * REGLAS_PUNTOS["puntos_por_mil_detal"])


def calcular_descuento_porcentaje(puntos: int, modalidad: str) -> int:
    """Calcula el porcentaje de descuento automático según nivel y modalidad."""
    if puntos >= 600:
        return 10
    if puntos >= 200 and modalidad == "detal":
        return 5
    return 0


def obtener_nivel_fidelidad(puntos: int) -> Dict[str, Any]:
    puntos_norm = max(0, int(puntos))
    if puntos_norm >= 600:
        return {
            "nombre": "Zorzal Maestro",
            "min_puntos": 600,
            "max_puntos": None,
            "descuento_detal": 10,
            "descuento_mayorista": 10,
            "requisito": "Desde 600 pts acumulados (clientes frecuentes y aliados mayoristas).",
            "beneficio": "10% de descuento automático en todos tus pedidos (detal y mayorista), prioridad de cosecha Coonab y canje preferencial de puntos.",
            "beneficios_lista": [
                "10% de descuento automático en todos tus pedidos, al detal y al por mayor.",
                "Prioridad de despacho en cada cosecha fresca con respaldo Coonab.",
                "Canje preferencial de puntos por bolsas de café o lotes comerciales.",
            ],
            "siguiente_nivel": None,
            "puntos_para_siguiente": 0,
            "progreso_porcentaje": 100,
        }
    if puntos_norm >= 200:
        progreso = min(100, round(((puntos_norm - 200) / 400.0) * 100))
        return {
            "nombre": "Grano Dorado",
            "min_puntos": 200,
            "max_puntos": 599,
            "descuento_detal": 5,
            "descuento_mayorista": 0,
            "requisito": "Al alcanzar 200 pts (equivale a 5 bolsas de 500 g + tu bono de bienvenida).",
            "beneficio": "5% de descuento automático en todas tus compras al detal, acceso anticipado a lotes recién tostados y canje de puntos.",
            "beneficios_lista": [
                "5% de descuento automático en cada compra al detal al pedir en tu portal.",
                "Acceso anticipado a lotes recién tostados antes de su publicación general.",
                "Canje de puntos acumulados por presentaciones de Café Zorzal.",
            ],
            "siguiente_nivel": "Zorzal Maestro",
            "puntos_para_siguiente": 600 - puntos_norm,
            "progreso_porcentaje": progreso,
        }
    progreso = min(100, round((puntos_norm / 200.0) * 100))
    return {
        "nombre": "Semilla de Montaña",
        "min_puntos": 0,
        "max_puntos": 199,
        "descuento_detal": 0,
        "descuento_mayorista": 0,
        "requisito": "Nivel inicial desde que creas tu cuenta (empiezas con 25 pts gratis).",
        "beneficio": "25 puntos de bienvenida, portal personal para pedidos e historial y acumulación de puntos en cada compra confirmada.",
        "beneficios_lista": [
            "25 puntos de regalo automáticos al registrarte por primera vez.",
            "Sumas 1 pt por cada $1.000 al detal y 1.5 pts por cada $1.000 al por mayor.",
            "Portal propio para pedir con molienda a tu gusto y revisar tu historial.",
        ],
        "siguiente_nivel": "Grano Dorado",
        "puntos_para_siguiente": 200 - puntos_norm,
        "progreso_porcentaje": progreso,
    }


def init_db() -> None:
    """Inicializa tablas, aplica migraciones seguras, crea índices y siembra el catálogo."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS productos (
              id TEXT PRIMARY KEY,
              nombre TEXT NOT NULL,
              presentacion TEXT NOT NULL,
              descripcion TEXT NOT NULL,
              tostion TEXT NOT NULL,
              notas TEXT NOT NULL,
              precio_detal INTEGER NOT NULL CHECK (precio_detal > 0),
              precio_mayorista INTEGER NOT NULL CHECK (precio_mayorista > 0),
              minimo_mayorista INTEGER NOT NULL CHECK (minimo_mayorista >= 1) DEFAULT 1,
              destacado INTEGER NOT NULL DEFAULT 0,
              disponible INTEGER NOT NULL DEFAULT 1,
              orden INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS clientes (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              nombre TEXT NOT NULL,
              email TEXT NOT NULL UNIQUE,
              telefono TEXT NOT NULL,
              ciudad TEXT NOT NULL DEFAULT 'Colombia',
              tipo_cliente TEXT NOT NULL CHECK (tipo_cliente IN ('detal', 'mayorista')) DEFAULT 'detal',
              password_hash TEXT NOT NULL,
              fecha_registro TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS compras (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              cliente_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
              fecha_compra TEXT NOT NULL,
              producto TEXT NOT NULL,
              presentacion TEXT NOT NULL,
              cantidad INTEGER NOT NULL CHECK (cantidad > 0),
              modalidad TEXT NOT NULL CHECK (modalidad IN ('detal', 'mayorista')),
              valor_unitario INTEGER NOT NULL CHECK (valor_unitario > 0),
              valor_total INTEGER NOT NULL CHECK (valor_total > 0),
              puntos_ganados INTEGER NOT NULL CHECK (puntos_ganados >= 0),
              notas TEXT NOT NULL DEFAULT '',
              estado TEXT NOT NULL DEFAULT 'confirmado' CHECK (estado IN ('pendiente', 'confirmado', 'despachado', 'cancelado')),
              molienda TEXT NOT NULL DEFAULT 'Molido medio (Cafetera / Filtro)',
              descuento_porcentaje INTEGER NOT NULL DEFAULT 0,
              descuento_valor INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS movimientos_puntos (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              cliente_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
              compra_id INTEGER REFERENCES compras(id) ON DELETE SET NULL,
              tipo TEXT NOT NULL CHECK (tipo IN ('acumulacion', 'bono_bienvenida', 'canje')),
              puntos INTEGER NOT NULL,
              descripcion TEXT NOT NULL,
              fecha_movimiento TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS app_config (
              key TEXT PRIMARY KEY,
              value TEXT NOT NULL
            );
            """
        )

        # Migración idempotente para bases de datos existentes creadas con el esquema anterior
        cols_rows = conn.execute("PRAGMA table_info(compras)").fetchall()
        existing_cols = {row["name"] for row in cols_rows}
        if "estado" not in existing_cols:
            conn.execute("ALTER TABLE compras ADD COLUMN estado TEXT NOT NULL DEFAULT 'confirmado'")
        if "molienda" not in existing_cols:
            conn.execute(
                "ALTER TABLE compras ADD COLUMN molienda TEXT NOT NULL DEFAULT 'Molido medio (Cafetera / Filtro)'"
            )
        if "descuento_porcentaje" not in existing_cols:
            conn.execute("ALTER TABLE compras ADD COLUMN descuento_porcentaje INTEGER NOT NULL DEFAULT 0")
        if "descuento_valor" not in existing_cols:
            conn.execute("ALTER TABLE compras ADD COLUMN descuento_valor INTEGER NOT NULL DEFAULT 0")

        # Índices para escalar consultas de portal y administración
        conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_compras_cliente_fecha
              ON compras (cliente_id, fecha_compra DESC);
            CREATE INDEX IF NOT EXISTS idx_compras_estado_fecha
              ON compras (estado, fecha_compra DESC);
            CREATE INDEX IF NOT EXISTS idx_movimientos_cliente_fecha
              ON movimientos_puntos (cliente_id, fecha_movimiento DESC);
            """
        )

        # Sembrar catálogo si la tabla productos está vacía
        total_productos = conn.execute("SELECT COUNT(*) AS total FROM productos").fetchone()["total"]
        if total_productos == 0:
            for prod in CATALOGO_INICIAL:
                conn.execute(
                    """
                    INSERT INTO productos (
                      id, nombre, presentacion, descripcion, tostion, notas,
                      precio_detal, precio_mayorista, minimo_mayorista, destacado, disponible, orden
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        prod["id"],
                        prod["nombre"],
                        prod["presentacion"],
                        prod["descripcion"],
                        prod["tostion"],
                        prod["notas"],
                        prod["precio_detal"],
                        prod["precio_mayorista"],
                        prod["minimo_mayorista"],
                        prod["destacado"],
                        prod["disponible"],
                        prod["orden"],
                    ),
                )

        # Sembrar cuentas de prueba solo si la tabla clientes está vacía y DEMO_MODE está activo
        total_clientes = conn.execute("SELECT COUNT(*) AS total FROM clientes").fetchone()["total"]
        if total_clientes == 0 and is_demo_mode():
            seed_sample_data(conn)


def seed_sample_data(conn: Any) -> None:
    """Inserta clientes y compras de demostración coherentes con el catálogo actual."""
    demo_hash = hash_password("Zorzal2026!")

    camila_id = conn.execute(
        """
        INSERT INTO clientes (nombre, email, telefono, ciudad, tipo_cliente, password_hash, fecha_registro)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        ("Camila Mendoza", "camila.mendoza@ejemplo.com", "3104829104", "Bogotá", "detal", demo_hash, "2026-09-12 09:30:00"),
    ).lastrowid

    carlos_id = conn.execute(
        """
        INSERT INTO clientes (nombre, email, telefono, ciudad, tipo_cliente, password_hash, fecha_registro)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Carlos Ramírez (Tienda El Roble)",
            "carlos.ramirez@tiendaelroble.com",
            "3157294810",
            "Bucaramanga",
            "mayorista",
            demo_hash,
            "2026-08-05 14:15:00",
        ),
    ).lastrowid

    lucia_id = conn.execute(
        """
        INSERT INTO clientes (nombre, email, telefono, ciudad, tipo_cliente, password_hash, fecha_registro)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        ("Lucía Vargas", "lucia.vargas@ejemplo.com", "3186042219", "Medellín", "detal", demo_hash, "2026-08-20 11:05:00"),
    ).lastrowid

    for cid, fecha in [
        (camila_id, "2026-09-12 09:30:00"),
        (carlos_id, "2026-08-05 14:15:00"),
        (lucia_id, "2026-08-20 11:05:00"),
    ]:
        conn.execute(
            """
            INSERT INTO movimientos_puntos (cliente_id, compra_id, tipo, puntos, descripcion, fecha_movimiento)
            VALUES (?, NULL, 'bono_bienvenida', ?, 'Bono de bienvenida Café Zorzal', ?)
            """,
            (cid, REGLAS_PUNTOS["bono_bienvenida"], fecha),
        )

    compras_iniciales = [
        (
            camila_id,
            "2026-09-18 10:20:00",
            "Café Tostado Tradicional Zorzal",
            "500 g (Molido)",
            2,
            "detal",
            35000,
            "Molido fino (Greca / Espresso)",
            "Entrega hogar",
        ),
        (
            camila_id,
            "2026-10-22 16:40:00",
            "Café Tostado Tradicional Zorzal",
            "400 g (Molido)",
            2,
            "detal",
            30000,
            "Molido medio (Cafetera / Filtro)",
            "Pedido familiar mensual",
        ),
        (
            carlos_id,
            "2026-08-14 08:50:00",
            "Caja Aliado Comercial Coonab",
            "Caja x 12 bolsas de 500 g (6 kg)",
            1,
            "mayorista",
            360000,
            "Molido medio (Cafetera / Filtro)",
            "Primer lote de exhibición en Tienda El Roble",
        ),
        (
            carlos_id,
            "2026-10-03 11:10:00",
            "Café Tostado Tradicional Zorzal",
            "500 g (Molido)",
            12,
            "mayorista",
            30000,
            "Molido medio (Cafetera / Filtro)",
            "Reposición mensual aliado",
        ),
        (
            lucia_id,
            "2026-09-02 15:05:00",
            "Café Tostado Tradicional Zorzal",
            "500 g (Molido)",
            4,
            "detal",
            35000,
            "Molido grueso (Prensa francesa)",
            "Pedido estudio de arquitectura",
        ),
        (
            lucia_id,
            "2026-11-04 09:45:00",
            "Café Tostado Tradicional Zorzal",
            "400 g (Molido)",
            4,
            "detal",
            30000,
            "Molido medio (Cafetera / Filtro)",
            "Pedido oficina Medellín",
        ),
    ]

    for cid, fecha, prod, pres, cant, mod, v_unit, molienda, notas in compras_iniciales:
        v_total = cant * v_unit
        pts = calcular_puntos_compra(v_total, mod)
        compra_id = conn.execute(
            """
            INSERT INTO compras (
              cliente_id, fecha_compra, producto, presentacion, cantidad, modalidad,
              valor_unitario, valor_total, puntos_ganados, notas, estado, molienda,
              descuento_porcentaje, descuento_valor
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirmado', ?, 0, 0)
            """,
            (cid, fecha, prod, pres, cant, mod, v_unit, v_total, pts, notas, molienda),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO movimientos_puntos (cliente_id, compra_id, tipo, puntos, descripcion, fecha_movimiento)
            VALUES (?, ?, 'acumulacion', ?, ?, ?)
            """,
            (cid, compra_id, pts, f"Compra {cant}x {pres} ({mod})", fecha),
        )


def listar_productos(solo_disponibles: bool = False) -> List[Dict[str, Any]]:
    query = "SELECT * FROM productos"
    if solo_disponibles:
        query += " WHERE disponible = 1"
    query += " ORDER BY orden ASC, id ASC"
    with get_connection() as conn:
        return conn.execute(query).fetchall()


def obtener_producto(producto_id: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        return conn.execute("SELECT * FROM productos WHERE id = ?", (producto_id,)).fetchone()


def actualizar_producto(
    producto_id: str,
    precio_detal: int,
    precio_mayorista: int,
    minimo_mayorista: int,
    disponible: bool,
) -> Dict[str, Any]:
    if precio_detal < 1000 or precio_mayorista < 1000:
        raise ValueError("Los precios deben ser mayores o iguales a $1.000 COP.")
    if precio_mayorista > precio_detal:
        raise ValueError("El precio mayorista no puede ser superior al precio al detal.")
    if minimo_mayorista < 1 or minimo_mayorista > 500:
        raise ValueError("El mínimo mayorista debe estar entre 1 y 500 unidades.")

    with get_connection(transaction=True) as conn:
        prod = conn.execute("SELECT * FROM productos WHERE id = ?", (producto_id,)).fetchone()
        if not prod:
            raise ValueError("Producto no encontrado.")
        conn.execute(
            """
            UPDATE productos
            SET precio_detal = ?, precio_mayorista = ?, minimo_mayorista = ?, disponible = ?
            WHERE id = ?
            """,
            (precio_detal, precio_mayorista, minimo_mayorista, 1 if disponible else 0, producto_id),
        )
        return conn.execute("SELECT * FROM productos WHERE id = ?", (producto_id,)).fetchone()


def _obtener_saldo_cliente_conn(conn: Any, cliente_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(puntos), 0) AS saldo FROM movimientos_puntos WHERE cliente_id = ?",
        (cliente_id,),
    ).fetchone()
    return int(row["saldo"]) if row else 0


def _validar_y_cotizar_compra(
    conn: Any,
    cliente_id: int,
    producto_id: str,
    cantidad: int,
    modalidad: str,
    molienda: str,
    notas: str,
) -> Dict[str, Any]:
    producto = conn.execute("SELECT * FROM productos WHERE id = ?", (producto_id,)).fetchone()
    if not producto:
        raise ValueError("Producto no encontrado en el catálogo.")
    if not int(producto["disponible"]):
        raise ValueError(f"La presentación '{producto['presentacion']}' estará disponible próximamente.")
    if cantidad < 1 or cantidad > 500:
        raise ValueError("La cantidad debe ser un número entero entre 1 y 500.")

    mod = "mayorista" if modalidad == "mayorista" else "detal"
    minimo = int(producto["minimo_mayorista"])
    if mod == "mayorista" and cantidad < minimo:
        unidad = "caja" if "Caja" in producto["presentacion"] else "unidades"
        raise ValueError(
            f"La tarifa mayorista para {producto['presentacion']} requiere mínimo {minimo} {unidad}."
        )

    cliente = conn.execute("SELECT id, nombre FROM clientes WHERE id = ?", (cliente_id,)).fetchone()
    if not cliente:
        raise ValueError("Cliente no encontrado.")

    saldo_actual = _obtener_saldo_cliente_conn(conn, cliente_id)
    valor_unitario = int(producto["precio_mayorista"] if mod == "mayorista" else producto["precio_detal"])
    subtotal = valor_unitario * cantidad
    descuento_pct = calcular_descuento_porcentaje(saldo_actual, mod)
    descuento_valor = int(round(subtotal * (descuento_pct / 100.0)))
    valor_total = max(1, subtotal - descuento_valor)

    molienda_limpia = molienda if molienda in MOLIENDAS_DISPONIBLES else MOLIENDAS_DISPONIBLES[0]
    notas_limpias = notas.strip()[:240]

    return {
        "cliente": cliente,
        "producto": producto,
        "modalidad": mod,
        "cantidad": cantidad,
        "valor_unitario": valor_unitario,
        "subtotal": subtotal,
        "descuento_porcentaje": descuento_pct,
        "descuento_valor": descuento_valor,
        "valor_total": valor_total,
        "molienda": molienda_limpia,
        "notas": notas_limpias,
    }


def crear_solicitud_pedido(
    cliente_id: int,
    producto_id: str,
    cantidad: int,
    modalidad: str,
    molienda: str = "",
    notas: str = "",
) -> Dict[str, Any]:
    """Crea una solicitud de pedido en estado 'pendiente' (sin acreditar puntos aún)."""
    fecha = utc_now_str()
    with get_connection(transaction=True) as conn:
        cot = _validar_y_cotizar_compra(conn, cliente_id, producto_id, cantidad, modalidad, molienda, notas)
        puntos_estimados = calcular_puntos_compra(cot["valor_total"], cot["modalidad"])

        res = conn.execute(
            """
            INSERT INTO compras (
              cliente_id, fecha_compra, producto, presentacion, cantidad, modalidad,
              valor_unitario, valor_total, puntos_ganados, notas, estado, molienda,
              descuento_porcentaje, descuento_valor
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'pendiente', ?, ?, ?)
            """,
            (
                cliente_id,
                fecha,
                cot["producto"]["nombre"],
                cot["producto"]["presentacion"],
                cot["cantidad"],
                cot["modalidad"],
                cot["valor_unitario"],
                cot["valor_total"],
                cot["notas"],
                cot["molienda"],
                cot["descuento_porcentaje"],
                cot["descuento_valor"],
            ),
        )
        return {
            "compra_id": res.lastrowid,
            "cliente_nombre": cot["cliente"]["nombre"],
            "producto": cot["producto"]["nombre"],
            "presentacion": cot["producto"]["presentacion"],
            "cantidad": cot["cantidad"],
            "modalidad": cot["modalidad"],
            "molienda": cot["molienda"],
            "descuento_porcentaje": cot["descuento_porcentaje"],
            "descuento_valor": cot["descuento_valor"],
            "valor_total": cot["valor_total"],
            "puntos_estimados": puntos_estimados,
            "estado": "pendiente",
        }


def registrar_compra_admin(
    cliente_id: int,
    producto_id: str,
    cantidad: int,
    modalidad: str,
    molienda: str = "",
    notas: str = "",
) -> Dict[str, Any]:
    """Registra una compra confirmada directamente desde el panel comercial y suma puntos."""
    fecha = utc_now_str()
    with get_connection(transaction=True) as conn:
        cot = _validar_y_cotizar_compra(conn, cliente_id, producto_id, cantidad, modalidad, molienda, notas)
        puntos = calcular_puntos_compra(cot["valor_total"], cot["modalidad"])

        compra_id = conn.execute(
            """
            INSERT INTO compras (
              cliente_id, fecha_compra, producto, presentacion, cantidad, modalidad,
              valor_unitario, valor_total, puntos_ganados, notas, estado, molienda,
              descuento_porcentaje, descuento_valor
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirmado', ?, ?, ?)
            """,
            (
                cliente_id,
                fecha,
                cot["producto"]["nombre"],
                cot["producto"]["presentacion"],
                cot["cantidad"],
                cot["modalidad"],
                cot["valor_unitario"],
                cot["valor_total"],
                puntos,
                cot["notas"],
                cot["molienda"],
                cot["descuento_porcentaje"],
                cot["descuento_valor"],
            ),
        ).lastrowid

        conn.execute(
            """
            INSERT INTO movimientos_puntos (cliente_id, compra_id, tipo, puntos, descripcion, fecha_movimiento)
            VALUES (?, ?, 'acumulacion', ?, ?, ?)
            """,
            (
                cliente_id,
                compra_id,
                puntos,
                f"Compra {cot['cantidad']}x {cot['producto']['presentacion']} ({cot['modalidad']})",
                fecha,
            ),
        )
        nuevo_saldo = _obtener_saldo_cliente_conn(conn, cliente_id)

        return {
            "compra_id": compra_id,
            "cliente_nombre": cot["cliente"]["nombre"],
            "puntos_ganados": puntos,
            "valor_total": cot["valor_total"],
            "descuento_porcentaje": cot["descuento_porcentaje"],
            "nuevo_saldo": nuevo_saldo,
        }


def confirmar_pedido(compra_id: int) -> Dict[str, Any]:
    """Confirma un pedido pendiente y acredita los puntos Zorzal al cliente."""
    fecha = utc_now_str()
    with get_connection(transaction=True) as conn:
        compra = conn.execute(
            """
            SELECT cp.*, c.nombre AS cliente_nombre
            FROM compras cp
            JOIN clientes c ON c.id = cp.cliente_id
            WHERE cp.id = ?
            """,
            (compra_id,),
        ).fetchone()
        if not compra:
            raise ValueError("Pedido no encontrado.")
        if compra["estado"] != "pendiente":
            raise ValueError(f"El pedido #{compra_id} ya fue procesado (estado: {compra['estado']}).")

        puntos = calcular_puntos_compra(int(compra["valor_total"]), compra["modalidad"])
        conn.execute(
            "UPDATE compras SET estado = 'confirmado', puntos_ganados = ? WHERE id = ?",
            (puntos, compra_id),
        )
        conn.execute(
            """
            INSERT INTO movimientos_puntos (cliente_id, compra_id, tipo, puntos, descripcion, fecha_movimiento)
            VALUES (?, ?, 'acumulacion', ?, ?, ?)
            """,
            (
                compra["cliente_id"],
                compra_id,
                puntos,
                f"Pedido #{compra_id} confirmado: {compra['cantidad']}x {compra['presentacion']} ({compra['modalidad']})",
                fecha,
            ),
        )
        nuevo_saldo = _obtener_saldo_cliente_conn(conn, int(compra["cliente_id"]))
        return {
            "compra_id": compra_id,
            "cliente_nombre": compra["cliente_nombre"],
            "puntos_ganados": puntos,
            "nuevo_saldo": nuevo_saldo,
        }


def actualizar_estado_pedido(compra_id: int, nuevo_estado: str) -> Dict[str, Any]:
    """Permite marcar un pedido confirmado como despachado o cancelar un pedido pendiente."""
    if nuevo_estado not in {"despachado", "cancelado"}:
        raise ValueError("Estado de pedido no válido.")

    with get_connection(transaction=True) as conn:
        compra = conn.execute("SELECT id, estado FROM compras WHERE id = ?", (compra_id,)).fetchone()
        if not compra:
            raise ValueError("Pedido no encontrado.")
        estado_actual = compra["estado"]
        if nuevo_estado == "cancelado" and estado_actual != "pendiente":
            raise ValueError("Solo se pueden cancelar pedidos que aún están pendientes.")
        if nuevo_estado == "despachado" and estado_actual != "confirmado":
            raise ValueError("Solo se pueden marcar como despachados los pedidos confirmados.")

        conn.execute("UPDATE compras SET estado = ? WHERE id = ?", (nuevo_estado, compra_id))
        return {"compra_id": compra_id, "estado": nuevo_estado}


def registrar_canje_puntos(cliente_id: int, puntos: int, descripcion: str) -> Dict[str, Any]:
    """Registra un canje de puntos (movimiento negativo) verificando saldo suficiente."""
    if puntos < 1:
        raise ValueError("La cantidad de puntos a canjear debe ser mayor a cero.")
    if puntos > 100000:
        raise ValueError("La cantidad máxima permitida por canje es 100.000 puntos.")
    desc = descripcion.strip()[:200]
    if len(desc) < 3:
        raise ValueError("Describe el beneficio o producto canjeado (mínimo 3 caracteres).")

    fecha = utc_now_str()
    with get_connection(transaction=True) as conn:
        cliente = conn.execute("SELECT id, nombre FROM clientes WHERE id = ?", (cliente_id,)).fetchone()
        if not cliente:
            raise ValueError("Cliente no encontrado.")

        saldo_actual = _obtener_saldo_cliente_conn(conn, cliente_id)
        if saldo_actual < puntos:
            raise ValueError(
                f"Saldo insuficiente para {cliente['nombre']}: tiene {saldo_actual} pts disponibles."
            )

        conn.execute(
            """
            INSERT INTO movimientos_puntos (cliente_id, compra_id, tipo, puntos, descripcion, fecha_movimiento)
            VALUES (?, NULL, 'canje', ?, ?, ?)
            """,
            (cliente_id, -puntos, desc, fecha),
        )
        nuevo_saldo = saldo_actual - puntos
        return {
            "cliente_nombre": cliente["nombre"],
            "puntos_canjeados": puntos,
            "nuevo_saldo": nuevo_saldo,
        }


def crear_cliente(
    nombre: str,
    email: str,
    telefono: str,
    ciudad: str,
    tipo_cliente: str,
    password: str,
) -> int:
    """Crea un cliente nuevo y acredita automáticamente el bono de bienvenida."""
    now = utc_now_str()
    with get_connection(transaction=True) as conn:
        existe = conn.execute("SELECT id FROM clientes WHERE email = ?", (email,)).fetchone()
        if existe:
            raise IntegrityError("Ya existe una cuenta registrada con ese correo.")

        cliente_id = conn.execute(
            """
            INSERT INTO clientes (nombre, email, telefono, ciudad, tipo_cliente, password_hash, fecha_registro)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (nombre, email, telefono, ciudad, tipo_cliente, hash_password(password), now),
        ).lastrowid

        conn.execute(
            """
            INSERT INTO movimientos_puntos (cliente_id, compra_id, tipo, puntos, descripcion, fecha_movimiento)
            VALUES (?, NULL, 'bono_bienvenida', ?, 'Bono de bienvenida Café Zorzal', ?)
            """,
            (cliente_id, REGLAS_PUNTOS["bono_bienvenida"], now),
        )
        return int(cliente_id)


def actualizar_perfil_cliente(
    cliente_id: int,
    telefono: str,
    ciudad: str,
    tipo_cliente: str,
) -> None:
    tel = telefono.strip()
    ciu = ciudad.strip() or "Colombia"
    tipo = "mayorista" if tipo_cliente == "mayorista" else "detal"
    if len(tel) < 7 or len(tel) > 20:
        raise ValueError("Ingresa un teléfono válido (entre 7 y 20 caracteres).")
    if len(ciu) > 60:
        raise ValueError("El nombre de la ciudad es demasiado largo.")

    with get_connection(transaction=True) as conn:
        conn.execute(
            "UPDATE clientes SET telefono = ?, ciudad = ?, tipo_cliente = ? WHERE id = ?",
            (tel, ciu, tipo, cliente_id),
        )


def cambiar_password_cliente(cliente_id: int, password_actual: str, password_nueva: str) -> None:
    if len(password_nueva) < 8:
        raise ValueError("La nueva contraseña debe tener al menos 8 caracteres.")
    with get_connection(transaction=True) as conn:
        row = conn.execute("SELECT password_hash FROM clientes WHERE id = ?", (cliente_id,)).fetchone()
        if not row or not verify_password(password_actual, row["password_hash"]):
            raise ValueError("La contraseña actual no es correcta.")
        conn.execute(
            "UPDATE clientes SET password_hash = ? WHERE id = ?",
            (hash_password(password_nueva), cliente_id),
        )


def obtener_portal_cliente(cliente_id: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        cliente = conn.execute(
            """
            SELECT id, nombre, email, telefono, ciudad, tipo_cliente, fecha_registro
            FROM clientes WHERE id = ?
            """,
            (cliente_id,),
        ).fetchone()
        if not cliente:
            return None

        saldo = _obtener_saldo_cliente_conn(conn, cliente_id)

        compras = conn.execute(
            """
            SELECT id, fecha_compra, producto, presentacion, cantidad, modalidad,
                   valor_unitario, valor_total, puntos_ganados, notas, estado,
                   molienda, descuento_porcentaje, descuento_valor
            FROM compras
            WHERE cliente_id = ?
            ORDER BY fecha_compra DESC, id DESC
            """,
            (cliente_id,),
        ).fetchall()

        movimientos = conn.execute(
            """
            SELECT id, compra_id, tipo, puntos, descripcion, fecha_movimiento
            FROM movimientos_puntos
            WHERE cliente_id = ?
            ORDER BY fecha_movimiento DESC, id DESC
            """,
            (cliente_id,),
        ).fetchall()

        resumen = conn.execute(
            """
            SELECT
              COALESCE(SUM(CASE WHEN estado IN ('confirmado', 'despachado') THEN 1 ELSE 0 END), 0) AS total_compras,
              COALESCE(SUM(CASE WHEN estado IN ('confirmado', 'despachado') THEN valor_total ELSE 0 END), 0) AS total_invertido,
              COALESCE(SUM(CASE WHEN estado = 'pendiente' THEN 1 ELSE 0 END), 0) AS pedidos_pendientes
            FROM compras
            WHERE cliente_id = ?
            """,
            (cliente_id,),
        ).fetchone()

    return {
        "cliente": cliente,
        "puntos_totales": saldo,
        "nivel": obtener_nivel_fidelidad(saldo),
        "resumen": resumen,
        "compras": compras,
        "movimientos": movimientos,
    }


def obtener_datos_admin(busqueda: str = "") -> Dict[str, Any]:
    """Obtiene clientes agregados, pedidos pendientes, compras recientes y métricas globales."""
    filtro = busqueda.strip().lower()
    with get_connection() as conn:
        params: List[Any] = []
        where_clause = ""
        if filtro:
            like = f"%{filtro}%"
            where_clause = "WHERE LOWER(c.nombre) LIKE ? OR LOWER(c.email) LIKE ? OR LOWER(c.ciudad) LIKE ?"
            params = [like, like, like]

        clientes_raw = conn.execute(
            f"""
            SELECT
              c.id,
              c.nombre,
              c.email,
              c.telefono,
              c.ciudad,
              c.tipo_cliente,
              c.fecha_registro,
              COALESCE(mp.puntos_totales, 0) AS puntos_totales,
              COALESCE(cp.total_compras, 0) AS total_compras,
              COALESCE(cp.total_invertido, 0) AS total_invertido
            FROM clientes c
            LEFT JOIN (
              SELECT cliente_id, SUM(puntos) AS puntos_totales
              FROM movimientos_puntos
              GROUP BY cliente_id
            ) mp ON mp.cliente_id = c.id
            LEFT JOIN (
              SELECT cliente_id,
                     COUNT(*) AS total_compras,
                     SUM(valor_total) AS total_invertido
              FROM compras
              WHERE estado IN ('confirmado', 'despachado')
              GROUP BY cliente_id
            ) cp ON cp.cliente_id = c.id
            {where_clause}
            ORDER BY c.id ASC
            """,
            params,
        ).fetchall()

        clientes = []
        for row in clientes_raw:
            item = dict(row)
            item["nivel"] = obtener_nivel_fidelidad(int(item["puntos_totales"]))["nombre"]
            clientes.append(item)

        # Lista completa de clientes para los selectores de formularios aunque haya búsqueda activa
        todos_clientes = (
            clientes
            if not filtro
            else conn.execute(
                """
                SELECT c.id, c.nombre, c.tipo_cliente,
                       COALESCE(mp.puntos_totales, 0) AS puntos_totales
                FROM clientes c
                LEFT JOIN (
                  SELECT cliente_id, SUM(puntos) AS puntos_totales
                  FROM movimientos_puntos
                  GROUP BY cliente_id
                ) mp ON mp.cliente_id = c.id
                ORDER BY c.nombre ASC
                """
            ).fetchall()
        )

        pedidos_pendientes = conn.execute(
            """
            SELECT cp.id, cp.fecha_compra, cp.cliente_id, c.nombre AS cliente_nombre,
                   c.telefono AS cliente_telefono, cp.presentacion, cp.cantidad,
                   cp.modalidad, cp.molienda, cp.valor_total, cp.descuento_porcentaje, cp.notas
            FROM compras cp
            JOIN clientes c ON c.id = cp.cliente_id
            WHERE cp.estado = 'pendiente'
            ORDER BY cp.fecha_compra ASC, cp.id ASC
            """
        ).fetchall()

        compras_recientes = conn.execute(
            """
            SELECT cp.id, cp.fecha_compra, c.nombre AS cliente_nombre, cp.presentacion,
                   cp.cantidad, cp.modalidad, cp.molienda, cp.valor_total,
                   cp.descuento_porcentaje, cp.puntos_ganados, cp.estado
            FROM compras cp
            JOIN clientes c ON c.id = cp.cliente_id
            WHERE cp.estado != 'pendiente'
            ORDER BY cp.fecha_compra DESC, cp.id DESC
            LIMIT 25
            """
        ).fetchall()

        resumen_global = conn.execute(
            """
            SELECT
              (SELECT COUNT(*) FROM clientes) AS total_clientes,
              (SELECT COUNT(*) FROM compras WHERE estado = 'pendiente') AS pendientes,
              (SELECT COALESCE(SUM(valor_total), 0) FROM compras WHERE estado IN ('confirmado', 'despachado')) AS ventas_totales,
              (SELECT COALESCE(SUM(puntos), 0) FROM movimientos_puntos) AS puntos_en_circulacion
            """
        ).fetchone()

        productos = conn.execute("SELECT * FROM productos ORDER BY orden ASC, id ASC").fetchall()

    return {
        "clientes": clientes,
        "todos_clientes": todos_clientes,
        "pedidos_pendientes": pedidos_pendientes,
        "compras_recientes": compras_recientes,
        "productos": productos,
        "resumen_global": resumen_global,
        "db_info": get_db_backend_info(),
    }


if __name__ == "__main__":
    init_db()
    info = get_db_backend_info()
    print(f"Base de datos lista ({info['backend']} -> {info['target']})")
