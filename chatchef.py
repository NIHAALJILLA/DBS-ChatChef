"""DBS ChatChef - chat with a recipe database in plain English.
NL request -> slots (rule-based NLU) -> parameterised SQL -> SQLite (10,000 seeded recipes).
Multi-turn: filters persist between messages ("make it vegan", "without onion", "show more").

  python chatchef.py          interactive chat
  python chatchef.py --test   self-check (parser + multi-turn)
  python chatchef.py --bench  query latency with vs without indexes
"""
import bz2, difflib, random, re, sqlite3, sys, time

DB = "chatchef.db"
N_RECIPES = 10000

# ----------------------------------------------------------------- seed data
# main ingredient: (diet, kcal, protein_g, extra ingredients)
MAINS = {
    "paneer": ("vegetarian", 260, 18, "cream"), "tofu": ("vegan", 150, 16, "soy sauce"),
    "tempeh": ("vegan", 195, 19, "tamari"), "quinoa": ("vegan", 180, 8, "lemon"),
    "chickpea": ("vegan", 220, 12, "cumin"), "mushroom": ("vegan", 90, 6, "thyme"),
    "lentil": ("vegan", 200, 14, "turmeric"), "spinach": ("vegan", 70, 5, "nutmeg"),
    "broccoli": ("vegan", 85, 5, "sesame"), "edamame": ("vegan", 140, 14, "sea salt"),
    "potato": ("vegan", 180, 4, "paprika"), "cauliflower": ("vegan", 100, 6, "coriander"),
    "eggplant": ("vegan", 110, 3, "basil"), "black bean": ("vegan", 210, 14, "lime"),
    "sweet potato": ("vegan", 190, 4, "cinnamon"), "zucchini": ("vegan", 80, 4, "oregano"),
    "egg": ("vegetarian", 160, 13, "butter"), "halloumi": ("vegetarian", 300, 20, "mint"),
    "chicken": ("non-vegetarian", 280, 32, "pepper"), "lamb": ("non-vegetarian", 340, 28, "rosemary"),
    "beef": ("non-vegetarian", 330, 30, "thyme"), "pork": ("non-vegetarian", 295, 27, "garlic"),
    "shrimp": ("non-vegetarian", 190, 26, "lemon"), "salmon": ("non-vegetarian", 310, 30, "dill"),
    "turkey": ("non-vegetarian", 250, 31, "sage"), "fish": ("non-vegetarian", 220, 27, "parsley"),
}
SWEETS = {"mango": 120, "chocolate": 260, "apple": 110, "banana": 130, "coconut": 200,
          "almond": 230, "carrot": 100, "strawberry": 90, "blueberry": 95, "peach": 105}
