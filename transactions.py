"""Transaction model, atomic money transfers, and transaction history queries."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from account import (
    MAX_MONEY_VALUE,
    TWO_PLACES,
    parse_account_number,
    parse_positive_amount,
)
from database import (
    AccountNotFoundError,
    Database,
    InsufficientBalanceError,
    ValidationError,
)


class Transaction:
    """Represents a banking transaction and provides transfer/history operations."""

    ALLOWED_TYPES = ("DEPOSIT", "WITHDRAWAL", "TRANSFER_OUT", "TRANSFER_IN")

    def __init__(
        self,
        account_no: int,
        transaction_type: str,
        amount: Decimal,
        transaction_id: Optional[int] = None,
        transaction_date: Optional[datetime] = None,
    ) -> None:
        """Initialize a Transaction record."""
        if transaction_type not in self.ALLOWED_TYPES:
            raise ValidationError(f"Unsupported transaction type: {transaction_type!r}")
        self._transaction_id = transaction_id
        self._account_no = parse_account_number(account_no)
        self._transaction_type = transaction_type
        self._amount = Decimal(amount).quantize(TWO_PLACES)
        self._transaction_date = transaction_date

    @property
    def transaction_id(self) -> Optional[int]:
        """Return the auto-incremented transaction ID."""
        return self._transaction_id

    @property
    def account_no(self) -> int:
        """Return the associated bank account number."""
        return self._account_no

    @property
    def transaction_type(self) -> str:
        """Return the transaction type (DEPOSIT, WITHDRAWAL, TRANSFER_OUT, TRANSFER_IN)."""
        return self._transaction_type

    @property
    def amount(self) -> Decimal:
        """Return the transaction amount."""
        return self._amount

    @property
    def transaction_date(self) -> Optional[datetime]:
        """Return the timestamp when the transaction occurred."""
        return self._transaction_date

    @classmethod
    def transfer_money(
        cls,
        db: Database,
        raw_sender_no: Any,
        raw_receiver_no: Any,
        raw_amount: Any,
    ) -> Dict[str, Any]:
        """Atomically transfer funds between two distinct accounts using COMMIT/ROLLBACK."""
        sender_no = parse_account_number(raw_sender_no)
        receiver_no = parse_account_number(raw_receiver_no)

        if sender_no == receiver_no:
            raise ValidationError("Cannot transfer money to the same account.")

        amount = parse_positive_amount(raw_amount)

        with db.transaction() as (_, cursor):
            # Lock rows in sorted account_no order to prevent deadlocks.
            first_no, second_no = sorted((sender_no, receiver_no))
            cursor.execute(
                "SELECT account_no, balance FROM accounts "
                "WHERE account_no IN (%s, %s) ORDER BY account_no FOR UPDATE",
                (first_no, second_no),
            )
            rows = cursor.fetchall()
            balances = {
                int(row["account_no"]): Decimal(row["balance"]).quantize(TWO_PLACES)
                for row in rows
            }

            if sender_no not in balances:
                raise AccountNotFoundError(f"Sender account {sender_no} was not found.")
            if receiver_no not in balances:
                raise AccountNotFoundError(f"Receiver account {receiver_no} was not found.")

            sender_balance = balances[sender_no]
            receiver_balance = balances[receiver_no]

            if sender_balance < amount:
                raise InsufficientBalanceError(
                    f"Insufficient balance in sender account. Available: {sender_balance:.2f}"
                )

            new_sender_balance = (sender_balance - amount).quantize(TWO_PLACES)
            new_receiver_balance = (receiver_balance + amount).quantize(TWO_PLACES)
            if new_receiver_balance > MAX_MONEY_VALUE:
                raise ValidationError(
                    "Transfer would exceed the receiver account's maximum balance limit."
                )

            cursor.execute(
                "UPDATE accounts SET balance = %s WHERE account_no = %s",
                (new_sender_balance, sender_no),
            )
            cursor.execute(
                "UPDATE accounts SET balance = %s WHERE account_no = %s",
                (new_receiver_balance, receiver_no),
            )
            cursor.execute(
                "INSERT INTO transactions (account_no, transaction_type, amount) "
                "VALUES (%s, %s, %s)",
                (sender_no, "TRANSFER_OUT", amount),
            )
            cursor.execute(
                "INSERT INTO transactions (account_no, transaction_type, amount) "
                "VALUES (%s, %s, %s)",
                (receiver_no, "TRANSFER_IN", amount),
            )

        return {
            "sender_account_no": sender_no,
            "receiver_account_no": receiver_no,
            "amount": amount,
            "sender_balance": new_sender_balance,
            "receiver_balance": new_receiver_balance,
        }

    @classmethod
    def get_transaction_history(
        cls,
        db: Database,
        raw_account_no: Any,
    ) -> List["Transaction"]:
        """Fetch all transactions for an account ordered from newest to oldest."""
        account_no = parse_account_number(raw_account_no)

        account_exists = db.execute_query(
            "SELECT 1 FROM accounts WHERE account_no = %s",
            (account_no,),
            fetch_one=True,
        )
        if not account_exists:
            raise AccountNotFoundError(f"Account number {account_no} was not found.")

        query = (
            "SELECT transaction_id, account_no, transaction_type, amount, transaction_date "
            "FROM transactions "
            "WHERE account_no = %s "
            "ORDER BY transaction_date DESC, transaction_id DESC"
        )
        rows = db.execute_query(query, (account_no,), fetch_all=True) or []

        return [
            cls(
                transaction_id=row["transaction_id"],
                account_no=row["account_no"],
                transaction_type=row["transaction_type"],
                amount=Decimal(row["amount"]),
                transaction_date=row["transaction_date"],
            )
            for row in rows
        ]

    def to_dict(self) -> Dict[str, Any]:
        """Return transaction fields as a plain dictionary."""
        return {
            "transaction_id": self._transaction_id,
            "account_no": self._account_no,
            "transaction_type": self._transaction_type,
            "amount": self._amount,
            "transaction_date": self._transaction_date,
        }

    def __str__(self) -> str:
        date_str = (
            self._transaction_date.strftime("%Y-%m-%d %H:%M:%S")
            if isinstance(self._transaction_date, datetime)
            else str(self._transaction_date or "")
        )
        return (
            f"Transaction(id={self._transaction_id}, account={self._account_no}, "
            f"type={self._transaction_type}, amount={self._amount:.2f}, date={date_str})"
        )
