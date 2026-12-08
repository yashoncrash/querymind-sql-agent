import os
from typing import TypedDict, Optional
from dotenv import load_dotenv
from sqlalchemy import text
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START, END

from db_connect import connect, read_schema
from safety import check_sql

load_dotenv()

llm = ChatGoogleGenerativeAI(
    model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
    temperature=0,
)

MAX_RETRIES = 3
ENGINE = None  # set in run_agent()

# sqlalchemy name -> sqlglot name
DIALECTS = {"postgresql": "postgres", "mssql": "tsql"}


# FIX: Gemini can return a list of blocks instead of a string
def get_text(response):
    content = response.content
    if isinstance(content, str):
        return content
    return "".join(
        block.get("text", "") if isinstance(block, dict) else str(block)
        for block in content
    )


# 1. STATE: shared notebook every node reads and writes
class State(TypedDict):
    question: str
    schema: str
    sql: str
    columns: list
    rows: list
    error: Optional[str]
    retries: int
    answer: str


# 2. NODES
def get_schema(state: State):
    return {"schema": read_schema(ENGINE), "retries": 0, "error": None}


def write_sql(state: State):
    db_type = ENGINE.dialect.name
    prompt = f"""You are a {db_type} SQL expert.

Database schema:
{state['schema']}

Question: {state['question']}
"""
    if state.get("error"):
        prompt += f"""
Your previous SQL failed.
Previous SQL: {state['sql']}
Error: {state['error']}
Fix it.
"""
    prompt += "\nReturn ONLY the SQL query. No explanation, no markdown."

    sql = get_text(llm.invoke(prompt)).strip()
    sql = sql.replace("```sql", "").replace("```", "").strip()
    return {"sql": sql}


def safety_and_run(state: State):
    dialect = DIALECTS.get(ENGINE.dialect.name, ENGINE.dialect.name)

    # guard first
    ok, result = check_sql(state["sql"], dialect=dialect)
    if not ok:
        return {"error": result, "retries": state["retries"] + 1}

    # then run
    try:
        with ENGINE.connect() as conn:
            res = conn.execute(text(result))
            columns = list(res.keys())
            rows = [list(r) for r in res.fetchall()]
        return {"sql": result, "columns": columns, "rows": rows, "error": None}
    except Exception as e:
        return {"error": str(e), "retries": state["retries"] + 1}


def summarize(state: State):
    prompt = f"""Question: {state['question']}
SQL used: {state['sql']}
Result columns: {state['columns']}
Result rows (first 20): {state['rows'][:20]}

Answer the question in 1-2 simple sentences."""
    return {"answer": get_text(llm.invoke(prompt)).strip()}


def give_up(state: State):
    return {"answer": f"Sorry, I could not fix the query after {MAX_RETRIES} tries. Last error: {state['error']}"}


# 3. CONDITIONAL EDGE: where to go after running
def check_result(state: State):
    if state["error"] is None:
        return "summarize"
    if state["retries"] >= MAX_RETRIES:
        return "give_up"
    return "write_sql"  # go back and try again


# 4. BUILD THE GRAPH
builder = StateGraph(State)

builder.add_node("get_schema", get_schema)
builder.add_node("write_sql", write_sql)
builder.add_node("safety_and_run", safety_and_run)
builder.add_node("summarize", summarize)
builder.add_node("give_up", give_up)

builder.add_edge(START, "get_schema")
builder.add_edge("get_schema", "write_sql")
builder.add_edge("write_sql", "safety_and_run")
builder.add_conditional_edges("safety_and_run", check_result,
                              ["summarize", "give_up", "write_sql"])
builder.add_edge("summarize", END)
builder.add_edge("give_up", END)

graph = builder.compile()


# 5. ONE FUNCTION TO CALL FROM ANYWHERE
def run_agent(conn_string, question):
    global ENGINE
    ENGINE = connect(conn_string)
    return graph.invoke({"question": question})


# 6. TEST FROM TERMINAL
if __name__ == "__main__":
    q = input("Ask a question: ")
    out = run_agent("sqlite:///bank.db", q)
    print("\nSQL    :", out.get("sql"))
    print("Tries  :", out.get("retries", 0) + 1)
    print("Answer :", out["answer"])