# cuisine -> [(dish pattern, course, group, method)]; group: all / veg (no meat) / sweet
CUISINES = {
    "indian": [("{m} Curry", "dinner", "all", "Saute onion, ginger and garlic, add spices and tomato, simmer {m} until tender."),
               ("{m} Biryani", "lunch", "all", "Layer spiced {m} with basmati rice and steam on low heat."),
               ("{m} Tikka Masala", "dinner", "all", "Char {m}, then simmer in a creamy tomato masala."),
               ("{m} Paratha", "breakfast", "veg", "Stuff dough with spiced {m}, roll and pan-fry."),
               ("{m} Pakora", "snack", "veg", "Coat {m} in gram-flour batter and fry until crisp."),
               ("{m} Halwa", "dessert", "sweet", "Cook {m} slowly with ghee and sugar until thick.")],
    "italian": [("{m} Pasta", "lunch", "all", "Toss {m} with al dente pasta, garlic and olive oil."),
                ("{m} Risotto", "dinner", "all", "Stir arborio rice with stock, fold in {m} at the end."),
                ("{m} Pizza", "dinner", "all", "Top a thin base with sauce, {m} and cheese; bake hot."),
                ("{m} Bruschetta", "snack", "veg", "Pile seasoned {m} on toasted bread."),
                ("{m} Gelato", "dessert", "sweet", "Churn {m} with milk and sugar, then freeze.")],
    "mexican": [("{m} Tacos", "dinner", "all", "Season and cook {m}, serve in warm tortillas with salsa."),
                ("{m} Burrito Bowl", "lunch", "all", "Layer rice, beans and {m} with salsa."),
                ("{m} Quesadilla", "snack", "all", "Fill a tortilla with {m} and cheese; griddle until crisp."),
                ("{m} Breakfast Burrito", "breakfast", "all", "Scramble eggs, add {m}, wrap and toast."),
                ("{m} Churros", "dessert", "sweet", "Fry piped dough, roll in sugar, dip in {m} sauce.")],
    "chinese": [("{m} Fried Rice", "lunch", "all", "Wok-fry day-old rice with {m} and soy sauce."),
                ("{m} Stir Fry", "dinner", "all", "Flash-fry {m} with vegetables over high heat."),
                ("{m} Noodles", "lunch", "all", "Toss noodles with {m} and a savoury sauce."),
                ("{m} Dumplings", "snack", "all", "Fill wrappers with {m}, steam or pan-fry.")],
    "thai": [("{m} Green Curry", "dinner", "all", "Simmer {m} in green curry paste and coconut milk."),
             ("{m} Pad Thai", "lunch", "all", "Stir-fry rice noodles with {m}, tamarind and peanuts."),
             ("{m} Basil Stir Fry", "dinner", "all", "Fry {m} with chilli, garlic and holy basil."),
             ("{m} Spring Rolls", "snack", "veg", "Wrap {m} in rice paper and serve with dipping sauce.")],
    "japanese": [("{m} Teriyaki Bowl", "lunch", "all", "Glaze {m} in teriyaki and serve over rice."),
                 ("{m} Ramen", "dinner", "all", "Ladle hot broth over noodles and top with {m}."),
                 ("{m} Sushi Roll", "snack", "all", "Roll {m} with seasoned rice in nori."),
                 ("{m} Okonomiyaki", "breakfast", "all", "Pan-fry a cabbage batter pancake with {m}.")],
    "mediterranean": [("{m} Salad", "lunch", "all", "Toss {m} with greens, olive oil and lemon."),
                      ("{m} Grain Bowl", "lunch", "all", "Pile {m} on couscous with hummus."),
                      ("{m} Skewers", "dinner", "all", "Marinate {m}, thread on skewers and grill."),
                      ("{m} Shakshuka Bake", "breakfast", "all", "Bake {m} in spiced tomato sauce."),
                      ("{m} Baklava", "dessert", "sweet", "Layer filo with {m}, nuts and syrup.")],
    "american": [("{m} Burger", "dinner", "all", "Form or stack {m} in a bun with toppings."),
                 ("{m} Sandwich", "lunch", "all", "Grill {m} in toasted bread with cheese."),
                 ("{m} Omelette", "breakfast", "all", "Fold {m} into a fluffy egg omelette."),
                 ("{m} Soup", "lunch", "all", "Simmer {m} with stock and herbs, then blend or serve chunky."),
                 ("{m} Pie", "dessert", "sweet", "Bake {m} filling in a buttery crust."),
                 ("{m} Smoothie", "snack", "sweet", "Blend {m} with yogurt and ice.")],
}
# modifier: (kcal delta, minutes delta, extra ingredient, spice or None)
MODS = {"": (0, 0, "", None), "Spicy": (10, 0, "chilli", "hot"), "Creamy": (90, 5, "cream", "mild"),
        "Grilled": (-20, 5, "olive oil", None), "Baked": (0, 15, "garlic", None),
        "Light": (-90, -5, "lemon", "mild"), "Roasted": (20, 15, "garlic", None),
        "Smoky": (15, 10, "paprika", "medium"), "Garlic": (10, 0, "garlic", None),
        "Herb": (0, 0, "parsley", "mild"), "Coconut": (80, 5, "coconut", "mild"),
        "Honey": (60, 0, "honey", "mild")}
BASE_TIME = {"breakfast": 15, "snack": 20, "lunch": 25, "dinner": 35, "dessert": 40}
SPICE = {"indian": "medium", "thai": "medium", "mexican": "medium"}
AROMATICS = {"indian": "onion,tomato,ginger,garam masala", "italian": "tomato,olive oil,basil",
             "mexican": "onion,tomato,cumin,lime", "chinese": "ginger,garlic,soy sauce",
             "thai": "coconut,garlic,lime", "japanese": "soy sauce,ginger",
             "mediterranean": "olive oil,lemon,oregano", "american": "onion,butter"}


