from __future__ import annotations

import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context
from app.persistence.orm import Base
from app.settings import settings

config = context.config

if config.config_file_name is not None:
    # Migrations also run inside the app's own process (the test suite, the E2E
    # server); the default would disable every logger that already exists there.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# PER-03: the URL comes from the app's own settings by default, so dev and
# Alembic never drift apart. Tests point this at a separate database by
# setting ALEMBIC_DATABASE_URL before invoking `alembic upgrade head`
# (see tests/integration/db_test_support.py) instead of touching this file.
db_url = os.environ.get("ALEMBIC_DATABASE_URL", settings.database_url)
config.set_main_option("sqlalchemy.url", db_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=db_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
