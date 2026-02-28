import json
import re
import random
import os
from bs4 import BeautifulSoup
from rapidfuzz import fuzz, process
from typing import Optional
from db import init_db, log_message

# Initialise DB at startup (creates tables if they don't exist)
init_db()

# -----------------------------------------
# LOAD DATA  (API first — live updates reflected instantly, bundled fallback)
# -----------------------------------------

DATA_FILE = os.path.join(os.path.dirname(__file__), "info.json")
API_URL   = "https://innovativeskillsbd.com/api/courses/info"

def load_data():
    """
    Load order:
    1. Live API  — always tried first so any course/instructor update is instantly reflected.
    2. Bundled info.json — offline fallback if the API is unreachable.
    """
    # 1. Live API first
    try:
        import requests
        r = requests.get(API_URL, timeout=12)
        r.raise_for_status()
        data = r.json()
        if data.get("courses"):
            print("Data loaded from live API")
            return data
        print("API returned empty courses list, falling back to bundled file")
    except Exception as e:
        print(f"Live API unreachable ({e}), falling back to bundled file")

    # 2. Bundled file fallback
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            print("Data loaded from bundled info.json (offline fallback)")
            return data
        except Exception as e:
            print(f"Could not read info.json: {e}")

    print("No data source available — chatbot will have empty course list")
    return {"courses": [], "instructors": []}

_data       = load_data()
courses     = _data.get("courses", [])
instructors = _data.get("instructors", [])

# -----------------------------------------
# RESPONSE BANKS
# -----------------------------------------

GREETINGS = [
    "Hello! How can I help you today?",
    "Hi there! What would you like to know?",
    "Hey! Welcome to Innovative Skills BD! How may I assist you?",
    "Hello! Great to connect! What can I help with?",
]
FAREWELLS = [
    "Goodbye! Feel free to come back anytime!",
    "See you later! Best of luck with your learning journey!",
    "Take care! Feel free to reach out if you have more questions!",
    "Bye! Happy learning!",
]
THANKS = [
    "You're welcome! Anything else you'd like to know?",
    "Happy to help! Is there anything else?",
    "My pleasure! Feel free to ask more questions!",
    "Glad I could assist! What else can I help with?",
]

# -----------------------------------------
# CAREER MAPS
# -----------------------------------------

CAREER_MAP = {
    "web developer": [
        "web development","web design","django","laravel","php",
        "html","css","javascript","react","angular","vue","node",
        "frontend","bootstrap","wordpress","web programming","mern",
    ],
    "data scientist": [
        "machine learning","deep learning","nlp","natural language processing",
        "data science","data analysis","python","statistics","tensorflow",
        "keras","pandas","numpy","data mining","big data","ai","artificial intelligence",
    ],
    "ai engineer": [
        "deep learning","machine learning","ai","artificial intelligence",
        "nlp","computer vision","tensorflow","pytorch","neural network",
        "data science","python",
    ],
    "software engineer": [
        "data structure","algorithm","django","laravel","web development",
        "python","java","c++","c#","software development","oop",
        "programming","git","api","backend","fullstack","full stack","mern",
    ],
    "devops engineer": [
        "linux","docker","kubernetes","aws","azure","cloud",
        "ci/cd","devops","git","ansible","terraform","jenkins",
        "infrastructure","shell scripting","bash","networking",
    ],
    "cybersecurity": [
        "cybersecurity","cyber security","ethical hacking","network security",
        "penetration testing","pen testing","linux","security","firewall",
        "vulnerability","kali linux","information security","infosec",
    ],
    "mobile developer": [
        "android","ios","react native","flutter","mobile","kotlin",
        "swift","dart","mobile app","app development",
    ],
    "database administrator": [
        "sql","mysql","postgresql","mongodb","database","nosql",
        "oracle","data warehouse","redis","elasticsearch",
    ],
    "ui/ux designer": [
        "ui","ux","figma","adobe xd","design","photoshop",
        "illustrator","canva","user interface","user experience",
        "graphic design","prototyping","wireframe",
    ],
    "digital marketer": [
        "seo","digital marketing","social media","content marketing",
        "google ads","facebook ads","email marketing","affiliate marketing",
        "e-commerce","growth hacking","ppc","analytics",
    ],
    "project manager": [
        "project management","scrum","agile","jira","pmp",
        "leadership","communication","product management","kanban",
    ],
}