def build_db(path=DB):
    db = sqlite3.connect(path)
    db.execute("DROP TABLE IF EXISTS recipes")
    db.execute("""CREATE TABLE recipes(id INTEGER PRIMARY KEY, name TEXT UNIQUE, cuisine TEXT, course TEXT,
        diet TEXT, calories INT, protein_g INT, prep_time INT, difficulty TEXT, spice TEXT,
        ingredients TEXT, steps TEXT)""")
    rng, combos = random.Random(42), []
    for cuisine, dishes in CUISINES.items():
        for pat, course, group, method in dishes:
            mains = SWEETS if group == "sweet" else {k: v for k, v in MAINS.items() if group == "all" or v[0] != "non-vegetarian"}
            combos += [(cuisine, pat, course, group, method, m, mod) for m in mains for mod in MODS]
    rng.shuffle(combos)
    rows, seen = [], set()
    for cuisine, pat, course, group, method, m, mod in combos:
        name = f"{mod} {pat.format(m=m.title())}".strip()
        if name in seen:
            continue
        seen.add(name)
        dk, dm, extra, spice = MODS[mod]
        if group == "sweet":
            diet, kcal, prot, ex = "vegetarian", SWEETS[m] + 150, 3, "sugar"
        else:
            diet, kcal, prot, ex = MAINS[m][0], MAINS[m][1], MAINS[m][2], MAINS[m][3]
        kcal += rng.randint(60, 200) + dk
        t = max(5, BASE_TIME[course] + dm + rng.randint(-5, 15))
        ing = ",".join(dict.fromkeys(filter(None, [m, ex, extra] + rng.sample(AROMATICS[cuisine].split(","), rng.randint(1, 2)))))
        rows.append((name, cuisine, course, diet, kcal, prot, t, "easy" if t <= 20 else "medium" if t <= 45 else "hard",
                     spice or SPICE.get(cuisine, "mild"), "," + ing + ",", method.format(m=m)))
        if len(rows) == N_RECIPES:
            break
    db.executemany("INSERT INTO recipes(name,cuisine,course,diet,calories,protein_g,prep_time,difficulty,spice,"
                   "ingredients,steps) VALUES(?,?,?,?,?,?,?,?,?,?,?)", rows)
    db.commit()
    return db


def add_indexes(db):  # one composite index beats five single-column ones for these multi-filter queries
    db.execute("CREATE INDEX IF NOT EXISTS ix_main ON recipes(cuisine, diet, course)")
    db.execute("ANALYZE")


# --------------------------------------------------------------------- NLU
COURSES = ["breakfast", "lunch", "dinner", "snack", "dessert"]
ORD = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "last": -1}
NEG = r"(without|no|exclude|excluding|except|avoid|hate|not|dont|don't|skip)\s+(?:\w+\s+){0,2}$"
CLEAR = {"cuisine": ["cuisine"], "diet": ["diet"], "course": ["course", "meal"], "max_kcal": ["calorie", "calories"],
         "max_time": ["time"], "min_protein": ["protein"], "spice": ["spice"], "difficulty": ["difficulty"],
         "include": ["ingredient", "ingredients"], "exclude": ["exclusion", "exclusions"]}


