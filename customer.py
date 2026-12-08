"""Customer model, input validation, and customer persistence operations."""

import re
from typing import Any, Dict, Optional

from database import Database, ValidationError

_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z\s.'-]{0,99}$")
_PHONE_PATTERN = re.compile(r"^\+?\d{10,15}$")
_EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


class Customer:
    """Represents a bank customer with validated contact details."""

    def __init__(
        self,
        name: str,
        phone: str,
        email: str,
        address: str,
        customer_id: Optional[int] = None,
    ) -> None:
        """Initialize and validate a Customer instance."""
        self._customer_id = customer_id
        self.name = name
        self.phone = phone
        self.email = email
        self.address = address

    @property
    def customer_id(self) -> Optional[int]:
        """Return the database customer ID, or None if not yet persisted."""
        return self._customer_id

    @property
    def name(self) -> str:
        """Return the customer's full name."""
        return self._name

    @name.setter
    def name(self, value: str) -> None:
        self._name = self.validate_name(value)

    @property
    def phone(self) -> str:
        """Return the customer's normalized phone number."""
        return self._phone

    @phone.setter
    def phone(self, value: str) -> None:
        self._phone = self.validate_phone(value)

    @property
    def email(self) -> str:
        """Return the customer's validated email address."""
        return self._email

    @email.setter
    def email(self, value: str) -> None:
        self._email = self.validate_email(value)

    @property
    def address(self) -> str:
        """Return the customer's residential address."""
        return self._address

    @address.setter
    def address(self, value: str) -> None:
        self._address = self.validate_address(value)

    @staticmethod
    def validate_name(name: str) -> str:
        """Validate that the customer name is non-empty and properly formatted."""
        if not isinstance(name, str):
            raise ValidationError("Customer name must be text.")
        cleaned = " ".join(name.strip().split())
        if not cleaned:
            raise ValidationError("Customer name cannot be empty.")
        if len(cleaned) > 100:
            raise ValidationError("Customer name cannot exceed 100 characters.")
        if not _NAME_PATTERN.match(cleaned):
            raise ValidationError(
                "Customer name must start with a letter and contain only letters, spaces, '.', '-', or \"'\"."
            )
        return cleaned

    @staticmethod
    def validate_phone(phone: str) -> str:
        """Validate and normalize a phone number (10 to 15 digits, optional '+')."""
        if not isinstance(phone, str):
            raise ValidationError("Phone number must be text.")
        normalized = re.sub(r"[\s\-()]+", "", phone.strip())
        if not normalized or not _PHONE_PATTERN.match(normalized) or len(normalized) > 15:
            raise ValidationError(
                "Invalid phone number. Enter 10 to 15 digits (optional leading '+')."
            )
        return normalized

    @staticmethod
    def validate_email(email: str) -> str:
        """Validate email format and length."""
        if not isinstance(email, str):
            raise ValidationError("Email address must be text.")
        cleaned = email.strip().lower()
        if not cleaned or len(cleaned) > 100 or not _EMAIL_PATTERN.match(cleaned):
            raise ValidationError("Invalid email address format (example: user@example.com).")
        return cleaned

    @staticmethod
    def validate_address(address: str) -> str:
        """Validate that the address is non-empty and fits column limits."""
        if not isinstance(address, str):
            raise ValidationError("Address must be text.")
        cleaned = " ".join(address.strip().split())
        if not cleaned:
            raise ValidationError("Address cannot be empty.")
        if len(cleaned) > 200:
            raise ValidationError("Address cannot exceed 200 characters.")
        return cleaned

    def insert_with_cursor(self, cursor: Any) -> int:
        """Insert this customer using an existing transaction cursor and return customer_id."""
        query = (
            "INSERT INTO customers (name, phone, email, address) "
            "VALUES (%s, %s, %s, %s)"
        )
        cursor.execute(query, (self._name, self._phone, self._email, self._address))
        self._customer_id = int(cursor.lastrowid)
        return self._customer_id

    def save(self, db: Database) -> int:
        """Persist a new customer to MySQL inside an atomic transaction."""
        with db.transaction() as (_, cursor):
            return self.insert_with_cursor(cursor)

    @classmethod
    def get_by_id(cls, db: Database, customer_id: int) -> Optional["Customer"]:
        """Fetch a customer record by customer_id, or return None if not found."""
        query = (
            "SELECT customer_id, name, phone, email, address "
            "FROM customers WHERE customer_id = %s"
        )
        row = db.execute_query(query, (customer_id,), fetch_one=True)
        if not row:
            return None
        return cls(
            customer_id=row["customer_id"],
            name=row["name"],
            phone=row["phone"],
            email=row["email"],
            address=row["address"],
        )

    def to_dict(self) -> Dict[str, Any]:
        """Return customer fields as a plain dictionary."""
        return {
            "customer_id": self._customer_id,
            "name": self._name,
            "phone": self._phone,
            "email": self._email,
            "address": self._address,
        }

    def __str__(self) -> str:
        return (
            f"Customer(id={self._customer_id}, name={self._name!r}, "
            f"phone={self._phone!r}, email={self._email!r})"
        )
