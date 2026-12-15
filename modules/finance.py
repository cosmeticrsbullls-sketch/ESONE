"""Office finance screens: immutable invoices, verified collections, batches and returns."""
from datetime import date, timedelta
from decimal import Decimal
from html import escape as E
from io import BytesIO
from secrets import compare_digest, token_urlsafe
import json

from fastapi import APIRouter, Request, Query
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from database.db import SessionLocal
from database.models import Client, Activity, SalesOrder, Delivery
from modules.finance_models import (ClientAccount, SalesInvoice, StockLot, StockMovement,
    InvoiceStock, PaymentReceipt, PaymentAllocation, ReturnRequest, ReturnEvidence, CreditNote)
from modules.finance_service import (MANAGERS, OFFICE, PRODUCTS, account_for, locked_client,
    issue_invoice, stock_entry, record_receipt, verify_receipt, request_return,
    approve_return, receive_return, return_issues, open_balance, digest_bill, load_bill, log)
from modules.billing import COMPANIES, CSS, money, decimal, read_bill, preview_html, bill_pdf
from modules.operations import business_today, xlsx
from modules.team import staff_access
from modules.workflows import hidden, page, now, salon_field, clients_select
from modules.duty import require_duty
from modules.roles import FIELD_ROLES

router = APIRouter()
NAV = '<p class="finance-nav"><a href="/billing">New bill</a> · <a href="/billing/invoices">Issued invoices</a> · <a href="/ledger">Business ledger</a> · <a href="/collections/receipts">Collections</a> · <a href="/inventory">Inventory</a> · <a href="/returns">Returns</a> · <a href="/company-policy">Company Policy</a></p>'


def guard(request, *, office=False, csrf=None):
    denied = staff_access(request, csrf)
    if denied is not None:
        return denied
    if request.session.get('role') not in (OFFICE if office else OFFICE | FIELD_ROLES):
        return HTMLResponse('Access Denied', 403)


def result(title, content,request=None):
    nav=NAV
    if request is not None and request.session.get('role') not in OFFICE:
        nav='<p><a href="/collections/receipts">My payment receipts</a> · <a href="/returns">My returns</a> · <a href="/company-policy">Company Policy</a></p>'
    return HTMLResponse(page(title, CSS + '<section class="finance-workspace">' + nav + content + '</section>'), headers={'Cache-Control':'no-store'})


def error(exc, status=400):
    return HTMLResponse(page('Check details', '<p role="alert">' + E(str(exc)) + '</p><p>Use Back to correct the form.</p>'), status_code=status)


def companies(selected='GST'):
    return ''.join(f'<option value="{key}" {"selected" if key==selected else ""}>{E(value["name"])}</option>' for key, value in COMPANIES.items())


def table(headings, rows):
    return '<div class="table"><table><thead><tr>' + ''.join('<th>'+E(h)+'</th>' for h in headings) + '</tr></thead><tbody>' + ''.join('<tr>'+''.join('<td>'+str(c)+'</td>' for c in row)+'</tr>' for row in rows) + ('<tr><td colspan="20">No records yet.</td></tr>' if not rows else '') + '</tbody></table></div>'


def invoice_allowed(db, request, invoice):
    if request.session.get('role') in OFFICE:
        return True
    if request.session.get('role') not in FIELD_ROLES:
        return False
    client = db.get(Client, invoice.client_id)
    if client.assigned_sales_id == request.session['user_id'] or client.created_by == request.session['user_id']:
        return True
    if invoice.order_id:
        order = db.get(SalesOrder, invoice.order_id)
        activity = db.get(Activity, order.activity_id)
        return activity.created_by == request.session['user_id']
    return False


def issue_controls(request, form, data):
    token = token_urlsafe(32)
    request.session['bill_review'] = {'token':token, 'digest':digest_bill(data)}
    fields = ''.join(f'<input type="hidden" name="{E(str(k),quote=True)}" value="{E(str(v),quote=True)}">' for k,v in form.multi_items() if k not in {'output','issue_token','exception_reason','tax_reviewed','confirm_issue'})
    exception = '<label>Management exception reason (only if credit/discount terms require approval)<textarea name="exception_reason" maxlength="2000"></textarea></label>' if request.session.get('role') in MANAGERS else ''
    tax = '<label class="finance-check"><input type="checkbox" name="tax_reviewed" value="yes" required> I reviewed supplier/customer details, HSN and GST rates for these products.</label>' if data['kind']=='GST' else ''
    return f'''<section class="card"><h2>Issue this invoice</h2><p>Issuing assigns the invoice number, records the business balance and deducts actual batch stock. Use Collections to record and verify a payment before treating it as paid.</p><form method="post" action="/billing/issue">{fields}<input type="hidden" name="issue_token" value="{token}">{exception}{tax}<label class="finance-check"><input type="checkbox" name="confirm_issue" value="yes" required> I have checked this bill and want to issue it.</label><button>Issue Invoice</button></form></section>'''


@router.post('/billing/issue')
async def issue(request: Request):
    form = await request.form()
    denied = guard(request, office=True, csrf=str(form.get('csrf','')))
    if denied is not None:
        return denied
    if form.get('confirm_issue') != 'yes':
        return error('Confirm the reviewed invoice before issuing.')
    token = str(form.get('issue_token',''))
    try:
        from modules.finance_service import submission_key
        key = submission_key(request.session['user_id'], token)
        with SessionLocal.begin() as db:
            existing = db.query(SalesInvoice).filter_by(submission=key, created_by=request.session['user_id']).first()
            if existing:
                identity = existing.id
            else:
                data = read_bill(form, db)
                reviewed = request.session.get('bill_review', {})
                if not compare_digest(reviewed.get('token',''),token) or not compare_digest(reviewed.get('digest',''),digest_bill(data)):
                    raise ValueError('This bill changed or its preview expired. Preview the bill again before issuing.')
                invoice = issue_invoice(db, data=data, actor=request.session['user_id'], role=request.session['role'],
                    token=token, exception_reason=str(form.get('exception_reason','')),
                    tax_reviewed=form.get('tax_reviewed')=='yes')
                identity = invoice.id
        request.session.pop('bill_review',None)
        return RedirectResponse(f'/billing/invoices/{identity}',303)
    except PermissionError as exc:
        return error(exc,403)
    except ValueError as exc:
        return error(exc)
    except IntegrityError:
        return error('The invoice/order was submitted already or stock changed. Reload the invoice list.',409)


