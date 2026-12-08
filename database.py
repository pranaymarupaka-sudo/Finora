"""Database connectivity, schema setup, and transaction management for the Bank Management System."""

from contextlib import contextmanager
import os
from pathlib import Path
import re
from typing import Any, Iterator, Optional, Tuple

import mysql.connector
from mysql.connector import Error as MySQLError


class BankingError(Exception):
    """Base exception for all Bank Management System errors."""


class DatabaseError(BankingError):
    """Raised when a MySQL connection or query operation fails."""


class ValidationError(BankingError):
    """Raised when user input or business validation fails."""


class AccountNotFoundError(BankingError):
    """Raised when a requested bank account does not exist."""


class InsufficientBalanceError(BankingError):
    """Raised when an account lacks funds for a withdrawal or transfer."""


def load_env_file(env_path: Optional[Path] = None) -> None:
    """Load key=value pairs from a local .env file without overriding existing env vars."""
    target = env_path or (Path(__file__).resolve().parent / ".env")
    if not target.is_file():
        return

    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


class Database:
    """Manages MySQL connections, parameterized queries, and atomic transactions."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        user: Optional[str] = None,
        password: Optional[str] = None,
        database: Optional[str] = None,
    ) -> None:
        """Initialize database configuration from explicit args or environment variables."""
        load_env_file()

        self._host = host or os.getenv("DB_HOST", "localhost")
        raw_port = port if port is not None else os.getenv("DB_PORT", "3306")
        try:
            self._port = int(raw_port)
        except (TypeError, ValueError) as exc:
            raise DatabaseError(f"Invalid DB_PORT value: {raw_port!r}") from exc

        self._user = user or os.getenv("DB_USER", "root")
        self._password = password if password is not None else os.getenv("DB_PASSWORD", "")
        db_name = database or os.getenv("DB_NAME", "bank_management")
        if not re.fullmatch(r"[A-Za-z0-9_]+", db_name):
            raise DatabaseError(f"Invalid DB_NAME value: {db_name!r}")
        self._database = db_name

    @property
    def host(self) -> str:
        """Return configured MySQL host."""
        return self._host

    @property
    def port(self) -> int:
        """Return configured MySQL port."""
        return self._port

    @property
    def user(self) -> str:
        """Return configured MySQL username."""
        return self._user

    @property
    def database_name(self) -> str:
        """Return configured MySQL database name."""
        return self._database

    def __repr__(self) -> str:
        return (
            f"Database(host={self._host!r}, port={self._port}, "
            f"user={self._user!r}, database={self._database!r})"
        )

    def connect(self, use_database: bool = True) -> Any:
        """Open and return a new MySQL connection with autocommit disabled."""
        config = {
            "host": self._host,
            "port": self._port,
            "user": self._user,
            "password": self._password,
            "autocommit": False,
        }
        if use_database:
            config["database"] = self._database

        try:
            return mysql.connector.connect(**config)
        except MySQLError as exc:
            raise DatabaseError(
                f"Failed to connect to MySQL at {self._host}:{self._port} "
                f"(database={self._database!r}): {exc}"
            ) from exc

    @contextmanager
    def transaction(self, dictionary: bool = True) -> Iterator[Tuple[Any, Any]]:
        """Provide an explicit MySQL START TRANSACTION / COMMIT / ROLLBACK block."""
        connection = None
        cursor = None
        try:
            connection = self.connect(use_database=True)
            cursor = connection.cursor(dictionary=dictionary)
            cursor.execute("START TRANSACTION")
            yield connection, cursor
            connection.commit()
        except MySQLError as exc:
            if connection is not None:
                try:
                    connection.rollback()
                except MySQLError:
                    pass
            raise DatabaseError(f"Database transaction failed and was rolled back: {exc}") from exc
        except Exception:
            if connection is not None:
                try:
                    connection.rollback()
                except MySQLError:
                    pass
            raise
        finally:
            if cursor is not None:
                cursor.close()
            if connection is not None and connection.is_connected():
                connection.close()

    def execute_query(
        self,
        query: str,
        params: Optional[Tuple[Any, ...]] = None,
        fetch_one: bool = False,
        fetch_all: bool = False,
        commit: bool = False,
        dictionary: bool = True,
    ) -> Any:
        """Execute a single parameterized SQL query and safely close resources."""
        connection = None
        cursor = None
        try:
            connection = self.connect(use_database=True)
            cursor = connection.cursor(dictionary=dictionary)
            cursor.execute(query, params or ())

            if commit:
                connection.commit()

            if fetch_one:
                return cursor.fetchone()
            if fetch_all:
                return cursor.fetchall()
            return cursor.lastrowid if commit else cursor.rowcount
        except MySQLError as exc:
            if commit and connection is not None:
                try:
                    connection.rollback()
                except MySQLError:
                    pass
            raise DatabaseError(f"Database query error: {exc}") from exc
        finally:
            if cursor is not None:
                cursor.close()
            if connection is not None and connection.is_connected():
                connection.close()

    def test_connection(self) -> bool:
        """Verify that the configured MySQL database is reachable."""
        row = self.execute_query("SELECT 1 AS ok", fetch_one=True)
        return bool(row and row.get("ok") == 1)

    def initialize_schema(self) -> None:
        """Create the bank_management database and required tables if they do not exist."""
        schema_statements = [
            f"CREATE DATABASE IF NOT EXISTS `{self._database}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci",
            f"USE `{self._database}`",
            """
            CREATE TABLE IF NOT EXISTS customers (
                customer_id INT PRIMARY KEY AUTO_INCREMENT,
                name VARCHAR(100) NOT NULL,
                phone VARCHAR(15) NOT NULL,
                email VARCHAR(100) NOT NULL,
                address VARCHAR(200) NOT NULL,
                INDEX idx_customers_phone (phone),
                INDEX idx_customers_email (email)
            ) ENGINE=InnoDB
            """,
            """
            CREATE TABLE IF NOT EXISTS accounts (
                account_no BIGINT PRIMARY KEY,
                customer_id INT NOT NULL,
                account_type VARCHAR(30) NOT NULL,
                balance DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
                CONSTRAINT fk_accounts_customer
                    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
                    ON DELETE RESTRICT
                    ON UPDATE CASCADE,
                CONSTRAINT chk_accounts_type
                    CHECK (account_type IN ('Savings', 'Current')),
                CONSTRAINT chk_accounts_balance
                    CHECK (balance >= 0.00),
                INDEX idx_accounts_customer_id (customer_id)
            ) ENGINE=InnoDB
            """,
            """
            CREATE TABLE IF NOT EXISTS transactions (
                transaction_id INT PRIMARY KEY AUTO_INCREMENT,
                account_no BIGINT NOT NULL,
                transaction_type VARCHAR(20) NOT NULL,
                amount DECIMAL(12, 2) NOT NULL,
                transaction_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT fk_transactions_account
                    FOREIGN KEY (account_no) REFERENCES accounts(account_no)
                    ON DELETE RESTRICT
                    ON UPDATE CASCADE,
                CONSTRAINT chk_transactions_type
                    CHECK (transaction_type IN ('DEPOSIT', 'WITHDRAWAL', 'TRANSFER_OUT', 'TRANSFER_IN')),
                CONSTRAINT chk_transactions_amount
                    CHECK (amount > 0.00),
                INDEX idx_transactions_account_date (account_no, transaction_date)
            ) ENGINE=InnoDB
            """,
        ]

        connection = None
        cursor = None
        try:
            connection = self.connect(use_database=False)
            cursor = connection.cursor()
            for stmt in schema_statements:
                cursor.execute(stmt)
            connection.commit()
        except MySQLError as exc:
            if connection is not None:
                try:
                    connection.rollback()
                except MySQLError:
                    pass
            raise DatabaseError(f"Failed to initialize database schema: {exc}") from exc
        finally:
            if cursor is not None:
                cursor.close()
            if connection is not None and connection.is_connected():
                connection.close()
