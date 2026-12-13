"""Exercise the real plugin entry point, not only channel handlers."""
import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace


def test_entry_point_registers_native_tools(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    name = "_kodor_registration_test"
    spec = importlib.util.spec_from_file_location(
        name, root / "__init__.py", submodule_search_locations=[str(root)]
    )
    plugin = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, plugin)
    platforms = []
    monkeypatch.setitem(
        sys.modules, f"{name}.adapter",
        SimpleNamespace(register=lambda ctx: platforms.append(ctx)),
    )
    gateway = ModuleType("gateway")
    gateway.__path__ = []
    monkeypatch.setitem(sys.modules, "gateway", gateway)
    monkeypatch.setitem(
        sys.modules, "gateway.session_context",
        SimpleNamespace(get_session_env=lambda key: None),
    )
    spec.loader.exec_module(plugin)
    registered = {}
    ctx = SimpleNamespace(
        register_tool=lambda **kwargs: registered.update({kwargs["name"]: kwargs})
    )
    plugin.register(ctx)
    assert platforms == [ctx]
    assert set(registered) == {"kodor_list_tools", "kodor_call_tool"}
    for tool in registered.values():
        assert "no_active_kodor_turn" in tool["handler"]({})
