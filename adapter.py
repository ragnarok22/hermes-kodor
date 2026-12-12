"""Native Hermes v1 platform registration and listener lifecycle."""

from importlib.util import find_spec

from gateway.config import Platform
from gateway.platforms._shared import extra_or_secret, get_scoped_secret, seed_extra_from_env
from gateway.platforms.base import BasePlatformAdapter, SendResult
from hermes_constants import get_hermes_dir

from .kodor_bridge.config import Settings
from .kodor_bridge.server import Bridge
from .kodor_bridge.store import Store


def settings(config):
    extra = config.extra or {}
    return Settings(
        home=get_hermes_dir(),
        port=int(extra_or_secret(extra, "port", "KODOR_PORT") or "8643"),
        upstream=extra_or_secret(extra, "upstream", "KODOR_UPSTREAM") or "",
        model=extra_or_secret(extra, "model", "KODOR_MODEL") or "",
        public_url=extra_or_secret(extra, "public_url", "KODOR_PUBLIC_URL") or "",
        upstream_key=get_scoped_secret("API_SERVER_KEY", "") or "",
    )


def validate(config):
    try:
        settings(config)
        return True
    except (TypeError, ValueError):
        return False


class KodorAdapter(BasePlatformAdapter):
    def __init__(self, config):
        super().__init__(config, Platform("kodor"))
        self.settings = settings(config)
        self.bridge = None

    async def connect(self, *, is_reconnect=False):
        bridge = Bridge(self.settings)
        try:
            await bridge.start()
        except (OSError, RuntimeError, ValueError):
            await bridge.close()
            return False
        self.bridge = bridge
        self._mark_connected()
        return True

    async def disconnect(self):
        if self.bridge:
            await self.bridge.close()
            self.bridge = None
        self._mark_disconnected()

    async def send(self, chat_id, content, reply_to=None, metadata=None):
        # Native outbound messaging is notification-only. Never trigger speech.
        if not self.bridge:
            return SendResult(success=False, error="Kodor bridge unavailable")
        try:
            delivery = self.bridge.store.notify(chat_id, content)
        except (ValueError, LookupError):
            return SendResult(success=False, error="Kodor notification rejected")
        return SendResult(success=True, message_id=delivery)

    async def get_chat_info(self, chat_id):
        name = Store(self.settings.home).device_name(chat_id)
        return {"name": name or "Kodor", "type": "dm"}


def enablement():
    if not get_scoped_secret("KODOR_PUBLIC_URL", ""):
        return None
    return seed_extra_from_env(
        (("KODOR_PORT", "port", None), ("KODOR_UPSTREAM", "upstream", None),
         ("KODOR_MODEL", "model", None), ("KODOR_PUBLIC_URL", "public_url", None)),
        home_env="KODOR_HOME_CHANNEL",
    )


def register(ctx):
    ctx.register_platform(
        name="kodor", label="Kodor", adapter_factory=KodorAdapter,
        check_fn=lambda: find_spec("aiohttp") is not None,
        validate_config=validate, env_enablement_fn=enablement,
        cron_deliver_env_var="KODOR_HOME_CHANNEL",
        max_message_length=4000, allow_update_command=False,
        dashboard_label="Kodor",
        dashboard_description="Pair a display using the profile-local Kodor bridge.",
        docs_url="https://github.com/ragnarok22/hermes-kodor#setup",
        dashboard_env_vars=("KODOR_PORT", "KODOR_UPSTREAM", "KODOR_MODEL",
                            "KODOR_PUBLIC_URL", "KODOR_HOME_CHANNEL"),
    )
