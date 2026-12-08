"""Automated test suite for the Bank Management System.

Covers all scenarios from Section 12 using a transactional in-memory MySQL
simulator (verifying SQL queries, parameters, START TRANSACTION/COMMIT/ROLLBACK,
and cursor/connection cleanup), plus optional live MySQL tests when
RUN_LIVE_MYSQL_TESTS=1 is set.
"""

import copy
from datetime import datetime
from decimal import Decimal
import os
import unittest
from unittest.mock import patch

from mysql.connector import Error as MySQLError

from account import Account, CurrentAccount, SavingsAccount
from customer import Customer
from database import (
    AccountNotFoundError,
    Database,
    DatabaseError,
    InsufficientBalanceError,
    ValidationError,
)
from main import BankManagementSystem
from transactions import Transaction


class InMemoryMySQLState:
    """Simulates MySQL tables and transactional snapshots for testing."""

    def __init__(self, fail_on_sql_substring: str = "") -> None:
        self.customers = {}
        self.accounts = {}
        self.transactions = []
        self.next_customer_id = 1
        self.next_transaction_id = 1
        self.fail_on_sql_substring = fail_on_sql_substring
        self.event_log = []


class FakeCursor:
    """Simulates a mysql-connector cursor supporting parameterized queries."""

    def __init__(self, connection: "FakeConnection", dictionary: bool = True) -> None:
        self._conn = connection
        self._dictionary = dictionary
        self._results = []
        self.lastrowid = None
        self.rowcount = 0
        self.closed = False

    def execute(self, query: str, params=()) -> None:
        normalized = " ".join(query.strip().split())
        self._conn.state.event_log.append((normalized, params))

        if (
            self._conn.state.fail_on_sql_substring
            and self._conn.state.fail_on_sql_substring in normalized
        ):
            raise MySQLError("Simulated MySQL query failure")

        store = self._conn.working_store
        upper = normalized.upper()

        if upper == "START TRANSACTION":
            self._conn.begin_snapshot()
            self._results = []
            self.rowcount = 0
            return

        if upper.startswith("SELECT 1 AS OK"):
            self._results = [{"ok": 1}]
            self.rowcount = 1
            return

        if upper.startswith("INSERT INTO CUSTOMERS"):
            name, phone, email, address = params
            cid = store["next_customer_id"]
            store["next_customer_id"] += 1
            store["customers"][cid] = {
                "customer_id": cid,
                "name": name,
                "phone": phone,
                "email": email,
                "address": address,
            }
            self.lastrowid = cid
            self.rowcount = 1
            self._results = []
            return

        if upper.startswith("SELECT CUSTOMER_ID, NAME, PHONE, EMAIL, ADDRESS FROM CUSTOMERS"):
            cid = params[0]
            row = store["customers"].get(cid)
            self._results = [copy.deepcopy(row)] if row else []
            self.rowcount = len(self._results)
            return

        if upper.startswith("SELECT 1 FROM ACCOUNTS WHERE ACCOUNT_NO"):
            account_no = int(params[0])
            exists = account_no in store["accounts"]
            self._results = [{"1": 1}] if exists else []
            self.rowcount = len(self._results)
            return

        if upper.startswith("INSERT INTO ACCOUNTS"):
            account_no, customer_id, account_type, balance = params
            account_no = int(account_no)
            if account_no in store["accounts"]:
                raise MySQLError("Duplicate entry for PRIMARY key")
            store["accounts"][account_no] = {
                "account_no": account_no,
                "customer_id": int(customer_id),
                "account_type": account_type,
                "balance": Decimal(balance),
            }
            self.rowcount = 1
            self._results = []
            return

        if "INNER JOIN CUSTOMERS C ON A.CUSTOMER_ID = C.CUSTOMER_ID" in upper:
            account_no = int(params[0])
            acct = store["accounts"].get(account_no)
            if not acct:
                self._results = []
            else:
                cust = store["customers"][acct["customer_id"]]
                self._results = [{
                    "account_no": acct["account_no"],
                    "customer_id": acct["customer_id"],
                    "account_type": acct["account_type"],
                    "balance": acct["balance"],
                    "name": cust["name"],
                    "phone": cust["phone"],
                    "email": cust["email"],
                    "address": cust["address"],
                }]
            self.rowcount = len(self._results)
            return

        if upper.startswith("SELECT BALANCE FROM ACCOUNTS WHERE ACCOUNT_NO"):
            account_no = int(params[0])
            acct = store["accounts"].get(account_no)
            self._results = [{"balance": acct["balance"]}] if acct else []
            self.rowcount = len(self._results)
            return

        if upper.startswith("SELECT ACCOUNT_NO, BALANCE FROM ACCOUNTS WHERE ACCOUNT_NO IN"):
            acc1, acc2 = int(params[0]), int(params[1])
            found = []
            for acc_no in sorted({acc1, acc2}):
                if acc_no in store["accounts"]:
                    found.append({
                        "account_no": acc_no,
                        "balance": store["accounts"][acc_no]["balance"],
                    })
            self._results = found
            self.rowcount = len(found)
            return

        if upper.startswith("UPDATE ACCOUNTS SET BALANCE = %S WHERE ACCOUNT_NO = %S"):
            new_balance, account_no = Decimal(params[0]), int(params[1])
            if account_no not in store["accounts"]:
                self.rowcount = 0
            else:
                store["accounts"][account_no]["balance"] = new_balance
                self.rowcount = 1
            self._results = []
            return

        if upper.startswith("INSERT INTO TRANSACTIONS"):
            account_no, txn_type, amount = int(params[0]), params[1], Decimal(params[2])
            tid = store["next_transaction_id"]
            store["next_transaction_id"] += 1
            store["transactions"].append({
                "transaction_id": tid,
                "account_no": account_no,
                "transaction_type": txn_type,
                "amount": amount,
                "transaction_date": datetime(2026, 12, 8, 15, 0, tid),
            })
            self.lastrowid = tid
            self.rowcount = 1
            self._results = []
            return

        if upper.startswith("SELECT TRANSACTION_ID, ACCOUNT_NO, TRANSACTION_TYPE"):
            account_no = int(params[0])
            matching = [
                copy.deepcopy(row)
                for row in store["transactions"]
                if row["account_no"] == account_no
            ]
            matching.sort(
                key=lambda r: (r["transaction_date"], r["transaction_id"]),
                reverse=True,
            )
            self._results = matching
            self.rowcount = len(matching)
            return

        raise AssertionError(f"Unexpected SQL query in test simulator: {normalized}")

    def fetchone(self):
        return self._results[0] if self._results else None

    def fetchall(self):
        return list(self._results)

    def close(self) -> None:
        self.closed = True


