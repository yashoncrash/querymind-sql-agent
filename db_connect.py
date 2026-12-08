from sqlalchemy import create_engine, inspect, text


def connect(conn_string):
    """Connect to any database using a connection string."""
    engine = create_engine(conn_string)
    # quick test that the connection works
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return engine


def read_schema(engine, sample_rows=3):
    """Read all tables, columns and a few sample rows. Returns one text block."""
    insp = inspect(engine)
    out = []

    for table in insp.get_table_names():
        cols = insp.get_columns(table)
        col_text = ", ".join(f"{c['name']} ({c['type']})" for c in cols)
        out.append(f"Table: {table}\nColumns: {col_text}")

        # foreign keys (the links between tables)
        for fk in insp.get_foreign_keys(table):
            out.append(
                f"  Link: {table}.{fk['constrained_columns']} -> "
                f"{fk['referred_table']}.{fk['referred_columns']}"
            )

        # a few sample rows so the LLM sees real values
        with engine.connect() as conn:
            rows = conn.execute(text(f"SELECT * FROM {table} LIMIT {sample_rows}")).fetchall()
        out.append(f"Sample rows: {[tuple(r) for r in rows]}\n")

    return "\n".join(out)


if __name__ == "__main__":
    engine = connect("sqlite:///bank.db")
    print("Database type:", engine.dialect.name)
    print()
    print(read_schema(engine))