CAREER_SYNONYMS = {
    "web developer": [
        "web developer","web dev","web designer","frontend developer","front end developer",
        "front-end developer","frontend dev","backend developer","back end developer",
        "back-end developer","backend dev","fullstack developer","full stack developer",
        "full-stack developer","fullstack dev","website developer","website designer",
        "react developer","angular developer","vue developer","javascript developer",
        "ui developer","web programmer","web engineer","mern developer",
    ],
    "data scientist": [
        "data scientist","data analyst","data engineer","ml engineer",
        "machine learning engineer","data professional","analytics engineer",
        "bi analyst","statistician","quantitative analyst","quant","data mining expert",
    ],
    "ai engineer": [
        "ai engineer","artificial intelligence engineer","ai developer","ai specialist",
        "ai researcher","deep learning engineer","nlp engineer","computer vision engineer",
        "ai professional","intelligent systems engineer","machine learning engineer","ml engineer",
    ],
    "software engineer": [
        "software engineer","software developer","software dev","swe","programmer",
        "coder","software architect","software professional","application developer",
        "backend engineer","systems engineer",
    ],
    "devops engineer": [
        "devops engineer","devops","cloud engineer","cloud architect",
        "site reliability engineer","sre","infrastructure engineer","platform engineer",
        "systems administrator","sysadmin","cloud developer","aws engineer",
        "azure engineer","gcp engineer","kubernetes engineer","docker engineer","ci/cd engineer",
    ],
    "cybersecurity": [
        "cybersecurity","cyber security","security engineer","security analyst",
        "ethical hacker","penetration tester","pen tester","infosec",
        "information security","network security engineer","security professional",
        "security researcher","cyber analyst","soc analyst","vulnerability analyst","white hat hacker",
    ],
    "mobile developer": [
        "mobile developer","android developer","ios developer","mobile app developer",
        "react native developer","flutter developer","mobile engineer","mobile programmer",
        "kotlin developer","swift developer","app maker","mobile coder",
    ],
    "database administrator": [
        "database administrator","dba","database engineer","database developer",
        "sql developer","database architect","data warehouse engineer",
        "database professional","database manager","nosql developer","db admin","database expert",
    ],
    "ui/ux designer": [
        "ui designer","ux designer","ui/ux designer","product designer",
        "interaction designer","visual designer","user experience designer",
        "user interface designer","graphic designer","design engineer",
        "ui ux designer","uiux designer","figma designer","creative designer",
    ],
    "digital marketer": [
        "digital marketer","digital marketing specialist","seo specialist","seo expert",
        "content marketer","social media manager","ppc specialist","growth hacker",
        "performance marketer","email marketer","marketing analyst",
        "online marketer","e-commerce specialist","marketing professional","marketing expert",
    ],
    "project manager": [
        "project manager","scrum master","agile coach","product manager","product owner",
        "program manager","it manager","tech lead","team lead",
        "engineering manager","delivery manager","project lead",
    ],
}

CAREER_TRIGGER_PHRASES = [
    "want to be","want to become","become a","become an",
    "aspire to be","aspire to become","goal is to be","goal is to become",
    "dream to be","dream to become","planning to become","plan to become",
    "aiming to become","aim to become","looking to become",
    "interested in becoming","thinking of becoming",
    "career in","career as","career path",
    "start a career","begin a career","build a career",
    "enter the field","get into the field","break into",
    "transition to","switch to","move into",
    "get a job as","get a job in","find a job as",
    "want a job in","work as","work in",
    "how to become","how do i become","how can i become",
    "what to learn to become","what should i learn to become",
    "what should i study to become",
    "courses to become","course to become",
    "courses for becoming","course for becoming",
    "path to become","roadmap to become",
    "roadmap for","learning path for",
    "what courses for","which courses for",
    "what course for","which course for",
    "which courses are better for","which course is better for",
    "what courses should i","which courses should i",
    "recommend courses for","suggest courses for",
    "skills needed to become","skills for becoming",
    "pursue a career","pursuing a career",
    "i want to","i'd like to","i would like to",
    "i plan to","i am planning to",
    "i am interested in becoming","i'm interested in becoming",
]

CAREER_EMOJI = {
    "web developer":"","data scientist":"","ai engineer":"",
    "software engineer":"","devops engineer":"","cybersecurity":"",
    "mobile developer":"","database administrator":"",
    "ui/ux designer":"","digital marketer":"","project manager":"",
}

# -----------------------------------------
# HELPERS
# -----------------------------------------

def word_in_text(word: str, text: str) -> bool:
    return bool(re.search(r'\b' + re.escape(word) + r'\b', text))

def clean_html(text: str) -> str:
    if not text:
        return ""
    return BeautifulSoup(text, "html.parser").get_text(separator="\n").strip()

def fuzzy_match_course(query: str, threshold: int = 70):
    if not courses:
        return None
    titles = [c["course_title"] for c in courses]
    m = process.extractOne(query, titles, scorer=fuzz.token_sort_ratio)
    if m and m[1] >= threshold:
        return next(c for c in courses if c["course_title"] == m[0])
    return None

def fuzzy_match_instructor(query: str, threshold: int = 65):
    if not instructors:
        return None
    names = [i["Name"] for i in instructors]
    m = process.extractOne(query, names, scorer=fuzz.token_sort_ratio)
    if m and m[1] >= threshold:
        return next(i for i in instructors if i["Name"] == m[0])
    return None

def extract_course_names_from_query(query: str) -> list:
    STOP_WORDS = {
        "course","courses","class","classes","learn","about","with","using",
        "from","tell","give","show","what","which","that","this","these","those",
        "is","are","was","were","the","and","for","me","my","information","details",
        "info","overview","description","want","need","like","make","build","create",
        "study","better","best","good","great","recommend","suggest",
        "become","becoming","developer","engineer","specialist","development",
        "programming","program","professional","expert","career","field","job","work","role",
        "basic","basics","advanced","complete","full","new","data","web","tech","technology",
        "software","digital","intro","introduction","foundation","beginner","artificial",
        "intelligence","science","analysis","analyst",
        "have","also","more","some","any","your","their","there","here","then","than",
        "into","onto",
    }
    q_lower = query.lower()
    q_tokens = {t for t in re.findall(r'[a-z0-9#+.]+', q_lower) if len(t) > 3} - STOP_WORDS
    if not q_tokens:
        return []
    scored = []
    for course in courses:
        t_tokens = {t for t in re.findall(r'[a-z0-9#+.]+', course["course_title"].lower())
                    if len(t) > 3} - STOP_WORDS
        if not t_tokens:
            continue
        matches = t_tokens & q_tokens
        if matches:
            score = len(matches) / len(t_tokens)
            scored.append((score, len(matches), course))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [c for s, _, c in scored if s >= 0.3]

