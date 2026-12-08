"""Console interface and application controller for the Bank Management System."""

from datetime import datetime
from typing import Any, Callable, Dict, Optional

from account import Account, validate_account_type
from customer import Customer
from database import (
    AccountNotFoundError,
    BankingError,
    Database,
    DatabaseError,
    InsufficientBalanceError,
    ValidationError,
)
from transactions import Transaction


class BankManagementSystem:
    """Console-based controller coordinating banking operations and user interaction."""

    MENU_CHOICES = {
        "1": "create_account",
        "2": "view_account_details",
        "3": "deposit_money",
        "4": "withdraw_money",
        "5": "transfer_money",
        "6": "check_balance",
        "7": "transaction_history",
        "8": "search_account",
        "9": "exit_app",
    }

    def __init__(
        self,
        db: Optional[Database] = None,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
    ) -> None:
        """Initialize the BankManagementSystem with database and I/O handlers."""
        self._db = db or Database()
        self._input = input_fn
        self._output = output_fn
        self._running = True

    def display_menu(self) -> None:
        """Display the main console menu."""
        self._output("\n========================================")
        self._output("       BANK MANAGEMENT SYSTEM")
        self._output("========================================\n")
        self._output("1. Create Account")
        self._output("2. View Account Details")
        self._output("3. Deposit Money")
        self._output("4. Withdraw Money")
        self._output("5. Transfer Money")
        self._output("6. Check Balance")
        self._output("7. Transaction History")
        self._output("8. Search Account")
        self._output("9. Exit\n")
        self._output("========================================\n")

    def _prompt_until_valid(self, prompt_text: str, validator: Callable[[str], Any]) -> Any:
        """Prompt user repeatedly until validator returns a valid value."""
        while True:
            raw_value = self._input(prompt_text)
            try:
                return validator(raw_value)
            except ValidationError as exc:
                self._output(f"Error: {exc}")

    def _prompt_account_type(self) -> str:
        """Prompt user to select Savings or Current account type."""
        self._output("Select Account Type:")
        self._output("  1. Savings")
        self._output("  2. Current")
        while True:
            choice = self._input("Enter account type (1/2 or Savings/Current): ").strip()
            if choice == "1":
                return "Savings"
            if choice == "2":
                return "Current"
            try:
                return validate_account_type(choice)
            except ValidationError as exc:
                self._output(f"Error: {exc}")

    def _display_account_summary(self, details: Dict[str, Any], title: str) -> None:
        """Render formatted customer and account details."""
        self._output(f"\n--- {title} ---")
        self._output(f"Account Number : {details['account_no']}")
        self._output(f"Account Type   : {details['account_type']}")
        self._output(f"Current Balance: {details['balance']:.2f}")
        self._output(f"Customer ID    : {details['customer_id']}")
        self._output(f"Customer Name  : {details['name']}")
        self._output(f"Phone          : {details['phone']}")
        self._output(f"Email          : {details['email']}")
        self._output(f"Address        : {details['address']}")

    def create_account(self) -> None:
        """Handle Module 1: Create a new customer and bank account."""
        self._output("\n--- Create New Bank Account ---")
        name = self._prompt_until_valid("Enter customer full name: ", Customer.validate_name)
        phone = self._prompt_until_valid("Enter phone number: ", Customer.validate_phone)
        email = self._prompt_until_valid("Enter email address: ", Customer.validate_email)
        address = self._prompt_until_valid("Enter address: ", Customer.validate_address)
        account_type = self._prompt_account_type()

        customer = Customer(name=name, phone=phone, email=email, address=address)
        account = Account.create_account(self._db, customer, account_type)

        self._output("\nAccount created successfully!")
        self._output(f"Account Number : {account.account_no}")
        self._output(f"Customer ID    : {account.customer_id}")
        self._output(f"Account Type   : {account.account_type}")
        self._output(f"Initial Balance: {account.balance:.2f}")
        self._output(f"Note           : {account.get_account_description()}")

    def view_account_details(self) -> None:
        """Handle Module 2: View full account and customer details."""
        account_no = self._input("Enter account number: ")
        details = Account.get_account_details(self._db, account_no)
        self._display_account_summary(details, "Account Details")

    def deposit_money(self) -> None:
        """Handle Module 3: Deposit money into an existing account."""
        account_no = self._input("Enter account number: ")
        amount = self._input("Enter deposit amount: ")
        new_balance = Account.deposit(self._db, account_no, amount)
        self._output(f"\nDeposit successful! Updated balance: {new_balance:.2f}")

    def withdraw_money(self) -> None:
        """Handle Module 4: Withdraw money from an existing account."""
        account_no = self._input("Enter account number: ")
        amount = self._input("Enter withdrawal amount: ")
        remaining_balance = Account.withdraw(self._db, account_no, amount)
        self._output(f"\nWithdrawal successful! Remaining balance: {remaining_balance:.2f}")

    def transfer_money(self) -> None:
        """Handle Module 5: Transfer money atomically between two accounts."""
        sender_no = self._input("Enter sender account number: ")
        receiver_no = self._input("Enter receiver account number: ")
        amount = self._input("Enter transfer amount: ")

        result = Transaction.transfer_money(self._db, sender_no, receiver_no, amount)
        self._output("\nMoney transfer successful!")
        self._output(f"Transferred Amount      : {result['amount']:.2f}")
        self._output(f"Sender New Balance      : {result['sender_balance']:.2f}")
        self._output(f"Receiver New Balance    : {result['receiver_balance']:.2f}")

    def check_balance(self) -> None:
        """Handle Module 6: Display current balance for an account."""
        account_no = self._input("Enter account number: ")
        balance = Account.check_balance(self._db, account_no)
        self._output(f"\nCurrent Balance: {balance:.2f}")

    def transaction_history(self) -> None:
        """Handle Module 7: Display transaction history for an account."""
        account_no = self._input("Enter account number: ")
        records = Transaction.get_transaction_history(self._db, account_no)

        if not records:
            self._output("\nNo transactions found for this account.")
            return

        self._output("\n--- Transaction History ---")
        self._output(f"{'ID':<8} {'Type':<15} {'Amount':>12}   {'Date'}")
        self._output("-" * 60)
        for txn in records:
            if isinstance(txn.transaction_date, datetime):
                date_str = txn.transaction_date.strftime("%Y-%m-%d %H:%M:%S")
            else:
                date_str = str(txn.transaction_date or "-")
            self._output(
                f"{str(txn.transaction_id):<8} "
                f"{txn.transaction_type:<15} "
                f"{txn.amount:>12.2f}   "
                f"{date_str}"
            )

    def search_account(self) -> None:
        """Handle Module 8: Search for an account by account number."""
        account_no = self._input("Enter account number to search: ")
        try:
            details = Account.get_account_details(self._db, account_no)
            self._display_account_summary(details, "Matching Account Found")
        except AccountNotFoundError as exc:
            self._output(f"\nNo account found: {exc}")

    def exit_app(self) -> None:
        """Terminate the menu loop cleanly."""
        self._running = False
        self._output("\nThank you for using the Bank Management System. Goodbye!")

    def ensure_database_ready(self) -> bool:
        """Ensure MySQL is reachable and required schema exists."""
        try:
            if self._db.test_connection():
                return True
        except DatabaseError:
            try:
                self._db.initialize_schema()
                return self._db.test_connection()
            except DatabaseError as exc:
                self._output(f"\nDatabase Connection Error: {exc}")
                self._output(
                    "Please verify MySQL is running and DB_HOST, DB_PORT, DB_USER, "
                    "DB_PASSWORD, and DB_NAME environment variables are configured."
                )
                return False
        return False

    def run_once(self, choice: str) -> None:
        """Execute a single menu action and handle domain/database errors gracefully."""
        action_name = self.MENU_CHOICES.get(choice.strip())
        if not action_name:
            self._output("\nInvalid choice. Please enter a number between 1 and 9.")
            return

        action = getattr(self, action_name)
        try:
            action()
        except (
            ValidationError,
            AccountNotFoundError,
            InsufficientBalanceError,
            DatabaseError,
            BankingError,
        ) as exc:
            self._output(f"\nError: {exc}")

    def run(self) -> None:
        """Start the interactive console application loop."""
        if not self.ensure_database_ready():
            return

        while self._running:
            self.display_menu()
            try:
                choice = self._input("Enter your choice: ")
            except (EOFError, KeyboardInterrupt):
                self._output("\nExiting Bank Management System.")
                break
            self.run_once(choice)


if __name__ == "__main__":
    app = BankManagementSystem()
    app.run()
