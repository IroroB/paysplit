from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.core.dependencies import DBSession, VerifiedUser
from app.core.enums import TransactionStatus, TransactionType
from app.core.pagination import PaginatedResponse, PaginationParams
from app.modules.transactions import service
from app.modules.transactions.schemas import (
    StatementRequest,
    TransactionDetailResponse,
    TransactionResponse,
    LedgerEntryResponse,
)

router = APIRouter(prefix="/transactions", tags=["Transactions"])


@router.get("/", response_model=PaginatedResponse[TransactionResponse])
async def list_transactions(
    db: DBSession,
    current_user: VerifiedUser,
    params: PaginationParams = Depends(),
    transaction_type: TransactionType | None = Query(default=None),
    status: TransactionStatus | None = Query(default=None),
    destination_id: str | None = Query(default=None),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    search: str | None = Query(default=None),
):
    transactions, total = await service.list_transactions(
        db,
        user_id=current_user.id,
        transaction_type=transaction_type,
        status=status,
        destination_id=destination_id,
        start_date=start_date,
        end_date=end_date,
        search=search,
        page=params.page,
        page_size=params.page_size,
    )
    items = [TransactionResponse.model_validate(t) for t in transactions]
    return PaginatedResponse.build(items=items, total=total, params=params)


@router.get("/statement")
async def download_statement(
    db: DBSession,
    current_user: VerifiedUser,
    start_date: datetime = Query(...),
    end_date: datetime = Query(...),
    format: str = Query(default="pdf", pattern="^(pdf|csv)$"),
):
    """Download account statement as PDF or CSV."""
    if format == "csv":
        content = await service.generate_statement_csv(
            db, current_user.id, start_date, end_date
        )
        return Response(
            content=content,
            media_type="text/csv",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="paysplit-statement-'
                    f'{start_date.strftime("%Y%m%d")}-{end_date.strftime("%Y%m%d")}.csv"'
                )
            },
        )
    else:
        content = await service.generate_statement_pdf(
            db, current_user.id, start_date, end_date
        )
        return Response(
            content=content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="paysplit-statement-'
                    f'{start_date.strftime("%Y%m%d")}-{end_date.strftime("%Y%m%d")}.pdf"'
                )
            },
        )


@router.get("/{transaction_id}", response_model=TransactionDetailResponse)
async def get_transaction(
    transaction_id: str,
    db: DBSession,
    current_user: VerifiedUser,
):
    txn, entries = await service.get_transaction_with_entries(
        db, current_user.id, transaction_id
    )
    response = TransactionDetailResponse.model_validate(txn)
    response.ledger_entries = [LedgerEntryResponse.model_validate(e) for e in entries]
    return response


@router.get("/{transaction_id}/receipt")
async def download_receipt(
    transaction_id: str,
    db: DBSession,
    current_user: VerifiedUser,
):
    """Download a PDF receipt for a completed transaction."""
    content = await service.generate_receipt_pdf(db, current_user.id, transaction_id)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="receipt-{transaction_id}.pdf"'
        },
    )