@router.get('/billing/invoices')
def invoices(request: Request, q: str = Query('',max_length=160)):
    denied = guard(request,office=True)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        query = db.query(SalesInvoice,Client).join(Client,Client.id==SalesInvoice.client_id)
        if q.strip():
            query = query.filter(or_(SalesInvoice.number.ilike('%'+q.strip()+'%'),Client.business_name.ilike('%'+q.strip()+'%')))
        rows = [[f'<a href="/billing/invoices/{i.id}">{E(i.number)}</a>',E(c.business_name),E(COMPANIES[i.company]['name']),i.bill_date,i.due_date,money(i.total),money(open_balance(i)),max(0,(business_today()-i.due_date).days) if open_balance(i)>0 else 0] for i,c in query.order_by(SalesInvoice.id.desc()).limit(500).all()]
    return result('Issued invoices', f'<form method="get"><label>Search invoice / business<input type="search" name="q" value="{E(q,quote=True)}"></label><button>Search</button></form><p><a href="/billing/invoices/export.xlsx">Download invoice register</a></p>' + table(['Invoice','Business','Company','Date','Due','Total','Pending','Overdue days'],rows))


@router.get('/billing/invoices/export.xlsx')
def invoice_export(request: Request):
    denied = guard(request,office=True)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        rows = [[i.number,c.business_name,COMPANIES[i.company]['name'],i.bill_date,i.due_date,i.total,i.paid,i.credited,open_balance(i),max(0,(business_today()-i.due_date).days) if open_balance(i)>0 else 0] for i,c in db.query(SalesInvoice,Client).join(Client,Client.id==SalesInvoice.client_id).order_by(SalesInvoice.bill_date,SalesInvoice.id).all()]
    return xlsx(['Invoice','Business','Company','Invoice date','Due date','Total','Allocated payment/credit','Return credit','Balance','Overdue days'],rows,'invoice_register')


def issued_data(db, invoice):
    data = load_bill(invoice.snapshot)
    data['invoice_number'] = invoice.number
    data['issued'] = True
    data['totals']['received'] = Decimal(invoice.paid)
    data['totals']['balance'] = open_balance(invoice)
    data['return_credit'] = Decimal(invoice.credited)
    data['batches'] = [(a.sku,db.get(StockLot,a.lot_id).batch,a.quantity) for a in db.query(InvoiceStock).filter_by(invoice_id=invoice.id).all()]
    return data


@router.get('/billing/invoices/{identity}')
def invoice_detail(identity: int,request: Request):
    denied = guard(request)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        invoice = db.get(SalesInvoice,identity)
        if not invoice:
            return error('Invoice not found.',404)
        if not invoice_allowed(db,request,invoice):
            return error('Access Denied',403)
        data = issued_data(db,invoice)
        html = preview_html(data)
        batches = table(['Product','Batch','Quantity'],[[E(PRODUCTS.get(s,(s,0))[0]),E(b),n] for s,b,n in data['batches']])
        allocations = table(['Source','Allocated amount'],[[E(a.kind.replace('_',' ').title()),money(a.amount)] for a in db.query(PaymentAllocation).filter_by(invoice_id=identity).order_by(PaymentAllocation.id).all()])
        notes = '<p>Issued records are preserved. Corrections use an approved return/credit note.</p>'
    return result('Invoice '+invoice.number, f'<p><a class="primary" href="/billing/invoices/{identity}/pdf">Download Invoice PDF</a> · <a href="/returns/new?invoice_id={identity}">Request return</a> · <a href="/ledger/{invoice.client_id}">Business ledger</a></p>'+html+'<h2>Batch traceability</h2>'+batches+'<h2>Payment allocations</h2>'+allocations+notes,request=request)


@router.get('/billing/invoices/{identity}/pdf')
def invoice_pdf(identity: int,request: Request):
    denied = guard(request)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        invoice = db.get(SalesInvoice,identity)
        if not invoice:
            return error('Invoice not found.',404)
        if not invoice_allowed(db,request,invoice):
            return error('Access Denied',403)
        content = bill_pdf(issued_data(db,invoice))
        filename = invoice.number.replace('/','-')
    return Response(content,media_type='application/pdf',headers={'Content-Disposition':f'attachment; filename="{filename}.pdf"','Cache-Control':'no-store'})


@router.get('/ledger')
def ledger_list(request: Request,q: str = Query('',max_length=160)):
    denied = guard(request,office=True)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        query = db.query(Client)
        if q.strip():
            query = query.filter(or_(Client.business_name.ilike('%'+q.strip()+'%'),Client.phone.ilike('%'+q.strip()+'%')))
        rows = [[f'<a href="/ledger/{c.id}">{E(c.business_name)}</a>',E(c.phone or ''),E(c.area or ''),money(c.outstanding_amount or 0)] for c in query.order_by(Client.business_name).limit(300).all()]
    return result('Business ledger',f'<form method="get"><label>Search business / phone<input name="q" value="{E(q,quote=True)}"></label><button>Search</button></form>'+table(['Business','Phone','Area','Net pending / credit (-)'],rows))


