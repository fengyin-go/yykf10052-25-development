"""每个测试前把仓库恢复到示例数据，避免演练用例互串。"""
from __future__ import annotations

import json
import os
import tempfile
from contextlib import closing

os.environ.setdefault(
    "WORKBENCH_DB",
    os.path.join(tempfile.mkdtemp(prefix="workbench-test-"), "workbench.sqlite3"),
)

import pytest  # noqa: E402

from app.seed import SEED_ROWS  # noqa: E402
from app.store import store  # noqa: E402


@pytest.fixture(autouse=True)
def reset_store():
    with closing(store.connect()) as db, db:
        db.executemany(
            "INSERT INTO modules(name, records) VALUES(?,?) "
            "ON CONFLICT(name) DO UPDATE SET records=excluded.records",
            [
                (name, json.dumps(rows, ensure_ascii=False))
                for name, rows in SEED_ROWS.items()
            ],
        )
    yield
