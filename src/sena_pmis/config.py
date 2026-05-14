from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

DEFAULT_SECRET_PATH = Path.home() / ".hermes" / "secrets" / "sena_pmis.env"


@dataclass(frozen=True)
class SiteProfile:
    key: str
    username: str
    password: str
    project: str
    label: str


_SITE_DEFAULTS = {
    "green": {
        "env_prefix": "SENA_PMIS_P4_GREEN",
        "project": "SECLP00001",
        "label": "P4 그린동 PH.4",
        "aliases": {"green", "greendong", "그린동", "p4-green"},
    },
    "cho": {
        "env_prefix": "SENA_PMIS_P4_CHO",
        "project": "SECLP00002",
        "label": "P4 초순수 PH.4",
        "aliases": {"cho", "ultrapure", "초순수", "p4-cho"},
    },
}


def load_env_file(path: Path = DEFAULT_SECRET_PATH) -> dict[str, str]:
    data: dict[str, str] = {}
    if not path.exists():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def normalize_site(site: str) -> str:
    s = site.strip().lower()
    for key, meta in _SITE_DEFAULTS.items():
        aliases = {str(x).lower() for x in meta["aliases"]}
        if s == key or s in aliases:
            return key
    raise KeyError(f"Unknown site '{site}'. Known: {', '.join(_SITE_DEFAULTS)}")


def get_site_profile(site: str, env_path: Path = DEFAULT_SECRET_PATH, env: Mapping[str, str] | None = None) -> SiteProfile:
    key = normalize_site(site)
    meta = _SITE_DEFAULTS[key]
    values = dict(env) if env is not None else load_env_file(env_path)
    prefix = str(meta["env_prefix"])
    username = values.get(f"{prefix}_ID") or ""
    password = values.get(f"{prefix}_PASSWORD") or ""
    project = values.get(f"{prefix}_PROJECT") or str(meta["project"])
    label = values.get(f"{prefix}_LABEL") or str(meta["label"])
    if not username or not password:
        raise RuntimeError(f"Missing credentials for {key} in {env_path}")
    return SiteProfile(key=key, username=username, password=password, project=project, label=label)


def known_sites() -> list[tuple[str, str, str]]:
    return [(key, str(meta["project"]), str(meta["label"])) for key, meta in _SITE_DEFAULTS.items()]