@router.get('/ledger/{client_id}')
def client_ledger(client_id: int,request: Request):
    denied = guard(request,office=True)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        client = db.get(Client,client_id)
        if not client:
            return error('Business not found.',404)
        account = db.get(ClientAccount,client_id)
        opening = account.opening_remaining if account else Decimal(client.outstanding_amount or 0)
        opening_company = account.opening_company if account else None
        heading = f'<p><strong>{E(client.business_name)}</strong> · Net pending: ₹{money(client.outstanding_amount or 0)} (negative means credit).</p><p>Earlier balance without imported bill detail: ₹{money(opening)}. This is kept separately; invoice dates and payment receipts have not been invented.</p>'
        invoices = [[f'<a href="/billing/invoices/{i.id}">{E(i.number)}</a>',E(COMPANIES[i.company]['name']),i.bill_date,i.due_date,money(i.total),money(i.paid),money(i.credited),money(open_balance(i)),max(0,(business_today()-i.due_date).days) if open_balance(i)>0 else 0] for i in db.query(SalesInvoice).filter_by(client_id=client_id).order_by(SalesInvoice.bill_date,SalesInvoice.id).all()]
        payments = [[r.number or f'Pending #{r.id}',E(COMPANIES[r.company]['name']),r.paid_on,money(r.amount),E(r.mode),E(r.status),money(r.unapplied)] for r in db.query(PaymentReceipt).filter_by(client_id=client_id).order_by(PaymentReceipt.id.desc()).all()]
        terms = ''
        if request.session.get('role') in MANAGERS:
            limit = str(account.credit_limit) if account and account.credit_limit is not None else ''
            days = account.credit_days if account else 30
            terms = f'''<details><summary>Approved credit terms / opening-balance company</summary><form method="post" action="/ledger/{client_id}/terms">{hidden(request)}<label>Approved credit limit (blank = advance payment only)<input name="credit_limit" type="number" step="0.01" min="0" value="{limit}"></label><label>Credit days<input name="credit_days" type="number" min="0" max="365" value="{days}" required></label><label>Company for the existing opening balance<select name="opening_company"><option value="">No opening balance to assign</option>{companies(opening_company or '')}</select></label><label>Management reason<textarea name="reason" minlength="10" maxlength="2000" required></textarea></label><button>Save approved terms</button></form></details>'''
    return result('Business ledger',heading+f'<p><a href="/collections/receipts/new?client_id={client_id}">Record payment</a> · <a href="/ledger/{client_id}/export.xlsx">Download ledger Excel</a></p>'+terms+'<h2>Invoices</h2>'+table(['Invoice','Company','Date','Due','Total','Payments / allocations','Return credit','Pending','Overdue days'],invoices)+'<h2>Payment receipts</h2>'+table(['Receipt','Company','Paid on','Amount','Mode','Status','Unapplied advance'],payments))


@router.post('/ledger/{client_id}/terms')
async def terms(client_id: int,request: Request):
    form = await request.form()
    denied = guard(request,office=True,csrf=str(form.get('csrf','')))
    if denied is not None:
        return denied
    if request.session.get('role') not in MANAGERS:
        return error('Only Management can approve credit terms.',403)
    try:
        reason = str(form.get('reason','')).strip()
        days = int(str(form.get('credit_days','30')))
        raw_limit = str(form.get('credit_limit','')).strip()
        limit = decimal(raw_limit) if raw_limit else None
        company = str(form.get('opening_company','')) or None
        if not 0 <= days <= 365 or not 10 <= len(reason) <= 2000 or company not in {None,*COMPANIES}:
            raise ValueError('Enter valid credit days, company and a reason of 10–2000 characters.')
        with SessionLocal.begin() as db:
            client = locked_client(db,client_id)
            account = account_for(db,client)
            if account.opening_balance != 0 and not company:
                raise ValueError('Choose which company owns the existing opening balance.')
            used_opening = db.query(PaymentAllocation.id).filter(PaymentAllocation.client_id==client_id,
                (PaymentAllocation.invoice_id.is_(None)) | (PaymentAllocation.kind=='OPENING_CREDIT')).first()
            if account.opening_company and company!=account.opening_company and used_opening:
                raise ValueError('Opening-balance company cannot change after allocations. Contact accounts for reconciliation.')
            account.opening_company, account.credit_limit, account.credit_days, account.updated_by = company,limit,days,request.session['user_id']
            log(db,request.session['user_id'],'ClientAccount',client_id,'CREDIT_TERMS_APPROVED',{'limit':str(limit),'days':days,'opening_company':company,'reason':reason})
        return RedirectResponse(f'/ledger/{client_id}',303)
    except (ValueError,ArithmeticError) as exc:
        return error(exc)


@router.get('/ledger/{client_id}/export.xlsx')
def ledger_export(client_id: int,request: Request):
    denied = guard(request,office=True)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        client = db.get(Client,client_id)
        if not client:
            return error('Business not found.',404)
        account = db.get(ClientAccount,client_id)
        rows = [['Opening balance (bill detail unavailable)','',account.opening_remaining if account else client.outstanding_amount or 0,'','','','','']]
        rows += [[i.number,i.bill_date,i.total,i.paid,i.credited,open_balance(i),i.due_date,max(0,(business_today()-i.due_date).days) if open_balance(i)>0 else 0] for i in db.query(SalesInvoice).filter_by(client_id=client_id).order_by(SalesInvoice.bill_date,SalesInvoice.id).all()]
    return xlsx(['Document','Date','Amount / opening pending','Payment allocations','Credit notes','Invoice pending','Due date','Overdue days'],rows,'business_ledger')