class FakeConnection:
    """Simulates a mysql-connector connection with commit/rollback/close tracking."""

    def __init__(self, state: InMemoryMySQLState) -> None:
        self.state = state
        self.connected = True
        self.committed_count = 0
        self.rolled_back_count = 0
        self.cursors = []
        self._snapshot = None
        self.working_store = self._export_state()

    def _export_state(self):
        return {
            "customers": copy.deepcopy(self.state.customers),
            "accounts": copy.deepcopy(self.state.accounts),
            "transactions": copy.deepcopy(self.state.transactions),
            "next_customer_id": self.state.next_customer_id,
            "next_transaction_id": self.state.next_transaction_id,
        }

    def begin_snapshot(self) -> None:
        self._snapshot = self._export_state()
        self.working_store = copy.deepcopy(self._snapshot)

    def cursor(self, dictionary: bool = True) -> FakeCursor:
        cur = FakeCursor(self, dictionary=dictionary)
        self.cursors.append(cur)
        return cur

    def commit(self) -> None:
        self.state.customers = copy.deepcopy(self.working_store["customers"])
        self.state.accounts = copy.deepcopy(self.working_store["accounts"])
        self.state.transactions = copy.deepcopy(self.working_store["transactions"])
        self.state.next_customer_id = self.working_store["next_customer_id"]
        self.state.next_transaction_id = self.working_store["next_transaction_id"]
        self.committed_count += 1
        self.state.event_log.append(("COMMIT", ()))

    def rollback(self) -> None:
        if self._snapshot is not None:
            self.working_store = copy.deepcopy(self._snapshot)
        self.rolled_back_count += 1
        self.state.event_log.append(("ROLLBACK", ()))

    def is_connected(self) -> bool:
        return self.connected

    def close(self) -> None:
        self.connected = False


