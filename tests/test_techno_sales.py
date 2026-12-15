"""Techno-Sales is a field role with normal ownership, approval and evidence gates."""
import re
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from tests import test_operations as fixtures
from tests.test_device_camera import photo_form
from database.db import SessionLocal
from database.models import (User, UserAccessPolicy, Client, Activity, Visit,
    VisitPhoto, SalesOrder, DemoBooking, DemoBookingRequest, PaymentReceipt)
from modules.finance import invoice_allowed
from modules.operations import business_today


class TechnoSalesTests(unittest.TestCase):
    setUpClass = classmethod(fixtures.OperationsTests.setUpClass.__func__)
    tearDown = fixtures.OperationsTests.tearDown
    login = fixtures.OperationsTests.login
    punch_in_for_test = fixtures.OperationsTests.punch_in_for_test

    def setUp(self):
        fixtures.OperationsTests.setUp(self)
        with SessionLocal.begin() as db:
            person = db.get(User, 2)
            person.role = 'TECHNO_SALES'
            person.full_name = 'Techno-Sales Employee'

    def form(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, response.text[:500])
        return {name: re.search(r'name="'+name+r'" value="([^"]+)"', response.text)[1]
                for name in ['csrf'] + (['submission'] if 'name="submission"' in response.text else [])}

    def test_super_admin_can_create_role_and_ui_uses_exact_name(self):
        with SessionLocal.begin() as db:
            db.get(User, 1).role = 'SUPER_ADMIN'
        self.login()
        form = self.client.get('/users')
        self.assertIn('<option value="TECHNO_SALES">Techno-Sales</option>', form.text)
        token = re.search(r'name="csrf" value="([^"]+)"', form.text)[1]
        payload = dict(full_name='New Technical Employee', email='new-tech@example.test',
                       password='Test-only-password-123', role='TECHNO_SALES', access_type='MOBILE')
        self.assertEqual(self.client.post('/users/create', data={**payload, 'csrf':'bad'}).status_code, 403)
        self.assertEqual(self.client.post('/users/create', data={**payload, 'csrf':token}, follow_redirects=False).status_code, 303)
        with SessionLocal() as db:
            person = db.query(User).filter_by(email=payload['email']).one()
            self.assertEqual(person.role, 'TECHNO_SALES')
            self.assertEqual(db.get(UserAccessPolicy, person.id).access_type, 'MOBILE')
            self.assertEqual(db.get(User, 3).role, 'SALES')
        for path in ['/users','/employees','/clients','/command-center/passwords']:
            page = self.client.get(path)
            self.assertEqual(page.status_code, 200)
            self.assertIn('Techno-Sales', page.text)
            self.assertNotIn('<td>TECHNO_SALES</td>', page.text)

    def test_new_device_and_mobile_only_policy_are_enforced(self):
        with SessionLocal.begin() as db:
            db.add(UserAccessPolicy(user_id=2, access_type='MOBILE'))
        payload = {'email':'a@example.test','password':'Test-only-password-123'}
        self.assertEqual(self.client.post('/login', data=payload).status_code, 403)
        self.client.headers['user-agent'] = 'Mozilla/5.0 (Linux; Android 14) Mobile'
        response = self.client.post('/login', data=payload, follow_redirects=False)
        self.assertEqual(response.headers['location'], '/device-access')
        self.assertEqual(self.client.get('/workspace', follow_redirects=False).headers['location'], '/device-access')
        self.assertIn('PENDING', self.client.get('/device-access').text)

    def test_field_pages_and_own_visits_without_office_privileges(self):
        with SessionLocal.begin() as db:
            c = Client(business_name='Other employee private visit', created_by=3)
            db.add(c); db.flush()
            a = Activity(client_id=c.id, activity_type='FIELD_VISIT', status='CREATED',
                         created_by=3, assigned_user_id=3)
            db.add(a); db.flush()
            db.add(Visit(activity_id=a.id, visit_type='SALES'))
            other_id = a.id
        self.login('a')
        for path in ['/mobile','/workspace','/visits','/orders','/attendance',
                     '/demos','/demos/new','/company-policy','/collections/receipts','/returns']:
            self.assertEqual(self.client.get(path).status_code, 200, path)
        own = self.client.get('/visits')
        self.assertIn('<small>Techno-Sales</small>', own.text)
        self.assertNotIn('Other employee private visit', own.text)
        self.assertEqual(self.client.get('/visits/6').status_code, 200)
        self.assertEqual(self.client.get(f'/visits/{other_id}').status_code, 403)
        for path in ['/users','/employees','/clients','/billing','/inventory','/ledger',
                     '/calls/new','/operations','/live-activity','/command-center/passwords',
                     '/command-center/devices','/command-center/demo-requests']:
            self.assertEqual(self.client.get(path).status_code, 403, path)

    def test_visit_requires_punch_in_and_keeps_camera_evidence_owned(self):
        self.login('a')
        data = dict(csrf=self.csrf, client_id=1, latitude=23, longitude=72, accuracy=12)
        self.assertEqual(self.client.post('/visit-camera/challenge', data=data).status_code, 409)
        self.punch_in_for_test(2)
        response = self.client.post('/field/start', data=photo_form(self))
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertEqual(response.json()['redirect'], '/workspace')
        with SessionLocal() as db:
            photo = db.query(VisitPhoto).one()
            identity = photo.activity_id
            self.assertEqual(photo.user_id, 2)
            self.assertEqual(db.get(Activity, identity).status, 'COMPLETED')
        self.assertEqual(self.client.get(f'/activities/{identity}/photo').status_code, 200)
        self.login('b')
        self.assertEqual(self.client.get(f'/activities/{identity}/photo').status_code, 404)

    def test_orders_and_new_business_stay_assigned_to_field_employee(self):
        self.login('a')
        data = self.form('/orders/new')
        data.update(client_id=1, **{'qty_ES-01':'1','discount_ES-01':'50'})
        self.assertEqual(self.client.post('/orders', data=data).status_code, 409)
        self.punch_in_for_test(2)
        response = self.client.post('/orders', data=data, follow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text[:500])
        order_url = response.headers['location']
        self.assertEqual(self.client.get(order_url).status_code, 200)
        values = self.form('/salons/new')
        values.update(business_name='New Techno Salon', phone='9998887776', client_type='SALON')
        response = self.client.post('/salons/new', data=values, follow_redirects=False)
        self.assertIn(response.status_code, [200,303], response.text[:500])
        with SessionLocal() as db:
            client = db.query(Client).filter_by(business_name='New Techno Salon').one()
            self.assertEqual((client.created_by, client.assigned_sales_id), (2,2))
            order = db.query(SalesOrder).one()
            self.assertEqual(db.get(Activity, order.activity_id).created_by, 2)
        self.login('b')
        self.assertEqual(self.client.get(order_url).status_code, 404)
        self.assertEqual(self.client.get(order_url+'/pdf').status_code, 404)

    def test_demo_requests_still_need_approval_and_assigned_tech_can_execute(self):
        self.login('a'); self.punch_in_for_test(2)
        future = datetime.now(ZoneInfo('Asia/Kolkata')) + timedelta(days=1)
        data = self.form('/demos/new?demo_day='+str(future.date()))
        data.update(client_id=1, educator_id=2, treatment='KeraBeen',
                    demo_at=future.strftime('%Y-%m-%dT%H:%M'), notes='Technical demo request')
        response = self.client.post('/demos', data=data, follow_redirects=False)
        self.assertEqual(response.headers['location'], '/demo-requests')
        with SessionLocal() as db:
            pending = db.query(DemoBookingRequest).one()
            self.assertEqual((pending.status, pending.source), ('PENDING','TECHNO_SALES'))
            self.assertEqual(db.query(DemoBooking).count(), 0)
            request_id = pending.id
        review_url = f'/command-center/demo-requests/{request_id}'
        self.assertEqual(self.client.post(review_url, data=dict(csrf=self.csrf, decision='APPROVED')).status_code, 403)
        self.login()
        csrf = self.form('/command-center/demo-requests')['csrf']
        response = self.client.post(review_url, data=dict(csrf=csrf, decision='APPROVED'), follow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text[:500])
        with SessionLocal() as db:
            booking = db.query(DemoBooking).one()
            demo_url = f'/demos/{booking.id}'
            self.assertEqual(booking.assigned_educator_id, 2)
        self.login('b')
        self.assertEqual(self.client.post(demo_url, data=dict(csrf=self.csrf, action='START',notes='Other employee')).status_code, 403)
        self.login('a')
        transition = self.form(demo_url)
        self.assertEqual(self.client.post(demo_url+'/educator', data={**transition,'educator_id':3}).status_code, 403)
        for action in ['START','COMPLETE']:
            response = self.client.post(demo_url, data={**transition,'action':action,
                'result':'CONVERTED','notes':'Techno-Sales performed the demo'}, follow_redirects=False)
            self.assertEqual(response.status_code, 303, response.text[:500])
        with SessionLocal() as db:
            self.assertEqual(db.query(DemoBooking).one().conversion_status, 'CONVERTED')
            self.assertEqual(db.get(Activity, db.query(DemoBooking).one().activity_id).status, 'COMPLETED')

    def test_receipts_are_own_pending_records_and_cannot_self_verify(self):
        with SessionLocal.begin() as db:
            db.get(Client, 1).assigned_sales_id = 2
        self.login('a'); self.punch_in_for_test(2)
        data = self.form('/collections/receipts/new')
        data.update(client_id=1, company='GST', amount='100', mode='Cash', reference='TECH-QA-ONLY',
                    paid_on=str(business_today()), notes='Synthetic receipt recorded')
        response = self.client.post('/collections/receipts', data=data, follow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text[:500])
        with SessionLocal() as db:
            receipt = db.query(PaymentReceipt).one()
            self.assertEqual((receipt.status,receipt.created_by), ('PENDING',2))
            self.assertEqual(db.get(Client, 1).outstanding_amount, 0)
            identity = receipt.id
            request = SimpleNamespace(session={'user_id':2, 'role':'TECHNO_SALES'})
            self.assertTrue(invoice_allowed(db, request, SimpleNamespace(client_id=1,order_id=None)))
            self.assertFalse(invoice_allowed(db, request, SimpleNamespace(client_id=2,order_id=None)))
        self.assertEqual(self.client.post(f'/collections/receipts/{identity}/review',
            data=dict(csrf=self.csrf,decision='VERIFY',reason='Self verification',confirmed='yes')).status_code, 403)
        self.assertIn('TECH-QA-ONLY', self.client.get('/collections/receipts').text)
        self.login('b')
        self.assertNotIn('TECH-QA-ONLY', self.client.get('/collections/receipts').text)
