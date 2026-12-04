from limits.aio import storage, strategies

# https://limits.readthedocs.io/en/stable/quickstart.html

limits_storage = storage.MemoryStorage()
limiter = strategies.FixedWindowRateLimiter(limits_storage)
