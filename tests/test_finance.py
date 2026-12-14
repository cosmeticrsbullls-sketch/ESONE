import os
os.environ['DATABASE_URL']='sqlite:///:memory:'
import re
import json
import unittest
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from PIL import Image
from pypdf import PdfReader
from tests.test_operations import OperationsTests
from tests.test_billing import BillingRouteTests
from database.db import SessionLocal
from database.models import Client, User, SalesOrder, Delivery
from modules.finance_models import (ClientAccount,SalesInvoice,StockLot,StockMovement,PaymentReceipt,
    PaymentAllocation,ReturnRequest,CreditNote,FinanceCounter)
from modules.finance_service import stock_entry,open_balance
from modules.operations import business_today
from modules.workflows import now


class FinanceTests(unittest.TestCase):
    setUpClass=classmethod(OperationsTests.setUpClass.__func__)
    tearDown=OperationsTests.tearDown
    login=OperationsTests.login
    form=BillingRouteTests.form
    base_setup=OperationsTests.setUp

    def setUp(self):
        self.base_setup()
        with SessionLocal.begin() as db:
            db.add(ClientAccount(client_id=1,opening_balance=0,opening_remaining=0,opening_credit_remaining=0,
                credit_limit=100000,credit_days=30,created_at=now()))
            stock_entry(db,company='GST',sku='ES-01',batch='',expiry=None,delta=20,
                reference='Opening count QA',reason='Synthetic counted stock',token='test-opening-stock-token',actor=1,role='MANAGEMENT')
        self.login()

    def invoice_form(self,**changes):
        values={'rate_ES-01':'1999'};values.update(changes)
        return self.form(bill_date=str(business_today()),due_date=str(business_today()+timedelta(days=30)),**values)

    def prepare(self,**changes):
        payload=self.invoice_form(**changes)
        response=self.client.post('/billing/preview',data=payload)
        self.assertEqual(response.status_code,200,response.text[:500])
        payload.update(issue_token=re.search(r'name="issue_token" value="([^"]+)"',response.text)[1],confirm_issue='yes',tax_reviewed='yes')
        return payload

    def issued(self,**changes):
        payload=self.prepare(**changes)
        response=self.client.post('/billing/issue',data=payload,follow_redirects=False)
        self.assertEqual(response.status_code,303,response.text[:700])
        return int(response.headers['location'].rsplit('/',1)[1]),payload

    def receipt(self,amount='500',company='GST',reference='QA-UTR-1',verify=True):
        response=self.client.post('/collections/receipts',data=dict(csrf=self.csrf,client_id='1',company=company,
            amount=amount,mode='UPI',reference=reference,paid_on=str(business_today()),notes='Synthetic actual receipt',submission='receipt-token-'+reference),follow_redirects=False)
        self.assertEqual(response.status_code,303,response.text[:700])
        with SessionLocal() as db:identity=db.query(PaymentReceipt.id).order_by(PaymentReceipt.id.desc()).first()[0]
        if verify:
            response=self.client.post(f'/collections/receipts/{identity}/review',data=dict(csrf=self.csrf,decision='VERIFY',reason='Checked synthetic bank receipt',confirmed='yes'),follow_redirects=False)
            self.assertEqual(response.status_code,303,response.text[:700])
        return identity

    def return_request(self,invoice_id,quantity=1,sealed=True,kind='COMMERCIAL',token='return-request-qa-one'):
        from modules.finance_models import InvoiceStock
        with SessionLocal() as db:allocation=db.query(InvoiceStock).filter_by(invoice_id=invoice_id).one().id
        response=self.client.post('/returns',data=dict(csrf=self.csrf,invoice_id=invoice_id,allocation_id=allocation,
            quantity=quantity,kind=kind,sealed='yes' if sealed else '',reason='Synthetic return reason',submission=token),follow_redirects=False)
        self.assertEqual(response.status_code,303,response.text[:700])
        with SessionLocal() as db:identity=db.query(ReturnRequest.id).order_by(ReturnRequest.id.desc()).first()[0]
        return identity

    def approve(self,identity):
        picture=BytesIO();Image.new('RGB',(10,10),'white').save(picture,format='PNG')
        r=self.client.post(f'/returns/{identity}/evidence',data={'csrf':self.csrf},files={'photo':('qa.png',picture.getvalue(),'image/png')},follow_redirects=False)
        self.assertEqual(r.status_code,303,r.text[:700])
        r=self.client.post(f'/returns/{identity}/review',data=dict(csrf=self.csrf,decision='APPROVE',reason='Management verified synthetic evidence'),follow_redirects=False)
        self.assertEqual(r.status_code,303,r.text[:700])

    def receive(self,identity,restock=True):
        return self.client.post(f'/returns/{identity}/receive',data=dict(csrf=self.csrf,
            reason='Physical units received and inspected',confirmed='yes',restock='yes' if restock else ''),follow_redirects=False)

    def test_batch_optional_and_blank_stock_merges_without_fabricated_batch(self):
        response=self.client.get('/inventory')
        self.assertIn('Batch number (optional)',response.text)
        self.assertNotRegex(response.text,r'name="batch"[^>]*required')
        data=dict(csrf=self.csrf,company='GST',sku='ES-01',batch='',expiry='',quantity='5',reference='QA source',reason='Actual counted stock',submission='optional-batch-stock-test')
        self.assertEqual(self.client.post('/inventory/entries',data=data,follow_redirects=False).status_code,303)
        self.assertEqual(self.client.post('/inventory/entries',data=data,follow_redirects=False).status_code,303)
        with SessionLocal() as db:
            self.assertEqual(db.query(StockLot).count(),1)
            self.assertEqual((db.query(StockLot).one().batch,db.query(StockLot).one().quantity),('',25))

    def test_issue_is_atomic_numbered_and_replay_does_not_reduce_stock_twice(self):
        identity,payload=self.issued()
        response=self.client.post('/billing/issue',data=payload,follow_redirects=False)
        self.assertEqual(response.status_code,303)
        with SessionLocal() as db:
            invoice=db.get(SalesInvoice,identity)
            self.assertLessEqual(len(invoice.number),16)
            self.assertEqual((db.query(SalesInvoice).count(),invoice.total,open_balance(invoice)),(1,Decimal('1999'),Decimal('1999')))
            self.assertEqual(db.query(StockLot).one().quantity,18)
            self.assertEqual(db.get(Client,1).outstanding_amount,Decimal('1999'))

    def test_changed_review_cannot_issue_and_missing_stock_rolls_back_all_lines(self):
        payload=self.prepare();payload['qty_ES-01']='3'
        self.assertEqual(self.client.post('/billing/issue',data=payload).status_code,400)
        payload=self.prepare(**{'qty_ES-02':'1','hsn_ES-02':'3305','gst_ES-02':'18'})
        response=self.client.post('/billing/issue',data=payload)
        self.assertEqual(response.status_code,400)
        self.assertIn('Insufficient unexpired stock',response.text)
        with SessionLocal() as db:
            self.assertEqual(db.query(SalesInvoice).count(),0)
            self.assertEqual(db.query(StockLot).one().quantity,20)
            self.assertEqual(db.get(Client,1).outstanding_amount,0)
            self.assertEqual(db.query(StockMovement).count(),1)

    def test_expired_stock_cannot_be_invoiced(self):
        with SessionLocal.begin() as db:db.query(StockLot).one().expiry=business_today()-timedelta(days=1)
        response=self.client.post('/billing/issue',data=self.prepare())
        self.assertEqual(response.status_code,400)
        with SessionLocal() as db:self.assertEqual(db.query(StockLot).one().quantity,20)

    def test_pending_payment_is_not_posted_and_fifo_handles_partial_bills(self):
        first,_=self.issued()
        second,_=self.issued()
        receipt=self.receipt('3000',verify=False)
        with SessionLocal() as db:self.assertEqual(db.get(Client,1).outstanding_amount,3998)
        data=dict(csrf=self.csrf,decision='VERIFY',reason='Checked bank receipt',confirmed='yes')
        self.assertEqual(self.client.post(f'/collections/receipts/{receipt}/review',data=data,follow_redirects=False).status_code,303)
        self.assertEqual(self.client.post(f'/collections/receipts/{receipt}/review',data=data).status_code,400)
        with SessionLocal() as db:
            self.assertEqual(open_balance(db.get(SalesInvoice,first)),0)
            self.assertEqual(open_balance(db.get(SalesInvoice,second)),998)
            self.assertEqual(db.get(Client,1).outstanding_amount,998)
            self.assertEqual(sum(a.amount for a in db.query(PaymentAllocation).all()),3000)

    def test_opening_balance_is_preserved_and_allocated_before_new_invoices(self):
        with SessionLocal.begin() as db:
            a=db.get(ClientAccount,1);a.opening_balance=500;a.opening_remaining=500;a.opening_company='GST'
            db.get(Client,1).outstanding_amount=500
        self.receipt('300')
        with SessionLocal() as db:
            self.assertEqual(db.get(ClientAccount,1).opening_remaining,200)
            self.assertEqual(db.get(Client,1).outstanding_amount,200)
            self.assertEqual(db.query(SalesInvoice).count(),0)
            self.assertIsNone(db.query(PaymentAllocation).one().invoice_id)

    def test_verified_advance_is_applied_without_double_reducing_client_balance(self):
        with SessionLocal.begin() as db:db.get(ClientAccount,1).credit_limit=None
        self.receipt('2000')
        identity,_=self.issued()
        with SessionLocal() as db:
            self.assertEqual(open_balance(db.get(SalesInvoice,identity)),0)
            self.assertEqual(db.get(Client,1).outstanding_amount,-1)
            self.assertEqual(db.query(PaymentReceipt).one().unapplied,1)

    def test_other_company_advance_cannot_pay_this_company_invoice(self):
        with SessionLocal.begin() as db:db.get(ClientAccount,1).credit_limit=None
        self.receipt('2000',company='NON_GST')
        response=self.client.post('/billing/issue',data=self.prepare())
        self.assertEqual(response.status_code,400)
        self.assertIn('Advance payment or an approved credit limit',response.text)
        with SessionLocal() as db:self.assertEqual(db.query(SalesInvoice).count(),0)

    def test_duplicate_utr_csrf_and_bank_confirmation_guards(self):
        self.receipt(verify=False)
        response=self.client.post('/collections/receipts',data=dict(csrf=self.csrf,client_id='1',company='GST',amount='500',mode='UPI',reference='QA-UTR-1',paid_on=str(business_today()),notes='Another receipt same UTR',submission='another-synthetic-receipt'))
        self.assertEqual(response.status_code,400)
        with SessionLocal() as db:self.assertEqual(db.query(PaymentReceipt).count(),1)
        data=dict(csrf='bad',quantity='5',company='GST')
        self.assertEqual(self.client.post('/inventory/entries',data=data).status_code,403)
        self.assertEqual(self.client.post('/billing/issue',data=data).status_code,403)
        self.assertEqual(self.client.post('/returns',data=data).status_code,403)
        self.assertEqual(self.client.post('/collections/receipts/1/review',data=dict(csrf=self.csrf,decision='VERIFY',reason='Checked receipt')).status_code,400)

    def test_return_approval_does_not_credit_or_restock_until_physical_receipt(self):
        identity,_=self.issued()
        request=self.return_request(identity)
        self.approve(request)
        with SessionLocal() as db:
            self.assertEqual((db.query(CreditNote).count(),db.query(StockLot).one().quantity,db.get(Client,1).outstanding_amount),(0,18,1999))
        response=self.receive(request)
        self.assertEqual(response.status_code,303,response.text[:700])
        self.assertEqual(self.receive(request).status_code,400)
        with SessionLocal() as db:
            self.assertEqual((db.query(CreditNote).count(),db.query(StockLot).one().quantity,db.get(Client,1).outstanding_amount),(1,19,Decimal('999.50')))

    def test_opened_return_is_quarantined_and_overreturn_rejected(self):
        identity,_=self.issued()
        request=self.return_request(identity,quantity=2,sealed=False,kind='DEFECT')
        self.approve(request)
        self.assertEqual(self.receive(request,restock=True).status_code,400)
        self.assertEqual(self.receive(request,restock=False).status_code,303)
        with SessionLocal() as db:
            self.assertEqual((db.query(StockLot).one().quantity,db.query(StockLot).one().quarantine),(18,2))
            self.assertEqual(open_balance(db.get(SalesInvoice,identity)),0)
        from modules.finance_models import InvoiceStock
        with SessionLocal() as db:allocation=db.query(InvoiceStock).one().id
        response=self.client.post('/returns',data=dict(csrf=self.csrf,invoice_id=identity,allocation_id=allocation,quantity=1,kind='DEFECT',reason='One extra unit requested',submission='extra-return-token-12345'))
        self.assertEqual(response.status_code,400)

    def test_paid_return_creates_available_credit_for_next_invoice(self):
        identity,_=self.issued();self.receipt('1999')
        request=self.return_request(identity,quantity=2)
        self.approve(request);self.assertEqual(self.receive(request).status_code,303)
        with SessionLocal() as db:self.assertEqual(db.get(Client,1).outstanding_amount,-1999)
        following,_=self.issued()
        with SessionLocal() as db:
            self.assertEqual(open_balance(db.get(SalesInvoice,following)),0)
            self.assertEqual(db.get(Client,1).outstanding_amount,0)
            self.assertEqual(db.query(CreditNote).one().unapplied,0)

    def test_issued_and_credit_pdfs_have_real_number_and_original_reference(self):
        identity,_=self.issued()
        response=self.client.get(f'/billing/invoices/{identity}/pdf')
        self.assertEqual(response.status_code,200)
        pages=PdfReader(BytesIO(response.content)).pages
        self.assertEqual(len(pages),1)
        text=''.join(p.extract_text() for p in pages)
        self.assertIn('TAX INVOICE',text);self.assertNotIn('NOT ISSUED',text)
        self.assertIn('Authorised signatory',text)
        request=self.return_request(identity);self.approve(request);self.assertEqual(self.receive(request).status_code,303)
        with SessionLocal() as db:credit=db.query(CreditNote).one();cid=credit.id
        response=self.client.get(f'/credit-notes/{cid}/pdf')
        text=''.join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages)
        self.assertIn('CREDIT NOTE',text);self.assertIn('Original invoice:',text)
        self.assertNotIn('NOT ISSUED',text)

    def test_sales_cannot_issue_approve_or_read_other_business_invoices(self):
        identity,_=self.issued()
        self.login('b')
        for url in ['/inventory','/ledger','/billing/invoices',f'/billing/invoices/{identity}',f'/billing/invoices/{identity}/pdf']:
            self.assertEqual(self.client.get(url).status_code,403,url)
        self.assertEqual(self.client.post('/billing/issue',data={'csrf':self.csrf}).status_code,403)
        self.assertEqual(self.client.post('/returns/1/review',data={'csrf':self.csrf}).status_code,403)

    def test_exports_and_views_do_not_modify_financial_records(self):
        self.issued()
        with SessionLocal() as db:before=(db.query(SalesInvoice).count(),db.query(StockMovement).count(),db.get(Client,1).outstanding_amount)
        for url in ['/billing/invoices','/billing/invoices/export.xlsx','/ledger/1','/ledger/1/export.xlsx','/inventory','/inventory/export.xlsx','/collections/receipts','/returns']:
            response=self.client.get(url);self.assertEqual(response.status_code,200,url)
        with SessionLocal() as db:self.assertEqual(before,(db.query(SalesInvoice).count(),db.query(StockMovement).count(),db.get(Client,1).outstanding_amount))

    def test_partial_return_tax_and_rounding_sum_to_the_original_invoice(self):
        identity,_=self.issued(**{'qty_ES-01':'3'})
        for n in range(3):
            request=self.return_request(identity,token='partial-rounded-return-'+str(n))
            self.approve(request);self.assertEqual(self.receive(request).status_code,303)
        with SessionLocal() as db:
            invoice=db.get(SalesInvoice,identity)
            notes=db.query(CreditNote).all()
            self.assertEqual(sum(c.amount for c in notes),invoice.total)
            original=json.loads(invoice.snapshot)['totals']
            for key in ['taxable','cgst','sgst','igst']:
                self.assertEqual(sum(Decimal(json.loads(c.snapshot)[key]) for c in notes),Decimal(original[key]))
            self.assertEqual(db.query(StockLot).one().quantity,20)
            self.assertEqual(db.get(Client,1).outstanding_amount,0)

    def test_special_discount_needs_an_explicit_management_exception(self):
        payload=self.prepare(**{'discount_ES-01':'65'})
        response=self.client.post('/billing/issue',data=payload)
        self.assertEqual(response.status_code,400)
        self.assertIn('Special discount',response.text)
        payload['exception_reason']='Approved introductory discount for this synthetic case'
        self.assertEqual(self.client.post('/billing/issue',data=payload,follow_redirects=False).status_code,303)
        with SessionLocal() as db:self.assertIn('introductory',db.query(SalesInvoice).one().exception_reason)

    def test_office_cannot_grant_credit_terms_or_override_policy(self):
        with SessionLocal.begin() as db:db.get(User,1).role='OFFICE'
        r=self.client.post('/ledger/1/terms',data=dict(csrf=self.csrf,credit_limit='10000',credit_days='30',opening_company='',reason='Office cannot approve this'))
        self.assertEqual(r.status_code,403)
        payload=self.prepare(**{'discount_ES-01':'65'});payload['exception_reason']='Office is not authorised to grant this'
        self.assertEqual(self.client.post('/billing/issue',data=payload).status_code,400)
        self.assertEqual(self.client.post('/returns/1/review',data=dict(csrf=self.csrf,decision='APPROVE',reason='Office cannot approve this')).status_code,403)

    def test_opening_credit_is_carried_forward_without_inventing_a_receipt(self):
        with SessionLocal.begin() as db:
            account=db.get(ClientAccount,1);account.opening_balance=-500;account.opening_credit_remaining=500;account.opening_company='GST'
            db.get(Client,1).outstanding_amount=-500
        identity,_=self.issued()
        with SessionLocal() as db:
            self.assertEqual(open_balance(db.get(SalesInvoice,identity)),1499)
            self.assertEqual(db.get(Client,1).outstanding_amount,1499)
            self.assertEqual(db.query(PaymentReceipt).count(),0)
            self.assertEqual(db.query(PaymentAllocation).one().kind,'OPENING_CREDIT')

    def test_receipt_pdf_only_after_verification_and_reference_is_mode_independent(self):
        identity=self.receipt(verify=False)
        self.assertEqual(self.client.get(f'/collections/receipts/{identity}/pdf').status_code,409)
        r=self.client.post('/collections/receipts',data=dict(csrf=self.csrf,client_id='1',company='GST',amount='500',mode='Bank Transfer',reference='qa-utr-1 ',paid_on=str(business_today()),notes='Same bank reference another mode',submission='receipt-mode-duplicate-token'))
        self.assertEqual(r.status_code,400)
        r=self.client.post(f'/collections/receipts/{identity}/review',data=dict(csrf=self.csrf,decision='VERIFY',reason='Bank statement verified',confirmed='yes'),follow_redirects=False)
        self.assertEqual(r.status_code,303)
        r=self.client.get(f'/collections/receipts/{identity}/pdf')
        self.assertEqual(r.status_code,200)
        text=''.join(p.extract_text() for p in PdfReader(BytesIO(r.content)).pages)
        self.assertIn('Payment Receipt',text)

    def test_order_invoice_dispatch_delivery_does_not_double_deduct_stock(self):
        r=self.client.post('/orders',data={'csrf':self.csrf,'submission':'complete-order-qa-token','client_id':'1','qty_ES-01':'2','discount_ES-01':'50'},follow_redirects=False)
        self.assertEqual(r.status_code,303,r.text[:700])
        oid=int(r.headers['location'].rsplit('/',1)[1])
        self.issued(order_id=str(oid))
        payload=dict(csrf=self.csrf,action='DISPATCH',mode='Courier',provider='Synthetic QA courier',tracking='QA-TRACK',notes='Actual synthetic dispatch recorded')
        self.assertEqual(self.client.post(f'/orders/{oid}/fulfilment',data=payload,follow_redirects=False).status_code,303)
        self.assertEqual(self.client.post(f'/orders/{oid}/fulfilment',data=payload).status_code,400)
        payload=dict(csrf=self.csrf,action='DELIVER',receiver='Synthetic receiver',notes='Actual synthetic handover confirmed')
        self.assertEqual(self.client.post(f'/orders/{oid}/fulfilment',data=payload,follow_redirects=False).status_code,303)
        with SessionLocal() as db:
            self.assertEqual(db.get(SalesOrder,oid).status,'DELIVERED')
            self.assertEqual(db.query(Delivery).one().received_by,'Synthetic receiver')
            self.assertEqual(db.query(StockLot).one().quantity,18)


del OperationsTests,BillingRouteTests