def has_modules(description: str) -> bool:
    if not description:
        return False
    soup = BeautifulSoup(description, "html.parser")

    cleaned = clean_html(description)
    if any(kw in cleaned for kw in ["KEY MODULES", "Course Modules"]):
        return True

    BOILERPLATE_TRIGGERS = [
        "certificate", "certifcate", "certif", "evaluation", "evaluate",
        "attendance", "assignment", "mock test", "project submission",
        "soft skills", "bootcamp", "white belt", "black belt",
        "general certif", "how do we", "will you get",
    ]
    for lst in soup.find_all(["ol", "ul"]):
        items = [li.get_text().strip() for li in lst.find_all("li") if li.get_text().strip()]
        if not items:
            continue
        boilerplate_count = sum(
            1 for item in items
            if any(t in item.lower() for t in BOILERPLATE_TRIGGERS)
        )
        if boilerplate_count / len(items) < 0.5:
            return True

    EXCLUDE_HEADINGS = {"conclusion", "conclusion:"}
    meaningful_h2 = [
        tag.get_text().strip()
        for tag in soup.find_all("h2")
        if tag.get_text().strip()
        and tag.get_text().strip().lower().rstrip(":") not in EXCLUDE_HEADINGS
        and not any(t in tag.get_text().lower() for t in BOILERPLATE_TRIGGERS)
    ]
    if meaningful_h2:
        return True

    return False


def extract_modules(description: str) -> str:
    if not description:
        return "__NO_MODULES__"

    soup = BeautifulSoup(description, "html.parser")

    BOILERPLATE_TRIGGERS = [
        "certificate", "certifcate", "certif", "evaluation", "evaluate",
        "attendance", "assignment", "mock test", "project submission",
        "soft skills", "bootcamp", "white belt", "black belt",
        "general certif", "how do we", "will you get",
    ]

    # PATH A: KEY MODULES anchor -> numbered <li> items
    key_modules_el = None
    for el in soup.find_all(["p", "ins", "strong", "h2", "h3", "h4"]):
        if "KEY MODULES" in el.get_text().upper():
            key_modules_el = el
            break

    if key_modules_el:
        target_list = None
        for sib in key_modules_el.parent.next_siblings if key_modules_el.parent else []:
            if sib.name in ("ol", "ul"):
                target_list = sib
                break
        if not target_list:
            for sib in key_modules_el.next_siblings:
                if hasattr(sib, "name") and sib.name in ("ol", "ul"):
                    target_list = sib
                    break

        if target_list:
            items = [li.get_text().strip() for li in target_list.find_all("li") if li.get_text().strip()]
            if items:
                return "\n".join(f"{i}. {item}" for i, item in enumerate(items, 1))

    # PATH B: <h2> headings as module topics (Deep Learning style)
    EXCLUDE_HEADINGS = {"conclusion", "conclusion:"}
    h2_items = []
    for tag in soup.find_all("h2"):
        text = tag.get_text().strip()
        if not text:
            continue
        if text.lower().rstrip(":") in EXCLUDE_HEADINGS:
            continue
        if any(t in text.lower() for t in BOILERPLATE_TRIGGERS):
            continue
        h2_items.append(text.rstrip(":").strip())

    if h2_items:
        return "\n".join(f"{i}. {item}" for i, item in enumerate(h2_items, 1))

    return "__NO_MODULES__"


def extract_prerequisites(description: str) -> Optional[str]:
    if not description:
        return None
    cleaned = clean_html(description).lower()
    for kw in ["prerequisite","prerequisites","required knowledge","you should know","basic knowledge"]:
        if kw in cleaned:
            start = cleaned.find(kw)
            return cleaned[start:start + 300]
    return None

# -----------------------------------------
# CAREER DETECTION
# -----------------------------------------

def detect_career_intent(message: str) -> Optional[str]:
    q = message.lower().strip()
    all_synonyms = [
        (career, syn)
        for career, synonyms in CAREER_SYNONYMS.items()
        for syn in synonyms
    ]
    sorted_synonyms = sorted(all_synonyms, key=lambda x: len(x[1]), reverse=True)
    has_trigger = any(trigger in q for trigger in CAREER_TRIGGER_PHRASES)

    if has_trigger:
        for career, syn in sorted_synonyms:
            if syn in q:
                return career
        synonym_strings = [s for _, s in all_synonyms]
        m = process.extractOne(q, synonym_strings, scorer=fuzz.partial_ratio)
        if m and m[1] >= 80:
            for career, syn in all_synonyms:
                if syn == m[0]:
                    return career
    else:
        for career, syn in sorted_synonyms:
            if word_in_text(syn, q):
                return career
    return None

def filter_courses_by_career(career: str) -> list:
    keywords = CAREER_MAP.get(career, [])
    matched, seen = [], set()
    for course in courses:
        if course["id"] in seen:
            continue
        title = course["course_title"].lower()
        desc  = clean_html(course.get("course_description","") or "").lower()
        if any(kw in title or kw in desc for kw in keywords):
            matched.append(course)
            seen.add(course["id"])
    return matched

def format_career_response(career: str, matched: list) -> str:
    label = career.title()
    out   = f"**Career Path: {label}**\n\n"
    out  += f"Great choice! Here are courses to help you become a **{label}**:\n\n"
    if matched:
        for i, c in enumerate(matched[:6], 1):
            out += f"{i}. **{c['course_title']}**\n"
            out += f"   Fee: {c['course_fee']}  |  Duration: {c['course_duration']}\n\n"
        out += "**Tip:** Start with fundamentals then advance progressively!\n\n"
        out += "Ask me about any specific course for more details!"
    else:
        out += ("We're continuously adding courses. "
                "Ask *'What courses do you offer?'* to see all available options.")
    return out

