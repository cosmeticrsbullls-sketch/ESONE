"""Transactional finance operations. Caller owns the transaction; errors roll it back."""
import hashlib
import json
import re
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from database.models import User, Client, Activity, AuditLog, SalesOrder, CollectionActivity
from modules.finance_models import (FinanceCounter, ClientAccount, SalesInvoice, StockLot,
    StockMovement, InvoiceStock, PaymentReceipt, PaymentAllocation, ReturnRequest, CreditNote)
from modules.billing import COMPANIES, PENNY, decimal
from modules.catalog import CATALOG
from modules.operations import business_today
from modules.workflows import now

MANAGERS = {'SUPER_ADMIN', 'MANAGEMENT'}
OFFICE = MANAGERS | {'OFFICE'}
PRODUCTS = {sku: (name, Decimal(mrp)) for sku, name, mrp in CATALOG}


def dump(value):
    return json.dumps(value, default=str, ensure_ascii=False, sort_keys=True)


def load_bill(snapshot):
    data = json.loads(snapshot)
    for row in data['lines']:
        for key in ('mrp', 'rate', 'discount', 'gst', 'gross', 'discount_amount', 'net', 'taxable', 'cgst', 'sgst', 'igst'):
            row[key] = Decimal(str(row.get(key, 0)))
    data['totals'] = {key: Decimal(str(value)) for key, value in data['totals'].items()}
    data['existing_outstanding'] = Decimal(str(data.get('existing_outstanding', 0)))
    return data


def digest_bill(data):
    copy = dict(data)
    copy.pop('existing_outstanding', None)
    return hashlib.sha256(dump(copy).encode()).hexdigest()


def submission_key(user_id, token):
    if not isinstance(token, str) or not 16 <= len(token) <= 100:
        raise ValueError('Reload the form before submitting.')
    return hashlib.sha256(f'{user_id}:{token}'.encode()).hexdigest()


def log(db, actor, kind, identity, action, detail):
    db.add(AuditLog(user_id=actor, entity_type=kind, entity_id=identity,
                    action=action, new_value=dump(detail)))


def locked_client(db, identity):
    client = db.query(Client).filter_by(id=identity).with_for_update().first()
    if not client:
        raise ValueError('Business not found.')
    return client


def change_balance(client, delta):
    value = Decimal(client.outstanding_amount or 0) + Decimal(delta)
    if not value.is_finite() or abs(value) > Decimal('9999999999.99'):
        raise ValueError('The business balance exceeds the supported amount. Ask Accounts to reconcile it first.')
    client.outstanding_amount = value


def account_for(db, client):
    account = db.get(ClientAccount, client.id)
    if account is None:
        opening = Decimal(client.outstanding_amount or 0)
        account = ClientAccount(client_id=client.id, opening_balance=opening,
            opening_remaining=max(opening, Decimal(0)), opening_credit_remaining=max(-opening, Decimal(0)),
            credit_days=30, created_at=now())
        db.add(account)
        db.flush()
    return account


def next_number(db, company, kind, day):
    year = day.year if day.month >= 4 else day.year - 1
    key = f'{company}:{kind}:{year}'
    counter = db.query(FinanceCounter).filter_by(key=key).with_for_update().first()
    if counter is None:
        try:
            with db.begin_nested():
                db.add(FinanceCounter(key=key, value=0))
                db.flush()
        except IntegrityError:
            pass
        counter = db.query(FinanceCounter).filter_by(key=key).with_for_update().one()
    if counter.value >= 999999:
        raise ValueError('This document series is full. Contact Management.')
    counter.value += 1
    prefix = 'SE' if company == 'GST' else 'SC'
    if kind == 'CREDIT':
        prefix = 'EC' if company == 'GST' else 'CC'
    if kind == 'RECEIPT':
        prefix += 'R'
    return f'{prefix}/{str(year)[-2:]}-{str(year+1)[-2:]}/{counter.value:06d}'


def open_balance(invoice):
    return max(Decimal(0), Decimal(invoice.total) - Decimal(invoice.paid or 0) - Decimal(invoice.credited or 0))


def available_funds(db, client_id, company, account):
    receipts = db.query(PaymentReceipt).filter_by(client_id=client_id, company=company, status='VERIFIED').all()
    credits = db.query(CreditNote).join(SalesInvoice, SalesInvoice.id == CreditNote.invoice_id).filter(
        SalesInvoice.client_id == client_id, SalesInvoice.company == company).all()
    return sum((Decimal(r.unapplied or 0) for r in receipts + credits), Decimal(0)) + (
        Decimal(account.opening_credit_remaining or 0) if account.opening_company == company else Decimal(0))


