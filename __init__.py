"""Hermes directory plugin entry point (lazy, no gateway import at discovery)."""

def register(ctx):
    from .adapter import register as register_adapter

    from .tools import register_tools

    register_adapter(ctx)
    register_tools(ctx)