# -----------------------------------------
# COURSE SEARCH  (no FAISS - simpler & HF-friendly)
# -----------------------------------------

def search_course(query: str):
    """
    Return (course, confidence) using a two-scorer fuzzy strategy + keyword scoring.
    - token_sort_ratio   : good for queries where word order varies
    - partial_ratio      : good for short queries against long titles
    Both are tried; the higher confident match wins.

    Acronym/alias expansion is applied first so short terms like "NLP", "DSA",
    "MERN" etc. are expanded into their full form before fuzzy matching.
    """
    # Acronym / alias expansion
    ALIASES = {
        r'\bnlp\b':              'natural language processing',
        r'\bdsa\b':              'data structure algorithm',
        r'\bdata structures?\b': 'data structure algorithm',
        r'\bmern\b':             'mern web development',
        r'\bdeep learning\b':    'deep learning computer vision',
        r'\bdl\b':               'deep learning computer vision',
        r'\bcv\b':               'computer vision',
        r'\bml\b':               'machine learning',
        r'\bai\b':               'artificial intelligence',
        r'\bphp\b':              'php laravel',
        r'\blaravel\b':          'php laravel',
        r'\bdjango\b':           'django web development',
        r'\bseo\b':              'digital marketing seo',
        r'\buiux\b':             'ui ux design',
        r'\bui ux\b':            'ui ux design',
        r'\bresearch\b':         'deep reinforcement learning research',
    }
    expanded = query.lower().strip()
    for pattern, replacement in ALIASES.items():
        expanded = re.sub(pattern, replacement, expanded)

    titles = [c["course_title"] for c in courses]
    if not titles:
        return None, 0.0

    best_title, best_score = None, 0

    for q in ([query, expanded] if expanded != query.lower().strip() else [query]):
        m1 = process.extractOne(q, titles, scorer=fuzz.token_sort_ratio)
        m2 = process.extractOne(q, titles, scorer=fuzz.partial_ratio)
        if m1 and m1[1] >= 45 and m1[1] > best_score:
            best_title, best_score = m1[0], m1[1]
        if m2 and m2[1] >= 55 and m2[1] > best_score:
            best_title, best_score = m2[0], m2[1]

    if best_title:
        matched = next((c for c in courses if c["course_title"] == best_title), None)
        if matched:
            return matched, 0.8

    found = extract_course_names_from_query(query)
    if found:
        return found[0], 0.6

    return None, 0.0


def search_instructor(query: str):
    m = fuzzy_match_instructor(query, threshold=60)
    return (m, 0.8) if m else (None, 0.0)

# -----------------------------------------
# INTENT DETECTION
# -----------------------------------------

def detect_intents(query: str) -> list:
    q = query.lower().strip()
    intents = []

    if (any(word_in_text(w, q) for w in ["hello","hi","hey"]) or
            any(p in q for p in ["good morning","good evening","good afternoon"])):
        intents.append("greeting")

    if (any(word_in_text(w, q) for w in ["bye","goodbye","later"]) or
            any(p in q for p in ["see you","take care"])):
        intents.append("farewell")

    if any(w in q for w in ["thank","thanks","appreciate","grateful"]):
        intents.append("thanks")

    if "how are you" in q or "how r u" in q:
        intents.append("how_are_you")

    if any(w in q for w in ["compare","difference between","vs","versus"]):
        intents.append("comparison")

    if any(w in q for w in ["recommend","suggest","best","should i","which course","better"]):
        intents.append("recommendation")

    if any(w in q for w in ["certificate","certification","certified"]):
        intents.append("certificate")

    if any(kw in q for kw in ["module","modules","syllabus","topics","topic",
                               "content","curriculum","outline","lessons","chapters"]):
        intents.append("modules")

    if any(w in q for w in ["prerequisite","prerequisites","need to know",
                             "required knowledge","do i need"]):
        intents.append("prerequisites")

    instructor_list_patterns = [
        "who are instructors","who are the instructors","list instructors",
        "list of instructors","all instructors","tell about instructors","show instructors",
    ]
    if any(p in q for p in instructor_list_patterns):
        intents.append("all_instructors")

    if "who is" in q or ("instructor" in q and "who" in q):
        intents.append("instructor_detail")

    if "who teach" in q or "taught by" in q:
        intents.append("instructor_for_course")

    if ("instructor" in q and
            not any(w in q for w in ["fee","duration","course"]) and
            "instructor_detail" not in intents and
            "all_instructors" not in intents):
        intents.append("all_instructors")

    if "course" in q and any(w in q for w in ["list","available","offer","all courses"]):
        intents.append("all_courses")

    if any(w in q for w in ["fee","price","cost","charge","how much","expensive","cheap"]):
        intents.append("fee")

    if any(w in q for w in ["duration","how long","length","time"]):
        intents.append("duration")

    if any(w in q for w in ["under","less than","more than","longer than","shorter than"]):
        intents.append("filter")

    if any(w in q for w in ["detail","details","description","info","information",
                             "overview","about","tell me about"]):
        intents.append("course_details")

    non_meta = [i for i in intents if i not in ("greeting","farewell","thanks","how_are_you")]
    if not non_meta:
        intents.append("general")

    return intents

# -----------------------------------------
# FORMATTERS
# -----------------------------------------

