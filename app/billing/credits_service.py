from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.credit_account import CreditAccount
from app.models.credit_transaction import CreditTransaction


def get_or_create_credit_account(db: Session, company_id: int) -> CreditAccount:
    """Fetch a company's CreditAccount or create one with zero balance."""
    account = (
        db.query(CreditAccount)
        .filter(CreditAccount.company_id == company_id)
        .first()
    )
    if not account:
        account = CreditAccount(company_id=company_id, balance=0)
        db.add(account)
        db.flush()
    return account


def apply_credit_change(
    db: Session,
    *,
    company_id: int,
    delta: int,
    transaction_type: str,
    description: str | None = None,
    reference_type: str | None = None,
    reference_id: int | None = None,
    created_by: int | None = None,
) -> tuple[CreditAccount, CreditTransaction]:
    """Adjust a company's credit balance and record a CreditTransaction."""
    account = get_or_create_credit_account(db, company_id)
    new_balance = account.balance + delta
    if new_balance < 0:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Insufficient credit balance. Available: {account.balance}, "
                f"required: {abs(delta)}"
            ),
        )

    account.balance = new_balance
    tx = CreditTransaction(
        company_id=company_id,
        credit_account_id=account.id,
        transaction_type=transaction_type,
        amount=delta,
        balance_after=new_balance,
        description=description,
        reference_type=reference_type,
        reference_id=reference_id,
        created_by=created_by,
    )
    db.add(tx)
    db.flush()
    return account, tx
