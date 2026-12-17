import csv, io, re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session
from ..adapters import ComplianceAdapter
from ..config import PLANS, ROLES
from ..db import get_db
from ..deps import (block_sales, check_limit, current_user, is_platform_admin,
                    plan_limits, rate_limit, require_roles, require_write)
from ..helpers import get_tenant, paginate, parse_date
from ..models import (AuditLog, Company, ComplianceSubmission, Customer, Document,
                      Payment, Purchase, ReminderLog, TaxSettings, TeamInvite, User)
from ..security import hash_password, hash_token, new_token
from ..serializers import company_out, document_out, user_out
from ..services import D, audit, document_pdf, effective_status, money, num, send_email, company_today, company_month_start_utc
from .auth import auth_response

router = APIRouter(tags=["admin"])
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ISSUED = ["issued", "sent", "partially_paid", "paid", "partially_refunded", "refunded"]


# ---------------- Team ----------------
@router.get("/api/team")
def team(user: User = Depends(current_user), db: Session = Depends(get_db)):
    users = db.query(User).filter_by(company_id=user.company_id).order_by(User.id).all()
    invites = db.query(TeamInvite).filter_by(company_id=user.company_id, used=False).all()
    return {"members": [user_out(u) for u in users],
            "pending_invites": [{"id": i.id, "email": i.email, "role": i.role,
                                 "expires_at": i.expires_at.isoformat()} for i in invites]}


@router.post("/api/team/invite", status_code=201)
async def invite(request: Request, user: User = Depends(require_roles("owner", "admin")),
                 db: Session = Depends(get_db)):
    body = await request.json()
    email = str(body.get("email", "")).strip().lower()
    role = body.get("role", "read_only")
    if not EMAIL_RE.match(email):
        raise HTTPException(422, "Invalid email")
    if role not in ROLES or role == "owner":
        raise HTTPException(422, f"role must be one of {[r for r in ROLES if r != 'owner']}")
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "User already exists")
    check_limit(db, db.get(Company, user.company_id), "users")
    token = new_token()
    inv = TeamInvite(company_id=user.company_id, email=email, role=role,
                     token_hash=hash_token(token),
                     expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=7))
    db.add(inv); db.flush()
    result, _ = send_email(db, user.company_id, email, "You are invited to NOVA E-Invoicing",
                           f"You were invited as {role}. Accept with this token: {token}",
                           kind="team_invite")
    audit(db, user.company_id, user.id, "team.invite", "team", inv.id, email)
    db.commit()
    # Token returned to the inviting admin so they can share the link when
    # email is unconfigured (email_sent tells them which case applies).
    return {"ok": True, "invite_id": inv.id, "email": email, "role": role,
            "invite_token": token if not result["email_sent"] else None, "email_sent": result["email_sent"]}


@router.post("/api/team/accept", status_code=201)
async def accept(request: Request, db: Session = Depends(get_db)):
    body = await request.json()
    password = str(body.get("password", ""))
    if len(password) < 8:
        raise HTTPException(422, "Password must be at least 8 characters")
    inv = db.query(TeamInvite).filter_by(token_hash=hash_token(str(body.get("token", "")))).first()
    if not inv or inv.used or inv.expires_at < datetime.now(timezone.utc).replace(tzinfo=None):
        raise HTTPException(400, "Invalid or expired invite token")
    if db.query(User).filter_by(email=inv.email).first():
        raise HTTPException(409, "User already exists")
    user = User(company_id=inv.company_id, email=inv.email,
                password_hash=hash_password(password), name=body.get("name", ""), role=inv.role)
    db.add(user); inv.used = True; db.flush()
    audit(db, inv.company_id, user.id, "team.accept", "users", user.id)
    db.commit(); db.refresh(user)
    return auth_response(user, db.get(Company, inv.company_id))