def format_course_details(course: dict, suggest: bool = True) -> str:
    out  = f"**{course['course_title']}**\n\n"
    out += f"Duration: {course['course_duration']}\n"
    out += f"Fee: {course['course_fee']}\n"
    if course.get("discount_percent") and course.get("discount_percent") != "N/A":
        out += f"Discount: {course['discount_percent']}%\n"
        out += f"Discounted Fee: {course['discount_fee']} BDT\n"
    desc_raw = course.get("course_description", "") or ""
    desc = _extract_intro(desc_raw)
    if desc:
        out += f"\nDescription:\n{desc}\n"
    if suggest:
        course_has_mods = has_modules(desc_raw)
        out += "\n**Want to know more?** Ask about:\n"
        if course_has_mods:
            out += "- Course modules/syllabus\n"
        out += "- Prerequisites\n"
        out += "- Instructor details\n"
        out += "- Certificate information"
    return out


def _extract_intro(description: str) -> str:
    if not description:
        return ""
    soup = BeautifulSoup(description, "html.parser")
    intro_parts = []
    for el in soup.children:
        if not hasattr(el, "name") or not el.name:
            continue
        if "KEY MODULES" in el.get_text().upper():
            break
        if el.name == "h2":
            break
        text = el.get_text().strip()
        if text:
            intro_parts.append(text)
    intro = "\n".join(intro_parts).strip()
    if not intro:
        intro = clean_html(description)
    return intro[:700] + ("..." if len(intro) > 700 else "")


def format_instructor_details(inst: dict) -> str:
    out  = f"**{inst['Name']}**\n\n"
    out += f"**Designation:** {inst['Designation']}\n"
    out += f"**Education:** {inst['Education']}\n"
    out += f"**Experience:** {inst.get('NumOfExperience','N/A')} years\n"
    out += f"**Organization:** {inst.get('Organization','N/A')}\n"
    skills = inst.get("Skill","")
    if skills:
        out += f"\n**Skills:**\n{skills[:500]}"
    return out


def compare_courses(query: str) -> Optional[str]:
    found = extract_course_names_from_query(query)
    if len(found) < 2:
        return None
    c1, c2 = found[0], found[1]
    out  = f"**Comparison: {c1['course_title']} vs {c2['course_title']}**\n\n"
    out += f"**Fee:**\n- {c1['course_title']}: {c1['course_fee']}\n- {c2['course_title']}: {c2['course_fee']}\n\n"
    out += f"**Duration:**\n- {c1['course_title']}: {c1['course_duration']}\n- {c2['course_title']}: {c2['course_duration']}\n"
    try:
        f1 = int(re.search(r'\d+', c1['course_fee']).group())
        f2 = int(re.search(r'\d+', c2['course_fee']).group())
        cheaper = c1 if f1 < f2 else c2 if f2 < f1 else None
        if cheaper:
            out += f"\n**{cheaper['course_title']}** is more affordable."
    except Exception:
        pass
    return out


def filter_courses_by_price(query: str) -> Optional[str]:
    q = query.lower()
    numbers = re.findall(r'\d+', query)
    if not numbers:
        return None
    threshold = int(numbers[0])
    filtered = []
    if any(w in q for w in ["under","less"]):
        for c in courses:
            try:
                fee = int(re.search(r'\d+', c['course_fee']).group())
                if fee < threshold:
                    filtered.append(c)
            except Exception:
                pass
    if filtered:
        out = f"**Courses under {threshold} BDT:**\n\n"
        for c in filtered:
            out += f"- **{c['course_title']}** — {c['course_fee']}\n"
        return out
    return None

# -----------------------------------------
# SESSION STORE
# -----------------------------------------

_sessions: dict = {}

def get_session(sid: str) -> dict:
    if sid not in _sessions:
        _sessions[sid] = {
            "last_course": None,
            "last_instructor": None,
            "mentioned_courses": [],
        }
    return _sessions[sid]

# -----------------------------------------
# CORE CHATBOT LOGIC
# -----------------------------------------

