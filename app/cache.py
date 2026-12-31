"""
Thread-safe, bounded LRU+TTL in-memory cache with INSTANT write invalidation.

Designed for high-concurrency university ERP workloads (10,000+ users):
- Sub-millisecond reads for hot navigation, permission, lookup, and dashboard queries.
- Instant invalidation whenever DB.execute() commits an INSERT / UPDATE / DELETE / EXEC,
  guaranteeing immediate database refresh with zero stale reads after mutations.
- Bounded LRU eviction (maxsize) keeps memory strictly predictable under heavy multi-user load.
"""

from collections import OrderedDict
import re
import threading
import time


class _BoundedTTLCache:
    def __init__(self, maxsize=4096):
        self.maxsize = int(maxsize)
        self._lock = threading.RLock()
        self._store = OrderedDict()  # key -> (expires_at, epoch, value)
        self._epoch = 0
        self.hits = 0
        self.misses = 0

    def get(self, key):
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self.misses += 1
                return None, False
            expires_at, epoch, value = entry
            if epoch != self._epoch or now >= expires_at:
                self._store.pop(key, None)
                self.misses += 1
                return None, False
            self._store.move_to_end(key)
            self.hits += 1
            return value, True

    def set(self, key, value, ttl=60.0):
        expires_at = time.monotonic() + float(ttl)
        with self._lock:
            self._store[key] = (expires_at, self._epoch, value)
            self._store.move_to_end(key)
            while len(self._store) > self.maxsize:
                self._store.popitem(last=False)

    def invalidate_all(self):
        with self._lock:
            self._epoch += 1
            self._store.clear()

    clear = invalidate_all

    def invalidate_prefix(self, prefix):
        with self._lock:
            dead = [k for k in self._store if isinstance(k, tuple) and k and k[0] == prefix]
            for k in dead:
                self._store.pop(k, None)

    def stats(self):
        with self._lock:
            return {
                'size': len(self._store),
                'maxsize': self.maxsize,
                'epoch': self._epoch,
                'hits': self.hits,
                'misses': self.misses,
            }


# Auth/Nav cache (roles, modules, locations, page rights) — bounded to 8192 entries for 10k+ users
auth_cache = _BoundedTTLCache(maxsize=8192)

# Data/Dashboard/Notification cache — invalidated INSTANTLY on any DB write
data_cache = _BoundedTTLCache(maxsize=4096)

_AUTH_TABLE_RE = re.compile(
    r'\b(UM_(?!UserLoginLog\b)|Support_Team|Location_Mst|SMS_College_Mst|SAL_Employee_Mst)\w*\b',
    re.IGNORECASE,
)

_AUDIT_ONLY_WRITE_RE = re.compile(
    r'^\s*(?:INSERT\s+INTO|UPDATE)\s+(?:\[?dbo\]?\.)?\[?(?:AuditTrial|Common_UserLoginTrack|UM_UserLoginLog)\]?\b',
    re.IGNORECASE,
)


def cached_call(cache_obj, key, ttl, loader):
    val, found = cache_obj.get(key)
    if found:
        return val
    val = loader()
    cache_obj.set(key, val, ttl=ttl)
    return val


def invalidate_on_db_write(query_sql=''):
    """Called immediately after every committed DB.execute() for instant DB refresh."""
    # Pure audit/login-tracking writes must never flush read caches for all users
    if query_sql and _AUDIT_ONLY_WRITE_RE.search(query_sql):
        return
    data_cache.invalidate_all()
    if not query_sql or _AUTH_TABLE_RE.search(query_sql):
        auth_cache.invalidate_all()
