"""Streamlit UI for DBS ChatChef."""

from __future__ import annotations

import bz2
import os
import sqlite3
import streamlit as st

from chatchef import Chef, add_indexes, build_db

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chatchef.db")

QUICK_PROMPTS = [
    "vegan Indian dinner under 500 calories",
    "make it spicy",
    "without onion",
    "what about Thai",
    "details on the first one",
    "show more",
    "how many?",
    "quick high protein chicken lunch",
    "any cuisine",
    "reset",
]


@st.cache_resource
def get_shared_db() -> sqlite3.Connection:
    """Open (or build) chatchef.db with thread-safe connection for Streamlit."""
    if not os.path.exists(DB_PATH):
        snapshot_path = DB_PATH + ".sql.bz2"
        if os.path.exists(snapshot_path):
            db = sqlite3.connect(DB_PATH)
            with bz2.open(snapshot_path, "rt", encoding="utf-8") as snapshot:
                db.executescript(snapshot.read())
            db.close()
        else:
            db = build_db(DB_PATH)
            db.close()
    db = sqlite3.connect(DB_PATH, check_same_thread=False)
    add_indexes(db)
    return db


def init_state() -> None:
    if "chef" not in st.session_state:
        st.session_state.chef = Chef(get_shared_db())
    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "text": (
                    "Welcome to **DBS ChatChef**! Ask for recipes in plain English — for example: "
                    "`vegan Indian dinner under 500 calories`, then refine with `make it spicy`, "
                    "`without onion`, `show more`, or `details on the first one`."
                ),
                "rows": [],
                "offset": 0,
                "sql": None,
                "filters": "none",
            }
        ]


def active_filter_items(chef: Chef) -> list[tuple[str, str]]:
    """Return human-readable (label, value) pairs for currently active slots."""
    s = chef.s
    items: list[tuple[str, str]] = []
    labels = {
        "cuisine": "Cuisine",
        "course": "Course",
        "diet": "Diet",
        "max_kcal": "Max kcal",
        "min_kcal": "Min kcal",
        "max_time": "Max time (min)",
        "min_protein": "Min protein (g)",
        "difficulty": "Difficulty",
        "spice": "Spice",
        "sort": "Sort",
        "limit": "Limit",
    }
    for key, label in labels.items():
        if s.get(key) is not None:
            items.append((label, str(s[key])))
    if s.get("include"):
        items.append(("Include", ", ".join(s["include"])))
    if s.get("exclude"):
        items.append(("Exclude", ", ".join(s["exclude"])))
    return items


def handle_prompt(prompt: str) -> None:
    """Process one user prompt through Chef and append both messages to history."""
    chef: Chef = st.session_state.chef
    st.session_state.messages.append({"role": "user", "text": prompt})

    reply_text = chef.reply(prompt)
    is_result_list = (
        "\n[filters: " in reply_text
        and not reply_text.startswith("No recipes match.")
        and " recipes match." not in reply_text
    )

    sql_info = None
    if "\n  SQL: " in reply_text:
        sql_info = reply_text.split("\n  SQL: ", 1)[1].strip()

    st.session_state.messages.append(
        {
            "role": "assistant",
            "text": reply_text,
            "rows": list(chef.last) if is_result_list else [],
            "offset": chef.offset if is_result_list else 0,
            "sql": sql_info,
            "filters": chef.filters(),
        }
    )


def render_recipe_cards(rows: list[tuple], offset: int) -> None:
    """Render matched recipe rows as expandable cards."""
    for i, r in enumerate(rows):
        name, cuisine, course, diet, kcal, prot, prep_time, spice, ingredients, steps = r
        ing_list = ingredients.strip(",").replace(",", ", ")
        header = (
            f"**{offset + i + 1}. {name}** — "
            f"{cuisine.title()} · {course.title()} · {diet} · "
            f"{kcal} kcal · {prot}g protein · {prep_time} min · {spice}"
        )
        with st.expander(header, expanded=(i == 0)):
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Calories", f"{kcal} kcal")
            c2.metric("Protein", f"{prot} g")
            c3.metric("Prep Time", f"{prep_time} min")
            c4.metric("Spice", spice.title())
            st.markdown(f"**Ingredients:** {ing_list}")
            st.markdown(f"**Method:** {steps}")


def render_assistant_message(msg: dict) -> None:
    rows = msg.get("rows") or []
    if rows:
        st.caption(f"Showing {len(rows)} recipe(s) | Active filters: `{msg.get('filters', 'none')}`")
        render_recipe_cards(rows, msg.get("offset", 0))
    else:
        if "\n" in msg["text"] and "Welcome to **DBS ChatChef**" not in msg["text"]:
            st.text(msg["text"])
        else:
            st.markdown(msg["text"])

    if msg.get("sql"):
        with st.expander("Generated SQL", expanded=False):
            st.code(msg["sql"], language="sql")


def main() -> None:
    st.set_page_config(page_title="DBS ChatChef", page_icon="🍳", layout="wide")
    init_state()
    chef: Chef = st.session_state.chef
    db = get_shared_db()

    with st.sidebar:
        st.title("🍳 DBS ChatChef")
        total_recipes = db.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]
        st.caption(f"SQLite database: **{total_recipes:,} recipes**")

        st.divider()
        st.subheader("Active Filters")
        items = active_filter_items(chef)
        if items:
            for label, val in items:
                st.markdown(f"- **{label}:** `{val}`")
        else:
            st.info("No active filters.")

        if st.button("Reset Filters & Chat", use_container_width=True, type="primary"):
            chef.reset()
            st.session_state.messages = st.session_state.messages[:1]
            st.rerun()

        st.divider()
        st.subheader("Quick Prompts")
        for idx, qp in enumerate(QUICK_PROMPTS):
            if st.button(qp, key=f"qp_{idx}", use_container_width=True):
                handle_prompt(qp)
                st.rerun()

    st.header("DBS ChatChef — Natural Language Recipe Search")
    st.caption(
        "Rule-based NLU → persistent multi-turn slot state → parameterised SQLite queries."
    )

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.markdown(msg["text"])
            else:
                render_assistant_message(msg)

    if prompt := st.chat_input("Ask for a recipe (e.g. 'vegan Indian dinner under 500 calories')..."):
        handle_prompt(prompt)
        st.rerun()


if __name__ == "__main__":
    main()