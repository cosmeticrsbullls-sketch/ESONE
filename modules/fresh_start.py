"""Explicit, one-time removal of disposable test records. No HTTP reset endpoint."""
import json
import os
import re

from sqlalchemy import inspect, select, func, delete, insert

from database.db import Base, engine

PREFIX = 'FRESH_START:'
CONFIRMATION = 'CLEAR_TEST_DATA_KEEP_ONLY_SUPER_ADMIN'
PRESERVED_TABLES = {'users', 'web_push_keys'}


def maintenance_requested():
    return bool(os.getenv('ESONE_FRESH_START_MODE', '').strip())


def operation_key(request_id):
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,28}', request_id):
        raise ValueError('A unique 8–28 character fresh-start request ID is required.')
    return PREFIX + request_id


def checked_tables(connection):
    # Unknown tables could belong to another application. Never guess or cascade.
    from database import models  # noqa: F401 — register every existing app table
    actual = set(inspect(connection).get_table_names())
    expected = set(Base.metadata.tables)
    if actual != expected:
        raise ValueError('Database table inventory differs from ESONE: ' +
                         json.dumps({'unknown': sorted(actual - expected),
                                     'missing': sorted(expected - actual)}))
    return list(Base.metadata.sorted_tables)


def counts(connection, tables):
    return {table.name: connection.scalar(select(func.count()).select_from(table))
            for table in tables}


def plan(connection, tables, request_id):
    from database.models import User
    admins = [dict(row) for row in connection.execute(select(
        User.id, User.email, User.is_active).where(User.role == 'SUPER_ADMIN')
    ).mappings()]
    eligible = len(admins) == 1 and admins[0]['is_active']
    return {'state': 'plan', 'request_id': request_id,
            'counts': counts(connection, tables), 'admin_candidates': admins,
            'preserve_admin_id': admins[0]['id'] if eligible else None}


def reset_test_data(database_engine, *, request_id, admin_id, confirmation):
    """One transaction, exact existing administrator preserved, no ID reuse."""
    key = operation_key(request_id)
    if confirmation != CONFIRMATION or type(admin_id) is not int or admin_id < 1:
        raise ValueError('Explicit confirmation and the reviewed Super Admin ID are required.')
    with database_engine.begin() as connection:
        tables = checked_tables(connection)
        if connection.dialect.name == 'postgresql':
            connection.exec_driver_sql("SET LOCAL lock_timeout = '15s'")
            names = ', '.join(connection.dialect.identifier_preparer.quote(t.name)
                              for t in sorted(tables, key=lambda t: t.name))
            connection.exec_driver_sql('LOCK TABLE ' + names + ' IN ACCESS EXCLUSIVE MODE')
        elif connection.dialect.name != 'sqlite':
            raise ValueError('Unsupported database; no records were removed.')
        users = Base.metadata.tables['users']
        counters = Base.metadata.tables['finance_counters']
        previous = connection.scalar(select(counters.c.value).where(counters.c.key == key))
        if previous is not None:
            if previous != admin_id:
                raise ValueError('This request already preserved a different administrator.')
            return {'state': 'already_complete', 'request_id': request_id,
                    'preserved_admin_id': previous, 'counts': counts(connection, tables)}
        original = connection.execute(select(users).where(users.c.id == admin_id)).mappings().first()
        if not original or original['role'] != 'SUPER_ADMIN' or not original['is_active']:
            raise ValueError('The reviewed existing active Super Admin was not found.')
        original = dict(original)  # includes credentials for equality check, never returned/logged
        before = counts(connection, tables)
        for table in reversed(tables):
            if table.name in PRESERVED_TABLES:
                continue
            statement = delete(table)
            if table.name == 'finance_counters':
                # Keep replay-prevention receipts, not invoice/stock counters.
                statement = statement.where(~table.c.key.startswith(PREFIX, autoescape=True))
            connection.execute(statement)
        connection.execute(delete(users).where(users.c.id != admin_id))
        preserved = dict(connection.execute(select(users).where(users.c.id == admin_id)).mappings().one())
        if preserved != original:
            raise RuntimeError('Administrator changed; the complete reset was rolled back.')
        connection.execute(insert(counters).values(key=key, value=admin_id))
        after = counts(connection, tables)
        nonempty = {name: total for name, total in after.items()
                    if name not in PRESERVED_TABLES | {'finance_counters'} and total}
        business_counters = connection.scalar(select(func.count()).select_from(counters).where(
            ~counters.c.key.startswith(PREFIX, autoescape=True)))
        if after['users'] != 1 or nonempty or business_counters:
            raise RuntimeError('Reset verification failed; all changes were rolled back.')
        # Sequence values are deliberately not rewound, preventing reuse of old links/user IDs.
        return {'state': 'complete', 'request_id': request_id,
                'preserved_admin_id': admin_id, 'credentials_unchanged': True,
                'before': before, 'after': after, 'nonempty_business_tables': nonempty}


def run_from_environment():
    mode = os.getenv('ESONE_FRESH_START_MODE', '').strip()
    if not mode:
        return
    request_id = os.getenv('ESONE_FRESH_START_ID', '').strip()
    operation_key(request_id)
    if mode == 'plan':
        with engine.connect() as connection:
            report = plan(connection, checked_tables(connection), request_id)
    elif mode == 'execute':
        try:
            admin_id = int(os.getenv('ESONE_FRESH_START_ADMIN_ID', ''))
        except ValueError:
            raise ValueError('The reviewed Super Admin ID is required.') from None
        report = reset_test_data(engine, request_id=request_id, admin_id=admin_id,
            confirmation=os.getenv('ESONE_FRESH_START_CONFIRM', ''))
    else:
        raise ValueError('Fresh-start mode must be plan or execute.')
    print('ESONE_FRESH_START ' + json.dumps(report, sort_keys=True), flush=True)


if __name__ == '__main__':
    run_from_environment()
