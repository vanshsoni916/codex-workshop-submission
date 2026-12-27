from alembic import context

from radar.storage import database

with database().begin() as connection:
    context.configure(connection=connection, transactional_ddl=True)
    connection.exec_driver_sql("BEGIN IMMEDIATE")
    with context.begin_transaction():
        context.run_migrations()
