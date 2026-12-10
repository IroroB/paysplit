import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# Load .env so DATABASE_URL_SYNC etc. are available
from dotenv import load_dotenv
load_dotenv()

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Override sqlalchemy.url from environment if set
database_url_sync = os.getenv(
    "DATABASE_URL_SYNC",
    "postgresql+psycopg://paysplit:paysplit@localhost:5432/paysplit",
)
config.set_main_option("sqlalchemy.url", database_url_sync)

# Import Base and all models so Alembic can detect schema changes
from app.database import Base  # noqa: E402

# Import every model module to register tables on Base.metadata
import app.modules.users.models  # noqa: F401
import app.modules.wallets.models  # noqa: F401
import app.modules.beneficiaries.models  # noqa: F401
import app.modules.split_rules.models  # noqa: F401
import app.modules.split_engine.models  # noqa: F401
import app.modules.transactions.models  # noqa: F401
import app.modules.admin.models  # noqa: F401

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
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
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