@router.patch("/api/team/{user_id}")
async def patch_member(user_id: int, request: Request,
                       user: User = Depends(require_roles("owner", "admin")),
                       db: Session = Depends(get_db)):
    member = get_tenant(db, User, user_id, user.company_id)
    body = await request.json()
    if not isinstance(body, dict) or not body:
        raise HTTPException(422, "Member update must be a non-empty object")
    unknown = set(body) - {"role", "active", "name"}
    if unknown:
        raise HTTPException(422, f"Unsupported member fields: {', '.join(sorted(unknown))}")
    if "role" in body and (not isinstance(body["role"], str) or body["role"] not in ROLES):
        raise HTTPException(422, "Invalid role")
    if "active" in body and type(body["active"]) is not bool:
        raise HTTPException(422, "active must be a boolean")
    if "name" in body and (not isinstance(body["name"], str) or len(body["name"].strip()) > 255):
        raise HTTPException(422, "name must be a string of at most 255 characters")
    if member.role == "owner" and (body.get("role") not in (None, "owner")
                                   or body.get("active") is False):
        raise HTTPException(409, "The company owner cannot be demoted or deactivated")
    if member.id == user.id and body.get("active") is False:
        raise HTTPException(409, "You cannot deactivate your own account")
    if body.get("role") == "owner" and user.role != "owner":
        raise HTTPException(403, "Only the company owner can assign the owner role")
    if "role" in body:
        member.role = body["role"]
    if "active" in body:
        member.active = body["active"]
    if "name" in body:
        member.name = body["name"].strip()
    audit(db, user.company_id, user.id, "team.update", "users", member.id)
    db.commit(); db.refresh(member)
    return user_out(member)


# ---------------- Tax / compliance ----------------
def get_tax(db, company_id):
    ts = db.query(TaxSettings).filter_by(company_id=company_id).first()
    if not ts:
        ts = TaxSettings(company_id=company_id, rates=[], required_fields=[])
        db.add(ts); db.flush()
    return ts


def tax_out(ts):
    return {"country": ts.country, "tax_id": ts.tax_id, "rates": ts.rates or [],
            "tax_inclusive": bool(ts.tax_inclusive),
            "reverse_charge": bool(ts.reverse_charge),
            "required_fields": ts.required_fields or []}


@router.get("/api/tax/settings")
def tax_settings(user: User = Depends(block_sales), db: Session = Depends(get_db)):
    ts = get_tax(db, user.company_id)
    db.commit()
    return tax_out(ts)


@router.get("/api/tax/calculation-settings")
def tax_calculation_settings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ts = get_tax(db, user.company_id)
    db.commit()
    return {"rates": ts.rates or [], "tax_inclusive": bool(ts.tax_inclusive),
            "reverse_charge": bool(ts.reverse_charge)}