def chatbot_response(message: str, session_id: str = "default") -> str:
    mem = get_session(session_id)
    intents = detect_intents(message)

    # 1. Career intent
    career = detect_career_intent(message)
    if career:
        matched = filter_courses_by_career(career)
        return format_career_response(career, matched)

    # 2. Simple conversational
    if "greeting" in intents and all(i in ("greeting","general") for i in intents):
        return random.choice(GREETINGS)
    if "farewell" in intents:
        return random.choice(FAREWELLS)
    if "thanks" in intents:
        return random.choice(THANKS)
    if "how_are_you" in intents:
        return ("I'm doing great, thanks for asking! "
                "I'm here to help you find the perfect course. What would you like to know?")

    # 3. Comparison
    if "comparison" in intents:
        result = compare_courses(message)
        if result:
            return result

    # 4. All instructors
    if "all_instructors" in intents:
        if not instructors:
            return "No instructors found in the system."
        out = "**Our Expert Instructors:**\n\n"
        for i, inst in enumerate(instructors, 1):
            out += f"{i}. **{inst['Name']}** — {inst['Designation']}\n"
            out += f"   Education: {inst['Education']}\n"
            out += f"   Experience: {inst.get('NumOfExperience','N/A')} years\n\n"
        out += "\nAsk *'Who is [name]?'* for a full instructor profile."
        return out

    # 5. Specific instructor
    if "instructor_detail" in intents:
        inst, _ = search_instructor(message)
        if inst:
            mem["last_instructor"] = inst
            return format_instructor_details(inst)
        return (
            "I couldn't find that instructor. Our instructors are:\n\n" +
            "\n".join(f"- {i['Name']}" for i in instructors)
        )

    # 6. All courses
    if "all_courses" in intents:
        out = "**Available Courses:**\n\n"
        for i, c in enumerate(courses, 1):
            out += f"{i}. **{c['course_title']}**\n"
            out += f"   Fee: {c['course_fee']}  |  Duration: {c['course_duration']}\n\n"
        out += "\nAsk me about any specific course for more details!"
        return out

    # 7. Certificate info
    if "certificate" in intents:
        return (
            "**Yes! Certification is available for all our courses.**\n\n"
            "**Certificate Types:**\n"
            "- General Certificate (60-70% score)\n"
            "- White Belt Certificate (70-90% score)\n"
            "- Black Belt Certificate (90-100% score)\n\n"
            "**Evaluated on:** Attendance, Assignments, Mock Tests, Projects, Soft Skills\n\n"
            "White/Black Belt holders are invited to our Bootcamp and job recommendation program!"
        )

    # 8. Price filter
    if "filter" in intents:
        result = filter_courses_by_price(message)
        if result:
            return result

    # 9. Course search
    q = message.lower().strip()
    vague_refs = ["it","this course","that course","the course","what about","and the","also"]
    is_contextual = any(ref in q for ref in vague_refs) and mem["last_course"]

    course, confidence = search_course(message)

    if confidence < 0.3 and not is_contextual:
        found = extract_course_names_from_query(message)
        if len(found) > 1:
            out = "I found multiple matching courses. Which one are you interested in?\n\n"
            for i, c in enumerate(found[:4], 1):
                out += f"{i}. {c['course_title']}\n"
            return out

    if is_contextual and not course:
        course = mem["last_course"]

    if course:
        mem["last_course"] = course
        if course["course_title"] not in mem["mentioned_courses"]:
            mem["mentioned_courses"].append(course["course_title"])

        responses = []
        if "fee" in intents:
            fee_msg = f"The fee for **{course['course_title']}** is **{course['course_fee']} BDT**."
            discount_percent = course.get("discount_percent")
            discount_fee = course.get("discount_fee")
            if discount_percent and discount_fee and str(discount_percent) not in ("N/A", "null", "None", "0"):
                fee_msg += f"\n\nCurrently there is a **{discount_percent}% discount** — you can enroll for only **{discount_fee} BDT**."
            responses.append(fee_msg)
        if "duration" in intents:
            responses.append(f"The duration of **{course['course_title']}** is **{course['course_duration']}**.")
        if "modules" in intents:
            raw_modules = extract_modules(course.get("course_description",""))
            if raw_modules == "__NO_MODULES__":
                responses.append(
                    f"The **{course['course_title']}** course description does not include a published "
                    f"module list. Please contact Innovative Skills BD directly for the full syllabus."
                )
            else:
                responses.append(f"**Modules for '{course['course_title']}':**\n\n{raw_modules}")
        if "prerequisites" in intents:
            prereqs = extract_prerequisites(course.get("course_description",""))
            if prereqs:
                responses.append(f"**Prerequisites for '{course['course_title']}':**\n\n{prereqs}")
            else:
                responses.append(f"No specific prerequisites — **{course['course_title']}** is beginner-friendly!")
        if "course_details" in intents or (len(intents) == 1 and "general" in intents):
            responses.append(format_course_details(course))

        if responses:
            return "\n\n".join(responses)
        return format_course_details(course)

    # 10. Out-of-scope / enrollment
    if any(kw in message.lower() for kw in ["enroll","register","admission","payment","contact"]):
        return (
            "For enrollment, registration, and payment, please contact our admin team directly.\n\n"
            "I specialise in course info, instructor details, fees, duration, and certificates. "
            "How can I help with those?"
        )

    # 11. Default fallback
    return (
        "I couldn't find specific information about that. Here's what I can help with:\n\n"
        "- Course details, fees, duration, modules, prerequisites\n"
        "- Instructor profiles and qualifications\n"
        "- Certificate types and requirements\n"
        "- Career path course recommendations\n\n"
        "**Try asking:**\n"
        "- *'What courses do you offer?'*\n"
        "- *'I want to become a software engineer'*\n"
        "- *'Tell me about the Django course'*\n"
        "- *'What is the fee for the Deep Learning course?'*\n"
        "- *'Who are the instructors?'*"
    )

# -----------------------------------------
# GRADIO UI
# -----------------------------------------

import gradio as gr
import uuid

SUGGESTION_BUTTONS = [
    "What courses do you offer?",
    "I want to become a software engineer",
    "Tell me about the Django course",
    "Who are the instructors?",
    "Is there a certificate after completion?",
    "How do I become a data scientist?",
    "What is the fee for the Deep Learning course?",
    "Which courses are under 5000 BDT?",
]

