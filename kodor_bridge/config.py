"""Validate trusted owner-supplied configuration."""

from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


def validate_url(value: str, *, public: bool) -> str:
    if not value or any(c.isspace() or not c.isprintable() for c in value):
        raise ValueError("Invalid URL")
    url = urlsplit(value)
    if (not url.hostname or url.username is not None or url.password is not None
            or any(c in value for c in "?#\\") or url.path.rstrip("/") != "/v1"):
        raise ValueError("Expected a /v1 endpoint")
    if public:
        if url.scheme != "https":
            raise ValueError("Public URL requires HTTPS")
    elif url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port:
        raise ValueError("Upstream must be this profile's IPv4 loopback API")
    return value.rstrip("/")


@dataclass(frozen=True)
class Settings:
    home: Path
    port: int
    upstream: str
    model: str
    public_url: str
    upstream_key: str = field(repr=False)

    def __post_init__(self):
        object.__setattr__(self, "home", Path(self.home).resolve())
        object.__setattr__(self, "upstream", validate_url(self.upstream, public=False))
        object.__setattr__(self, "public_url", validate_url(self.public_url, public=True))
        if not 1024 <= self.port <= 65535 or urlsplit(self.upstream).port == self.port:
            raise ValueError("Invalid bridge port")
        if not self.model.strip() or len(self.model) > 128 or not self.model.isprintable():
            raise ValueError("Invalid model alias")
        if not self.upstream_key or not self.upstream_key.isascii() or any(
            c.isspace() or not c.isprintable() for c in self.upstream_key
        ):
            raise ValueError("Profile API key required")