def client_allowed(db,request,client):
    uid = request.session['user_id']
    return request.session.get('role') in OFFICE or client.created_by==uid or client.assigned_sales_id==uid or db.query(Activity.id).filter(
        Activity.client_id==client.id, or_(Activity.created_by==uid,Activity.assigned_user_id==uid)).first() is not None


@router.get('/collections/receipts')
def receipts(request: Request):
    denied = guard(request)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        query = db.query(PaymentReceipt,Client).join(Client,Client.id==PaymentReceipt.client_id)
        if request.session.get('role') not in OFFICE:
            query = query.filter(PaymentReceipt.created_by==request.session['user_id'])
        rows=[]
        for receipt,client in query.order_by(PaymentReceipt.id.desc()).limit(400).all():
            action=''
            if receipt.status=='PENDING' and request.session.get('role') in OFFICE:
                action=f'''<form method="post" action="/collections/receipts/{receipt.id}/review">{hidden(request)}<label>Accounts decision<select name="decision"><option value="VERIFY">Verify received payment</option><option value="REJECT">Reject entry</option></select></label><label>Verification reason<input name="reason" minlength="5" maxlength="2000" required></label><label class="finance-check"><input type="checkbox" name="confirmed" value="yes" required> Checked bank receipt / actual cash handover</label><button>Save verification</button></form>'''
            label=(f'<a href="/collections/receipts/{receipt.id}/pdf">{E(receipt.number)}</a>' if receipt.number else f'Pending #{receipt.id}')
            rows.append([label,E(client.business_name),E(COMPANIES[receipt.company]['name']),receipt.paid_on,money(receipt.amount),E(receipt.mode),E(receipt.reference or '—'),E(receipt.status),money(receipt.unapplied),action])
    return result('Payment receipts','<p><a class="primary" href="/collections/receipts/new">Record Payment</a></p><p>Entries remain pending until Office verifies actual receipt. Verified payments are allocated to the earlier opening balance, then oldest pending invoices for the same company. Excess stays as an advance.</p>'+table(['Receipt','Business','Company','Paid on','Amount','Mode','Reference','Status','Advance left','Review'],rows),request=request)


@router.get('/collections/receipts/new')
def receipt_form(request: Request,client_id: int=0):
    denied=guard(request)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        clients=[c for c in db.query(Client).order_by(Client.business_name).all() if client_allowed(db,request,c)]
        options='<option value="">Select registered business</option>'+''.join(f'<option value="{c.id}" {"selected" if c.id==client_id else ""}>{E(c.business_name)} · {E(c.phone or "")}</option>' for c in clients)
    form=f'''<form method="post" action="/collections/receipts">{hidden(request)}<input type="hidden" name="submission" value="{token_urlsafe(24)}">{salon_field(options,'/collections/receipts/new')}<label>Receiving company<select name="company">{companies()}</select></label><label>Amount received<input name="amount" type="number" min="0.01" step="0.01" required></label><label>Payment date<input name="paid_on" type="date" max="{business_today()}" value="{business_today()}" required></label><label>Payment mode<select name="mode"><option>UPI</option><option>Bank Transfer</option><option>Cash</option><option>Cheque</option></select></label><label>Bank / UPI / cheque reference (required except Cash)<input name="reference" maxlength="160"></label><label>Payment / handover notes<textarea name="notes" minlength="5" maxlength="2000" required></textarea></label><button>Record for Accounts Verification</button></form>'''
    return result('Record Payment',form,request=request)


@router.post('/collections/receipts')
async def receipt_create(request: Request):
    form=await request.form()
    denied=guard(request,csrf=str(form.get('csrf','')))
    if denied is not None:
        return denied
    try:
        with SessionLocal.begin() as db:
            denied=require_duty(db,request,office_work=True)
            if denied is not None:
                return denied
            client=db.get(Client,int(str(form.get('client_id','0'))))
            if not client or not client_allowed(db,request,client):
                return error('Business not found or outside your assigned activity.',403)
            record_receipt(db,client_id=client.id,company=str(form.get('company','')),
                value=str(form.get('amount','')),mode=str(form.get('mode','')),reference=str(form.get('reference','')),
                paid_on=date.fromisoformat(str(form.get('paid_on',''))),notes=str(form.get('notes','')),
                token=str(form.get('submission','')),actor=request.session['user_id'])
        return RedirectResponse('/collections/receipts',303)
    except (ValueError,ArithmeticError) as exc:
        return error(exc)
    except IntegrityError:
        return error('This payment/reference was recorded already. Check the receipt list.',409)


@router.post('/collections/receipts/{identity}/review')
async def receipt_review(identity: int,request: Request):
    form=await request.form()
    denied=guard(request,office=True,csrf=str(form.get('csrf','')))
    if denied is not None:
        return denied
    if form.get('confirmed')!='yes':
        return error('Confirm the actual bank receipt or cash handover.')
    try:
        with SessionLocal.begin() as db:
            verify_receipt(db,identity=identity,decision=str(form.get('decision','')),
                reason=str(form.get('reason','')),actor=request.session['user_id'],role=request.session['role'])
        return RedirectResponse('/collections/receipts',303)
    except PermissionError as exc:
        return error(exc,403)
    except ValueError as exc:
        return error(exc)