def apply_funds(db, client, account, company):
    """Apply already verified funds, never infer a receipt from a balance difference."""
    sources = []
    if account.opening_company == company and account.opening_credit_remaining > 0:
        sources.append(('OPENING_CREDIT', account))
    sources += [('RECEIPT', r) for r in db.query(PaymentReceipt).filter_by(
        client_id=client.id, company=company, status='VERIFIED').filter(PaymentReceipt.unapplied > 0)
        .order_by(PaymentReceipt.paid_on, PaymentReceipt.id).with_for_update().all()]
    sources += [('CREDIT_NOTE', c) for c in db.query(CreditNote).join(SalesInvoice,
        SalesInvoice.id == CreditNote.invoice_id).filter(SalesInvoice.client_id == client.id,
        SalesInvoice.company == company, CreditNote.unapplied > 0).order_by(CreditNote.created_at,
        CreditNote.id).with_for_update(of=CreditNote).all()]
    invoices = db.query(SalesInvoice).filter_by(client_id=client.id, company=company).order_by(
        SalesInvoice.bill_date, SalesInvoice.id).with_for_update().all()
    for kind, source in sources:
        field = 'opening_credit_remaining' if kind == 'OPENING_CREDIT' else 'unapplied'
        remaining = Decimal(getattr(source, field))
        targets = ([None] if account.opening_company == company and account.opening_remaining > 0 else []) + invoices
        for invoice in targets:
            due = Decimal(account.opening_remaining) if invoice is None else open_balance(invoice)
            take = min(due, remaining)
            if take <= 0:
                continue
            if invoice is None:
                account.opening_remaining -= take
            else:
                invoice.paid = Decimal(invoice.paid or 0) + take
            db.add(PaymentAllocation(client_id=client.id, kind=kind,
                receipt_id=source.id if kind == 'RECEIPT' else None,
                credit_note_id=source.id if kind == 'CREDIT_NOTE' else None,
                invoice_id=invoice.id if invoice else None, amount=take, created_at=now()))
            remaining -= take
            if not remaining:
                break
        setattr(source, field, remaining)


def credit_checks(db, client, account, data):
    problems = []
    day = date.fromisoformat(data['bill_date'])
    due = date.fromisoformat(data['due_date'])
    if day > business_today():
        raise ValueError('Invoice date cannot be in the future.')
    if due > day + timedelta(days=account.credit_days):
        problems.append('Due date exceeds the approved credit period')
    if account.opening_balance != 0 and not account.opening_company:
        raise ValueError('Assign the existing opening balance to its billing company in the business ledger first.')
    if db.query(SalesInvoice.id).filter(SalesInvoice.client_id == client.id,
        SalesInvoice.due_date < business_today(), SalesInvoice.total > SalesInvoice.paid + SalesInvoice.credited).first():
        problems.append('Business has an overdue invoice')
    total = data['totals']['total']
    unpaid = max(Decimal(0), total - available_funds(db, client.id, data['kind'], account))
    exposure = Decimal(0)
    for kind in COMPANIES:
        owed = sum((open_balance(i) for i in db.query(SalesInvoice).filter_by(client_id=client.id, company=kind).all()), Decimal(0))
        if account.opening_company == kind:
            owed += Decimal(account.opening_remaining)
        if kind == data['kind']:
            owed += total
        exposure += max(Decimal(0), owed - available_funds(db, client.id, kind, account))
    if unpaid and (account.credit_limit is None or exposure > account.credit_limit):
        problems.append('Advance payment or an approved credit limit is required')
    standard = Decimal(65 if client.client_type == 'DISTRIBUTOR' else 50)
    for line in data['lines']:
        if line['rate'] > line['mrp']:
            raise ValueError('Selling price cannot exceed the recorded MRP.')
        effective = (1 - line['net'] / (line['mrp'] * line['quantity'])) * 100 if line['mrp'] else Decimal(0)
        if effective > standard + Decimal('.01'):
            problems.append('Special discount needs Management approval')
            break
    return problems


