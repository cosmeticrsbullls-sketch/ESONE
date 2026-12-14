"""Additive invoice, receipt, return and stock records. Never seed business data."""
from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, CheckConstraint, LargeBinary
from database.db import Base


class FinanceCounter(Base):
    __tablename__ = 'finance_counters'
    key = Column(String(40), primary_key=True)
    value = Column(Integer, nullable=False, default=0)


class ClientAccount(Base):
    __tablename__ = 'client_accounts'
    client_id = Column(Integer, ForeignKey('clients.id'), primary_key=True)
    opening_balance = Column(Numeric(14, 2), nullable=False)
    opening_remaining = Column(Numeric(14, 2), nullable=False)
    opening_company = Column(String(10))
    opening_credit_remaining = Column(Numeric(14, 2), nullable=False, default=0)
    credit_limit = Column(Numeric(14, 2))
    credit_days = Column(Integer, nullable=False, default=30)
    created_at = Column(DateTime, nullable=False)
    updated_by = Column(Integer, ForeignKey('users.id'))


class SalesInvoice(Base):
    __tablename__ = 'sales_invoices'
    id = Column(Integer, primary_key=True)
    number = Column(String(16), nullable=False, unique=True)
    company = Column(String(10), nullable=False, index=True)
    client_id = Column(Integer, ForeignKey('clients.id'), nullable=False, index=True)
    order_id = Column(Integer, ForeignKey('sales_orders.id'), unique=True)
    bill_date = Column(Date, nullable=False, index=True)
    due_date = Column(Date, nullable=False, index=True)
    total = Column(Numeric(14, 2), nullable=False)
    paid = Column(Numeric(14, 2), nullable=False, default=0)
    credited = Column(Numeric(14, 2), nullable=False, default=0)
    snapshot = Column(Text, nullable=False)
    submission = Column(String(64), nullable=False, unique=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime, nullable=False)
    exception_reason = Column(Text, nullable=False, default='')
    __table_args__ = (CheckConstraint('total >= 0 AND paid >= 0 AND credited >= 0'),)


class StockLot(Base):
    __tablename__ = 'stock_lots'
    id = Column(Integer, primary_key=True)
    company = Column(String(10), nullable=False)
    sku = Column(String(40), nullable=False, index=True)
    batch = Column(String(80), nullable=False, default='')
    expiry = Column(Date)
    quantity = Column(Integer, nullable=False, default=0)
    quarantine = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False)
    __table_args__ = (UniqueConstraint('company', 'sku', 'batch', 'expiry'), CheckConstraint('quantity >= 0 AND quarantine >= 0'))


class StockMovement(Base):
    __tablename__ = 'stock_movements'
    id = Column(Integer, primary_key=True)
    lot_id = Column(Integer, ForeignKey('stock_lots.id'), nullable=False, index=True)
    quantity = Column(Integer, nullable=False)
    quarantine = Column(Integer, nullable=False, default=0)
    kind = Column(String(30), nullable=False)
    reference = Column(String(160), nullable=False)
    reason = Column(Text, nullable=False)
    submission = Column(String(64), nullable=False, unique=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime, nullable=False)


class InvoiceStock(Base):
    __tablename__ = 'invoice_stock'
    id = Column(Integer, primary_key=True)
    invoice_id = Column(Integer, ForeignKey('sales_invoices.id'), nullable=False, index=True)
    lot_id = Column(Integer, ForeignKey('stock_lots.id'), nullable=False)
    sku = Column(String(40), nullable=False)
    quantity = Column(Integer, nullable=False)
    returned = Column(Integer, nullable=False, default=0)
    __table_args__ = (CheckConstraint('quantity > 0 AND returned >= 0 AND returned <= quantity'),)


class PaymentReceipt(Base):
    __tablename__ = 'payment_receipts'
    id = Column(Integer, primary_key=True)
    number = Column(String(40), unique=True)
    client_id = Column(Integer, ForeignKey('clients.id'), nullable=False, index=True)
    company = Column(String(10), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    unapplied = Column(Numeric(14, 2), nullable=False, default=0)
    mode = Column(String(20), nullable=False)
    reference = Column(String(160), nullable=False)
    reference_hash = Column(String(64), unique=True)
    paid_on = Column(Date, nullable=False)
    notes = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default='PENDING', index=True)
    submission = Column(String(64), nullable=False, unique=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime, nullable=False)
    reviewed_by = Column(Integer, ForeignKey('users.id'))
    reviewed_at = Column(DateTime)
    review_reason = Column(Text)
    activity_id = Column(Integer, ForeignKey('activities.id'), unique=True)
    __table_args__ = (CheckConstraint('amount > 0 AND unapplied >= 0 AND unapplied <= amount'),)


class ReturnRequest(Base):
    __tablename__ = 'product_returns'
    id = Column(Integer, primary_key=True)
    invoice_id = Column(Integer, ForeignKey('sales_invoices.id'), nullable=False, index=True)
    allocation_id = Column(Integer, ForeignKey('invoice_stock.id'), nullable=False)
    quantity = Column(Integer, nullable=False)
    kind = Column(String(20), nullable=False)
    sealed = Column(Integer, nullable=False)
    reason = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default='PENDING', index=True)
    submission = Column(String(64), nullable=False, unique=True)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime, nullable=False)
    approved_by = Column(Integer, ForeignKey('users.id'))
    reviewed_at = Column(DateTime)
    review_reason = Column(Text)
    received_by = Column(Integer, ForeignKey('users.id'))
    received_at = Column(DateTime)
    received_reason = Column(Text)
    __table_args__ = (CheckConstraint('quantity > 0'),)


class ReturnEvidence(Base):
    __tablename__ = 'return_evidence'
    id = Column(Integer, primary_key=True)
    return_id = Column(Integer, ForeignKey('product_returns.id'), nullable=False, index=True)
    media_type = Column(String(30), nullable=False)
    original = Column(LargeBinary, nullable=False)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime, nullable=False)


class CreditNote(Base):
    __tablename__ = 'credit_notes'
    id = Column(Integer, primary_key=True)
    number = Column(String(16), nullable=False, unique=True)
    invoice_id = Column(Integer, ForeignKey('sales_invoices.id'), nullable=False)
    return_id = Column(Integer, ForeignKey('product_returns.id'), nullable=False, unique=True)
    amount = Column(Numeric(14, 2), nullable=False)
    unapplied = Column(Numeric(14, 2), nullable=False, default=0)
    snapshot = Column(Text, nullable=False)
    approved_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_by = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime, nullable=False)


class PaymentAllocation(Base):
    __tablename__ = 'payment_allocations'
    id = Column(Integer, primary_key=True)
    receipt_id = Column(Integer, ForeignKey('payment_receipts.id'), index=True)
    credit_note_id = Column(Integer, ForeignKey('credit_notes.id'), index=True)
    invoice_id = Column(Integer, ForeignKey('sales_invoices.id'), index=True)
    client_id = Column(Integer, ForeignKey('clients.id'), nullable=False)
    kind = Column(String(25), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    created_at = Column(DateTime, nullable=False)
    __table_args__ = (CheckConstraint('amount > 0'),)