THEME_CSS = """
/* Global reset */
body, .gradio-container {
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif !important;
    background: #f0f4ff !important;
}

/* Header card */
#header-card {
    background: linear-gradient(135deg, #1a237e 0%, #283593 50%, #1565c0 100%);
    border-radius: 16px;
    padding: 28px 32px;
    margin-bottom: 4px;
    box-shadow: 0 8px 32px rgba(26,35,126,0.25);
    text-align: center;
}
#header-card h1 {
    color: #ffffff;
    font-size: 1.9rem;
    font-weight: 700;
    margin: 0 0 6px;
    letter-spacing: -0.5px;
}
#header-card p {
    color: #bbdefb;
    font-size: 0.95rem;
    margin: 0;
}

/* Stat pills */
#stats-row {
    display: flex;
    gap: 10px;
    justify-content: center;
    flex-wrap: wrap;
    margin-top: 14px;
}
.stat-pill {
    background: rgba(255,255,255,0.15);
    border: 1px solid rgba(255,255,255,0.25);
    border-radius: 20px;
    padding: 4px 14px;
    color: #e3f2fd;
    font-size: 0.82rem;
    font-weight: 500;
}

/* Chat window */
#chatbot-window {
    border-radius: 14px !important;
    border: 1px solid #dce3f5 !important;
    background: #ffffff !important;
    box-shadow: 0 4px 20px rgba(0,0,0,0.06) !important;
}

/* Message bubbles */
.message.user .bubble-wrap  { background: #1a237e !important; color: #fff !important; }
.message.bot  .bubble-wrap  { background: #f5f7ff !important; color: #1a1a2e !important;
                               border: 1px solid #e0e8ff !important; }

/* Input bar */
#input-row textarea {
    border-radius: 12px !important;
    border: 2px solid #c5cae9 !important;
    padding: 12px 16px !important;
    font-size: 0.95rem !important;
    transition: border-color .2s;
}
#input-row textarea:focus {
    border-color: #3949ab !important;
    box-shadow: 0 0 0 3px rgba(57,73,171,.15) !important;
}

/* Buttons */
#send-btn {
    background: linear-gradient(135deg, #1a237e, #3949ab) !important;
    color: #fff !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
    border: none !important;
    height: 48px !important;
    transition: opacity .2s !important;
}
#send-btn:hover { opacity: .88 !important; }

#clear-btn {
    background: #fff !important;
    color: #5c6bc0 !important;
    border: 2px solid #9fa8da !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
    height: 48px !important;
}

/* Quick suggestions */
.suggestion-btn {
    background: #e8eaf6 !important;
    color: #283593 !important;
    border: 1px solid #c5cae9 !important;
    border-radius: 20px !important;
    font-size: 0.82rem !important;
    padding: 6px 14px !important;
    transition: background .2s !important;
    cursor: pointer !important;
}
.suggestion-btn:hover {
    background: #c5cae9 !important;
}

/* Footer */
#footer {
    text-align: center;
    color: #9e9e9e;
    font-size: 0.78rem;
    margin-top: 8px;
}
"""

def respond(message: str, history: list, session_id: str) -> tuple:
    """Process one turn and return updated history + cleared input."""
    if not message.strip():
        return history, ""
    reply = chatbot_response(message.strip(), session_id)
    log_message(session_id, "user", message.strip())
    log_message(session_id, "bot",  reply)
    history = history + [[message, reply]]
    return history, ""

def use_suggestion(btn_label: str, history: list, session_id: str) -> tuple:
    return respond(btn_label, history, session_id)

def clear_chat(session_id: str) -> tuple:
    """Clear chat and reset session memory."""
    if session_id in _sessions:
        del _sessions[session_id]
    return [], ""

# -----------------------------------------
# ADMIN HELPER FUNCTIONS
# -----------------------------------------

from db import (
    get_all_sessions, get_session_logs, get_recent_logs,
    get_stats, search_logs, export_session_csv, DB_PATH,
    check_connection,
)

def _admin_check_db():
    ok, msg = check_connection()
    return msg

def _admin_load_dashboard():
    stats    = get_stats()
    stats_md = (
        f"**Total Q&A Exchanges:** {stats['total_messages']}  |  "
        f"**Sessions:** {stats['total_sessions']}  |  "
        f"**User Questions:** {stats['user_messages']}  |  "
        f"**Since:** {stats['first_message']}"
    )
    session_rows = [
        [s["session_id"][:20]+"...", s["message_count"], s["first_seen"], s["last_seen"]]
        for s in get_all_sessions()
    ]
    recent_rows = [
        [
            r["timestamp"],
            r["session_id"][:16]+"...",
            r["user_msg"][:180],
            r["bot_reply"][:180],
        ]
        for r in get_recent_logs(limit=50)
    ]
    return stats_md, session_rows, recent_rows

def _admin_view_session(session_id: str):
    if not session_id or not session_id.strip():
        return [], "Please enter a session ID."
    logs = get_session_logs(session_id.strip())
    if not logs:
        return [], f"No logs found for: `{session_id.strip()}`"
    rows = [[r["timestamp"], r["user_msg"], r["bot_reply"]] for r in logs]
    return rows, f"**Session:** `{session_id.strip()}`  — **{len(logs)} exchanges**"

def _admin_export(session_id: str):
    if not session_id or not session_id.strip():
        return None
    csv_text = export_session_csv(session_id.strip())
    path = f"/tmp/session_{session_id.strip()[:12]}.csv"
    with open(path, "w", encoding="utf-8") as f:
        f.write(csv_text)
    return path

def _admin_search(keyword: str):
    if not keyword or not keyword.strip():
        return [], "Enter a keyword to search."
    results = search_logs(keyword.strip(), limit=100)
    if not results:
        return [], f"No messages found containing **'{keyword.strip()}'**"
    rows = [
        [
            r["timestamp"],
            r["session_id"][:16]+"...",
            r["user_msg"][:180],
            r["bot_reply"][:180],
        ]
        for r in results
    ]
    return rows, f"Found **{len(results)}** exchanges containing **'{keyword.strip()}'**"

def _admin_load_sessions():
    return [
        [s["session_id"], s["message_count"], s["last_seen"]]
        for s in get_all_sessions()
    ]


# -----------------------------------------
# MAIN APP  (Chatbot + Admin tabs)
# -----------------------------------------