def issue_invoice(db, *, data, actor, role, token, exception_reason='', tax_reviewed=False):
    key = submission_key(actor, token)
    existing = db.query(SalesInvoice).filter_by(submission=key, created_by=actor).first()
    if existing:
        return existing
    if role not in OFFICE:
        raise PermissionError('Only Office or Management can issue invoices.')
    if data['kind'] == 'GST' and not tax_reviewed:
        raise ValueError('Review and confirm GSTIN, HSN and GST rates before issuing.')
    if data['totals']['received']:
        raise ValueError('Record and verify the payment in Collections first, then preview the invoice with Received amount 0.')
    company = data['kind']
    number = next_number(db, company, 'INVOICE', date.fromisoformat(data['bill_date']))
    client = locked_client(db, data['client_id'])
    account = account_for(db, client)
    if data.get('order_id'):
        order = db.query(SalesOrder).filter_by(id=data['order_id']).with_for_update().first()
        if not order or order.status != 'PLACED' or db.query(SalesInvoice.id).filter_by(order_id=order.id).first():
            raise ValueError('This order has already been invoiced or is unavailable.')
    problems = credit_checks(db, client, account, data)
    if problems and (role not in MANAGERS or len(exception_reason.strip()) < 10):
        raise ValueError('; '.join(problems) + '. Management must record an exception reason of at least 10 characters.')
    invoice = SalesInvoice(number=number, company=company, client_id=client.id,
        order_id=data['order_id'] or None, bill_date=date.fromisoformat(data['bill_date']),
        due_date=date.fromisoformat(data['due_date']), total=data['totals']['total'], paid=0, credited=0,
        snapshot=dump(data), submission=key, created_by=actor, created_at=now(),
        exception_reason=exception_reason.strip() if problems else '')
    db.add(invoice)
    db.flush()
    for line in sorted(data['lines'], key=lambda item: item['sku']):
        left = line['quantity']
        lots = db.query(StockLot).filter_by(company=company, sku=line['sku']).filter(
            StockLot.quantity > 0, (StockLot.expiry.is_(None)) | (StockLot.expiry >= business_today()))
        lots = lots.order_by(StockLot.expiry.asc().nullslast(), StockLot.id).with_for_update().all()
        for lot in lots:
            take = min(lot.quantity, left)
            if not take:
                continue
            changed = db.execute(update(StockLot).where(StockLot.id == lot.id, StockLot.quantity >= take)
                .values(quantity=StockLot.quantity - take), execution_options={'synchronize_session':False}).rowcount
            if changed != 1:
                raise ValueError('Stock changed while issuing. Preview again.')
            db.add(InvoiceStock(invoice_id=invoice.id, lot_id=lot.id, sku=line['sku'], quantity=take, returned=0))
            db.add(StockMovement(lot_id=lot.id, quantity=-take, quarantine=0, kind='SALE',
                reference=number, reason='Issued sales invoice', submission=hashlib.sha256(f'sale:{invoice.id}:{lot.id}'.encode()).hexdigest(),
                created_by=actor, created_at=now()))
            left -= take
            if not left:
                break
        if left:
            raise ValueError(f'Insufficient unexpired stock for {line["name"]}. Add actual opening/received stock for this company first.')
    change_balance(client,invoice.total)
    if data.get('order_id'):
        order.status = 'INVOICED'
    db.flush()
    apply_funds(db, client, account, company)
    log(db, actor, 'SalesInvoice', invoice.id, 'INVOICE_ISSUED', {'number':number, 'total':str(invoice.total), 'exceptions':problems, 'reason':invoice.exception_reason})
    return invoice


def stock_entry(db, *, company, sku, batch, expiry, delta, reference, reason, token, actor, role):
    if company not in COMPANIES or sku not in PRODUCTS or len(batch.strip()) > 80:
        raise ValueError('Choose a company/product; an optional batch number may contain at most 80 characters.')
    if not isinstance(delta, int) or not delta or abs(delta) > 1000000:
        raise ValueError('Enter a non-zero whole-number stock quantity within 1,000,000.')
    if role not in OFFICE or (delta < 0 and role not in MANAGERS):
        raise PermissionError('Only Management can reduce stock manually.')
    if not reference.strip() or len(reference) > 160 or len(reason.strip()) < 5 or len(reason) > 2000:
        raise ValueError('Enter a source reference and reason (5–2000 characters).')
    key = submission_key(actor, token)
    old = db.query(StockMovement).filter_by(submission=key).first()
    if old:
        return old
    # Serialize company stock receipts, including blank batches with nullable expiry.
    next_number(db, company, 'STOCK', business_today())
    lot = db.query(StockLot).filter_by(company=company, sku=sku, batch=batch.strip(), expiry=expiry).with_for_update().first()
    if lot is None:
        if delta < 0:
            raise ValueError('This batch does not have stock to reduce.')
        lot = StockLot(company=company, sku=sku, batch=batch.strip(), expiry=expiry,
            quantity=0, quarantine=0, created_at=now())
        db.add(lot)
        db.flush()
    if lot.quantity + delta < 0:
        raise ValueError('Stock cannot become negative.')
    lot.quantity += delta
    movement = StockMovement(lot_id=lot.id, quantity=delta, quarantine=0,
        kind='STOCK_IN' if delta > 0 else 'ADJUSTMENT', reference=reference.strip(), reason=reason.strip(),
        submission=key, created_by=actor, created_at=now())
    db.add(movement)
    db.flush()
    log(db, actor, 'StockMovement', movement.id, 'STOCK_RECORDED', {'batch':lot.batch, 'delta':delta, 'reason':reason.strip()})
    return movement


