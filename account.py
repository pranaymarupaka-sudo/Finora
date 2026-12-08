"""Account models, validation helpers, and account CRUD/balance operations."""

from decimal import Decimal, InvalidOperation
import secrets
from typing import Any, Dict

from customer import Customer
from database import (
    AccountNotFoundError,
    Database,
    InsufficientBalanceError,
    ValidationError,
)

MAX_ACCOUNT_NUMBER = 9_223_372_036_854_775_807
MAX_MONEY_VALUE = Decimal("9999999999.99")
TWO_PLACES = Decimal("0.01")


def parse_account_number(raw_account_no: Any) -> int:
    """Parse and validate a positive integer bank account number."""
    if isinstance(raw_account_no, bool):
        raise ValidationError("Invalid account number.")

    if isinstance(raw_account_no, int):
        account_no = raw_account_no
    elif isinstance(raw_account_no, str):
        cleaned = raw_account_no.strip()
        if not cleaned or not cleaned.isdigit():
            raise ValidationError("Account number must contain digits only.")
        account_no = int(cleaned)
    else:
        raise ValidationError("Account number must be a positive integer.")

    if account_no <= 0 or account_no > MAX_ACCOUNT_NUMBER:
        raise ValidationError("Invalid account number range.")
    return account_no


def parse_positive_amount(raw_amount: Any) -> Decimal:
    """Parse and validate a strictly positive monetary amount with up to 2 decimals."""
    if isinstance(raw_amount, bool):
        raise ValidationError("Invalid amount.")

    try:
        if isinstance(raw_amount, Decimal):
            amount = raw_amount
        elif isinstance(raw_amount, (int, float)):
            amount = Decimal(str(raw_amount))
        elif isinstance(raw_amount, str):
            cleaned = raw_amount.strip()
            if not cleaned:
                raise ValidationError("Amount cannot be empty.")
            amount = Decimal(cleaned)
        else:
            raise ValidationError("Amount must be a valid number.")
    except InvalidOperation as exc:
        raise ValidationError("Invalid amount. Please enter a valid numeric value.") from exc

    if not amount.is_finite():
        raise ValidationError("Amount must be a finite number.")
    if amount <= Decimal("0.00"):
        raise ValidationError("Amount must be greater than zero.")
    if amount.as_tuple().exponent < -2:
        raise ValidationError("Amount cannot have more than 2 decimal places.")
    if amount > MAX_MONEY_VALUE:
        raise ValidationError("Amount exceeds the maximum supported limit.")

    return amount.quantize(TWO_PLACES)


def validate_account_type(account_type: str) -> str:
    """Validate and normalize the account type ('Savings' or 'Current')."""
    if not isinstance(account_type, str):
        raise ValidationError("Account type must be text.")
    normalized = account_type.strip().capitalize()
    if normalized not in Account.ALLOWED_TYPES:
        raise ValidationError("Account type must be either 'Savings' or 'Current'.")
    return normalized