def build_demo() -> gr.Blocks:
    with gr.Blocks(css=THEME_CSS, title="Innovative Skills BD Chatbot") as demo:

        with gr.Tab("Chatbot"):

            session_id = gr.State(lambda: str(uuid.uuid4()))

            gr.Markdown("# Innovative Skills BD — AI Assistant\nAsk me about courses, instructors, fees, certificates, and career paths!")

            chatbot = gr.Chatbot(
                value=[],
                elem_id="chatbot-window",
                label="",
                height=460,
                show_label=False,
                bubble_full_width=False,
                avatar_images=(None, "https://raw.githubusercontent.com/gradio-app/gradio/main/guides/assets/logo.png"),
            )

            with gr.Row(elem_id="input-row"):
                user_input = gr.Textbox(
                    placeholder="Ask about courses, instructors, career paths...",
                    show_label=False,
                    lines=1,
                    scale=8,
                    container=False,
                )
                send_btn  = gr.Button("Send", scale=1, elem_id="send-btn")
                clear_btn = gr.Button("Clear", scale=1, elem_id="clear-btn")

            gr.Markdown("**Quick Suggestions:**")
            with gr.Row():
                suggestion_btns = [
                    gr.Button(label, elem_classes=["suggestion-btn"])
                    for label in SUGGESTION_BUTTONS[:4]
                ]
            with gr.Row():
                suggestion_btns += [
                    gr.Button(label, elem_classes=["suggestion-btn"])
                    for label in SUGGESTION_BUTTONS[4:]
                ]

            gr.HTML('<div id="footer">Powered by Innovative Skills BD · AI Chatbot v4.0</div>')

            send_btn.click(respond, inputs=[user_input, chatbot, session_id], outputs=[chatbot, user_input])
            user_input.submit(respond, inputs=[user_input, chatbot, session_id], outputs=[chatbot, user_input])
            clear_btn.click(clear_chat, inputs=[session_id], outputs=[chatbot, user_input])
            for btn in suggestion_btns:
                btn.click(use_suggestion, inputs=[btn, chatbot, session_id], outputs=[chatbot, user_input])

        with gr.Tab("Admin — Dashboard"):
            gr.Markdown("## Chat Log Dashboard")
            gr.Markdown(f"_Database: `{DB_PATH}`_")

            with gr.Row():
                check_btn   = gr.Button("Check DB Connection", variant="secondary", scale=1)
                refresh_btn = gr.Button("Refresh Stats", variant="primary", scale=1)
            conn_status = gr.Markdown("_Click **Check DB Connection** first to verify setup._")
            stats_md    = gr.Markdown("")

            gr.Markdown("### All Sessions")
            sessions_df = gr.Dataframe(
                headers=["Session ID", "Messages", "First Seen", "Last Seen"],
                datatype=["str","number","str","str"],
                interactive=False, wrap=True,
            )

            gr.Markdown("### Recent 50 Exchanges")
            recent_df = gr.Dataframe(
                headers=["Timestamp", "Session", "User Question", "Bot Reply"],
                datatype=["str","str","str","str"],
                interactive=False, wrap=True,
            )

            check_btn.click(_admin_check_db, inputs=[], outputs=[conn_status])
            refresh_btn.click(_admin_load_dashboard, inputs=[], outputs=[stats_md, sessions_df, recent_df])

        with gr.Tab("Admin — Session Explorer"):
            gr.Markdown("## Session Explorer\nPaste a Session ID to view its full conversation.")

            with gr.Row():
                sid_input  = gr.Textbox(placeholder="Paste full session ID...", label="Session ID", scale=5)
                view_btn2  = gr.Button("View", variant="primary", scale=1)
                export_btn = gr.Button("Export CSV", scale=1)

            session_summary = gr.Markdown("")
            session_df = gr.Dataframe(
                headers=["Timestamp", "User Question", "Bot Reply"],
                datatype=["str","str","str"],
                interactive=False, wrap=True,
            )
            csv_file = gr.File(label="Download CSV")

            gr.Markdown("### All Sessions (copy an ID from here)")
            all_sid_df = gr.Dataframe(
                headers=["Session ID","Messages","Last Seen"],
                datatype=["str","number","str"],
                interactive=False, wrap=False,
            )
            load_sids_btn = gr.Button("Load All Sessions")

            view_btn2.click(_admin_view_session, inputs=[sid_input], outputs=[session_df, session_summary])
            sid_input.submit(_admin_view_session, inputs=[sid_input], outputs=[session_df, session_summary])
            export_btn.click(_admin_export, inputs=[sid_input], outputs=[csv_file])
            load_sids_btn.click(_admin_load_sessions, inputs=[], outputs=[all_sid_df])

        with gr.Tab("Admin — Search Logs"):
            gr.Markdown("## Search Messages\nCase-insensitive keyword search across all chat history (up to 100 results).")

            with gr.Row():
                kw_input   = gr.Textbox(placeholder="Enter keyword...", label="Keyword", scale=6)
                search_btn = gr.Button("Search", variant="primary", scale=1)

            search_summary = gr.Markdown("")
            search_df = gr.Dataframe(
                headers=["Timestamp", "Session", "User Question", "Bot Reply"],
                datatype=["str","str","str","str"],
                interactive=False, wrap=True,
            )

            search_btn.click(_admin_search, inputs=[kw_input], outputs=[search_df, search_summary])
            kw_input.submit(_admin_search, inputs=[kw_input], outputs=[search_df, search_summary])

    return demo


if __name__ == "__main__":
    demo = build_demo()
    demo.launch(server_name="0.0.0.0", server_port=7860, share=False)