class Chef:
    def __init__(self, db):
        self.db = db
        self.vocab = sorted({i for (s,) in db.execute("SELECT ingredients FROM recipes") for i in s.strip(",").split(",")},
                            key=len, reverse=True)
        self.known = set(COURSES) | set(CUISINES) | {w for v in self.vocab for w in v.split()} | {
            "vegan", "vegetarian", "spicy", "mild", "easy", "hard", "medium", "protein", "calorie", "calories"}
        self.reset()

    def reset(self):
        self.s = dict(include=[], exclude=[])
        self.last, self.offset = [], 0

    # -- helpers
    def fix_typos(self, text):  # ponytail: difflib fuzzy match, swap for embeddings if vocab grows
        out = []
        for w in text.split():
            c = difflib.get_close_matches(w, self.known, 1, 0.82) if len(w) >= 5 and w not in self.known else []
            out.append(c[0] if c else w)
        return " ".join(out)

    def parse(self, text):
        """Update self.s from text. Returns intent."""
        t = self.fix_typos(text.lower().strip())
        s = self.s
        if re.search(r"\b(reset|start over|new search|clear all|forget everything)\b", t):
            self.reset()
            return "reset"
        if re.fullmatch(r"(hi|hello|hey|help|\?)\W*", t): return "help"
        if re.fullmatch(r"(bye|quit|exit|thanks?)\W*", t): return "bye"
        m = re.search(r"\b(?:#|number |no\.? |option )?(\d+|first|second|third|fourth|last)(?:st|nd|rd)?\b.*\b(details?|recipe|steps|ingredients)\b"
                      r"|\b(details?|recipe|steps|ingredients|more about|tell me about)\b.*?(?:#|number |no\.? |option |the )?(\d+|first|second|third|fourth|last)\b", t)
        if m and self.last:
            tok = next(g for g in (m.group(1), m.group(4)) if g)
            self.pick = ORD[tok] if tok in ORD else int(tok) - 1
            return "detail"
        if re.fullmatch(r"(show |give me |see )?(some )?(more|next)( please)?\W*", t): return "more"
        for slot, words in CLEAR.items():  # "any cuisine", "remove the calorie filter"
            if any(re.search(rf"\b(any|all|remove|clear|drop|forget|ignore)\s+(the\s+)?{w}s?\b", t) for w in words):
                s[slot] = [] if slot in ("include", "exclude") else None
                s.pop(slot, None) if slot not in ("include", "exclude") else None
                return "search"
        # slots
        for c in CUISINES:
            if re.search(rf"\b{c}\b", t): s["cuisine"] = c
        for c in COURSES:
            if re.search(rf"\b{c}s?\b", t): s["course"] = c
        if re.search(r"\bnon[- ]?veg\b|\bmeat\b", t): s["diet"] = "non-vegetarian"
        elif re.search(r"\bvegan\b", t): s["diet"] = "vegan"
        elif re.search(r"\bveg(etarian|gie|gies)?\b", t): s["diet"] = "vegetarian"
        if (x := re.search(r"(?:under|below|less than|max|at most|<)\s*(\d+)\s*(?:k?cal)", t)): s["max_kcal"] = int(x[1])
        if (x := re.search(r"(?:over|above|more than|at least|>)\s*(\d+)\s*(?:k?cal)", t)): s["min_kcal"] = int(x[1])
        if (x := re.search(r"(?:under|within|less than|max|in|at most|<)\s*(\d+)\s*(?:min)", t)): s["max_time"] = int(x[1])
        if (x := re.search(r"(?:over|above|at least|more than)\s*(\d+)\s*g?\s*(?:of\s*)?protein|(\d+)\s*g\s*(?:of\s*)?protein", t)):
            s["min_protein"] = int(x[1] or x[2])
        if re.search(r"high[- ]protein", t): s["min_protein"] = max(s.get("min_protein") or 0, 25)
        if re.search(r"low[- ]cal|\blight\b|diet food", t): s["max_kcal"] = min(s.get("max_kcal") or 9999, 350)
        if re.search(r"\bquick|\bfast\b|\bin a hurry\b", t): s["max_time"] = min(s.get("max_time") or 999, 20)
        for d in ("easy", "medium", "hard"):
            if re.search(rf"\b{d}\b(?! spice)", t) and d != "medium": s["difficulty"] = d
        if re.search(r"\bsimple\b", t): s["difficulty"] = "easy"
        if re.search(r"\bspicy|\bhot\b|\bfiery\b", t): s["spice"] = "hot"
        elif re.search(r"\bmild\b|\bnot spicy\b", t): s["spice"] = "mild"
        if re.search(r"(highest|most|more) protein|protein[- ]rich", t): s["sort"] = "protein_g DESC"
        elif re.search(r"(lowest|fewest|least) cal", t): s["sort"] = "calories ASC"
        elif re.search(r"quickest|fastest|shortest", t): s["sort"] = "prep_time ASC"
        if (x := re.search(r"(?:top|show|give me|first|list)\s*(\d+)\b(?!\s*(?:min|cal|g))|\b(\d+)\s+(?:recipes|dishes|options|ideas)", t)):
            s["limit"] = min(int(x[1] or x[2]), 25)
        # ingredients: include unless preceded by a negation word
        for ing in self.vocab:
            for x in re.finditer(rf"\b{re.escape(ing)}(?:s|es)?\b", t):
                if ing in s["exclude"] or ing in s["include"] and not re.search(NEG, t[:x.start()]): continue
                if re.search(NEG, t[:x.start()]):
                    s["exclude"].append(ing)
                    if ing in s["include"]: s["include"].remove(ing)
                elif ing not in (s.get("cuisine"),):
                    s["include"].append(ing)
                    if ing in s["exclude"]: s["exclude"].remove(ing)
        return "count" if re.search(r"\bhow many\b", t) else "search"

    # -- SQL generation
    def sql(self, count=False):
        s, w, p = self.s, [], []
        for col in ("cuisine", "course", "difficulty", "spice"):
            if s.get(col): w.append(f"{col} = ?"); p.append(s[col])
        if s.get("diet") == "vegetarian": w.append("diet IN ('vegan','vegetarian')")
        elif s.get("diet"): w.append("diet = ?"); p.append(s["diet"])
        for k, col, op in (("max_kcal", "calories", "<="), ("min_kcal", "calories", ">="),
                           ("max_time", "prep_time", "<="), ("min_protein", "protein_g", ">=")):
            if s.get(k) is not None: w.append(f"{col} {op} ?"); p.append(s[k])
        for i in s["include"]: w.append("ingredients LIKE ?"); p.append(f"%,{i},%")
        for i in s["exclude"]: w.append("ingredients NOT LIKE ?"); p.append(f"%,{i},%")
        where = " WHERE " + " AND ".join(w) if w else ""
        if count: return f"SELECT COUNT(*) FROM recipes{where}", p
        return (f"SELECT name,cuisine,course,diet,calories,protein_g,prep_time,spice,ingredients,steps FROM recipes{where} "
                f"ORDER BY {s.get('sort', 'id')} LIMIT ? OFFSET ?", p + [s.get("limit", 5), self.offset])

    def filters(self):
        s = self.s
        parts = [f"{k}={v}" for k, v in s.items() if k not in ("include", "exclude", "limit", "sort") and v is not None]
        parts += [f"with {i}" for i in s["include"]] + [f"without {i}" for i in s["exclude"]]
        return ", ".join(parts) or "none"

    # -- reply
    def reply(self, text):
        intent = self.parse(text)
        if intent == "help":
            return ("Ask me for recipes, e.g. 'vegan Indian dinner under 400 calories'. Then refine: 'make it spicy', "
                    "'without onion', 'high protein', 'show more', 'details on the second one', 'how many?', 'reset'.")
        if intent == "bye": return "Happy cooking!"
        if intent == "reset": return "Okay, cleared all filters. What would you like to cook?"
        if intent == "detail":
            try: r = self.last[self.pick]
            except IndexError: return "I don't have that number in the last results."
            return (f"{r[0]} ({r[1]}, {r[2]}, {r[3]})\n  {r[4]} kcal | {r[5]} g protein | {r[6]} min | spice: {r[7]}\n"
                    f"  Ingredients: {r[8].strip(',').replace(',', ', ')}\n  Method: {r[9]}")
        if intent == "more": self.offset += self.s.get("limit", 5)
        else: self.offset = 0
        if intent == "count":
            q, p = self.sql(count=True)
            return f"{self.db.execute(q, p).fetchone()[0]} recipes match.   [filters: {self.filters()}]\n  SQL: {q}  {p}"
        q, p = self.sql()
        rows = self.db.execute(q, p).fetchall()
        if not rows:
            return "No recipes match. " + self._suggest() + f"   [filters: {self.filters()}]"
        self.last = rows
        lines = [f"{self.offset + i + 1}. {r[0]} - {r[1]}, {r[2]}, {r[3]} | {r[4]} kcal | {r[5]}g protein | {r[6]} min | {r[7]}"
                 for i, r in enumerate(rows)]
        return "\n".join(lines) + f"\n[filters: {self.filters()}]\n  SQL: {q}  {p}"

    def _suggest(self):  # which single filter, if dropped, would give results?
        keep, hints = dict(self.s), []
        for k in [k for k, v in keep.items() if v and k not in ("limit", "sort")]:
            self.s = {**keep, k: ([] if k in ("include", "exclude") else None)}
            q, p = self.sql(count=True)
            n = self.db.execute(q, p).fetchone()[0]
            if n: hints.append(f"dropping '{k}' gives {n}")
        self.s = keep
        return ("Try: " + "; ".join(hints) + ".") if hints else "Say 'reset' to start over."


