import sqlite3
import random
from datetime import date, timedelta

random.seed(42)
conn = sqlite3.connect("bank.db")
c = conn.cursor()

c.executescript("""
DROP TABLE IF EXISTS transactions;
DROP TABLE IF EXISTS loans;
DROP TABLE IF EXISTS accounts;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS branches;

CREATE TABLE branches (
    branch_id INTEGER PRIMARY KEY,
    branch_name TEXT,
    city TEXT
);
CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    name TEXT,
    age INTEGER,
    city TEXT,
    branch_id INTEGER,
    join_date TEXT
);
CREATE TABLE accounts (
    account_id INTEGER PRIMARY KEY,
    customer_id INTEGER,
    account_type TEXT,
    balance REAL,
    opened_date TEXT
);
CREATE TABLE loans (
    loan_id INTEGER PRIMARY KEY,
    customer_id INTEGER,
    loan_type TEXT,
    amount REAL,
    interest_rate REAL,
    status TEXT,
    start_date TEXT
);
CREATE TABLE transactions (
    txn_id INTEGER PRIMARY KEY,
    account_id INTEGER,
    txn_type TEXT,
    amount REAL,
    txn_date TEXT
);
""")

def rand_date(start_year=2022):
    start = date(start_year, 1, 1)
    return (start + timedelta(days=random.randint(0, 1450))).isoformat()

# branches
cities = ["Ahmedabad", "Gandhinagar", "Mumbai", "Bangalore", "Chennai", "Hyderabad"]
for i, city in enumerate(cities, 1):
    c.execute("INSERT INTO branches VALUES (?,?,?)", (i, f"{city} Main Branch", city))

# customers
first = ["Amit", "Priya", "Rahul", "Sneha", "Karan", "Neha", "Vikram", "Anjali", "Rohan", "Pooja"]
last = ["Patel", "Shah", "Sharma", "Mehta", "Reddy", "Iyer", "Singh", "Desai", "Nair", "Joshi"]
for i in range(1, 201):
    b = random.randint(1, 6)
    c.execute("INSERT INTO customers VALUES (?,?,?,?,?,?)",
              (i, f"{random.choice(first)} {random.choice(last)}",
               random.randint(21, 65), cities[b - 1], b, rand_date()))

# accounts
acc_id = 1
for cust in range(1, 201):
    for _ in range(random.choice([1, 1, 2])):
        c.execute("INSERT INTO accounts VALUES (?,?,?,?,?)",
                  (acc_id, cust, random.choice(["Savings", "Current", "Salary"]),
                   round(random.uniform(1000, 500000), 2), rand_date()))
        acc_id += 1
total_accounts = acc_id - 1

# loans
for i in range(1, 151):
    c.execute("INSERT INTO loans VALUES (?,?,?,?,?,?,?)",
              (i, random.randint(1, 200),
               random.choice(["Home", "Personal", "Car", "Education"]),
               round(random.uniform(50000, 5000000), 2),
               round(random.uniform(7, 15), 2),
               random.choices(["Active", "Closed", "Defaulted"], weights=[60, 30, 10])[0],
               rand_date()))

# transactions
for i in range(1, 3001):
    c.execute("INSERT INTO transactions VALUES (?,?,?,?,?)",
              (i, random.randint(1, total_accounts),
               random.choice(["Deposit", "Withdrawal", "Transfer"]),
               round(random.uniform(100, 100000), 2), rand_date()))

conn.commit()
conn.close()
print("bank.db created")
