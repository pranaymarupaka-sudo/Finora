# Bank Management System (Python & MySQL)

A console-based **Bank Management System** built strictly with **Python**, **MySQL**, and `mysql-connector-python` using Object-Oriented Programming (OOP), parameterized SQL queries, input validation, and atomic database transactions (`START TRANSACTION`, `COMMIT`, `ROLLBACK`).

---

## Features

1. **Create Account**: Register a customer (`name`, `phone`, `email`, `address`), choose `Savings` or `Current`, generate a unique 10-digit account number, and initialize balance to `0.00`.
2. **View Account Details**: Retrieve and display customer and account details by account number.
3. **Deposit Money**: Validate positive amounts, update balance, and record a `DEPOSIT` transaction.
4. **Withdraw Money**: Verify sufficient funds, prevent negative/zero withdrawals, update balance, and record a `WITHDRAWAL` transaction.
5. **Transfer Money**: Atomically debit sender and credit receiver (`TRANSFER_OUT` / `TRANSFER_IN`) with `START TRANSACTION`, `COMMIT`, and `ROLLBACK`.
6. **Check Balance**: Fetch the current balance for an account.
7. **Transaction History**: View chronological deposit, withdrawal, and transfer records (`transaction_id`, `transaction_type`, `amount`, `transaction_date`).
8. **Search Account**: Search by account number and display matching customer/account details or a clear not-found message.

---

## Project Structure

```text
bank_management/
│
├── main.py              # Console menu and BankManagementSystem controller
├── database.py          # MySQL connection, schema initialization, transaction context manager, exceptions
├── customer.py          # Customer class, validation rules, customer persistence
├── account.py           # Account, SavingsAccount, CurrentAccount classes and balance operations
├── transactions.py      # Transaction class, atomic money transfers, transaction history
├── schema.sql           # MySQL database and table creation script
├── test_bank_system.py  # Automated test suite for all scenarios
├── .env.example         # Template for database environment variables
├── requirements.txt     # Python dependency list
└── README.md            # Setup, usage, and test documentation
```

---

## Step-by-Step Installation Instructions

### 1. Prerequisites

- **Python 3.9+** installed (`python --version`)
- **MySQL Server 8.0+** installed and running

### 2. Navigate to the Project Folder

```powershell
cd bank_management
```

### 3. Create and Activate a Virtual Environment (Recommended)

**Windows (PowerShell):**
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
```

### 4. Install Python Dependencies

```bash
pip install -r requirements.txt
```

---

## Setting Up the MySQL Database

You can create the database and tables in either of two ways:

### Option A: Run `schema.sql` in MySQL

Open MySQL CLI or MySQL Workbench and execute `schema.sql`:

```bash
mysql -u root -p < schema.sql
```

Or copy and run the SQL statements inside `schema.sql` directly in MySQL Workbench.

### Option B: Automatic Initialization on Startup

If your MySQL user has `CREATE DATABASE` privileges, running `python main.py` will automatically create `bank_management` and the `customers`, `accounts`, and `transactions` tables if they do not already exist.

---

## Connecting Python with MySQL (Environment Variables)

Database credentials are **never hardcoded** in the source code. Set the following environment variables before running the application:

| Variable | Description | Default |
|---|---|---|
| `DB_HOST` | MySQL server hostname | `localhost` |
| `DB_PORT` | MySQL server port | `3306` |
| `DB_USER` | MySQL username | `root` |
| `DB_PASSWORD` | MySQL user password | *(empty string)* |
| `DB_NAME` | Target database name | `bank_management` |

### Using a `.env` file

1. Copy `.env.example` to `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Edit `.env` with your actual MySQL password:
   ```env
   DB_HOST=localhost
   DB_PORT=3306
   DB_USER=root
   DB_PASSWORD=your_actual_password
   DB_NAME=bank_management
   ```

### Or Set Environment Variables in Your Terminal

**Windows PowerShell:**
```powershell
$env:DB_HOST = "localhost"
$env:DB_PORT = "3306"
$env:DB_USER = "root"
$env:DB_PASSWORD = "your_actual_password"
$env:DB_NAME = "bank_management"
```

**macOS / Linux:**
```bash
export DB_HOST="localhost"
export DB_PORT="3306"
export DB_USER="root"
export DB_PASSWORD="your_actual_password"
export DB_NAME="bank_management"
```

---

## Running the Application

```bash
python main.py
```

---

## Running Automated Tests

### Unit & Workflow Tests (Transactional Simulator)

```bash
python -m unittest test_bank_system.py -v
```

### Optional Live MySQL Integration Test

With MySQL running and your `DB_*` environment variables configured:

**Windows PowerShell:**
```powershell
$env:RUN_LIVE_MYSQL_TESTS = "1"
python -m unittest test_bank_system.py -v
```

---

## Sample Test Cases for All Operations

| # | Operation | Sample Input | Expected Result |
|---|---|---|---|
| 1 | **Create Account** | Name: `Meera Iyer`, Phone: `9876501234`, Email: `meera@example.com`, Address: `42 Park Street`, Type: `Savings` | Unique 10-digit account number generated; initial balance `0.00` |
| 2 | **Search / View Account** | Valid account number | Displays customer name, phone, email, address, account type, and balance |
| 3 | **Search Missing Account** | `9999999999` | Displays `"No account found: Account number 9999999999 was not found."` |
| 4 | **Deposit Money** | Account: `<acc1>`, Amount: `1000.00` | Balance becomes `1000.00`; `DEPOSIT` row inserted in `transactions` |
| 5 | **Withdraw (Sufficient)** | Account: `<acc1>`, Amount: `250.00` | Balance becomes `750.00`; `WITHDRAWAL` row inserted in `transactions` |
| 6 | **Withdraw (Insufficient)** | Account: `<acc1>`, Amount: `5000.00` | Rejected with `Insufficient balance` error; balance stays `750.00` |
| 7 | **Transfer (Valid)** | Sender: `<acc1>`, Receiver: `<acc2>`, Amount: `150.00` | `<acc1>` becomes `600.00` (`TRANSFER_OUT`), `<acc2>` becomes `150.00` (`TRANSFER_IN`) |
| 8 | **Transfer (Invalid)** | Sender == Receiver, or missing receiver, or amount `<= 0` | Rejected; `ROLLBACK` ensures no balances are modified |
| 9 | **Transaction History** | Account: `<acc1>` | Lists `TRANSFER_OUT 150.00`, `WITHDRAWAL 250.00`, `DEPOSIT 1000.00` newest first |
| 10 | **Invalid Inputs** | Empty name, bad email, negative deposit, menu choice `abc` | Friendly validation error shown; application continues cleanly |
