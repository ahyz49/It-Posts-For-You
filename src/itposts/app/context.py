"""What the screens need besides the window's database connection: where the database is (for
work done in other threads, which open their own connection), the vault, Facebook and the
settings. Tests pass fakes; the app uses the real ones."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from itposts import paths
from itposts.facebook.graph import GraphClient
from itposts.vault import Vault


@dataclass
class AppContext:
    db_path: Path = field(default_factory=paths.db_path)
    make_vault: Callable[[], Vault] = Vault
    make_graph: Callable[[], GraphClient] = GraphClient
    load_settings: Callable[[], paths.Settings] = paths.Settings.load
    _vault: Vault | None = field(default=None, init=False, repr=False)

    @property
    def vault(self) -> Vault:
        if self._vault is None:
            self._vault = self.make_vault()
        return self._vault