class SimulatedDatabase(Database):
    """Database subclass backed by InMemoryMySQLState for deterministic unit testing."""

    def __init__(self, state: InMemoryMySQLState) -> None:
        super().__init__(host="localhost", port=3306, user="test", password="", database="bank_management")
        self.state = state
        self.connections = []

    def connect(self, use_database: bool = True):
        conn = FakeConnection(self.state)
        self.connections.append(conn)
        return conn


class TestBankManagementSystem(unittest.TestCase):
    """Tests covering all modules, validations, transactions, and CLI workflows."""

    def setUp(self) -> None:
        self.state = InMemoryMySQLState()
        self.db = SimulatedDatabase(self.state)

    def _create_sample_account(self, name="Aarav Sharma", account_type="Savings"):
        customer = Customer(
            name=name,
            phone="+919876543210",
            email=f"{name.lower().replace(' ', '.')}@example.com",
            address="123 MG Road, Bengaluru",
        )
        return Account.create_account(self.db, customer, account_type)

    def test_1_create_new_account_and_oop_types(self) -> None:
        savings = self._create_sample_account("Priya Nair", "Savings")
        current = self._create_sample_account("Rohan Mehta", "Current")

        self.assertIsInstance(savings, SavingsAccount)
        self.assertIsInstance(current, CurrentAccount)
        self.assertEqual(savings.balance, Decimal("0.00"))
        self.assertEqual(current.balance, Decimal("0.00"))
        self.assertNotEqual(savings.account_no, current.account_no)
        self.assertIn("Savings", savings.get_account_description())
        self.assertIn("Current", current.get_account_description())

        # Ensure every opened connection and cursor was closed properly
        for conn in self.db.connections:
            self.assertFalse(conn.is_connected())
            self.assertTrue(all(cur.closed for cur in conn.cursors))

    def test_2_search_and_view_existing_and_missing_account(self) -> None:
        created = self._create_sample_account("Ananya Verma", "Savings")
        details = Account.get_account_details(self.db, created.account_no)

        self.assertEqual(details["account_no"], created.account_no)
        self.assertEqual(details["name"], "Ananya Verma")
        self.assertEqual(details["account_type"], "Savings")
        self.assertEqual(details["balance"], Decimal("0.00"))

        with self.assertRaises(AccountNotFoundError):
            Account.get_account_details(self.db, 9999999999)

    def test_3_deposit_money(self) -> None:
        acc = self._create_sample_account("Vikram Rao", "Savings")
        updated = Account.deposit(self.db, acc.account_no, "1500.50")

        self.assertEqual(updated, Decimal("1500.50"))
        self.assertEqual(Account.check_balance(self.db, acc.account_no), Decimal("1500.50"))

        history = Transaction.get_transaction_history(self.db, acc.account_no)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].transaction_type, "DEPOSIT")
        self.assertEqual(history[0].amount, Decimal("1500.50"))

    def test_4_withdraw_sufficient_balance(self) -> None:
        acc = self._create_sample_account("Neha Kapoor", "Savings")
        Account.deposit(self.db, acc.account_no, "1000.00")

        remaining = Account.withdraw(self.db, acc.account_no, "350.25")
        self.assertEqual(remaining, Decimal("649.75"))
        self.assertEqual(Account.check_balance(self.db, acc.account_no), Decimal("649.75"))

    def test_5_withdraw_insufficient_balance_rolls_back(self) -> None:
        acc = self._create_sample_account("Kabir Das", "Savings")
        Account.deposit(self.db, acc.account_no, "200.00")

        with self.assertRaises(InsufficientBalanceError):
            Account.withdraw(self.db, acc.account_no, "500.00")

        self.assertEqual(Account.check_balance(self.db, acc.account_no), Decimal("200.00"))
        history = Transaction.get_transaction_history(self.db, acc.account_no)
        self.assertEqual(len(history), 1)  # Only the initial deposit

    def test_6_transfer_money_between_accounts_atomic(self) -> None:
        sender = self._create_sample_account("Sender User", "Savings")
        receiver = self._create_sample_account("Receiver User", "Current")
        Account.deposit(self.db, sender.account_no, "2500.00")

        result = Transaction.transfer_money(self.db, sender.account_no, receiver.account_no, "750.00")
        self.assertEqual(result["sender_balance"], Decimal("1750.00"))
        self.assertEqual(result["receiver_balance"], Decimal("750.00"))
        self.assertEqual(Account.check_balance(self.db, sender.account_no), Decimal("1750.00"))
        self.assertEqual(Account.check_balance(self.db, receiver.account_no), Decimal("750.00"))

        sender_history = Transaction.get_transaction_history(self.db, sender.account_no)
        receiver_history = Transaction.get_transaction_history(self.db, receiver.account_no)
        self.assertEqual(sender_history[0].transaction_type, "TRANSFER_OUT")
        self.assertEqual(receiver_history[0].transaction_type, "TRANSFER_IN")

        # Verify START TRANSACTION and COMMIT occurred
        commands = [entry[0] for entry in self.state.event_log]
        self.assertIn("START TRANSACTION", commands)
        self.assertIn("COMMIT", commands)

    def test_7_invalid_transfers_and_failure_rollback(self) -> None:
        acc1 = self._create_sample_account("Alice", "Savings")
        acc2 = self._create_sample_account("Bob", "Savings")
        Account.deposit(self.db, acc1.account_no, "500.00")

        # Self transfer blocked
        with self.assertRaises(ValidationError):
            Transaction.transfer_money(self.db, acc1.account_no, acc1.account_no, "100.00")

        # Nonexistent receiver blocked
        with self.assertRaises(AccountNotFoundError):
            Transaction.transfer_money(self.db, acc1.account_no, 9876543210, "100.00")

        # Insufficient sender funds blocked
        with self.assertRaises(InsufficientBalanceError):
            Transaction.transfer_money(self.db, acc1.account_no, acc2.account_no, "900.00")

        # Simulated mid-transfer SQL failure triggers ROLLBACK leaving balances untouched
        self.state.fail_on_sql_substring = "INSERT INTO transactions"
        with self.assertRaises(DatabaseError):
            Transaction.transfer_money(self.db, acc1.account_no, acc2.account_no, "200.00")
        self.state.fail_on_sql_substring = ""

        self.assertEqual(Account.check_balance(self.db, acc1.account_no), Decimal("500.00"))
        self.assertEqual(Account.check_balance(self.db, acc2.account_no), Decimal("0.00"))
        commands = [entry[0] for entry in self.state.event_log]
        self.assertIn("ROLLBACK", commands)

    def test_8_transaction_history_ordering_and_types(self) -> None:
        acc1 = self._create_sample_account("History One", "Savings")
        acc2 = self._create_sample_account("History Two", "Current")

        Account.deposit(self.db, acc1.account_no, "1000.00")
        Account.withdraw(self.db, acc1.account_no, "150.00")
        Transaction.transfer_money(self.db, acc1.account_no, acc2.account_no, "250.00")

        history = Transaction.get_transaction_history(self.db, acc1.account_no)
        self.assertEqual(
            [t.transaction_type for t in history],
            ["TRANSFER_OUT", "WITHDRAWAL", "DEPOSIT"],
        )

    def test_9_input_validations(self) -> None:
        with self.assertRaises(ValidationError):
            Customer("   ", "9876543210", "a@b.com", "Addr")
        with self.assertRaises(ValidationError):
            Customer("John Doe", "12345", "a@b.com", "Addr")
        with self.assertRaises(ValidationError):
            Customer("John Doe", "9876543210", "invalid-email", "Addr")
        with self.assertRaises(ValidationError):
            Customer("John Doe", "9876543210", "john@example.com", "")

        acc = self._create_sample_account("Validator User", "Savings")
        for bad_amount in ["0", "-10", "abc", "12.345", ""]:
            with self.assertRaises(ValidationError):
                Account.deposit(self.db, acc.account_no, bad_amount)
            with self.assertRaises(ValidationError):
                Account.withdraw(self.db, acc.account_no, bad_amount)

        for bad_acc in ["abc", "0", "-5", ""]:
            with self.assertRaises(ValidationError):
                Account.check_balance(self.db, bad_acc)

    def test_10_database_connection_failure_handling(self) -> None:
        bad_db = Database(host="127.0.0.1", port=3306, user="root", password="wrong", database="bank_management")
        outputs = []
        with patch("database.mysql.connector.connect", side_effect=MySQLError("Access denied")):
            with self.assertRaises(DatabaseError):
                bad_db.test_connection()

            app = BankManagementSystem(db=bad_db, input_fn=lambda _: "9", output_fn=outputs.append)
            app.run()

        combined = "\n".join(outputs)
        self.assertIn("Database Connection Error", combined)

    def test_11_cli_end_to_end_menu_flow(self) -> None:
        # Pre-create a receiver account so transfer can also be exercised via CLI
        receiver = self._create_sample_account("Receiver CLI", "Current")

        created_acc_no = []
        outputs = []

        def capture_output(text: str) -> None:
            outputs.append(text)
            if text.startswith("Account Number : ") and not created_acc_no:
                created_acc_no.append(text.split(":", 1)[1].strip())

        def input_generator():
            yield "invalid"            # Invalid menu choice
            yield "1"                  # 1. Create Account
            yield "Meera Iyer"         # Name
            yield "9876501234"         # Phone
            yield "meera@example.com"  # Email
            yield "42 Park Street"     # Address
            yield "1"                  # Savings
            acc_no = created_acc_no[0]
            yield "2"                  # 2. View Account Details
            yield acc_no
            yield "3"                  # 3. Deposit Money
            yield acc_no
            yield "1000.00"
            yield "4"                  # 4. Withdraw Money
            yield acc_no
            yield "250.00"
            yield "5"                  # 5. Transfer Money
            yield acc_no
            yield str(receiver.account_no)
            yield "150.00"
            yield "6"                  # 6. Check Balance
            yield acc_no
            yield "7"                  # 7. Transaction History
            yield acc_no
            yield "8"                  # 8. Search Account (found)
            yield acc_no
            yield "8"                  # 8. Search Account (missing)
            yield "9999999999"
            yield "9"                  # 9. Exit

        gen = input_generator()
        app = BankManagementSystem(
            db=self.db,
            input_fn=lambda prompt: next(gen),
            output_fn=capture_output,
        )
        app.run()

        rendered = "\n".join(outputs)
        self.assertIn("Invalid choice", rendered)
        self.assertIn("Account created successfully!", rendered)
        self.assertIn("Initial Balance: 0.00", rendered)
        self.assertIn("Account Details", rendered)
        self.assertIn("Updated balance: 1000.00", rendered)
        self.assertIn("Remaining balance: 750.00", rendered)
        self.assertIn("Money transfer successful!", rendered)
        self.assertIn("Current Balance: 600.00", rendered)
        self.assertIn("TRANSFER_OUT", rendered)
        self.assertIn("Matching Account Found", rendered)
        self.assertIn("No account found", rendered)
        self.assertIn("Goodbye!", rendered)


@unittest.skipUnless(
    os.getenv("RUN_LIVE_MYSQL_TESTS") == "1",
    "Set RUN_LIVE_MYSQL_TESTS=1 with valid DB_* env vars to run live MySQL tests.",
)
class TestLiveMySQLIntegration(unittest.TestCase):
    """Optional integration test against a real MySQL server."""

    def test_live_schema_and_roundtrip(self) -> None:
        db = Database()
        db.initialize_schema()
        self.assertTrue(db.test_connection())

        c1 = Customer("Live Test One", "9998887771", "live1@example.com", "Test City")
        c2 = Customer("Live Test Two", "9998887772", "live2@example.com", "Test City")
        a1 = Account.create_account(db, c1, "Savings")
        a2 = Account.create_account(db, c2, "Current")

        Account.deposit(db, a1.account_no, "500.00")
        Transaction.transfer_money(db, a1.account_no, a2.account_no, "200.00")

        self.assertEqual(Account.check_balance(db, a1.account_no), Decimal("300.00"))
        self.assertEqual(Account.check_balance(db, a2.account_no), Decimal("200.00"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
