"""Hermes directory plugin entry point (lazy, no gateway import at discovery)."""

def register(ctx):
    from .adapter import register as register_adapter

    register_adapter(ctx)