@router.get('/inventory')
def inventory(request: Request,company: str='GST',q: str=Query('',max_length=160)):
    denied=guard(request,office=True)
    if denied is not None:
        return denied
    if company not in COMPANIES:
        return error('Choose a company.')
    with SessionLocal() as db:
        lots=db.query(StockLot).filter_by(company=company).order_by(StockLot.sku,StockLot.expiry.asc().nullslast(),StockLot.id).all()
        rows=[]
        for lot in lots:
            name=PRODUCTS.get(lot.sku,(lot.sku,0))[0]
            if q.strip() and q.strip().casefold() not in f'{name} {lot.sku} {lot.batch}'.casefold():
                continue
            expired=lot.expiry is not None and lot.expiry<business_today()
            rows.append([E(lot.sku),E(name),E(lot.batch or 'Not provided'),lot.expiry or 'Not provided',lot.quantity,lot.quarantine,'Expired — not saleable' if expired else ('Check actual expiry label' if not lot.expiry else 'Available')])
        movements=[[m.created_at,E(PRODUCTS.get(l.sku,(l.sku,0))[0]),E(l.batch or 'Not provided'),m.quantity,m.quarantine,E(m.kind),E(m.reference),E(m.reason)] for m,l in db.query(StockMovement,StockLot).join(StockLot,StockLot.id==StockMovement.lot_id).filter(StockLot.company==company).order_by(StockMovement.id.desc()).limit(100).all()]
    form=f'''<details><summary>Add actual stock / audited adjustment</summary><form method="post" action="/inventory/entries">{hidden(request)}<input type="hidden" name="submission" value="{token_urlsafe(24)}"><label>Company<select name="company">{companies(company)}</select></label><label>Product<select name="sku">{''.join(f'<option value="{s}">{E(n)}</option>' for s,(n,_) in PRODUCTS.items())}</select></label><label>Batch number (optional)<input name="batch" maxlength="80"></label><label>Expiry date (optional; enter from label)<input type="date" name="expiry"></label><label>Whole units (+ stock received, − Management adjustment)<input type="number" name="quantity" min="-1000000" max="1000000" step="1" required></label><label>Source / purchase / opening reference<input name="reference" maxlength="160" required></label><label>Reason / stock-count notes<textarea name="reason" minlength="5" maxlength="2000" required></textarea></label><button>Save Stock Entry</button></form></details>'''
    search=f'<form method="get"><label>Company<select name="company">{companies(company)}</select></label><label>Search product / batch<input name="q" value="{E(q,quote=True)}"></label><button>Apply</button></form>'
    return result('Inventory',search+'<p>Batch number is optional. Stock is kept separately for each billing company; invoices consume unexpired stock in expiry order. No opening quantities have been assumed.</p><p><a href="/inventory/export.xlsx?company='+company+'">Download stock Excel</a></p>'+form+table(['SKU','Product','Batch (optional)','Expiry','On hand','Quarantine','Status'],rows)+'<h2>Latest stock movements</h2>'+table(['Recorded at (UTC)','Product','Batch','Stock change','Quarantine change','Type','Reference','Reason'],movements))


@router.post('/inventory/entries')
async def inventory_entry(request: Request):
    form=await request.form()
    denied=guard(request,office=True,csrf=str(form.get('csrf','')))
    if denied is not None:
        return denied
    try:
        raw_expiry=str(form.get('expiry','')).strip()
        company=str(form.get('company',''))
        with SessionLocal.begin() as db:
            stock_entry(db,company=company,sku=str(form.get('sku','')),batch=str(form.get('batch','')),
                expiry=date.fromisoformat(raw_expiry) if raw_expiry else None,delta=int(str(form.get('quantity','0'))),
                reference=str(form.get('reference','')),reason=str(form.get('reason','')),
                token=str(form.get('submission','')),actor=request.session['user_id'],role=request.session['role'])
        return RedirectResponse('/inventory?company='+company,303)
    except PermissionError as exc:
        return error(exc,403)
    except ValueError as exc:
        return error(exc)
    except IntegrityError:
        return error('Stock entry was recorded already or stock changed. Reload Inventory.',409)


@router.get('/inventory/export.xlsx')
def stock_export(request: Request,company: str='GST'):
    denied=guard(request,office=True)
    if denied is not None:
        return denied
    if company not in COMPANIES:
        return error('Choose a company.')
    with SessionLocal() as db:
        rows=[[COMPANIES[l.company]['name'],l.sku,PRODUCTS.get(l.sku,(l.sku,0))[0],l.batch,l.expiry,l.quantity,l.quarantine] for l in db.query(StockLot).filter_by(company=company).order_by(StockLot.sku,StockLot.id).all()]
    return xlsx(['Company','SKU','Product','Optional batch','Expiry','Stock','Quarantine'],rows,'inventory')