# ------------------------------------------------------------------- modes
def get_db():
    import os
    if not os.path.exists(DB) and os.path.exists(DB + ".sql.bz2"):
        db = sqlite3.connect(DB)
        with bz2.open(DB + ".sql.bz2", "rt", encoding="utf-8") as snapshot:
            db.executescript(snapshot.read())
        db.close()
    db = sqlite3.connect(DB) if os.path.exists(DB) else build_db()
    add_indexes(db)
    return db


def selftest():
    db = build_db(":memory:")
    n = db.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]
    assert n >= 1000, n
    add_indexes(db)
    c = Chef(db)
    r = c.reply("vegan Indian dinner under 500 calories")
    assert c.s["diet"] == "vegan" and c.s["cuisine"] == "indian" and c.s["course"] == "dinner" and c.s["max_kcal"] == 500
    assert all(x[3] == "vegan" and x[4] <= 500 for x in c.last) and c.last, r
    c.reply("make it spicy")                      # multi-turn: earlier slots persist
    assert c.s["spice"] == "hot" and c.s["cuisine"] == "indian"
    c.reply("without onion")
    assert "onion" in c.s["exclude"] and c.last and all(",onion," not in x[8] for x in c.last)
    c.reply("what about Thai")                    # override one slot, keep rest
    assert c.s["cuisine"] == "thai" and c.s["diet"] == "vegan" and "onion" in c.s["exclude"]
    first = c.last[0][0]
    assert first in c.reply("details on the first one")
    c.reply("show more"); assert c.offset == 5
    assert "recipes match" in c.reply("how many are there?")
    c.reply("any cuisine"); assert not c.s.get("cuisine") and c.s["diet"] == "vegan"
    c.reply("reset"); assert c.s["include"] == [] and "diet" not in c.s
    c.reply("quick high protein chiken lunch")    # typo + synonyms
    assert c.s["max_time"] <= 20 and c.s["min_protein"] >= 25 and "chicken" in c.s["include"]
    assert "Try:" in (c.reply("vegan lamb") if c.reply("reset") else "")  # impossible combo -> suggestions
    print(f"all checks passed ({n} recipes)")