class Account:
    """Base bank account entity and database operations."""

    ALLOWED_TYPES = ("Savings", "Current")
    DEFAULT_DESCRIPTION = "Standard bank account."

    def __init__(
        self,
        account_no: int,
        customer_id: int,
        account_type: str,
        balance: Decimal = Decimal("0.00"),
    ) -> None:
        """Initialize an Account instance."""
        self._account_no = parse_account_number(account_no)
        self._customer_id = int(customer_id)
        self._account_type = validate_account_type(account_type)
        self._balance = Decimal(balance).quantize(TWO_PLACES)

    @property
    def account_no(self) -> int:
        """Return the unique account number."""
        return self._account_no

    @property
    def customer_id(self) -> int:
        """Return the owning customer's ID."""
        return self._customer_id

    @property
    def account_type(self) -> str:
        """Return the account type ('Savings' or 'Current')."""
        return self._account_type

    @property
    def balance(self) -> Decimal:
        """Return the account balance as a 2-decimal Decimal."""
        return self._balance

    def get_account_description(self) -> str:
        """Return a human-readable summary of the account rules."""
        return self.DEFAULT_DESCRIPTION

    @classmethod
    def from_type(
        cls,
        account_no: int,
        customer_id: int,
        account_type: str,
        balance: Decimal = Decimal("0.00"),
    ) -> "Account":
        """Instantiate the appropriate Account subclass based on account_type."""
        normalized = validate_account_type(account_type)
        subclass_map = {
            "Savings": SavingsAccount,
            "Current": CurrentAccount,
        }
        target_cls = subclass_map[normalized]
        return target_cls(
            account_no=account_no,
            customer_id=customer_id,
            balance=balance,
        )

    @staticmethod
    def generate_unique_account_number(db: Database, cursor: Any = None) -> int:
        """Generate a unique 10-digit account number not present in the accounts table."""
        for _ in range(25):
            candidate = 1_000_000_000 + secrets.randbelow(9_000_000_000)
            if cursor is not None:
                cursor.execute(
                    "SELECT 1 FROM accounts WHERE account_no = %s",
                    (candidate,),
                )
                exists = cursor.fetchone()
            else:
                exists = db.execute_query(
                    "SELECT 1 FROM accounts WHERE account_no = %s",
                    (candidate,),
                    fetch_one=True,
                )
            if not exists:
                return candidate
        raise ValidationError("Unable to generate a unique account number. Please try again.")

    @classmethod
    def create_account(
        cls,
        db: Database,
        customer: Customer,
        account_type: str,
    ) -> "Account":
        """Create a customer and bank account with zero initial balance atomically."""
        if not isinstance(customer, Customer):
            raise ValidationError("A valid Customer object is required.")
        normalized_type = validate_account_type(account_type)
        initial_balance = Decimal("0.00")

        with db.transaction() as (_, cursor):
            customer_id = customer.insert_with_cursor(cursor)
            account_no = cls.generate_unique_account_number(db, cursor=cursor)

            insert_account_sql = (
                "INSERT INTO accounts (account_no, customer_id, account_type, balance) "
                "VALUES (%s, %s, %s, %s)"
            )
            cursor.execute(
                insert_account_sql,
                (account_no, customer_id, normalized_type, initial_balance),
            )

        return cls.from_type(
            account_no=account_no,
            customer_id=customer_id,
            account_type=normalized_type,
            balance=initial_balance,
        )

    @classmethod
    def get_account_details(cls, db: Database, raw_account_no: Any) -> Dict[str, Any]:
        """Retrieve combined account and customer information by account number."""
        account_no = parse_account_number(raw_account_no)
        query = (
            "SELECT a.account_no, a.customer_id, a.account_type, a.balance, "
            "c.name, c.phone, c.email, c.address "
            "FROM accounts a "
            "INNER JOIN customers c ON a.customer_id = c.customer_id "
            "WHERE a.account_no = %s"
        )
        row = db.execute_query(query, (account_no,), fetch_one=True)
        if not row:
            raise AccountNotFoundError(f"Account number {account_no} was not found.")

        row["balance"] = Decimal(row["balance"]).quantize(TWO_PLACES)
        return row

    @classmethod
    def check_balance(cls, db: Database, raw_account_no: Any) -> Decimal:
        """Return the current balance for a valid existing account."""
        account_no = parse_account_number(raw_account_no)
        query = "SELECT balance FROM accounts WHERE account_no = %s"
        row = db.execute_query(query, (account_no,), fetch_one=True)
        if not row:
            raise AccountNotFoundError(f"Account number {account_no} was not found.")
        return Decimal(row["balance"]).quantize(TWO_PLACES)

    @classmethod
    def deposit(cls, db: Database, raw_account_no: Any, raw_amount: Any) -> Decimal:
        """Deposit a positive amount into an account and log a DEPOSIT transaction."""
        account_no = parse_account_number(raw_account_no)
        amount = parse_positive_amount(raw_amount)

        with db.transaction() as (_, cursor):
            cursor.execute(
                "SELECT balance FROM accounts WHERE account_no = %s FOR UPDATE",
                (account_no,),
            )
            row = cursor.fetchone()
            if not row:
                raise AccountNotFoundError(f"Account number {account_no} was not found.")

            current_balance = Decimal(row["balance"]).quantize(TWO_PLACES)
            new_balance = (current_balance + amount).quantize(TWO_PLACES)
            if new_balance > MAX_MONEY_VALUE:
                raise ValidationError("Deposit would exceed the maximum account balance limit.")

            cursor.execute(
                "UPDATE accounts SET balance = %s WHERE account_no = %s",
                (new_balance, account_no),
            )
            cursor.execute(
                "INSERT INTO transactions (account_no, transaction_type, amount) "
                "VALUES (%s, %s, %s)",
                (account_no, "DEPOSIT", amount),
            )

        return new_balance

    @classmethod
    def withdraw(cls, db: Database, raw_account_no: Any, raw_amount: Any) -> Decimal:
        """Withdraw a positive amount if sufficient balance exists and log WITHDRAWAL."""
        account_no = parse_account_number(raw_account_no)
        amount = parse_positive_amount(raw_amount)

        with db.transaction() as (_, cursor):
            cursor.execute(
                "SELECT balance FROM accounts WHERE account_no = %s FOR UPDATE",
                (account_no,),
            )
            row = cursor.fetchone()
            if not row:
                raise AccountNotFoundError(f"Account number {account_no} was not found.")

            current_balance = Decimal(row["balance"]).quantize(TWO_PLACES)
            if current_balance < amount:
                raise InsufficientBalanceError(
                    f"Insufficient balance. Available balance: {current_balance:.2f}"
                )

            new_balance = (current_balance - amount).quantize(TWO_PLACES)
            cursor.execute(
                "UPDATE accounts SET balance = %s WHERE account_no = %s",
                (new_balance, account_no),
            )
            cursor.execute(
                "INSERT INTO transactions (account_no, transaction_type, amount) "
                "VALUES (%s, %s, %s)",
                (account_no, "WITHDRAWAL", amount),
            )

        return new_balance

    def __str__(self) -> str:
        return (
            f"{self._account_type}Account(no={self._account_no}, "
            f"customer_id={self._customer_id}, balance={self._balance:.2f})"
        )


class SavingsAccount(Account):
    """Savings account intended for personal deposits and everyday banking."""

    DEFAULT_DESCRIPTION = "Savings account with zero minimum opening balance."

    def __init__(
        self,
        account_no: int,
        customer_id: int,
        balance: Decimal = Decimal("0.00"),
    ) -> None:
        super().__init__(
            account_no=account_no,
            customer_id=customer_id,
            account_type="Savings",
            balance=balance,
        )


class CurrentAccount(Account):
    """Current account intended for frequent business or day-to-day transactions."""

    DEFAULT_DESCRIPTION = "Current account designed for frequent transactions."

    def __init__(
        self,
        account_no: int,
        customer_id: int,
        balance: Decimal = Decimal("0.00"),
    ) -> None:
        super().__init__(
            account_no=account_no,
            customer_id=customer_id,
            account_type="Current",
            balance=balance,
        )
