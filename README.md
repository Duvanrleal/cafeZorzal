# Café Zorzal — Plataforma Web Oficial (Flask + Turso.tech)

Aplicación web unificada para **Café Zorzal — Tradición en cada taza** con respaldo cooperativo **Coonab**.  
Construida en **Python (Flask)** con capa de persistencia dual compatible con **Turso.tech (libSQL vía Hrana HTTP v2)** en la nube y **SQLite local** para desarrollo.

## Estructura del proyecto

```text
cafeZorzal/
├── app.py                  # Servidor Flask, rutas públicas, portal cliente, panel admin y seguridad
├── db.py                   # Driver dual: Turso.tech (Hrana HTTP v2 /v2/pipeline) y SQLite local (WAL)
├── database.py             # Esquema relacional, migraciones seguras, catálogo en BD y reglas de fidelidad
├── requirements.txt        # Dependencias Python (Flask, httpx, python-dotenv, gunicorn, pytest)
├── .env.example            # Plantilla de variables de entorno
├── static/
│   ├── css/styles.css      # Estilos responsivos sin estilos inline (compatible con CSP estricto)
│   ├── js/app.js           # Menú móvil, cotizador en vivo, selector Detal/Mayorista y utilidades UI
│   └── img/                # Imágenes oficiales y favicon SVG
├── templates/
│   ├── base.html           # Layout base, SEO/OpenGraph y navegación responsiva
│   ├── index.html          # Página de marca, perfil sensorial, catálogo dinámico y contacto WhatsApp
│   ├── login.html          # Inicio de sesión de clientes
│   ├── registro.html       # Registro de nuevos clientes (+25 pts de bienvenida)
│   ├── portal.html         # Portal personal (saldo, progreso, pedidos, molienda, movimientos y perfil)
│   └── admin.html          # Consola comercial (pedidos pendientes, ventas, canjes, catálogo y CSV)
└── tests/
    └── test_app.py         # Pruebas automatizadas (reglas de negocio, seguridad, Flask y cliente Turso)
```

## Instalación y ejecución local

1. Crea y activa un entorno virtual:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   *(En Linux / macOS: `python3 -m venv .venv && source .venv/bin/activate`)*

2. Instala las dependencias:
   ```bash
   pip install -r requirements.txt
   ```

3. Copia `.env.example` a `.env` y ajusta las variables:
   ```powershell
   Copy-Item .env.example .env
   ```

4. Inicia el servidor:
   ```bash
   python app.py
   ```
   Abre `http://127.0.0.1:5000` (el panel comercial está en `/admin` y el chequeo de salud en `/health`).

## Conexión con Turso.tech

La aplicación detecta automáticamente **Turso.tech** cuando defines `TURSO_DATABASE_URL` y `TURSO_AUTH_TOKEN` en tu `.env` (o variables de entorno del proveedor de hosting):

```env
TURSO_DATABASE_URL=libsql://tu-base-tu-org.turso.io
TURSO_AUTH_TOKEN=eyJhbGciOi...
```

Pasos rápidos con el CLI de Turso:
```bash
turso db create cafe-zorzal
turso db show cafe-zorzal --url
turso db tokens create cafe-zorzal
```

Al arrancar, `init_db()` crea las tablas (`productos`, `clientes`, `compras`, `movimientos_puntos`, `app_config`), aplica migraciones idempotentes, crea los índices y carga el catálogo inicial directamente en Turso.

> Si `TURSO_DATABASE_URL` está vacío, la app usa automáticamente `cafe_zorzal.db` en SQLite local (con `WAL` y `busy_timeout`).

## Checklist para producción

Antes de publicar en Render, Railway, Fly.io o tu servidor:

- Configura `FLASK_ENV=production`
- Configura `DEMO_MODE=false` (oculta cuentas de prueba y desactiva su siembra)
- Configura `ALLOW_ADMIN_CLAIM=false` y define `ADMIN_PASSCODE` con una clave robusta
- Define `FLASK_SECRET_KEY` (`python -c "import secrets; print(secrets.token_hex(32))"`)
- Activa `COOKIE_SECURE=true` (cuando sirvas detrás de HTTPS)
- Ejecuta en Linux con Gunicorn: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2`

## Pruebas automatizadas

```bash
pytest -v
```
