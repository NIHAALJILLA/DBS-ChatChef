# DBS ChatChef - Natural Language Recipe Assistant

DBS ChatChef is a Python recipe-search application that lets users query a local recipe database using everyday English. It combines a **rule-based natural-language parser**, **multi-turn conversation state**, **parameterised SQL**, and **SQLite**. A Streamlit interface presents the conversation and recipe results, while a command-line mode is also available.

> **Important:** ChatChef is not powered by an LLM or a trained machine-learning model. It uses regular expressions, a small vocabulary, and fuzzy matching to interpret supported phrases. The bundled 1,500-recipe dataset is generated demo data; calorie and protein values are illustrative estimates, not verified nutrition facts.

## Features

- Search recipes using prompts such as `vegan Indian dinner under 500 calories`.
- Filter by cuisine, meal course, diet, calorie bounds, preparation time, protein, difficulty, spice, and ingredients to include or exclude.
- Preserve filters between messages: follow-ups such as `make it spicy`, `without onion`, and `what about Thai` update the current search.
- Correct some ingredient typos using Python's `difflib` fuzzy matching.
- Request more results, ask for recipe details, count matches, and reset the conversation.
- Generate parameterised SQLite queries and show the generated SQL in the Streamlit UI.
- Suggest which single filter could be relaxed when no recipes match.
- Include a composite SQLite index, self-test, and query benchmark.

## Project structure

| File | Purpose |
|---|---|
| `app.py` | Streamlit chat interface, session state, recipe cards, active-filter sidebar, and generated-SQL display. |
| `chatchef.py` | Core engine: demo-data generation, SQLite setup, typo correction, rule-based NLU, slot state, SQL generation, replies, tests, and benchmark. |
| `chatchef.db` | SQLite database created on first run with 1,500 seeded demo recipes. |
| `requirements.txt` | Streamlit dependency for the web interface. |
| `.gitignore` | Excludes Python caches, virtual environments, editor files, and logs. |

## Requirements

- Python 3.9 or newer
- Streamlit (installed from `requirements.txt`)
- SQLite (included with Python's standard library in typical installations)

The core engine in `chatchef.py` uses only Python's standard library. Streamlit is required to run `app.py`.

## Run the Streamlit application

1. Clone the repository:

   ```bash
   git clone https://github.com/NIHAALJILLA/DBS-ChatChef.git
   cd DBS-ChatChef
   ```

2. Create and activate a virtual environment (recommended).

   **Windows PowerShell**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   **macOS / Linux**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. Install dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

4. Start the app:

   ```bash
   streamlit run app.py
   ```

The app opens in your browser. It looks for `chatchef.db` beside `app.py`. If the database is missing, the app creates it automatically and seeds 1,500 demo recipes.

## Run the command-line version

The recipe engine can run without Streamlit:

```bash
python chatchef.py
```

Type a prompt at the `you>` input. Type `help` for examples and `quit` to exit.

## Example conversation

```text
You: vegan Indian dinner under 500 calories
Chef: returns recipes matching cuisine, diet, course, and calorie limit

You: make it spicy
Chef: keeps earlier filters and adds the hot-spice filter

You: without onion
Chef: keeps the current filters and excludes onion

You: what about Thai
Chef: changes cuisine to Thai while retaining the other active filters

You: details on the first one
Chef: displays the selected recipe's ingredients and preparation method

You: show more
Chef: retrieves the next page of matches

You: how many?
Chef: counts all recipes matching the active filters

You: reset
Chef: clears the conversation filters
```

## How it works

1. **Input normalisation:** The message is lowercased and trimmed, then passed through fuzzy typo correction against known cuisine, course, and ingredient vocabulary.
2. **Rule-based intent and slot extraction:** Regular expressions identify intents such as help, exit, reset, detail, more-results, and count. Other rules extract cuisine, diet, course, calorie bounds, time bounds, protein minimum, spice, difficulty, and ingredient inclusion/exclusion.
3. **Multi-turn state:** The `Chef` object stores active slots in `self.s`. A follow-up updates or overrides only the slots it mentions. Reset clears the state.
4. **SQL generation:** `Chef.sql()` creates a `WHERE` clause and a separate parameter list. User-provided values are bound using SQLite placeholders (`?`) rather than interpolated into SQL values.
5. **Database retrieval:** SQLite executes the query. `LIMIT` and `OFFSET` paginate results; a separate `COUNT(*)` query handles count requests.
6. **Response rendering:** The engine returns text and rows. Streamlit stores conversation messages in `st.session_state` and renders recipes as expandable cards.

## Database design

The main table is `recipes`:

| Column | Meaning |
|---|---|
| `id` | Integer primary key. |
| `name` | Unique recipe name. |
| `cuisine` | Cuisine label. |
| `course` | Breakfast, lunch, dinner, snack, or dessert. |
| `diet` | Vegan, vegetarian, or non-vegetarian. |
| `calories` | Illustrative calorie estimate. |
| `protein_g` | Illustrative protein estimate in grams. |
| `prep_time` | Illustrative preparation time in minutes. |
| `difficulty` | Easy, medium, or hard. |
| `spice` | Mild, medium, or hot. |
| `ingredients` | Comma-delimited ingredients with boundary delimiters for matching. |
| `steps` | Preparation-method text. |

The composite index `ix_main` covers `(cuisine, diet, course)`. `add_indexes()` creates it if missing and runs SQLite `ANALYZE` to update query-planner statistics.

## Test and benchmark

Run the built-in self-test:

```bash
python chatchef.py --test
```

It builds an in-memory database and checks recipe count, slot parsing, multi-turn filter persistence, ingredient exclusion, cuisine override, detail lookup, pagination, counting, filter clearing, reset, typo correction, and no-results suggestions.

Run the query benchmark:

```bash
python chatchef.py --bench
```

The benchmark compares example queries before and after creating the composite index. Results depend on the computer, Python/SQLite versions, and data; they are not a universal performance guarantee.

## Limitations and future improvements

- The parser is rule-based and recognises supported phrases; it does not understand arbitrary language like a general-purpose language model.
- Fuzzy matching is vocabulary-based and can occasionally make an incorrect correction.
- Recipes are generated demo records, not curated real-world recipes. Nutrition and preparation values should not be used for medical, dietary, or food-safety decisions.
- Ingredient matching uses `LIKE` on delimited text. A normalised `recipe_ingredients` table would scale better.
- A production version could use a verified recipe dataset, user accounts, persistent conversations, stronger validation, and automated integration tests.

## Technology stack

- **Python** - application and rule-based NLP logic
- **Streamlit** - interactive web interface
- **SQLite** - local relational database
- **Regular expressions (`re`)** - intent and slot extraction
- **`difflib`** - fuzzy typo correction

## Author

**Nihaal Kumar Jilla**  
GitHub: [@NIHAALJILLA](https://github.com/NIHAALJILLA)
