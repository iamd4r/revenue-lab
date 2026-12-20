"""Small helpers shared by the analysis modules."""

from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np

from . import generate

SQL_DIR = generate.ROOT / "sql"


def sql_text(name: str) -> str:
    return (SQL_DIR / f"{name}.sql").read_text()


def open_db(db_path: Path = generate.DB_PATH, seed: int = generate.DEFAULT_SEED):
    """Open the DuckDB file, building it first if it does not exist."""
    db_path = Path(db_path)
    if not db_path.exists():
        generate.write(db_path, db_path.parent / "ground_truth.json", seed)
    return duckdb.connect(str(db_path), read_only=True)


def query_columns(con, sql: str) -> dict[str, np.ndarray]:
    """Run a query and return {column: numpy array}."""
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    rows = cur.fetchall()
    return {n: np.array([r[i] for r in rows]) for i, n in enumerate(names)}


def account_exposure(con) -> dict[str, np.ndarray]:
    return query_columns(con, sql_text("account_exposure"))