def record_receipt(db, *, client_id, company, value, mode, reference, paid_on, notes, token, actor):
    if company not in COMPANIES or mode not in {'Cash','UPI','Bank Transfer','Cheque'}:
        raise ValueError('Choose the receiving company and payment mode.')
    value = decimal(value)
    if value <= 0 or paid_on > business_today() or not 5 <= len(notes.strip()) <= 2000 or len(reference) > 160:
        raise ValueError('Enter a positive payment, actual date and notes of 5–2000 characters.')
    if mode != 'Cash' and not reference.strip():
        raise ValueError('Bank/UPI/cheque reference is required for verification.')
    key = submission_key(actor, token)
    existing = db.query(PaymentReceipt).filter_by(submission=key, created_by=actor).first()
    if existing:
        return existing
    client = locked_client(db, client_id)
    normalized_reference = re.sub(r'\s+', '', reference).casefold()
    refhash = hashlib.sha256(f'{company}:{normalized_reference}'.encode()).hexdigest() if mode != 'Cash' else None
    if refhash and db.query(PaymentReceipt.id).filter_by(reference_hash=refhash).first():
        raise ValueError('This payment reference is already recorded. Open the existing receipt.')
    activity = Activity(client_id=client.id, activity_type='COLLECTION', source='PAYMENT_RECEIPT',
        status='OPEN', title='Payment awaiting accounts verification', notes=notes.strip(),
        created_by=actor, assigned_user_id=actor, created_at=now())
    db.add(activity)
    db.flush()
    db.add(CollectionActivity(activity_id=activity.id, channel='PAYMENT_RECEIPT', outcome='RECEIVED',
        amount_received=value, payment_mode=mode, payment_reference=reference.strip(), accounts_status='PENDING'))
    receipt = PaymentReceipt(client_id=client.id, company=company, amount=value, unapplied=0,
        mode=mode, reference=reference.strip(), reference_hash=refhash, paid_on=paid_on,
        notes=notes.strip(), status='PENDING', submission=key, created_by=actor, created_at=now(), activity_id=activity.id)
    db.add(receipt)
    db.flush()
    log(db, actor, 'PaymentReceipt', receipt.id, 'PAYMENT_RECORDED', {'amount':str(value), 'status':'PENDING'})
    return receipt


def verify_receipt(db, *, identity, decision, reason, actor, role):
    if role not in OFFICE:
        raise PermissionError('Only Office or Management may verify payments.')
    if decision not in {'VERIFY','REJECT'} or not 5 <= len(reason.strip()) <= 2000:
        raise ValueError('Enter a verification decision and reason of 5–2000 characters.')
    receipt = db.get(PaymentReceipt,identity)
    if not receipt:
        raise ValueError('Receipt not found.')
    client = locked_client(db, receipt.client_id)
    receipt = db.query(PaymentReceipt).filter_by(id=identity).populate_existing().with_for_update().one()
    if receipt.status != 'PENDING':
        raise ValueError('This receipt was already reviewed.')
    account = account_for(db, client)
    if decision == 'VERIFY' and account.opening_balance != 0 and not account.opening_company:
        raise ValueError('Assign the existing opening balance to its company in the business ledger first.')
    receipt.status = 'VERIFIED' if decision == 'VERIFY' else 'REJECTED'
    receipt.reviewed_by, receipt.reviewed_at, receipt.review_reason = actor, now(), reason.strip()
    activity = db.get(Activity, receipt.activity_id)
    collection = db.query(CollectionActivity).filter_by(activity_id=activity.id).one()
    activity.status, activity.completed_at = 'COMPLETED', now()
    collection.accounts_status = receipt.status
    if decision == 'VERIFY':
        receipt.number = next_number(db, receipt.company, 'RECEIPT', business_today())
        collection.accounts_verified_at = now()
        receipt.unapplied = receipt.amount
        change_balance(client,-receipt.amount)
        db.flush()
        apply_funds(db, client, account, receipt.company)
    else:
        receipt.reference_hash = None
    log(db, actor, 'PaymentReceipt', receipt.id, 'PAYMENT_' + receipt.status, {'number':receipt.number, 'reason':reason.strip()})
    return receipt