def bench():
    db = build_db(":memory:")
    c = Chef(db)
    qs = ["vegan indian dinner", "vegetarian italian lunch under 500 calories", "non-vegetarian thai dinner high protein",
          "mexican snack under 30 minutes", "japanese lunch easy", "mediterranean breakfast without garlic", "american dessert",
          "chinese dinner under 600 calories"]
    plans = []
    for q in qs:
        c.reset(); c.parse(q); plans.append(c.sql())
    def run(reps=500):
        t = time.perf_counter()
        for _ in range(reps):
            for sql, p in plans: db.execute(sql, p).fetchall()
        return (time.perf_counter() - t) / (reps * len(plans)) * 1000
    before = run()
    add_indexes(db)
    after = run()
    print(f"avg query: {before:.3f} ms without indexes -> {after:.3f} ms with indexes ({(1 - after / before) * 100:.0f}% faster)")


def chat():
    chef = Chef(get_db())
    print("DBS ChatChef - type 'help' for examples, 'quit' to leave.")
    while True:
        try: msg = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt): break
        if not msg: continue
        out = chef.reply(msg)
        print("chef>", out)
        if out == "Happy cooking!": break


if __name__ == "__main__":
    {"--test": selftest, "--bench": bench}.get(sys.argv[1] if len(sys.argv) > 1 else "", chat)()