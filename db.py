"""Capa de acceso a datos compatible con Turso.tech (Hrana HTTP v2) y SQLite local.

- Si la variable de entorno ``TURSO_DATABASE_URL`` apunta a una base remota
  (``libsql://...``, ``https://...`` o ``http://...``), todas las consultas y
  transacciones se ejecutan mediante el protocolo oficial Hrana HTTP v2
  (``POST /v2/pipeline``) usando ``httpx``.
- En caso contrario (o si usa ``file:...``), se conecta a un archivo SQLite
  local con ``WAL``, ``foreign_keys = ON`` y ``busy_timeout``.
- En entornos serverless de solo lectura (como Vercel), redirige
  automáticamente la base SQLite a ``/tmp/cafe_zorzal.db`` si no se definió
  una ruta explícita.
"""

from __future__ import annotations

import base64
import os
import sqlite3
from pathlib import Path
from typing import Any, List, Optional, Sequence

import httpx

BASE_DIR = Path(__file__).resolve().parent


class DatabaseError(Exception):
    """Error genérico de base de datos."""


class IntegrityError(DatabaseError):
    """Error de integridad referencial o restricción UNIQUE/CHECK."""


class QueryResult:
    """Resultado uniforme para consultas en SQLite local y Turso remoto."""

    def __init__(
        self,
        rows: List[dict[str, Any]],
        lastrowid: Optional[int] = None,
        rowcount: int = 0,
    ) -> None:
        self._rows = rows
        self.lastrowid = lastrowid
        self.rowcount = rowcount

    def fetchone(self) -> Optional[dict[str, Any]]:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> List[dict[str, Any]]:
        return list(self._rows)


def _normalize_turso_http_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("libsql://"):
        url = "https://" + url[len("libsql://") :]
    url = url.rstrip("/")
    if not url.endswith("/v2/pipeline"):
        url = f"{url}/v2/pipeline"
    return url