def request_return(db, *, invoice_id, allocation_id, quantity, kind, sealed, reason, token, actor):
    if kind not in {'DAMAGE','WRONG','COMMERCIAL','DEFECT'} or quantity <= 0 or len(reason.strip()) < 10 or len(reason) > 2000:
        raise ValueError('Enter a return type, positive quantity and reason of 10–2000 characters.')
    key = submission_key(actor, token)
    old = db.query(ReturnRequest).filter_by(submission=key, created_by=actor).first()
    if old:
        return old
    invoice = db.get(SalesInvoice,invoice_id)
    if not invoice:
        raise ValueError('Original invoice not found.')
    locked_client(db,invoice.client_id)
    invoice = db.query(SalesInvoice).filter_by(id=invoice_id).populate_existing().with_for_update().one()
    allocation = db.query(InvoiceStock).filter_by(id=allocation_id, invoice_id=invoice_id).with_for_update().first()
    if not invoice or not allocation:
        raise ValueError('Choose a batch from the original invoice.')
    pending = sum(r.quantity for r in db.query(ReturnRequest).filter_by(allocation_id=allocation.id)
        .filter(ReturnRequest.status.in_(['PENDING','APPROVED'])).all())
    if quantity > allocation.quantity - allocation.returned - pending:
        raise ValueError('Return quantity exceeds the unreturned quantity on this invoice/batch.')
    record = ReturnRequest(invoice_id=invoice.id, allocation_id=allocation.id, quantity=quantity,
        kind=kind, sealed=int(bool(sealed)), reason=reason.strip(), status='PENDING', submission=key,
        created_by=actor, created_at=now())
    db.add(record)
    db.flush()
    log(db, actor, 'ReturnRequest', record.id, 'RETURN_REQUESTED', {'invoice':invoice.number, 'quantity':quantity, 'kind':kind})
    return record


def return_issues(record, invoice):
    age = (business_today() - invoice.bill_date).days
    issues = []
    if record.kind == 'DAMAGE' and age > 2:
        issues.append('Transit-damage reporting is outside the 48-hour standard window')
    if record.kind == 'WRONG' and age > 7:
        issues.append('Wrong-delivery request is outside the 7-day standard window')
    if record.kind == 'COMMERCIAL' and (age > 15 or not record.sealed):
        issues.append('Commercial returns require sealed stock and the 15-day standard window')
    return issues


def approve_return(db, *, identity, decision, reason, actor, role):
    from modules.finance_models import ReturnEvidence
    if role not in MANAGERS:
        raise PermissionError('Only Management can approve returns and credit notes.')
    if decision not in {'APPROVE','REJECT'} or not 10 <= len(reason.strip()) <= 2000:
        raise ValueError('Record the decision and Management reason of 10–2000 characters.')
    record = db.query(ReturnRequest).filter_by(id=identity).with_for_update().first()
    if not record or record.status != 'PENDING':
        raise ValueError('This return is unavailable or already reviewed.')
    if decision == 'APPROVE' and not db.query(ReturnEvidence.id).filter_by(return_id=identity).first():
        raise ValueError('Attach product/batch photographic evidence before approval.')
    record.status = 'APPROVED' if decision == 'APPROVE' else 'REJECTED'
    record.approved_by, record.reviewed_at, record.review_reason = actor, now(), reason.strip()
    log(db, actor, 'ReturnRequest', record.id, 'RETURN_' + record.status,
        {'reason':reason.strip(), 'policy_exceptions':return_issues(record, db.get(SalesInvoice, record.invoice_id))})
    return record


