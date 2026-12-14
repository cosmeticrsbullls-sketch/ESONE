"""Employee company policy library; batch numbers remain optional."""
from html import escape
from fastapi import APIRouter, Request, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from modules.workflows import page

router = APIRouter()
POLICIES = [["ES-P01","Sales & Discount Policy","Sales, વેચાણ, discount, ડિસ્કાઉન્ટ, order, credit, billing, target",["New salon: first order on advance payment. Existing salons: approved credit limit only.","Standard discount: salon 50% of MRP; distributor 65% of MRP. Special discounts, free products and verbal commitments require management approval.","Register every order and sales visit in ESONE; verify outstanding before ordering. Overdue credit orders must be held. Track monthly targets, repeat business and payment realization."]],["ES-P02","Credit & Collection Policy","collection, વસૂલાત, payment, ચુકવણી, overdue, ઉધાર, FIFO, PTP, cash, cheque, UPI",["Standard credit period: 30 days; customer-wise limit requires management approval. Adjust payments against oldest pending bill first; partial payments accepted.","Remind customers seven days before due date. Record promises to pay (PTP); notify office and management when broken.","Age from invoice date for standard 30-day credit: 0–30 normal; 31–45 collection priority and credit hold; 46–60 high risk; 61–90 management intervention; above 90 formal recovery.","Collect via authorized cash, company UPI, bank transfer or cheque. Issue official receipt; submit cash same day or next working day. Bad debt settlement requires management approval."]],["ES-P03","Product Demo & Technical Support","demo, ડેમો, training, technician, model, NanoBeen, BeenBotox, KeraBeen, conversion",["Demo types: new business, training, complaint/technical support and approved promotion.","Book at least two working days ahead. Command Center approval required; one approved introductory demo per salon; repeat demos chargeable or specially approved.","Salon arranges model; company assigns technician. Record approved product quantity in ml, actual cost, feedback and before/after photographs only with informed consent.","Sales follow-up within 24 hours; review conversion after 7 and 15 days. Where possible cancel at least 24 hours ahead."]],["ES-P04","Product Return & Replacement","return, રિટર્ન, replacement, refund, credit note, leakage, damage, expiry, batch, defect, ફરિયાદ",["Company wrong delivery: replacement; transit damage/leakage: verified replacement; manufacturing defect: quality review and approved replacement or credit.","Customer wrong order or unopened excess stock: conditional management approval. Opened/used, slow-moving, expired or improperly stored products are ordinarily not eligible for commercial return.","Report transit damage within 48 hours, wrong delivery within 7 days and ordinary commercial requests within 15 days of invoice. Genuine defects, safety concerns and applicable legal rights are handled separately.","Provide invoice, reason and photos; add the batch number when available (batch is optional). Ordinary commercial returns must be sealed, original and resalable. Freight is borne by the responsible party. Office verifies, technical team checks where required, management decides. No employee may promise replacement or credit without approval."]],["ES-P05","Employee Target & Incentive","employee, કર્મચારી, incentive, target, performance, KPI",["Sales score: collection 35%, net sales 30%, new business 15%, repeat business 10%, reporting/discipline 10%.","Technician score: quality 30%, conversion 25%, customer satisfaction 20%, product consumption 10%, punctuality/reporting 15%.","Incentives use verified collections and net sales after returns, cancellations and credit notes; management reviews exceptions outside employee control.","Company KPIs: sales achievement 100%, on-time collection 95%, demo conversion 60%, repeat business 70%, commercial return ratio at most 2%, no unauthorized discount/credit, reporting compliance 100%."]],["ES-P06","Distributor & Salon Partner Policy","distributor, ડિસ્ટ્રિબ્યુટર, salon, સેલોન, partner",["Use approved commercial terms and signed agreements; standard salon and distributor discounts are stated in ES-P01.","Follow approved credit, order and collection terms. Any partner-specific exception requires management approval.","Demo support and returns follow ES-P03 and ES-P04. Detailed territory, appointment and termination terms are subject to the separate partner agreement."]],["ES-P07","Approval & Authorization","approval, મંજૂરી, management, office, authority, exception",["Employees may record standard orders and collections; office verifies. Management approves special discounts, credit limits, returns, credit notes and bad debt settlements.","Office may approve standard eligible demos within approved budgets; management approves exceptions. Record approvals and reasons in ESONE.","No unauthorized commitments. Escalate any ambiguity before acting."]],["ES-P08","Customer Complaint Handling","complaint, ફરિયાદ, safety, quality, allergy, technical support, customer",["Record customer, invoice, optional batch number, application history and relevant evidence with consent. Escalate promptly to office and technical team.","For a suspected safety issue, stop using the affected product, isolate the batch and seek appropriate medical attention where necessary. Escalate immediately to management; do not dismiss safety reports based on commercial return deadlines.","Technical investigation determines next steps; management approves any replacement or credit. Communicate the decision and record closure."]]]

def matching_policies(query):
    terms = query.casefold().split()
    return [p for p in POLICIES if all(t in ' '.join([*p[:3], *p[3]]).casefold() for t in terms)]

@router.get('/company-policy', response_class=HTMLResponse)
def company_policy(request: Request, q: str = Query('', max_length=160)):
    if not request.session.get('user_id'):
        return RedirectResponse('/login', status_code=303)
    q = q.strip()
    matches = matching_policies(q)
    cards = ''.join(
        f'<details class="policy-item" {"open" if q else ""}><summary><strong>{escape(code)} · {escape(title)}</strong></summary><ol>'
        + ''.join(f'<li>{escape(rule)}</li>' for rule in rules) + '</ol></details>'
        for code, title, keywords, rules in matches
    )
    content = f'''
    <style>
    .policy-search{{display:flex;gap:10px;flex-wrap:wrap;align-items:end;margin:18px 0}}
    .policy-search label{{flex:1;min-width:180px;display:grid;gap:5px}}
    .policy-search input{{width:100%}}
    .policy-item{{border:1px solid #e4e8ed;border-radius:12px;padding:16px;margin:10px 0;background:white}}
    .policy-item summary{{cursor:pointer;line-height:1.5}}
    .policy-item li{{margin:10px 0;overflow-wrap:anywhere}}
    .policy-item ol{{padding-left:22px}}
    </style>
    <p>Earthshine Professional · Policy handbook · Version 1.1 · Updated 14 December 2026.</p>
    <p>Search by subject, keyword or policy code in English or supported Gujarati keywords.</p>
    <form class="policy-search" method="get" action="/company-policy">
      <label>Search company policies<input type="search" name="q" maxlength="160" value="{escape(q, quote=True)}" placeholder="e.g. credit, demo, return, વસૂલાત"></label>
      <button type="submit">Search</button><a class="secondary" href="/company-policy">Clear</a>
    </form>
    <p role="status">{len(matches)} of {len(POLICIES)} policies found.</p>
    {cards or '<p>No matching policy. Try a shorter keyword or contact Management.</p>'}
    <p>Standard terms apply alongside recorded Management exceptions and signed partner agreements. Batch number is optional. Sales targets and performance scores are policy references; operational records must be reviewed before applying incentives.</p>
    '''
    return HTMLResponse(page('Company Policy', content), headers={'Cache-Control':'no-store'})
