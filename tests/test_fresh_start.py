import contextlib
import io
import json
import os
import unittest
from datetime import datetime, date
from unittest.mock import patch

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
from sqlalchemy import create_engine, event, insert, select, func, text
from sqlalchemy.sql.sqltypes import Boolean, DateTime, Date, Integer, Float, Numeric, LargeBinary
from sqlalchemy.pool import StaticPool
from database.db import Base, SessionLocal
from database import models
from modules import fresh_start
from modules.security import hash_password


class FreshStartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password_hash = hash_password('Synthetic-admin-test-only')

    def setUp(self):
        self.engine = create_engine('sqlite://', poolclass=StaticPool,
                                    connect_args={'check_same_thread': False})
        @event.listens_for(self.engine, 'connect')
        def enable_foreign_keys(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
        Base.metadata.create_all(self.engine)
        with self.engine.begin() as connection:
            users = Base.metadata.tables['users']
            connection.execute(insert(users), [
                dict(id=7, full_name='Existing Super Admin', email='admin@example.test',
                     role='SUPER_ADMIN', is_active=True, password_hash=self.password_hash),
                dict(id=9, full_name='Disposable Sales', email='sales@example.test',
                     role='SALES', is_active=True, password_hash=self.password_hash)])
            for table in Base.metadata.sorted_tables:
                if table.name == 'users':
                    continue
                values = {}
                for column in table.columns:
                    name = column.name
                    if column.foreign_keys:
                        foreign = next(iter(column.foreign_keys)).column
                        values[name] = None if foreign.table.name == table.name else (9 if foreign.table.name == 'users' else 1)
                    elif isinstance(column.type, Boolean): values[name] = True
                    elif isinstance(column.type, DateTime): values[name] = datetime(2026, 12, 14, 10)
                    elif isinstance(column.type, Date): values[name] = date(2026, 12, 14)
                    elif isinstance(column.type, LargeBinary): values[name] = b'disposable-test-photo-or-document'
                    elif isinstance(column.type, (Integer, Float, Numeric)):
                        values[name] = 0 if name in {'paid','credited','returned','quarantine','unapplied','attempts'} else 1
                    else: values[name] = 'synthetic-test'
                if table.name == 'finance_counters': values['key'] = 'SE-2627'
                connection.execute(insert(table).values(**values))
        self.request_id = 'fresh_test_20261214'

    def tearDown(self):
        self.engine.dispose()

    def reset(self, **changes):
        args = dict(request_id=self.request_id, admin_id=7, confirmation=fresh_start.CONFIRMATION)
        args.update(changes)
        return fresh_start.reset_test_data(self.engine, **args)

    def totals(self):
        with self.engine.connect() as connection:
            return fresh_start.counts(connection, Base.metadata.sorted_tables)

    def test_every_business_table_and_other_users_removed_credentials_and_config_unchanged(self):
        with self.engine.connect() as connection:
            user_before = dict(connection.execute(select(models.User.__table__).where(models.User.id == 7)).mappings().one())
            keys_before = connection.execute(select(models.WebPushKey.__table__)).all()
        result = self.reset()
        self.assertEqual(result['state'], 'complete')
        self.assertTrue(result['credentials_unchanged'])
        self.assertEqual(result['nonempty_business_tables'], {})
        self.assertEqual(result['after']['users'], 1)
        self.assertTrue(all(result['before'][table.name] for table in Base.metadata.sorted_tables))
        with self.engine.connect() as connection:
            self.assertEqual(dict(connection.execute(select(models.User.__table__)).mappings().one()), user_before)
            self.assertEqual(connection.execute(select(models.WebPushKey.__table__)).all(), keys_before)
            self.assertEqual(connection.execute(text('PRAGMA foreign_key_check')).all(), [])
            self.assertEqual(connection.execute(select(models.FinanceCounter.__table__)).all(), [(fresh_start.operation_key(self.request_id), 7)])

    def test_plan_is_read_only_and_identifies_the_single_existing_admin(self):
        before = self.totals()
        with self.engine.connect() as connection:
            report = fresh_start.plan(connection, fresh_start.checked_tables(connection), self.request_id)
        self.assertEqual(report['preserve_admin_id'], 7)
        self.assertEqual(report['admin_candidates'][0]['email'], 'admin@example.test')
        self.assertEqual(self.totals(), before)
        self.assertNotIn(self.password_hash, json.dumps(report))

    def test_missing_or_ambiguous_admin_cannot_be_auto_selected(self):
        with self.engine.begin() as connection:
            connection.execute(models.User.__table__.update().where(models.User.id == 9).values(role='SUPER_ADMIN'))
            report = fresh_start.plan(connection, fresh_start.checked_tables(connection), self.request_id)
            self.assertIsNone(report['preserve_admin_id'])
            connection.execute(models.User.__table__.update().values(role='SALES'))
            report = fresh_start.plan(connection, fresh_start.checked_tables(connection), self.request_id)
            self.assertIsNone(report['preserve_admin_id'])
        before = self.totals()
        with self.assertRaises(ValueError): self.reset()
        self.assertEqual(self.totals(), before)

    def test_wrong_confirmation_invalid_id_inactive_or_nonadmin_never_delete(self):
        before = self.totals()
        for changes in [dict(confirmation=''), dict(request_id=''), dict(admin_id=0),
                        dict(admin_id=9), dict(admin_id=999)]:
            with self.assertRaises(ValueError): self.reset(**changes)
            self.assertEqual(self.totals(), before)
        with self.engine.begin() as connection:
            connection.execute(models.User.__table__.update().where(models.User.id == 7).values(is_active=False))
        with self.assertRaises(ValueError): self.reset()
        self.assertEqual(self.totals(), before)

    def test_midway_database_failure_rolls_back_every_deletion(self):
        before = self.totals()
        def fail_at_last_delete(connection, cursor, statement, parameters, context, executemany):
            if statement.startswith('DELETE FROM users'):
                raise RuntimeError('Synthetic failure at final delete')
        event.listen(self.engine, 'before_cursor_execute', fail_at_last_delete)
        try:
            with self.assertRaises(RuntimeError): self.reset()
        finally:
            event.remove(self.engine, 'before_cursor_execute', fail_at_last_delete)
        self.assertEqual(self.totals(), before)

    def test_unknown_database_table_aborts_without_touching_any_data(self):
        with self.engine.begin() as connection:
            connection.exec_driver_sql('CREATE TABLE unrelated_application (id INTEGER PRIMARY KEY)')
            connection.exec_driver_sql('INSERT INTO unrelated_application VALUES (1)')
        before = self.totals()
        with self.assertRaisesRegex(ValueError, 'unknown'): self.reset()
        self.assertEqual(self.totals(), before)

    def test_restarting_with_same_request_cannot_erase_newly_entered_records(self):
        self.reset()
        with self.engine.begin() as connection:
            connection.execute(insert(models.User.__table__).values(id=10, full_name='New real employee',
                email='new@example.test', role='SALES', password_hash=self.password_hash, is_active=True))
            connection.execute(insert(models.Client.__table__).values(id=10, business_name='New real business', created_by=7))
        before = self.totals()
        self.assertEqual(self.reset()['state'], 'already_complete')
        self.assertEqual(self.totals(), before)
        with self.assertRaises(ValueError): self.reset(admin_id=10)
        self.assertEqual(self.totals(), before)

    def test_environment_is_inert_by_default_and_plan_never_deletes(self):
        before = self.totals()
        with patch.dict(os.environ, {'ESONE_FRESH_START_MODE': ''}):
            fresh_start.run_from_environment()
        self.assertEqual(self.totals(), before)
        output = io.StringIO()
        with patch.object(fresh_start, 'engine', self.engine), patch.dict(os.environ,
            {'ESONE_FRESH_START_MODE': 'plan', 'ESONE_FRESH_START_ID': self.request_id}), contextlib.redirect_stdout(output):
            fresh_start.run_from_environment()
        self.assertEqual(self.totals(), before)
        self.assertNotIn(self.password_hash, output.getvalue())
        self.assertIn('"state": "plan"', output.getvalue())

    def test_execute_environment_requires_confirmation_and_logs_only_counts(self):
        output = io.StringIO()
        env = {'ESONE_FRESH_START_MODE':'execute', 'ESONE_FRESH_START_ID':self.request_id,
               'ESONE_FRESH_START_ADMIN_ID':'7', 'ESONE_FRESH_START_CONFIRM':''}
        before = self.totals()
        with patch.object(fresh_start, 'engine', self.engine), patch.dict(os.environ, env):
            with self.assertRaises(ValueError): fresh_start.run_from_environment()
        self.assertEqual(self.totals(), before)
        env['ESONE_FRESH_START_CONFIRM'] = fresh_start.CONFIRMATION
        with patch.object(fresh_start, 'engine', self.engine), patch.dict(os.environ, env), contextlib.redirect_stdout(output):
            fresh_start.run_from_environment()
        self.assertNotIn(self.password_hash, output.getvalue())
        self.assertNotIn('disposable-test-photo', output.getvalue())
        self.assertIn('"state": "complete"', output.getvalue())

    def test_maintenance_blocks_requests_and_clocks_but_keeps_health_checks(self):
        from fastapi.testclient import TestClient
        from main import app
        with patch.dict(os.environ, {'ESONE_FRESH_START_MODE':'plan'}), \
             patch('modules.auto_attendance.attendance_clock') as attendance, \
             patch('modules.web_push.push_clock') as push:
            with TestClient(app) as client:
                self.assertEqual(client.get('/health').status_code, 200)
                self.assertEqual(client.get('/login').status_code, 503)
                self.assertEqual(client.post('/login', data={'email':'admin@example.test','password':'Synthetic-admin-test-only'}).status_code, 503)
            attendance.assert_not_called()
            push.assert_not_called()

    def test_existing_admin_password_still_signs_in_and_deleted_staff_cannot(self):
        self.reset()
        from fastapi.testclient import TestClient
        from main import app
        previous = SessionLocal.kw.get('bind')
        SessionLocal.configure(bind=self.engine)
        try:
            with patch.dict(os.environ, {'ESONE_FRESH_START_MODE':''}):
                client = TestClient(app)
                response = client.post('/login', data={'email':'admin@example.test',
                    'password':'Synthetic-admin-test-only'}, follow_redirects=False)
                self.assertEqual((response.status_code, response.headers['location']), (303, '/workspace'))
                self.assertEqual(client.post('/login', data={'email':'sales@example.test',
                    'password':'Synthetic-admin-test-only'}).status_code, 401)
                client.close()
        finally:
            SessionLocal.configure(bind=previous)
