-- ============================================================
-- Bank Management System - MySQL Database Schema
-- ============================================================

CREATE DATABASE IF NOT EXISTS bank_management
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE bank_management;

-- ------------------------------------------------------------
-- Table 1: customers
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS customers (
    customer_id INT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(100) NOT NULL,
    phone VARCHAR(15) NOT NULL,
    email VARCHAR(100) NOT NULL,
    address VARCHAR(200) NOT NULL,
    INDEX idx_customers_phone (phone),
    INDEX idx_customers_email (email)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- Table 2: accounts
-- ------------------------------------------------------------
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
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- Table 3: transactions
-- ------------------------------------------------------------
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
) ENGINE=InnoDB;