@router.put("/api/tax/settings")
async def put_tax(request: Request, user: User = Depends(require_write),
                  db: Session = Depends(get_db)):
    if user.role == "sales":
        raise HTTPException(403, "Sales role has no access to tax settings")
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(422, "Tax settings must be an object")
    ts = get_tax(db, user.company_id)
    if "country" in body:
        country = body["country"]
        if not isinstance(country, str) or len(country.strip()) > 100:
            raise HTTPException(422, "country must be a string of at most 100 characters")
        ts.country = country.strip()
    if "tax_id" in body:
        tax_id = body["tax_id"]
        if not isinstance(tax_id, str) or len(tax_id.strip()) > 100:
            raise HTTPException(422, "tax_id must be a string of at most 100 characters")
        ts.tax_id = tax_id.strip()
    if "rates" in body:
        rates = body["rates"]
        if not isinstance(rates, list) or len(rates) > 50:
            raise HTTPException(422, "rates must be an array with at most 50 entries")
        normalized, names = [], set()
        for index, item in enumerate(rates, start=1):
            if not isinstance(item, dict):
                raise HTTPException(422, f"Tax rate {index} must be an object")
            name = item.get("name")
            if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
                raise HTTPException(422, f"Tax rate {index} requires a name of at most 80 characters")
            key = name.strip().casefold()
            if key in names:
                raise HTTPException(422, "Tax rate names must be unique")
            names.add(key)
            try:
                rate = D(item.get("rate"))
            except Exception:
                raise HTTPException(422, f"Tax rate {index} must be a valid number")
            if not rate.is_finite() or rate < 0 or rate > 100:
                raise HTTPException(422, f"Tax rate {index} must be between 0 and 100")
            normalized.append({"name": name.strip(), "rate": float(rate)})
        ts.rates = normalized
    if "required_fields" in body:
        fields = body["required_fields"]
        if not isinstance(fields, list) or len(fields) > 50:
            raise HTTPException(422, "required_fields must be an array with at most 50 entries")
        allowed_required_fields = {
            "company_name", "company_tax_id", "company_address", "company_email",
            "customer_name", "customer_tax_id", "customer_address",
            "supplier_name", "supplier_tax_id", "supplier_address",
            "document_number", "issue_date", "due_date", "currency",
        }
        normalized_fields = []
        for field in fields:
            if not isinstance(field, str) or not field.strip() or len(field.strip()) > 100:
                raise HTTPException(422, "required_fields entries must be non-empty strings of at most 100 characters")
            value = field.strip()
            if value not in allowed_required_fields:
                raise HTTPException(422, f"Unsupported required tax field: {value}")
            if value not in normalized_fields:
                normalized_fields.append(value)
        ts.required_fields = normalized_fields
    for field in ("tax_inclusive", "reverse_charge"):
        if field in body:
            if type(body[field]) is not bool:
                raise HTTPException(422, f"{field} must be a boolean")
            setattr(ts, field, body[field])
    company = db.get(Company, user.company_id)
    if "tax_id" in body:
        company.tax_id = ts.tax_id
    if "country" in body:
        company.country = ts.country
    audit(db, user.company_id, user.id, "tax.settings.update", "tax_settings", ts.id)
    db.commit(); db.refresh(ts)
    return tax_out(ts)


@router.get("/api/compliance/status")
def compliance(user: User = Depends(current_user), db: Session = Depends(get_db)):
    company = db.get(Company, user.company_id)
    ts = get_tax(db, user.company_id)
    checks = {"company_name": bool(company.name), "company_tax_id": bool(company.tax_id),
              "company_address": bool(company.address), "company_email": bool(company.email),
              "country": bool(company.country or ts.country),
              "tax_rates_configured": bool(ts.rates),
              "invoice_prefix": bool(company.invoice_prefix)}
    missing = [k for k, ok in checks.items() if not ok]
    completeness = round(100 * (len(checks) - len(missing)) / len(checks))
    errors = []
    adapter = ComplianceAdapter()
    issued = db.query(Document).filter(Document.company_id == user.company_id,
                                       Document.status.in_(ISSUED)).all()
    for doc in issued[:100]:
        for e in adapter.validate(company, doc, ts):
            errors.append({"document_id": doc.id, "number": doc.number, "error": e})
    submissions = db.query(ComplianceSubmission).filter_by(company_id=user.company_id).all()
    return {"completeness": completeness, "missing": missing,
            "validation_errors": errors,
            "submissions": [{"id": s.id, "document_id": s.document_id, "adapter": s.adapter,
                             "status": s.status, "detail": s.detail} for s in submissions],
            "adapters": [{"name": "generic_ubl", "submits_to_government": False,
                          "detail": "UBL 2.1 XML generation only; no government submission is performed."}],
            "note": "No tax-authority submission is configured or claimed."}