@router.get('/returns')
def returns(request: Request):
    denied=guard(request)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        query=db.query(ReturnRequest,SalesInvoice).join(SalesInvoice,SalesInvoice.id==ReturnRequest.invoice_id)
        if request.session.get('role') not in OFFICE:
            query=query.filter(ReturnRequest.created_by==request.session['user_id'])
        rows=[]
        for record,invoice in query.order_by(ReturnRequest.id.desc()).limit(300).all():
            allocation=db.get(InvoiceStock,record.allocation_id)
            lot=db.get(StockLot,allocation.lot_id)
            proofs=db.query(ReturnEvidence).filter_by(return_id=record.id).all()
            evidence=' · '.join(f'<a href="/returns/{record.id}/evidence/{p.id}">Photo {n+1}</a>' for n,p in enumerate(proofs))
            if record.status=='PENDING' and len(proofs)<3:
                evidence+=f'<form method="post" enctype="multipart/form-data" action="/returns/{record.id}/evidence">{hidden(request)}<label>Product photo<input type="file" name="photo" accept="image/jpeg,image/png,image/webp" required></label><button>Attach photo</button><small>Up to 3 photos; 5 MB each.</small></form>'
            action=''
            if record.status=='PENDING' and request.session.get('role') in MANAGERS:
                issues=return_issues(record,invoice)
                action=('<p>'+E('; '.join(issues))+'</p>' if issues else '')+f'''<form method="post" action="/returns/{record.id}/review">{hidden(request)}<label>Decision<select name="decision"><option value="APPROVE">Approve return and credit after physical receipt</option><option value="REJECT">Reject return</option></select></label><label>Management reason / any policy exception<textarea name="reason" minlength="10" maxlength="2000" required></textarea></label><button>Save Management Decision</button></form>'''
            if record.status=='APPROVED' and request.session.get('role') in OFFICE:
                action=f'''<form method="post" action="/returns/{record.id}/receive">{hidden(request)}<label>Inspection and physical receipt notes<textarea name="reason" minlength="10" maxlength="2000" required></textarea></label><label class="finance-check"><input type="checkbox" name="restock" value="yes"> Sealed, inspected and resalable: restore saleable stock (otherwise quarantine)</label><label class="finance-check"><input type="checkbox" name="confirmed" value="yes" required> These units were physically received and inspected.</label><button>Confirm Receipt &amp; Issue Approved Credit</button></form>'''
            credit=db.query(CreditNote).filter_by(return_id=record.id).first()
            if credit:
                action=f'<a href="/credit-notes/{credit.id}">{E(credit.number)}</a> · ₹{money(credit.amount)}'
            rows.append([record.id,f'<a href="/billing/invoices/{invoice.id}">{E(invoice.number)}</a>',E(PRODUCTS.get(allocation.sku,(allocation.sku,0))[0]),E(lot.batch or 'Not provided'),record.quantity,E(record.kind),E(record.reason),E(record.status),evidence,action])
    return result('Returns & Credit Notes','<p>Open the original issued invoice to request a return. Batch number is optional; the original stock allocation is retained. Approval alone does not create stock or credit. Physical receipt and inspection are recorded separately.</p>'+table(['Return','Invoice','Product','Batch (optional)','Qty','Type','Reason','Status','Evidence','Action / credit'],rows),request=request)


@router.get('/returns/new')
def return_form(request: Request,invoice_id: int):
    denied=guard(request)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        invoice=db.get(SalesInvoice,invoice_id)
        if not invoice:
            return error('Invoice not found.',404)
        if not invoice_allowed(db,request,invoice):
            return error('Access Denied',403)
        options=''
        for allocation in db.query(InvoiceStock).filter_by(invoice_id=invoice_id).all():
            lot=db.get(StockLot,allocation.lot_id)
            label=f'{PRODUCTS.get(allocation.sku,(allocation.sku,0))[0]} · Batch: {lot.batch or "not provided"} · Sold: {allocation.quantity} · Returned: {allocation.returned}'
            options+=f'<option value="{allocation.id}">{E(label)}</option>'
        number=invoice.number
    form=f'''<p>Original invoice: <strong>{E(number)}</strong></p><form method="post" action="/returns">{hidden(request)}<input type="hidden" name="submission" value="{token_urlsafe(24)}"><input type="hidden" name="invoice_id" value="{invoice_id}"><label>Original product / stock entry<select name="allocation_id">{options}</select></label><label>Units to return<input type="number" name="quantity" min="1" max="10000" step="1" required></label><label>Return type<select name="kind"><option value="DAMAGE">Transit damage / leakage</option><option value="WRONG">Wrong delivery</option><option value="COMMERCIAL">Commercial return</option><option value="DEFECT">Manufacturing / safety concern</option></select></label><label class="finance-check"><input type="checkbox" name="sealed" value="yes"> Original sealed packaging</label><label>Reason and details<textarea name="reason" minlength="10" maxlength="2000" required></textarea></label><p>Save the request, then attach product photos. Batch number is optional.</p><button>Request Management Review</button></form>'''
    return result('Request Return',form,request=request)


@router.post('/returns')
async def return_create(request: Request):
    form=await request.form()
    denied=guard(request,csrf=str(form.get('csrf','')))
    if denied is not None:
        return denied
    try:
        with SessionLocal.begin() as db:
            invoice=db.get(SalesInvoice,int(str(form.get('invoice_id','0'))))
            if not invoice or not invoice_allowed(db,request,invoice):
                return error('Access Denied',403)
            request_return(db,invoice_id=invoice.id,allocation_id=int(str(form.get('allocation_id','0'))),
                quantity=int(str(form.get('quantity','0'))),kind=str(form.get('kind','')),
                sealed=form.get('sealed')=='yes',reason=str(form.get('reason','')),token=str(form.get('submission','')),
                actor=request.session['user_id'])
        return RedirectResponse('/returns',303)
    except ValueError as exc:
        return error(exc)
    except IntegrityError:
        return error('This return request was already recorded. Reload Returns.',409)


@router.post('/returns/{identity}/evidence')
async def return_evidence(identity: int,request: Request):
    from PIL import Image, UnidentifiedImageError
    from starlette.datastructures import UploadFile
    form=await request.form()
    denied=guard(request,csrf=str(form.get('csrf','')))
    if denied is not None:
        return denied
    upload=form.get('photo')
    if not isinstance(upload,UploadFile):
        return error('Choose a product photo.')
    try:
        original=await upload.read(5*1024*1024+1)
    finally:
        await upload.close()
    if not original or len(original)>5*1024*1024:
        return error('Each photo must be 5 MB or smaller.')
    try:
        with Image.open(BytesIO(original)) as photo:
            if photo.format not in {'JPEG','PNG','WEBP'} or photo.width*photo.height>20000000:
                raise ValueError('Use JPEG, PNG or WebP up to 20 megapixels.')
            media={'JPEG':'image/jpeg','PNG':'image/png','WEBP':'image/webp'}[photo.format]
            photo.verify()
        with SessionLocal.begin() as db:
            record=db.query(ReturnRequest).filter_by(id=identity).with_for_update().first()
            if not record or record.status!='PENDING':
                raise ValueError('Photos can be added to a pending return only.')
            if request.session.get('role') not in OFFICE and record.created_by!=request.session['user_id']:
                return error('Access Denied',403)
            if db.query(ReturnEvidence.id).filter_by(return_id=identity).count()>=3:
                raise ValueError('This return already has three photos.')
            db.add(ReturnEvidence(return_id=identity,media_type=media,original=original,created_by=request.session['user_id'],created_at=now()))
        return RedirectResponse('/returns',303)
    except (ValueError,UnidentifiedImageError,OSError,Image.DecompressionBombError) as exc:
        return error('Photo could not be accepted: '+str(exc))


