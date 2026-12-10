"""Versioned cache for dashboard aggregations: any ticket/activity write bumps the version."""
from django.core.cache import cache

KEY = "metrics:version"


def version() -> int:
    v = cache.get(KEY)
    if v is None:
        cache.set(KEY, 1, None)
        return 1
    return v


def bump():
    try:
        cache.incr(KEY)
    except ValueError:
        cache.set(KEY, 2, None)


def cached(name: str, params: dict, fn, ttl=60):
    key = f"metrics:{version()}:{name}:" + "&".join(f"{k}={params[k]}" for k in sorted(params))
    val = cache.get(key)
    if val is None:
        val = fn()
        cache.set(key, val, ttl)
    return val
