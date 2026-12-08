import os
import re
import json
import time
import sqlite3

import pandas as pd
import streamlit as st

from db_connect import connect, read_schema
from graph import run_agent  # <-- this line was missing

st.set_page_config(page_title="Chat with your Database", page_icon="🗄️")
st.title("🗄️ Chat with your Database")

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# ---------- memory of the app ----------
defaults = {
    "messages": [],
    "conn_string": None,
    "tables": "",
    "ended": False,
    "source_label": "",
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v


# ---------- helpers ----------
def clean(name):
    """'Order Date' -> 'order_date'"""
    return re.sub(r"\W+", "_", str(name)).strip("_").lower() or "col"


def path_to_url(path):
    return "sqlite:///" + os.path.abspath(path).replace("\\", "/")


def save_upload(f):
    path = os.path.join(UPLOAD_DIR, f"{int(time.time())}_{f.name}")
    with open(path, "wb") as out:
        out.write(f.getbuffer())
    return path


def plain(v):
    """Make any value safe for SQLite. Lists/dicts become JSON text."""
    if isinstance(v, (list, dict)):
        return json.dumps(v, default=str)
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    return str(v)  # ObjectId, datetime, etc.


def make_table(records_or_df):
    """Flatten records (Mongo style) into a clean flat table."""
    if isinstance(records_or_df, pd.DataFrame):
        df = records_or_df
    else:
        df = pd.json_normalize(records_or_df, sep="_")  # nested docs -> columns
    df = df.apply(lambda col: col.map(plain))

    # clean column names and make them unique
    seen, cols = {}, []
    for c in df.columns:
        name = clean(c)
        seen[name] = seen.get(name, 0) + 1
        cols.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    df.columns = cols
    return df


# ---------- readers for each file type ----------
def read_json_file(f):
    text = f.getvalue().decode("utf-8", errors="ignore").strip()
    try:
        data = json.loads(text)                      # normal JSON
        if isinstance(data, dict):
            lists = [v for v in data.values() if isinstance(v, list)]
            data = lists[0] if len(lists) == 1 else [data]
    except json.JSONDecodeError:                     # JSON Lines (mongoexport default)
        data = [json.loads(line) for line in text.splitlines() if line.strip()]
    return data


def read_bson_file(f):
    try:
        from bson import decode_all                  # comes with pymongo
    except ImportError:
        raise RuntimeError("Run: pip install pymongo")
    return decode_all(f.getvalue())


def build_db_from_tables(files):
    """CSV / Excel / JSON / BSON files -> one new SQLite database."""
    path = os.path.join(UPLOAD_DIR, f"data_{int(time.time())}.db")
    con = sqlite3.connect(path)
    for f in files:
        name = f.name.lower()
        base = clean(os.path.splitext(f.name)[0])
        if name.endswith(".csv"):
            frames = {base: pd.read_csv(f)}
        elif name.endswith(".xlsx"):
            frames = {f"{base}_{clean(s)}": d for s, d in pd.read_excel(f, sheet_name=None).items()}
        elif name.endswith((".json", ".jsonl")):
            frames = {base: make_table(read_json_file(f))}
        elif name.endswith(".bson"):
            frames = {base: make_table(read_bson_file(f))}
        else:
            continue
        for table, df in frames.items():
            make_table(df).to_sql(table, con, index=False, if_exists="replace")
    con.close()
    return path


def load_sql_dump(f):
    """Load a .sql dump file into a new SQLite database (best effort)."""
    text = f.getvalue().decode("utf-8", errors="ignore")
    path = os.path.join(UPLOAD_DIR, f"dump_{int(time.time())}.db")

    def try_load(script):
        if os.path.exists(path):
            os.remove(path)
        con = sqlite3.connect(path)
        try:
            con.executescript(script)
            con.commit()
        finally:
            con.close()

    try:
        try_load(text)                                # works for SQLite dumps
    except Exception:
        s = re.sub(r"/\*!.*?\*/;?", "", text, flags=re.S)           # MySQL comments
        s = re.sub(r"^(LOCK|UNLOCK) TABLES.*$", "", s, flags=re.M | re.I)
        s = re.sub(r"ENGINE\s*=\s*\w+|DEFAULT CHARSET\s*=\s*\w+|COLLATE\s*=\s*\w+|AUTO_INCREMENT\s*=\s*\d+", "", s, flags=re.I)
        s = re.sub(r"\bAUTO_INCREMENT\b|\bUNSIGNED\b", "", s, flags=re.I)
        s = re.sub(r"^\s*(?:UNIQUE\s+)?KEY\s+[^\n]*\n", "", s, flags=re.M | re.I)   # MySQL index lines
        s = re.sub(r",\s*\n\s*\)", "\n)", s)                         # fix trailing comma
        try_load(s)
    return path


def connect_and_save(conn_string, label):
    try:
        engine = connect(conn_string)
        st.session_state.conn_string = conn_string
        st.session_state.tables = read_schema(engine)
        st.session_state.source_label = label
        st.session_state.messages = []
        st.session_state.ended = False
        st.success(f"Connected: {label} ({engine.dialect.name})")
    except Exception as e:
        st.session_state.conn_string = None
        st.error(f"Could not connect: {e}")


# ---------- sidebar ----------
with st.sidebar:
    st.header("1. Choose your data")
    source = st.radio(
        "Where is your data?",
        ["Upload from my laptop", "Sample bank.db", "Connection string"],
    )

    # --- A: upload from laptop ---
    if source == "Upload from my laptop":
        st.caption(
            "**SQL:** .db .sqlite .sql (dump)\n\n"
            "**MongoDB:** .json .jsonl (mongoexport) or .bson (mongodump)\n\n"
            "**Tables:** .csv .xlsx"
        )
        files = st.file_uploader(
            "Choose file(s)",
            type=["db", "sqlite", "sqlite3", "sql", "json", "jsonl", "bson", "csv", "xlsx"],
            accept_multiple_files=True,
        )
        if st.button("Load and connect", use_container_width=True):
            if not files:
                st.warning("Please choose a file first.")
            else:
                db_files = [f for f in files if f.name.lower().endswith((".db", ".sqlite", ".sqlite3"))]
                sql_files = [f for f in files if f.name.lower().endswith(".sql")]
                other = [f for f in files if f not in db_files and f not in sql_files]
                try:
                    with st.spinner("Loading your data..."):
                        if db_files:
                            path = save_upload(db_files[0])
                            label = db_files[0].name
                        elif sql_files:
                            path = load_sql_dump(sql_files[0])
                            label = sql_files[0].name
                        else:
                            path = build_db_from_tables(other)
                            label = ", ".join(f.name for f in other)
                    connect_and_save(path_to_url(path), label)
                except Exception as e:
                    st.error(f"Could not load the file: {e}")
                    if sql_files:
                        st.info(
                            "This dump uses syntax SQLite cannot read (common with "
                            "PostgreSQL dumps). Restore it on a real server and use "
                            "the 'Connection string' option instead."
                        )

    # --- B: sample ---
    elif source == "Sample bank.db":
        if st.button("Connect", use_container_width=True):
            if os.path.exists("bank.db"):
                connect_and_save("sqlite:///bank.db", "bank.db")
            else:
                st.error("bank.db not found. Run: python setup_db.py")

    # --- C: server database ---
    else:
        conn_input = st.text_input(
            "Connection string",
            placeholder="postgresql://user:pass@host/db",
            help="mysql+pymysql://user:pass@host/db | postgresql://user:pass@host/db",
        )
        if st.button("Connect", use_container_width=True):
            if conn_input.strip():
                connect_and_save(conn_input.strip(), "remote database")
            else:
                st.warning("Please enter a connection string.")

    st.divider()
    if st.session_state.conn_string:
        st.success(f"Active: {st.session_state.source_label}")
        with st.expander("See tables and columns"):
            st.text(st.session_state.tables)
    else:
        st.info("Not connected yet.")

    if st.button("New chat", use_container_width=True):
        st.session_state.messages = []
        st.session_state.ended = False
        st.rerun()

    st.caption("Type **q** in the chat to end the session.")


# ---------- show old messages ----------
def show_message(msg):
    with st.chat_message(msg["role"]):
        st.write(msg["content"])
        if msg.get("sql"):
            with st.expander(f"SQL used (attempts: {msg['tries']})"):
                st.code(msg["sql"], language="sql")
        if msg.get("df") is not None and not msg["df"].empty:
            st.dataframe(msg["df"], use_container_width=True)


for m in st.session_state.messages:
    show_message(m)

# ---------- status messages ----------
if not st.session_state.conn_string:
    st.info("Choose your data in the sidebar and connect to start.")
elif not st.session_state.messages and not st.session_state.ended:
    st.info("Ask a question about your data. Type **q** to quit.")

if st.session_state.ended:
    st.warning("Chat ended. Click **New chat** in the sidebar to start again.")

# ---------- chat box ----------
can_chat = st.session_state.conn_string is not None and not st.session_state.ended
question = st.chat_input("Ask a question... (q to quit)", disabled=not can_chat)

if question:
    question = question.strip()

    if question.lower() in ("q", "quit", "exit"):
        st.session_state.messages.append({"role": "user", "content": question})
        st.session_state.messages.append({"role": "assistant", "content": "Goodbye! Chat ended."})
        st.session_state.ended = True
        st.rerun()

    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.write(question)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                out = run_agent(st.session_state.conn_string, question)
                df = None
                if out.get("rows"):
                    df = pd.DataFrame(out["rows"], columns=out["columns"])
                reply = {
                    "role": "assistant",
                    "content": out["answer"],
                    "sql": out.get("sql"),
                    "tries": out.get("retries", 0) + 1,
                    "df": df,
                }
            except Exception as e:
                reply = {"role": "assistant", "content": f"Error: {e}"}

    st.session_state.messages.append(reply)
    st.rerun()