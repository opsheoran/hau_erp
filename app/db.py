from flask import g, has_app_context
import pyodbc
import os
import queue
from dotenv import load_dotenv
from functools import lru_cache
from app.cache import invalidate_on_db_write

load_dotenv()

# Enable ODBC Driver Manager native pooling as well
pyodbc.pooling = True


def _env_bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return str(v).strip().lower() in {"1", "true", "t", "yes", "y", "on"}


def _env_int(name: str, default: int) -> int:
    v = os.getenv(name)
    if v is None or str(v).strip() == "":
        return default
    try:
        return int(str(v).strip())
    except Exception:
        return default


class Database:
    def __init__(self):
        self.server = os.getenv('DB_SERVER')
        self.database = os.getenv('DB_NAME')
        self.username = os.getenv('DB_USERNAME')
        self.password = os.getenv('DB_PASSWORD')
        self.driver = os.getenv('DB_DRIVER') or 'ODBC Driver 17 for SQL Server'
        self.encrypt = _env_bool('DB_ENCRYPT', False)
        self.trust_server_certificate = _env_bool('DB_TRUST_SERVER_CERT', True)
        self.pooling = _env_bool('DB_POOLING', True)
        self.mars = _env_bool('DB_MARS', False)
        self.app_name = os.getenv('DB_APP_NAME') or 'hau_erp'
        self.query_timeout = _env_int('DB_COMMAND_TIMEOUT', 30)
        self.pool_size = _env_int('DB_POOL_SIZE', 48)
        self._pool = queue.LifoQueue(maxsize=max(4, self.pool_size))
        self._conn_str_cached = None

    def _build_conn_str(self):
        if self._conn_str_cached is not None:
            return self._conn_str_cached
        explicit = os.getenv("DB_ODBC_CONN_STR")
        if explicit and explicit.strip():
            self._conn_str_cached = explicit.strip()
            return self._conn_str_cached

        encrypt = "yes" if self.encrypt else "no"
        trust = "yes" if self.trust_server_certificate else "no"
        pooling = "yes" if self.pooling else "no"
        mars = "yes" if self.mars else "no"

        if self.username:
            cs = (
                f'DRIVER={{{self.driver}}};SERVER={self.server};DATABASE={self.database};'
                f'UID={self.username};PWD={self.password};Encrypt={encrypt};TrustServerCertificate={trust};'
                f'Pooling={pooling};MARS_Connection={mars};APP={self.app_name};'
            )
        else:
            cs = (
                f'DRIVER={{{self.driver}}};SERVER={self.server};DATABASE={self.database};'
                f'Trusted_Connection=yes;Encrypt={encrypt};TrustServerCertificate={trust};'
                f'Pooling={pooling};MARS_Connection={mars};APP={self.app_name};'
            )
        self._conn_str_cached = cs
        return cs

    def _create_connection(self):
        conn = pyodbc.connect(self._build_conn_str(), timeout=15)
        return conn

    def _acquire_from_pool(self):
        while True:
            try:
                conn = self._pool.get_nowait()
            except queue.Empty:
                return self._create_connection()
            try:
                # Lightweight liveness check: closed connection raises ProgrammingError
                if getattr(conn, 'closed', False):
                    continue
                return conn
            except Exception:
                try:
                    conn.close()
                except Exception:
                    pass

    def _release_to_pool(self, conn, healthy=True):
        if conn is None:
            return
        if not healthy:
            try:
                conn.close()
            except Exception:
                pass
            return
        try:
            # Ensure no lingering uncommitted transaction before returning to pool
            conn.rollback()
            self._pool.put_nowait(conn)
        except Exception:
            try:
                conn.close()
            except Exception:
                pass

    def get_connection(self):
        if has_app_context():
            conn = getattr(g, 'db_conn', None)
            if conn is None:
                g.db_conn = self._acquire_from_pool()
            else:
                try:
                    if getattr(conn, 'closed', False):
                        g.db_conn = self._acquire_from_pool()
                except Exception:
                    g.db_conn = self._acquire_from_pool()
            return g.db_conn
        return self._acquire_from_pool()

    def _reset_request_conn(self):
        if has_app_context():
            old = getattr(g, 'db_conn', None)
            if old is not None:
                self._release_to_pool(old, healthy=False)
                g.db_conn = None

    def _apply_timeout(self, cursor):
        if self.query_timeout and self.query_timeout >= 0:
            try:
                cursor.timeout = int(self.query_timeout)
            except Exception:
                pass

    @staticmethod
    def _apply_param_types(cursor, params):
        """Bind pure-ASCII strings as SQL_VARCHAR (bucketed sizes) so SQL Server uses VARCHAR B-tree index seeks instead of CONVERT_IMPLICIT scans."""
        if not params or not isinstance(params, (list, tuple)):
            return
        sizes = []
        has_ascii = False
        for p in params:
            if isinstance(p, str) and len(p) <= 4000 and p.isascii():
                n = len(p)
                sz = 50 if n <= 50 else (250 if n <= 250 else (1000 if n <= 1000 else 4000))
                sizes.append((pyodbc.SQL_VARCHAR, sz, 0))
                has_ascii = True
            else:
                sizes.append(None)
        if has_ascii:
            cursor.setinputsizes(sizes)

    def fetch_all(self, query, params=None):
        in_ctx = has_app_context()
        conn = self.get_connection()
        cursor = None
        healthy = True
        try:
            cursor = conn.cursor()
            self._apply_timeout(cursor)
            if params:
                self._apply_param_types(cursor, params)
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            if not cursor.description:
                return []
            columns = [column[0] for column in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]
        except pyodbc.OperationalError:
            healthy = False
            self._reset_request_conn()
            raise
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if not in_ctx:
                self._release_to_pool(conn, healthy=healthy)

    def fetch_one(self, query, params=None):
        in_ctx = has_app_context()
        conn = self.get_connection()
        cursor = None
        healthy = True
        try:
            cursor = conn.cursor()
            self._apply_timeout(cursor)
            if params:
                self._apply_param_types(cursor, params)
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            if not cursor.description:
                return None
            columns = [column[0] for column in cursor.description]
            row = cursor.fetchone()
            return dict(zip(columns, row)) if row else None
        except pyodbc.OperationalError:
            healthy = False
            self._reset_request_conn()
            raise
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if not in_ctx:
                self._release_to_pool(conn, healthy=healthy)

    def fetch_scalar(self, query, params=None):
        in_ctx = has_app_context()
        conn = self.get_connection()
        cursor = None
        healthy = True
        try:
            cursor = conn.cursor()
            self._apply_timeout(cursor)
            if params:
                self._apply_param_types(cursor, params)
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            row = cursor.fetchone()
            return row[0] if (row and row[0] is not None) else 0
        except pyodbc.OperationalError:
            healthy = False
            self._reset_request_conn()
            raise
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if not in_ctx:
                self._release_to_pool(conn, healthy=healthy)

    def execute(self, query, params=None):
        in_ctx = has_app_context()
        conn = self.get_connection()
        cursor = None
        healthy = True
        try:
            cursor = conn.cursor()
            self._apply_timeout(cursor)
            if params:
                self._apply_param_types(cursor, params)
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            conn.commit()
            # Instant DB refresh: immediately invalidate read caches after commit
            invalidate_on_db_write(query)
            return True
        except pyodbc.OperationalError:
            healthy = False
            try:
                conn.rollback()
            except Exception:
                pass
            self._reset_request_conn()
            raise
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if not in_ctx:
                self._release_to_pool(conn, healthy=healthy)

    @lru_cache(maxsize=512)
    def get_table_columns(self, table_name, schema='dbo'):
        query = """
            SELECT COLUMN_NAME
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?
            ORDER BY ORDINAL_POSITION
        """
        rows = self.fetch_all(query, [schema, table_name])
        return [r['COLUMN_NAME'] for r in rows]


DB = Database()


# Teardown returns pooled connection cleanly for instant reuse by next request
def teardown_db(exception):
    db_conn = getattr(g, 'db_conn', None)
    if db_conn is not None:
        g.db_conn = None
        DB._release_to_pool(db_conn, healthy=(exception is None))