@router.get('/returns/{identity}/evidence/{photo_id}')
def evidence_image(identity: int,photo_id: int,request: Request):
    denied=guard(request)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        record=db.get(ReturnRequest,identity)
        proof=db.query(ReturnEvidence).filter_by(id=photo_id,return_id=identity).first()
        if not record or not proof:
            return error('Photo not found.',404)
        if request.session.get('role') not in OFFICE and record.created_by!=request.session['user_id']:
            return error('Access Denied',403)
        return Response(proof.original,media_type=proof.media_type,headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})


@router.post('/returns/{identity}/review')
async def return_review(identity: int,request: Request):
    form=await request.form()
    denied=guard(request,office=True,csrf=str(form.get('csrf','')))
    if denied is not None:
        return denied
    try:
        with SessionLocal.begin() as db:
            approve_return(db,identity=identity,decision=str(form.get('decision','')),reason=str(form.get('reason','')),
                actor=request.session['user_id'],role=request.session['role'])
        return RedirectResponse('/returns',303)
    except PermissionError as exc:
        return error(exc,403)
    except ValueError as exc:
        return error(exc)


@router.post('/returns/{identity}/receive')
async def return_receive(identity: int,request: Request):
    form=await request.form()
    denied=guard(request,office=True,csrf=str(form.get('csrf','')))
    if denied is not None:
        return denied
    if form.get('confirmed')!='yes':
        return error('Confirm actual physical receipt and inspection first.')
    try:
        with SessionLocal.begin() as db:
            credit=receive_return(db,identity=identity,restock=form.get('restock')=='yes',reason=str(form.get('reason','')),
                actor=request.session['user_id'],role=request.session['role'])
            cid=credit.id
        return RedirectResponse(f'/credit-notes/{cid}',303)
    except PermissionError as exc:
        return error(exc,403)
    except ValueError as exc:
        return error(exc)
    except IntegrityError:
        return error('This return was already received/credited. Reload Returns.',409)


def credit_data(credit):
    from decimal import ROUND_HALF_UP
    saved=json.loads(credit.snapshot)
    data=load_bill(json.dumps(saved['data']))
    original=next(row for row in data['lines'] if row['sku']==saved['sku'])
    amount=Decimal(credit.amount)
    net=Decimal(saved['net_amount']);gross=Decimal(saved['gross'])
    values={k:Decimal(saved[k]) for k in ('taxable','cgst','sgst','igst')}
    data['lines']=[dict(original,quantity=saved['quantity'],net=net,gross=gross,discount_amount=gross-net,**values)]
    data['totals']={'gross':gross,'discount_amount':gross-net,'net':net,'total':amount,'round_off':Decimal(saved['round_off']),**values,'received':Decimal(0),'balance':amount}
    data.update(issued=True,document_type='CREDIT NOTE',invoice_number=credit.number,bill_date=saved['date'],due_date=saved['date'],
        original_invoice=saved['invoice_number'],original_invoice_date=saved['invoice_date'],notes='Return credit: '+saved['reason'],
        batches=[(saved['sku'],saved['batch'],saved['quantity'])])
    return data


@router.get('/credit-notes/{identity}')
def credit_detail(identity: int,request: Request):
    denied=guard(request)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        credit=db.get(CreditNote,identity)
        if not credit:
            return error('Credit note not found.',404)
        invoice=db.get(SalesInvoice,credit.invoice_id)
        if not invoice_allowed(db,request,invoice) and db.get(ReturnRequest,credit.return_id).created_by!=request.session['user_id']:
            return error('Access Denied',403)
        content=preview_html(credit_data(credit))
    return result('Credit Note',f'<p><a class="primary" href="/credit-notes/{identity}/pdf">Download Credit Note PDF</a></p>'+content,request=request)


@router.get('/credit-notes/{identity}/pdf')
def credit_pdf(identity: int,request: Request):
    denied=guard(request)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        credit=db.get(CreditNote,identity)
        if not credit:
            return error('Credit note not found.',404)
        invoice=db.get(SalesInvoice,credit.invoice_id)
        if not invoice_allowed(db,request,invoice) and db.get(ReturnRequest,credit.return_id).created_by!=request.session['user_id']:
            return error('Access Denied',403)
        data=bill_pdf(credit_data(credit))
        filename=credit.number.replace('/','-')
    return Response(data,media_type='application/pdf',headers={'Content-Disposition':f'attachment; filename="{filename}.pdf"','Cache-Control':'no-store'})


