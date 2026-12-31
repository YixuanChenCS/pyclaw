from __future__ import annotations

import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3

from packages.shared_types import Workspace, WorkspaceId


class SQLiteWorkspaceRepoStore:
    """Workspace locations shared by API and worker processes."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path)) as connection, connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS workspaces (
                workspace_id TEXT PRIMARY KEY, root_path TEXT NOT NULL
            )""")

    def register_workspace(self, workspace: Workspace) -> None:
        root = str(Path(workspace.root_path).resolve(strict=True))
        with closing(sqlite3.connect(self.db_path)) as connection, connection:
            connection.execute(
                "INSERT INTO workspaces VALUES (?, ?) ON CONFLICT(workspace_id) "
                "DO UPDATE SET root_path = excluded.root_path",
                (str(workspace.workspace_id), root),
            )

    async def get_workspace(self, workspace_id) -> Workspace | None:
        return await asyncio.to_thread(self._get, str(workspace_id))

    def _get(self, workspace_id: str) -> Workspace | None:
        with closing(sqlite3.connect(self.db_path)) as connection, connection:
            row = connection.execute(
                "SELECT root_path FROM workspaces WHERE workspace_id = ?", (workspace_id,)
            ).fetchone()
        return Workspace(workspace_id=WorkspaceId(workspace_id), root_path=row[0]) if row else None
