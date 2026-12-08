import sqlglot
from sqlglot import exp


def check_sql(sql, limit=1000, dialect=None):
    """Returns (True, safe_sql) or (False, error_message)."""
    try:
        statements = sqlglot.parse(sql, read=dialect)
    except Exception as e:
        return False, f"Could not read the SQL: {e}"

    # Rule 1: only one statement allowed
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        return False, "Only one SQL statement is allowed."
    tree = statements[0]

    # Rule 2: must be a SELECT
    if not isinstance(tree, (exp.Select, exp.Union)):
        return False, "Only SELECT queries are allowed."

    # Rule 3: no dangerous commands hidden inside
    bad = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Command)
    if tree.find(*bad):
        return False, "Query contains a blocked command."

    # Rule 4: add LIMIT if missing
    if not tree.args.get("limit"):
        tree = tree.limit(limit)

    return True, tree.sql(dialect=dialect)


if __name__ == "__main__":
    tests = [
        "SELECT * FROM customers",
        "SELECT city, COUNT(*) FROM customers GROUP BY city LIMIT 5",
        "DROP TABLE customers",
        "DELETE FROM loans",
        "SELECT * FROM customers; DROP TABLE customers",
        "UPDATE accounts SET balance = 0",
    ]
    for t in tests:
        ok, result = check_sql(t)
        print("PASS " if ok else "BLOCK", "|", t)
        print("      ->", result, "\n")