def _encode_hrana_arg(value: Any) -> dict[str, Any]:
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "integer", "value": "1" if value else "0"}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": value}
    if isinstance(value, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    return {"type": "text", "value": str(value)}


def _decode_hrana_cell(cell: dict[str, Any]) -> Any:
    cell_type = cell.get("type")
    if cell_type == "null":
        return None
    if cell_type == "integer":
        return int(cell["value"])
    if cell_type == "float":
        return float(cell["value"])
    if cell_type == "blob":
        return base64.b64decode(cell.get("base64", ""))
    return cell.get("value")


def _split_sql_script(script: str) -> List[str]:
    """Divide un script SQL en sentencias individuales respetando cadenas."""
    statements: List[str] = []
    buf: List[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(script)
    while i < n:
        ch = script[i]
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
        elif ch == "-" and not in_single and not in_double and i + 1 < n and script[i + 1] == "-":
            while i < n and script[i] != "\n":
                i += 1
            continue
        elif ch == ";" and not in_single and not in_double:
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def get_db_backend_info() -> dict[str, str]:
    """Devuelve información no sensible sobre el motor de base de datos activo."""
    turso_url = os.environ.get("TURSO_DATABASE_URL", "").strip()
    if turso_url and not turso_url.startswith("file:"):
        host = (
            turso_url.replace("libsql://", "")
            .replace("https://", "")
            .replace("http://", "")
            .split("/")[0]
        )
        return {"backend": "turso", "target": host}

    db_path = get_local_db_path()
    return {"backend": "sqlite", "target": db_path.name}


def get_local_db_path() -> Path:
    """Resuelve la ruta de la base de datos SQLite local."""
    turso_url = os.environ.get("TURSO_DATABASE_URL", "").strip()
    custom_db = os.environ.get("CAFE_ZORZAL_DB", "").strip()

    if turso_url.startswith("file:"):
        raw_path = turso_url[len("file:") :]
    elif custom_db:
        raw_path = custom_db
    elif os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        raw_path = "/tmp/cafe_zorzal.db"
    else:
        raw_path = str(BASE_DIR / "cafe_zorzal.db")

    path = Path(raw_path)
    if not path.is_absolute():
        path = (BASE_DIR / path).resolve()
    return path


class SqliteConnection:
    """Conexión SQLite local con WAL, claves foráneas y resultados tipo dict."""

    def __init__(self, db_path: Path, transaction: bool = False) -> None:
        self._db_path = db_path
        self._auto_transaction = transaction
        self._conn = sqlite3.connect(str(db_path), timeout=10.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA busy_timeout = 5000;")
        try:
            self._conn.execute("PRAGMA journal_mode = WAL;")
        except sqlite3.OperationalError:
            pass
        if transaction:
            self._conn.execute("BEGIN")

    def execute(self, sql: str, params: Sequence[Any] = ()) -> QueryResult:
        try:
            cur = self._conn.execute(sql, tuple(params))
            rows = [dict(r) for r in cur.fetchall()] if cur.description else []
            return QueryResult(rows=rows, lastrowid=cur.lastrowid, rowcount=cur.rowcount)
        except sqlite3.IntegrityError as exc:
            raise IntegrityError(str(exc)) from exc
        except sqlite3.DatabaseError as exc:
            raise DatabaseError(str(exc)) from exc

    def executescript(self, script: str) -> None:
        for stmt in _split_sql_script(script):
            self.execute(stmt)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "SqliteConnection":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        try:
            if exc_type is not None:
                self._conn.rollback()
            else:
                self._conn.commit()
        finally:
            self._conn.close()


# Cliente HTTP reutilizable para Turso (mantiene keep-alive entre solicitudes)
_http_client: Optional[httpx.Client] = None


def _get_http_client() -> httpx.Client:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0))
    return _http_client


class TursoConnection:
    """Conexión remota a Turso.tech sobre el protocolo Hrana HTTP v2 (/v2/pipeline)."""

    def __init__(
        self,
        url: str,
        auth_token: str,
        transaction: bool = False,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self._endpoint = _normalize_turso_http_url(url)
        self._auth_token = auth_token.strip()
        self._client = http_client or _get_http_client()
        self._baton: Optional[str] = None
        self._base_url: Optional[str] = None
        self._in_transaction = False
        self._closed = False

        if transaction:
            self.begin()

    def _current_endpoint(self) -> str:
        if self._base_url:
            return _normalize_turso_http_url(self._base_url)
        return self._endpoint

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._auth_token:
            headers["Authorization"] = f"Bearer {self._auth_token}"
        return headers

    def _send_pipeline(self, requests_payload: List[dict[str, Any]]) -> List[dict[str, Any]]:
        body: dict[str, Any] = {
            "baton": self._baton,
            "requests": requests_payload,
        }
        try:
            resp = self._client.post(
                self._current_endpoint(),
                headers=self._headers(),
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as exc:
            raise DatabaseError(f"Error de conexión con Turso: {exc}") from exc
        except ValueError as exc:
            raise DatabaseError(f"Respuesta inválida de Turso: {exc}") from exc

        self._baton = data.get("baton")
        if data.get("base_url"):
            self._base_url = data["base_url"]

        results = data.get("results", [])
        for item in results:
            if item.get("type") == "error":
                err = item.get("error", {})
                msg = err.get("message", "Error SQL en Turso")
                code = str(err.get("code", ""))
                if (
                    "CONSTRAINT" in code.upper()
                    or "CONSTRAINT" in msg.upper()
                    or "UNIQUE" in msg.upper()
                ):
                    raise IntegrityError(msg)
                raise DatabaseError(msg)
        return results

    def begin(self) -> None:
        if not self._in_transaction:
            self.execute("BEGIN")
            self._in_transaction = True

    def execute(self, sql: str, params: Sequence[Any] = ()) -> QueryResult:
        stmt: dict[str, Any] = {"sql": sql}
        if params:
            stmt["args"] = [_encode_hrana_arg(p) for p in params]

        results = self._send_pipeline([{"type": "execute", "stmt": stmt}])
        res_payload = results[0].get("response", {}).get("result", {})

        cols = [c.get("name", f"col_{idx}") for idx, c in enumerate(res_payload.get("cols", []))]
        rows: List[dict[str, Any]] = []
        for raw_row in res_payload.get("rows", []):
            rows.append({cols[i]: _decode_hrana_cell(cell) for i, cell in enumerate(raw_row)})

        raw_rowid = res_payload.get("last_insert_rowid")
        lastrowid = int(raw_rowid) if raw_rowid is not None else None
        rowcount = int(res_payload.get("affected_row_count") or 0)
        return QueryResult(rows=rows, lastrowid=lastrowid, rowcount=rowcount)

    def executescript(self, script: str) -> None:
        stmts = _split_sql_script(script)
        if not stmts:
            return
        reqs = [{"type": "execute", "stmt": {"sql": stmt}} for stmt in stmts]
        self._send_pipeline(reqs)

    def commit(self) -> None:
        if self._in_transaction:
            self.execute("COMMIT")
            self._in_transaction = False

    def rollback(self) -> None:
        if self._in_transaction:
            try:
                self.execute("ROLLBACK")
            finally:
                self._in_transaction = False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._baton:
            try:
                self._send_pipeline([{"type": "close"}])
            except DatabaseError:
                pass
            finally:
                self._baton = None

    def __enter__(self) -> "TursoConnection":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        try:
            if exc_type is not None:
                self.rollback()
            else:
                self.commit()
        finally:
            self.close()


def get_connection(transaction: bool = False) -> SqliteConnection | TursoConnection:
    """Retorna una conexión activa hacia Turso.tech o SQLite local según el entorno."""
    turso_url = os.environ.get("TURSO_DATABASE_URL", "").strip()
    if turso_url and not turso_url.startswith("file:"):
        auth_token = os.environ.get("TURSO_AUTH_TOKEN", "").strip()
        return TursoConnection(turso_url, auth_token, transaction=transaction)
    return SqliteConnection(get_local_db_path(), transaction=transaction)


def ping_database() -> dict[str, Any]:
    """Ejecuta una consulta mínima ``SELECT 1`` para verificar la salud de la BD."""
    info = get_db_backend_info()
    with get_connection() as conn:
        row = conn.execute("SELECT 1 AS ok").fetchone()
    return {
        "ok": bool(row and row.get("ok") == 1),
        "backend": info["backend"],
        "target": info["target"],
    }