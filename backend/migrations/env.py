from alembic import context

from control_plane.db import Base, configured_url, database


def run_migrations():
    url = configured_url()
    if context.is_offline_mode():
        context.configure(dialect_name=url.get_backend_name(), target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine, _ = database(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations()