def receive_return(db, *, identity, restock, reason, actor, role):
    if role not in OFFICE:
        raise PermissionError('Only Office or Management may confirm physical return receipt.')
    if not 10 <= len(reason.strip()) <= 2000:
        raise ValueError('Record physical receipt and inspection notes of 10–2000 characters.')
    record = db.get(ReturnRequest,identity)
    if not record:
        raise ValueError('Return request not found.')
    source = db.get(SalesInvoice,record.invoice_id)
    client = locked_client(db,source.client_id)
    invoice = db.query(SalesInvoice).filter_by(id=record.invoice_id).populate_existing().with_for_update().one()
    record = db.query(ReturnRequest).filter_by(id=identity).populate_existing().with_for_update().one()
    if record.status != 'APPROVED':
        raise ValueError('Only an approved return can be received, once.')
    account = account_for(db, client)
    allocation = db.query(InvoiceStock).filter_by(id=record.allocation_id).with_for_update().one()
    lot = db.query(StockLot).filter_by(id=allocation.lot_id).with_for_update().one()
    if allocation.returned + record.quantity > allocation.quantity:
        raise ValueError('Return quantity exceeds the original sale.')
    if restock and (not record.sealed or (lot.expiry and lot.expiry < business_today())):
        raise ValueError('Opened or expired returns must remain in quarantine, not saleable stock.')
    original = load_bill(invoice.snapshot)
    line = next(r for r in original['lines'] if r['sku'] == allocation.sku)
    returned_for_sku = sum(a.returned for a in db.query(InvoiceStock).filter_by(invoice_id=invoice.id, sku=allocation.sku).all())
    already_net = (line['net'] * returned_for_sku / line['quantity']).quantize(PENNY, rounding=ROUND_HALF_UP)
    cumulative_net = (line['net'] * (returned_for_sku + record.quantity) / line['quantity']).quantize(PENNY, rounding=ROUND_HALF_UP)
    net_part = cumulative_net - already_net
    def part(field):
        return ((line[field]*(returned_for_sku+record.quantity)/line['quantity']).quantize(PENNY,rounding=ROUND_HALF_UP)
            - (line[field]*returned_for_sku/line['quantity']).quantize(PENNY,rounding=ROUND_HALF_UP))
    tax_parts = {field:part(field) for field in ('cgst','sgst','igst')}
    taxable_part = net_part-sum(tax_parts.values(),Decimal(0))
    value = min(net_part,Decimal(invoice.total)-Decimal(invoice.credited))
    allocation.returned += record.quantity
    db.flush()
    allocations = db.query(InvoiceStock).filter_by(invoice_id=invoice.id).all()
    if all(a.returned == a.quantity for a in allocations):
        value = Decimal(invoice.total) - Decimal(invoice.credited)
    if value < 0 or value + Decimal(invoice.credited) > invoice.total:
        raise ValueError('Credit would exceed the original invoice.')
    balance = open_balance(invoice)
    invoice.credited = Decimal(invoice.credited) + value
    change_balance(client,-value)
    if invoice.order_id:
        order = db.query(SalesOrder).filter_by(id=invoice.order_id).with_for_update().one()
        order.status = 'RETURNED' if all(a.returned == a.quantity for a in allocations) else 'PARTIALLY_RETURNED'
        if order.status == 'RETURNED':
            activity = db.get(Activity,order.activity_id)
            activity.status, activity.completed_at = 'COMPLETED', now()
    credit = CreditNote(number=next_number(db, invoice.company, 'CREDIT', business_today()),
        invoice_id=invoice.id, return_id=record.id, amount=value, unapplied=max(Decimal(0), value-balance),
        snapshot=dump({'invoice_number':invoice.number, 'invoice_date':invoice.bill_date,
            'data':original, 'sku':allocation.sku, 'batch':lot.batch, 'quantity':record.quantity,
            'amount':value, 'net_amount':net_part, 'gross':part('gross'), 'taxable':taxable_part,
            **tax_parts, 'round_off':value-net_part, 'date':business_today(), 'reason':record.reason}),
        approved_by=record.approved_by, created_by=actor, created_at=now())
    db.add(credit)
    if restock:
        lot.quantity += record.quantity
    else:
        lot.quarantine += record.quantity
    record.status, record.received_by, record.received_at = 'RECEIVED', actor, now()
    record.received_reason = reason.strip()
    db.add(StockMovement(lot_id=lot.id, quantity=record.quantity if restock else 0,
        quarantine=0 if restock else record.quantity, kind='RETURN', reference=credit.number,
        reason=reason.strip(), submission=hashlib.sha256(f'return:{record.id}'.encode()).hexdigest(),
        created_by=actor, created_at=now()))
    db.flush()
    apply_funds(db, client, account, invoice.company)
    log(db, actor, 'ReturnRequest', record.id, 'RETURN_RECEIVED',
        {'credit_note':credit.number, 'credit':str(value), 'saleable':bool(restock), 'reason':reason.strip()})
    return credit