# ---------------- Analytics ----------------
@router.get("/api/analytics/summary")
def analytics(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    params = request.query_params
    date_from = parse_date(params.get("from") or params.get("date_from"))
    date_to = parse_date(params.get("to") or params.get("date_to"))
    docs = db.query(Document).filter(
        Document.company_id == user.company_id,
        Document.doc_type.in_(["invoice", "debit_note"]),
        Document.customer_id.isnot(None), Document.supplier_id.is_(None),
        Document.status.in_(ISSUED),
    ).all()
    credits = db.query(Document).filter(
        Document.company_id == user.company_id, Document.doc_type == "credit_note",
        Document.customer_id.isnot(None), Document.supplier_id.is_(None),
        Document.status.in_(ISSUED),
    ).all()
    payments = db.query(Payment).filter_by(company_id=user.company_id, status="completed").all()

    def in_range(d):
        return (not date_from or d >= date_from) and (not date_to or d <= date_to)

    currencies = {}
    def bucket(cur):
        return currencies.setdefault(cur, {"invoiced": D(0), "collected": D(0),
                                           "outstanding": D(0), "overdue": D(0),
                                           "invoice_count": 0})
    today = company_today(db.get(Company, user.company_id))
    top = defaultdict(lambda: {"customer_id": None, "name": "", "invoiced": D(0), "currency": ""})
    trend = defaultdict(lambda: {"invoiced": D(0), "collected": D(0)})
    for d in docs:
        b = bucket(d.currency)
        bal = D(d.total) - D(d.paid_amount)
        if bal > 0:
            b["outstanding"] += bal
            if d.due_date and d.due_date < today:
                b["overdue"] += bal
        if d.issue_date and in_range(d.issue_date):
            b["invoiced"] += D(d.total); b["invoice_count"] += 1
            trend[d.issue_date.isoformat()]["invoiced"] += D(d.total)
            if d.customer_id:
                t = top[(d.customer_id, d.currency)]
                t.update(customer_id=d.customer_id, currency=d.currency,
                         name=d.customer.name if d.customer else "")
                t["invoiced"] += D(d.total)
    for d in credits:
        credit_balance = D(d.total) - D(d.paid_amount)
        credit_bucket = bucket(d.currency)
        credit_bucket["outstanding"] -= credit_balance
        credit_bucket["overdue"] = max(D(0), credit_bucket["overdue"] - credit_balance)
        if d.issue_date and in_range(d.issue_date):
            credit_bucket["invoiced"] -= D(d.total)
            if d.customer_id:
                top_customer = top[(d.customer_id, d.currency)]
                top_customer.update(customer_id=d.customer_id, currency=d.currency,
                                    name=d.customer.name if d.customer else "")
                top_customer["invoiced"] -= D(d.total)
    doc_currency = {d.id: d.currency for d in docs}
    credit_currency = {d.id: d.currency for d in credits}
    for p in payments:
        if p.date and in_range(p.date) and p.document_id in doc_currency:
            cur = doc_currency[p.document_id]
            bucket(cur)["collected"] += D(p.amount)
            trend[p.date.isoformat()]["collected"] += D(p.amount)
    credit_refunds = db.query(Payment).filter_by(
        company_id=user.company_id, status="refunded").all()
    for payment in credit_refunds:
        if payment.date and in_range(payment.date) and payment.document_id in credit_currency:
            cur = credit_currency[payment.document_id]
            bucket(cur)["collected"] -= D(payment.amount)
            trend[payment.date.isoformat()]["collected"] -= D(payment.amount)
    currencies_out = {}
    for cur, b in currencies.items():
        rate = float(money(b["collected"] / b["invoiced"] * 100)) if b["invoiced"] > 0 else 0.0
        currencies_out[cur] = {"invoiced": num(b["invoiced"]), "collected": num(b["collected"]),
                               "outstanding": num(b["outstanding"]), "overdue": num(b["overdue"]),
                               "collection_rate": rate, "invoice_count": b["invoice_count"]}
    recent = sorted(docs, key=lambda d: d.id, reverse=True)[:10]
    upcoming = [d for d in docs if d.due_date and today <= d.due_date <= today + timedelta(days=30)
                and D(d.total) - D(d.paid_amount) > 0]
    upcoming.sort(key=lambda d: d.due_date)
    logs = db.query(ReminderLog).filter_by(company_id=user.company_id).all()
    return {"currencies": currencies_out,
            "top_customers": sorted(
                [{**t, "invoiced": num(t["invoiced"])} for t in top.values()],
                key=lambda t: t["invoiced"], reverse=True)[:10],
            "recent_invoices": [document_out(d, include_lines=False) for d in recent],
            "upcoming": [document_out(d, include_lines=False) for d in upcoming[:20]],
            "trend": [{"date": k, "invoiced": num(v["invoiced"]), "collected": num(v["collected"])}
                      for k, v in sorted(trend.items())],
            "reminder_activity": {"total": len(logs),
                                  "sent": sum(1 for l in logs if l.email_sent),
                                  "logged": sum(1 for l in logs if not l.email_sent)}}


# ---------------- Reports ----------------
def csv_response(name, rows):
    buf = io.StringIO(newline="")
    if rows:
        writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        safe_rows = []
        for row in rows:
            safe = {}
            for key, value in row.items():
                if isinstance(value, str) and re.match(r"^\s*[=+@-]", value):
                    value = "'" + value
                safe[key] = value
            safe_rows.append(safe)
        writer.writerows(safe_rows)
    # UTF-8 BOM keeps Arabic/French text readable in spreadsheet applications.
    return Response(content="\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


@router.get("/api/reports/{report}")
def report(report: str, request: Request, user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    if report == "tax" and user.role == "sales":
        raise HTTPException(403, "Sales role has no access to tax reports")
    if report in ("purchases", "expenses") and user.role == "sales":
        raise HTTPException(403, "Sales role has no access to purchases")
    params = request.query_params
    date_from, date_to = parse_date(params.get("from")), parse_date(params.get("to"))
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "Report start date must be on or before end date")
    fmt = params.get("format", "json")
    if fmt not in {"json", "csv"}:
        raise HTTPException(422, "format must be json or csv")
    cid = user.company_id
    rows, totals = [], {}

    def in_range(d):
        return d and (not date_from or d >= date_from) and (not date_to or d <= date_to)

    if report == "sales":
        docs = db.query(Document).filter(
            Document.company_id == cid,
            Document.doc_type.in_(["invoice", "debit_note", "credit_note"]),
            Document.customer_id.isnot(None), Document.supplier_id.is_(None),
            Document.status.in_(ISSUED),
        ).all()
        per_cur = defaultdict(lambda: {"subtotal": D(0), "tax": D(0), "total": D(0), "paid": D(0)})
        for d in docs:
            if not in_range(d.issue_date):
                continue
            sign = -1 if d.doc_type == "credit_note" else 1
            signed_paid = sign * D(d.paid_amount)
            signed_balance = sign * (D(d.total) - D(d.paid_amount))
            rows.append({"number": d.number, "doc_type": d.doc_type,
                         "customer": d.customer.name if d.customer else "",
                         "issue_date": d.issue_date.isoformat(), "currency": d.currency,
                         "subtotal": num(sign * D(d.subtotal)), "tax": num(sign * D(d.tax_total)),
                         "total": num(sign * D(d.total)), "paid": num(signed_paid),
                         "balance_due": num(signed_balance), "status": d.status})
            t = per_cur[d.currency]
            t["subtotal"] += sign * D(d.subtotal); t["tax"] += sign * D(d.tax_total)
            t["total"] += sign * D(d.total); t["paid"] += signed_paid
        totals = {c: {k: num(v) for k, v in t.items()} for c, t in per_cur.items()}
    elif report in ("purchases", "expenses"):
        purchases = db.query(Purchase).filter_by(company_id=cid).all()
        if report == "purchases":
            per_cur = defaultdict(lambda: {"amount": D(0), "tax": D(0), "total": D(0)})
            for p in purchases:
                if not in_range(p.date):
                    continue
                rows.append({"number": p.number, "supplier_id": p.supplier_id,
                             "date": p.date.isoformat() if p.date else "", "category": p.category,
                             "currency": p.currency, "amount": num(p.amount),
                             "tax_amount": num(p.tax_amount),
                             "total": num(D(p.amount) + D(p.tax_amount)), "status": p.status})
                t = per_cur[p.currency]
                t["amount"] += D(p.amount); t["tax"] += D(p.tax_amount)
                t["total"] += D(p.amount) + D(p.tax_amount)
            totals = {c: {k: num(v) for k, v in t.items()} for c, t in per_cur.items()}
        else:
            per_cat = defaultdict(lambda: {"amount": D(0), "tax": D(0), "count": 0})
            for p in purchases:
                if not in_range(p.date):
                    continue
                t = per_cat[(p.category or "uncategorized", p.currency)]
                t["amount"] += D(p.amount); t["tax"] += D(p.tax_amount); t["count"] += 1
            rows = [{"category": k[0], "currency": k[1], "amount": num(v["amount"]),
                     "tax_amount": num(v["tax"]), "total": num(v["amount"] + v["tax"]),
                     "count": v["count"]} for k, v in sorted(per_cat.items())]
            totals_by_currency = defaultdict(lambda: D(0))
            for row in rows:
                totals_by_currency[row["currency"]] += D(row["total"])
            totals = {currency: {"total": num(value)}
                      for currency, value in totals_by_currency.items()}
    elif report in ("aging", "customer-balances"):
        docs = db.query(Document).filter(
            Document.company_id == cid,
            Document.doc_type.in_(["invoice", "debit_note", "credit_note"]),
            Document.customer_id.isnot(None), Document.supplier_id.is_(None),
            Document.status.in_(ISSUED),
        ).all()
        today = company_today(db.get(Company, user.company_id))
        per = defaultdict(lambda: {"customer_id": None, "customer": "", "currency": "",
                                   "current": D(0), "days_1_30": D(0), "days_31_60": D(0),
                                   "days_61_90": D(0), "days_90_plus": D(0), "total": D(0)})
        credits_by_customer = defaultdict(lambda: D(0))
        for d in docs:
            key = (d.customer_id, d.currency)
            r = per[key]
            r.update(customer_id=d.customer_id, currency=d.currency,
                     customer=d.customer.name if d.customer else "")
            bal = D(d.total) - D(d.paid_amount)
            if d.doc_type == "credit_note":
                credits_by_customer[key] += bal
                continue
            if bal <= 0:
                continue
            days = (today - d.due_date).days if d.due_date else 0
            bucket = ("current" if days <= 0 else "days_1_30" if days <= 30 else
                      "days_31_60" if days <= 60 else "days_61_90" if days <= 90 else "days_90_plus")
            r[bucket] += bal; r["total"] += bal
        # Apply customer credits to the oldest overdue balances first.
        for key, credit in credits_by_customer.items():
            r = per[key]
            for bucket in ("days_90_plus", "days_61_90", "days_31_60", "days_1_30", "current"):
                applied = min(r[bucket], credit)
                r[bucket] -= applied
                r["total"] -= applied
                credit -= applied
            if credit > 0:
                r["current"] -= credit
                r["total"] -= credit
        rows = [{k: (num(v) if isinstance(v, type(D(0))) else v) for k, v in r.items()}
                for r in per.values()]
        if report == "customer-balances":
            rows = [{"customer_id": r["customer_id"], "customer": r["customer"],
                     "currency": r["currency"], "balance": r["total"],
                     "overdue": num(D(str(r["total"])) - D(str(r["current"])))} for r in rows]
        totals_by_currency = defaultdict(lambda: D(0))
        for row in rows:
            amount = row["total"] if report == "aging" else row["balance"]
            totals_by_currency[row["currency"]] += D(str(amount))
        totals = {currency: {"total": num(value)}
                  for currency, value in totals_by_currency.items()}
    elif report == "collections":
        payments = db.query(Payment).filter_by(company_id=cid).all()
        per_cur = defaultdict(lambda: D(0))
        for p in payments:
            if not in_range(p.date):
                continue
            doc = db.get(Document, p.document_id)
            if not doc or doc.customer_id is None or doc.supplier_id is not None:
                continue
            if p.status == "completed" and doc.doc_type in ("invoice", "debit_note"):
                amount = D(p.amount)
            elif p.status == "refunded" and doc.doc_type == "credit_note":
                amount = -D(p.amount)
            else:
                continue
            cur = doc.currency
            rows.append({"payment_id": p.id, "document_id": p.document_id,
                         "number": doc.number or "", "customer": doc.customer.name if doc.customer else "",
                         "date": p.date.isoformat(), "method": p.method,
                         "reference": p.reference, "currency": cur, "amount": num(amount),
                         "status": p.status})
            per_cur[cur] += amount
        totals = {c: {"collected": num(v)} for c, v in per_cur.items()}
    elif report == "tax":
        documents = db.query(Document).filter(
            Document.company_id == cid, Document.status.in_(ISSUED)).all()
        output_by_currency = defaultdict(lambda: {"taxable": D(0), "tax": D(0)})
        input_by_currency = defaultdict(lambda: {"taxable": D(0), "tax": D(0)})
        for document in documents:
            if document.doc_type not in ("invoice", "debit_note", "credit_note") or not in_range(document.issue_date):
                continue
            sign = -1 if document.doc_type == "credit_note" else 1
            taxable = D(document.total) - D(document.tax_total) - D(document.shipping)
            if document.supplier_id and not document.customer_id:
                input_by_currency[document.currency]["taxable"] += sign * taxable
                input_by_currency[document.currency]["tax"] += sign * D(document.tax_total)
            else:
                output_by_currency[document.currency]["taxable"] += sign * taxable
                output_by_currency[document.currency]["tax"] += sign * D(document.tax_total)
        for purchase in db.query(Purchase).filter_by(company_id=cid).all():
            if in_range(purchase.date):
                input_by_currency[purchase.currency]["taxable"] += D(purchase.amount)
                input_by_currency[purchase.currency]["tax"] += D(purchase.tax_amount)
        rows = []
        for currency, values in sorted(output_by_currency.items()):
            rows.append({"direction": "output", "currency": currency,
                         "taxable": num(values["taxable"]), "output_tax": num(values["tax"]),
                         "input_tax": 0, "net_tax": None})
        for currency, values in sorted(input_by_currency.items()):
            rows.append({"direction": "input", "currency": currency,
                         "taxable": num(values["taxable"]), "output_tax": 0,
                         "input_tax": num(values["tax"]), "net_tax": None})
        currencies = sorted(set(output_by_currency) | set(input_by_currency))
        totals = {}
        for currency in currencies:
            output_value = output_by_currency.get(currency, {"taxable": D(0), "tax": D(0)})
            input_value = input_by_currency.get(currency, {"taxable": D(0), "tax": D(0)})
            output_amount = output_value["tax"]
            input_amount = input_value["tax"]
            net_amount = output_amount - input_amount
            rows.append({"direction": "total", "currency": currency, "taxable": None,
                         "output_tax": num(output_amount), "input_tax": num(input_amount),
                         "net_tax": num(net_amount)})
            totals[currency] = {"output_tax": num(output_amount),
                                "input_tax": num(input_amount), "net_tax": num(net_amount)}
    else:
        raise HTTPException(404, "Unknown report")
    if fmt == "csv":
        return csv_response(report, rows)
    return {"report": report, "rows": rows, "totals": totals}


# ---------------- Subscription / plans ----------------
@router.get("/api/plans")
def plans():
    return [{"id": pid, **p} for pid, p in PLANS.items()]


def subscription_out(db, company):
    today = company_today(company)
    usage = {"users": db.query(User).filter_by(company_id=company.id, active=True).count(),
             "customers": db.query(Customer).filter_by(company_id=company.id).count(),
             "invoices_month": db.query(Document).filter(
                 Document.company_id == company.id, Document.doc_type == "invoice",
                 Document.created_at >= company_month_start_utc(company, today)).count()}
    return {"plan": company.plan, "status": company.subscription_status,
            "trial_ends": company.trial_ends.isoformat() if company.trial_ends else None,
            "usage": usage, "limits": plan_limits(company),
            "billing_configured": False,
            "note": "No payment gateway is configured; plan changes are recorded only."}


@router.get("/api/subscription")
def subscription(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return subscription_out(db, db.get(Company, user.company_id))


@router.post("/api/subscription/change")
async def change_plan(request: Request, user: User = Depends(require_roles("owner", "admin")),
                      db: Session = Depends(get_db)):
    body = await request.json()
    plan = body.get("plan")
    if plan not in PLANS:
        raise HTTPException(422, f"plan must be one of {list(PLANS)}")
    if plan != "free":
        raise HTTPException(503, "Paid plan activation is unavailable until a billing provider is configured.")
    company = db.get(Company, user.company_id)
    company.plan = plan
    company.subscription_status = "active" if plan != "free" else "trial"
    audit(db, company.id, user.id, "subscription.change", "company", company.id, plan)
    db.commit(); db.refresh(company)
    return subscription_out(db, company)


# ---------------- Platform admin / audit / public ----------------
@router.get("/api/platform/tenants")
def platform_tenants(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not is_platform_admin(user):
        raise HTTPException(403, "Platform admin only")
    tenants = []
    for c in db.query(Company).order_by(Company.id).all():
        tenants.append({"id": c.id, "name": c.name, "slug": c.slug, "country": c.country,
                        "plan": c.plan, "subscription_status": c.subscription_status,
                        "users": db.query(User).filter_by(company_id=c.id).count(),
                        "created_at": c.created_at.isoformat() if c.created_at else None})
    return {"tenants": tenants, "count": len(tenants)}


@router.get("/api/audit-logs")
def audit_logs(limit: int = 200, offset: int = 0, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    q = db.query(AuditLog).filter_by(company_id=user.company_id)
    return [{"id": a.id, "user_id": a.user_id, "action": a.action, "entity": a.entity,
             "entity_id": a.entity_id, "detail": a.detail,
             "created_at": a.created_at.isoformat() if a.created_at else None}
            for a in paginate(q.order_by(AuditLog.id.desc()), limit, offset)]


def public_doc(db, token):
    doc = db.query(Document).filter_by(public_token=token).first()
    if (not doc or doc.status in ("draft", "cancelled")
            or (doc.supplier_id and not doc.customer_id)):
        raise HTTPException(404, "Not found")
    return doc


@router.get("/api/public/invoices/{token}")
def public_invoice(token: str, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else 'unknown'
    rate_limit(f'public-invoice:{client_ip}', limit=60, window=60)
    doc = public_doc(db, token)
    company = db.get(Company, doc.company_id)
    # Public invoice links expose customer-facing presentation fields, never internal IDs.
    out = {
        "doc_type": doc.doc_type, "number": doc.number,
        "customer_name": doc.customer.name if doc.customer else None,
        "issue_date": doc.issue_date.isoformat() if doc.issue_date else None,
        "due_date": doc.due_date.isoformat() if doc.due_date else None,
        "currency": doc.currency, "language": doc.language,
        "status": effective_status(doc),
        "discount_percent": num(doc.discount_percent), "shipping": num(doc.shipping),
        "notes": doc.notes,
        "subtotal": num(doc.subtotal), "tax_total": num(doc.tax_total),
        "total": num(doc.total), "paid_amount": num(doc.paid_amount),
        "balance_due": num(D(doc.total) - D(doc.paid_amount)),
        "issued_at": doc.issued_at.isoformat() if doc.issued_at else None,
        "lines": [{
            "description": line.description, "quantity": float(D(line.quantity)),
            "unit_price": num(line.unit_price), "tax_rate": num(line.tax_rate),
            "discount_percent": num(line.discount_percent), "line_total": num(line.line_total),
        } for line in doc.lines],
    }
    return {"document": out, "company": {"name": company.name, "logo_url": company.logo_url,
                                         "brand_color": company.brand_color,
                                         "tax_id": company.tax_id, "email": company.email,
                                         "phone": company.phone, "address": company.address},
            "customer": {"name": doc.customer.name if doc.customer else None}}


@router.get("/api/public/invoices/{token}/pdf")
def public_pdf(token: str, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else 'unknown'
    rate_limit(f'public-invoice:{client_ip}', limit=60, window=60)
    doc = public_doc(db, token)
    data = document_pdf(db.get(Company, doc.company_id), doc)
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{doc.number}.pdf"'})