@router.get('/collections/receipts/{identity}/pdf')
def receipt_pdf(identity: int,request: Request):
    from modules.pdf_reports import pdf_response
    denied=guard(request)
    if denied is not None:
        return denied
    with SessionLocal() as db:
        receipt=db.get(PaymentReceipt,identity)
        if not receipt:
            return error('Receipt not found.',404)
        if request.session.get('role') not in OFFICE and receipt.created_by!=request.session['user_id']:
            return error('Access Denied',403)
        if receipt.status!='VERIFIED':
            return error('An official receipt is available after Accounts verifies the actual payment.',409)
        client=db.get(Client,receipt.client_id)
        rows=[]
        for a in db.query(PaymentAllocation).filter_by(receipt_id=identity).all():
            invoice=db.get(SalesInvoice,a.invoice_id) if a.invoice_id else None
            rows.append([invoice.number if invoice else 'Earlier opening balance (bill detail unavailable)',a.amount])
        if receipt.unapplied:
            rows.append(['Unapplied advance',receipt.unapplied])
        note=f'{COMPANIES[receipt.company]["name"]} | {client.business_name} | Received INR {money(receipt.amount)} on {receipt.paid_on} | {receipt.mode} | Reference: {receipt.reference or "Cash"} | Accounts verified. Authorised signatory: ____________________'
        return pdf_response('Payment Receipt '+receipt.number,['Allocation','Amount (INR)'],rows,receipt.number.replace('/','-')+'.pdf',note)


def fulfilment_controls(db,request,order):
    invoice=db.query(SalesInvoice).filter_by(order_id=order.id).first()
    delivery=db.query(Delivery).filter_by(order_id=order.id).order_by(Delivery.id.desc()).first()
    content=''
    if invoice:
        content+=f'<p><a href="/billing/invoices/{invoice.id}">Invoice {E(invoice.number)}</a></p>'
    elif request.session.get('role') in OFFICE and order.status=='PLACED':
        content+=f'<p><a href="/billing/new?kind=GST&amp;order_id={order.id}">Generate Shivam Export bill</a> · <a href="/billing/new?kind=NON_GST&amp;order_id={order.id}">Generate Shivam Cosmetics bill</a></p>'
    if delivery:
        content+=f'<p>Dispatch: {E(delivery.provider_name or delivery.mode or "")} · Tracking: {E(delivery.tracking_reference or "—")} · {E(delivery.status)}'+(f' · Received by {E(delivery.received_by)}' if delivery.received_by else '')+'</p>'
    if request.session.get('role') in OFFICE and order.status in {'INVOICED','DISPATCHED','PLACED'}:
        if order.status=='PLACED':
            fields='<input type="hidden" name="action" value="CANCEL"><label>Cancellation reason<textarea name="notes" minlength="10" maxlength="2000" required></textarea></label><button>Cancel Unbilled Order</button>'
        elif order.status=='INVOICED':
            fields='<input type="hidden" name="action" value="DISPATCH"><label>Delivery mode<select name="mode"><option>Courier</option><option>Transport</option><option>Hand delivery</option></select></label><label>Provider / delivery person<input name="provider" maxlength="150" required></label><label>Tracking / dispatch reference<input name="tracking" maxlength="100" required></label><label>Dispatch notes<textarea name="notes" minlength="10" maxlength="2000" required></textarea></label><button>Confirm Actual Dispatch</button>'
        else:
            fields='<input type="hidden" name="action" value="DELIVER"><label>Actual receiver name<input name="receiver" maxlength="150" required></label><label>Delivery confirmation notes<textarea name="notes" minlength="10" maxlength="2000" required></textarea></label><button>Confirm Actual Delivery</button>'
        content+=f'<details><summary>Order fulfilment</summary><form method="post" action="/orders/{order.id}/fulfilment">{hidden(request)}{fields}</form></details>'
    return content


@router.post('/orders/{identity}/fulfilment')
async def fulfil_order(identity: int,request: Request):
    form=await request.form()
    denied=guard(request,office=True,csrf=str(form.get('csrf','')))
    if denied is not None:
        return denied
    try:
        action=str(form.get('action',''))
        notes=str(form.get('notes','')).strip()
        if not 10<=len(notes)<=2000:
            raise ValueError('Record dispatch, delivery or cancellation notes of 10–2000 characters.')
        with SessionLocal.begin() as db:
            order=db.query(SalesOrder).filter_by(id=identity).with_for_update().first()
            if not order:
                raise ValueError('Order not found.')
            invoice=db.query(SalesInvoice).filter_by(order_id=identity).first()
            if action=='CANCEL' and order.status=='PLACED' and not invoice:
                order.status='CANCELLED'
                activity=db.get(Activity,order.activity_id)
                activity.status='CANCELLED';activity.completed_at=now()
            elif action=='DISPATCH' and order.status=='INVOICED' and invoice and not invoice.credited:
                provider=str(form.get('provider','')).strip();tracking=str(form.get('tracking','')).strip();mode=str(form.get('mode',''))
                if not 1<=len(provider)<=150 or not 1<=len(tracking)<=100 or mode not in {'Courier','Transport','Hand delivery'}:
                    raise ValueError('Record the actual delivery mode, provider and dispatch reference.')
                db.add(Delivery(order_id=identity,mode=mode,provider_name=provider,tracking_reference=tracking,
                    status='DISPATCHED',dispatched_at=now(),notes=notes))
                order.status='DISPATCHED'
            elif action=='DELIVER' and order.status=='DISPATCHED':
                delivery=db.query(Delivery).filter_by(order_id=identity,status='DISPATCHED').with_for_update().one()
                receiver=str(form.get('receiver','')).strip()
                if not 1<=len(receiver)<=150:
                    raise ValueError('Enter the actual receiver name.')
                delivery.status='DELIVERED';delivery.delivered_at=now();delivery.received_by=receiver
                delivery.notes=(delivery.notes or '')+'\nDelivery: '+notes
                order.status='DELIVERED'
                activity=db.get(Activity,order.activity_id);activity.status='COMPLETED';activity.completed_at=now()
            else:
                raise ValueError('This order is already updated or is not ready for that action. Billed corrections require a return/credit note.')
            log(db,request.session['user_id'],'SalesOrder',identity,'FULFILMENT_'+action,{'notes':notes,'status':order.status})
        return RedirectResponse(f'/orders/{identity}',303)
    except ValueError as exc:
        return error(exc)
