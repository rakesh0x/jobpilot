from __future__ import annotations

import re

# Canonical skill aliases. Key = lowercase alias, value = canonical display name.
_ALIAS_GROUPS: dict[str, list[str]] = {
    "Python": ["python", "python3"],
    "JavaScript": ["javascript", "js", "ecmascript"],
    "TypeScript": ["typescript", "ts"],
    "Java": ["java"],
    "Go": ["golang", "go lang"],
    "Rust": ["rust"],
    "C++": ["c++", "cpp"],
    "C#": ["c#", "csharp", ".net", "dotnet"],
    "Ruby": ["ruby"],
    "PHP": ["php"],
    "Kotlin": ["kotlin"],
    "Swift": ["swift"],
    "Scala": ["scala"],
    "SQL": ["sql"],
    "PostgreSQL": ["postgresql", "postgres", "psql"],
    "MySQL": ["mysql"],
    "MongoDB": ["mongodb", "mongo"],
    "Redis": ["redis"],
    "Elasticsearch": ["elasticsearch", "elastic search", "opensearch"],
    "Kafka": ["kafka", "apache kafka"],
    "RabbitMQ": ["rabbitmq"],
    "GraphQL": ["graphql"],
    "REST": ["rest", "restful", "rest api", "rest apis"],
    "gRPC": ["grpc"],
    "React": ["react", "react.js", "reactjs"],
    "Next.js": ["next.js", "nextjs", "next js"],
    "Vue": ["vue", "vue.js", "vuejs"],
    "Angular": ["angular", "angularjs"],
    "Svelte": ["svelte", "sveltekit"],
    "Node.js": ["node.js", "nodejs", "node js", "node"],
    "Express": ["express", "express.js", "expressjs"],
    "Django": ["django"],
    "FastAPI": ["fastapi", "fast api"],
    "Flask": ["flask"],
    "Spring": ["spring", "spring boot"],
    "Rails": ["rails", "ruby on rails"],
    "Tailwind": ["tailwind", "tailwindcss", "tailwind css"],
    "HTML": ["html", "html5"],
    "CSS": ["css", "css3"],
    "Docker": ["docker", "containerization"],
    "Kubernetes": ["kubernetes", "k8s"],
    "Terraform": ["terraform"],
    "AWS": ["aws", "amazon web services"],
    "GCP": ["gcp", "google cloud", "google cloud platform"],
    "Azure": ["azure", "microsoft azure"],
    "Linux": ["linux", "unix"],
    "Git": ["git", "github", "gitlab"],
    "CI/CD": ["ci/cd", "cicd", "continuous integration", "continuous delivery", "github actions", "jenkins"],
    "Machine Learning": ["machine learning", "ml", "statistical modeling", "predictive modeling"],
    "Deep Learning": ["deep learning", "neural networks"],
    "PyTorch": ["pytorch", "torch"],
    "TensorFlow": ["tensorflow", "keras"],
    "scikit-learn": ["scikit-learn", "sklearn", "scikit learn"],
    "NLP": ["nlp", "natural language processing"],
    "Computer Vision": ["computer vision", "opencv", "cv"],
    "LLMs": ["llm", "llms", "large language model", "large language models", "genai", "generative ai"],
    "LangChain": ["langchain", "langgraph"],
    "RAG": ["rag", "retrieval augmented generation", "retrieval-augmented generation"],
    "Vector Databases": ["vector database", "vector db", "pinecone", "weaviate", "chroma", "chromadb", "qdrant", "faiss", "pgvector"],
    "Hugging Face": ["hugging face", "huggingface", "transformers"],
    "Pandas": ["pandas"],
    "NumPy": ["numpy"],
    "Airflow": ["airflow", "apache airflow"],
    "Spark": ["spark", "apache spark", "pyspark"],
    "dbt": ["dbt"],
    "Tableau": ["tableau"],
    "Power BI": ["power bi", "powerbi"],
    "Excel": ["excel", "advanced excel"],
    "Figma": ["figma"],
    "Jira": ["jira", "confluence"],
    "Agile": ["agile", "scrum", "kanban"],
    "Testing": ["unit testing", "pytest", "jest", "test driven development", "tdd", "selenium", "playwright", "cypress"],
    "Microservices": ["microservices", "microservice", "service oriented architecture"],
    "System Design": ["system design", "distributed systems", "scalable systems"],
    "Data Structures": ["data structures", "algorithms"],
    "Android": ["android", "jetpack compose"],
    "iOS": ["ios", "swiftui", "uikit"],
    "Flutter": ["flutter", "dart"],
    "React Native": ["react native"],
    "Salesforce": ["salesforce"],
    "SAP": ["sap"],
    "HubSpot": ["hubspot"],
    "SEO": ["seo", "search engine optimization"],
    "Product Analytics": ["amplitude", "mixpanel", "google analytics"],
    "Prompt Engineering": ["prompt engineering", "prompting"],
    "Security": ["cybersecurity", "application security", "appsec", "owasp", "penetration testing"],
}

SKILL_ALIASES: dict[str, str] = {}
for canonical, aliases in _ALIAS_GROUPS.items():
    SKILL_ALIASES[canonical.lower()] = canonical
    for alias in aliases:
        SKILL_ALIASES[alias.lower()] = canonical

# Aliases too ambiguous for free-text scanning (still valid for canonicalizing explicit skills).
_AMBIGUOUS_ALIASES = {
    "go",
    "ts",
    "js",
    "node",
    "express",
    "rest",
    "spring",
    "flask",
    "cv",
    "spark",
    "airflow",
    "excel",
    "agile",
    "testing",
    "scala",
    "swift",
    "rust",
    "r",
}

# Pre-compiled matchers: alias -> regex
_ALIAS_PATTERNS: list[tuple[re.Pattern[str], str]] = []
for alias_lower, canonical in sorted(SKILL_ALIASES.items(), key=lambda kv: -len(kv[0])):
    # single-letter / very short aliases would match too much
    if len(alias_lower) < 2 or alias_lower in _AMBIGUOUS_ALIASES:
        continue
    pattern = re.compile(
        r"(?<![A-Za-z0-9])" + re.escape(alias_lower) + r"(?![A-Za-z0-9])", re.IGNORECASE
    )
    _ALIAS_PATTERNS.append((pattern, canonical))

COMMON_SKILLS = sorted(set(SKILL_ALIASES.values()))


def canonicalize_skill(name: str) -> str:
    if not name:
        return ""
    key = re.sub(r"\s+", " ", name.strip().lower())
    if key in SKILL_ALIASES:
        return SKILL_ALIASES[key]
    return name.strip()


def extract_skills_from_text(text: str) -> list[str]:
    """Find canonical skills mentioned in free text (dictionary based)."""
    if not text:
        return []
    found: dict[str, None] = {}
    for pattern, canonical in _ALIAS_PATTERNS:
        if canonical in found:
            continue
        if pattern.search(text):
            found[canonical] = None
    # Remove canonical that are subsumed by more specific ones where sensible
    if "Machine Learning" in found and "Deep Learning" in found:
        pass  # both are legitimate requirements
    return list(found.keys())


def skill_matches(text: str, skill: str) -> bool:
    """Check a single skill appears in text (case-insensitive, fuzzy for canonical form)."""
    if not text or not skill:
        return False
    low = text.lower()
    names = {skill.lower()}
    canonical = canonicalize_skill(skill)
    for alias, canon in SKILL_ALIASES.items():
        if canon == canonical:
            names.add(alias)
    for name in names:
        if name in low:
            return True
    # token fallback
    from rapidfuzz import fuzz

    return fuzz.partial_ratio(skill.lower(), low) >= 88


SENIORITY_LEVELS = ["intern", "entry", "mid", "senior", "lead"]
SENIORITY_RANK = {level: i for i, level in enumerate(SENIORITY_LEVELS)}


def normalize_seniority(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().lower()
    mapping = {
        "intern": "intern",
        "internship": "intern",
        "trainee": "intern",
        "entry": "entry",
        "junior": "entry",
        "jr": "entry",
        "fresher": "entry",
        "graduate": "entry",
        "associate": "entry",
        "mid": "mid",
        "mid-level": "mid",
        "intermediate": "mid",
        "senior": "senior",
        "sr": "senior",
        "lead": "lead",
        "principal": "lead",
        "staff": "lead",
        "head": "lead",
        "manager": "lead",
        "director": "lead",
    }
    return mapping.get(v, v if v in SENIORITY_RANK else None)


def infer_seniority_from_title(title: str) -> str | None:
    t = (title or "").lower()
    if re.search(r"\b(intern|internship|trainee)\b", t):
        return "intern"
    if re.search(r"\b(lead|principal|staff|head of|director|manager|architect)\b", t):
        return "lead"
    if re.search(r"\b(senior|sr\.?|snr)\b", t):
        return "senior"
    if re.search(r"\b(junior|jr\.?|entry[- ]level|graduate|fresher|associate)\b", t):
        return "entry"
    return None


_CITY_ALIASES = {
    "bangalore": "bengaluru",
    "bengaluru": "bengaluru",
    "blr": "bengaluru",
    "mumbai": "mumbai",
    "bombay": "mumbai",
    "delhi": "delhi",
    "new delhi": "delhi",
    "ncr": "delhi",
    "gurgaon": "gurugram",
    "gurugram": "gurugram",
    "noida": "noida",
    "hyderabad": "hyderabad",
    "hyd": "hyderabad",
    "chennai": "chennai",
    "madras": "chennai",
    "pune": "pune",
    "kolkata": "kolkata",
    "calcutta": "kolkata",
    "ahmedabad": "ahmedabad",
    "jaipur": "jaipur",
    "remote": "remote",
    "worldwide": "remote",
    "anywhere": "remote",
}

_COUNTRY_HINTS = {
    "india": "india",
    "ind": "india",
    "in": "india",
    "usa": "united states",
    "us": "united states",
    "united states": "united states",
    "uk": "united kingdom",
    "united kingdom": "united kingdom",
    "canada": "canada",
    "germany": "germany",
    "europe": "europe",
    "singapore": "singapore",
    "australia": "australia",
}


def normalize_location(loc: str | None) -> str:
    if not loc:
        return ""
    s = re.sub(r"\s+", " ", loc.strip().lower())
    s = re.sub(r"[,;/|]+", " ", s)
    return s.strip()


def location_tokens(loc: str | None) -> set[str]:
    s = normalize_location(loc)
    if not s:
        return set()
    tokens = set()
    for token in s.split():
        tokens.add(_CITY_ALIASES.get(token, token))
    return tokens


def locations_match(a: str | None, b: str | None) -> int:
    """0 = no match, 60 = same country / partial, 100 = same city / exact token match."""
    if not a or not b:
        return 0
    ta, tb = location_tokens(a), location_tokens(b)
    if not ta or not tb:
        return 0
    if ta & tb:
        return 100
    # substring containment e.g. "Bengaluru, India" vs "Bengaluru"
    na, nb = normalize_location(a), normalize_location(b)
    if na in nb or nb in na:
        return 100
    ca = {_COUNTRY_HINTS[t] for t in ta if t in _COUNTRY_HINTS}
    cb = {_COUNTRY_HINTS[t] for t in tb if t in _COUNTRY_HINTS}
    if ca & cb:
        return 60
    return 0


_ROLE_PHRASE_MAP = {
    "artificial intelligence": "ai",
    "machine learning": "ai",
    "deep learning": "ai",
    "generative ai": "ai",
    "large language models": "ai",
    "large language model": "ai",
    "genai": "ai",
    "llm": "ai",
    "llms": "ai",
    "ml": "ai",
    "data science": "data",
    "data scientist": "data",
    "data analytics": "data",
    "business intelligence": "data",
    "full stack": "fullstack",
    "fullstack": "fullstack",
    "full-stack": "fullstack",
    "front end": "frontend",
    "frontend": "frontend",
    "front-end": "frontend",
    "back end": "backend",
    "backend": "backend",
    "back-end": "backend",
    "site reliability": "infra",
    "sre": "infra",
    "devops": "infra",
    "platform engineering": "infra",
    "cloud": "infra",
    "infrastructure": "infra",
    "quality assurance": "qa",
    "testing": "qa",
    "qa": "qa",
    "test automation": "qa",
    "cybersecurity": "security",
    "application security": "security",
    "security": "security",
    "product management": "product",
    "product manager": "product",
    "product": "product",
    "ui/ux": "design",
    "ux": "design",
    "ui": "design",
    "user experience": "design",
    "mobile": "mobile",
    "android": "mobile",
    "ios": "mobile",
    "web development": "web",
    "web": "web",
}

_ROLE_STOPWORDS = {
    "engineer",
    "developer",
    "intern",
    "internship",
    "associate",
    "junior",
    "senior",
    "lead",
    "staff",
    "principal",
    "sr",
    "jr",
    "the",
    "a",
    "an",
    "of",
    "and",
    "for",
    "at",
    "in",
    "to",
    "role",
    "position",
    "analyst",
    "specialist",
    "consultant",
    "architect",
    "manager",
    "software",
    "computer",
    "science",
    "technology",
    "it",
}

# Neighbouring specialisations, scored below an exact match. Deliberately explicit and
# non-transitive: "web" is near "backend", but that must not make "design" near "backend".
_RELATED_DOMAINS: dict[frozenset[str], int] = {
    frozenset(pair): score
    for *pair, score in (
        ("backend", "fullstack", 80),
        ("frontend", "fullstack", 80),
        ("web", "fullstack", 80),
        ("web", "frontend", 80),
        ("web", "backend", 70),
        ("backend", "infra", 60),
        ("ai", "data", 70),
        ("mobile", "frontend", 55),
        ("design", "frontend", 45),
        ("design", "product", 45),
        ("security", "infra", 55),
    )
}

_KNOWN_DOMAINS = set(_ROLE_PHRASE_MAP.values())

# What the person does, independent of the domain ("web" design manager vs web engineer).
_ROLE_FUNCTIONS = {
    "engineering": {
        "engineer", "engineers", "engineering", "developer", "developers", "programmer",
        "architect", "sde", "swe", "devops", "sre", "scientist", "researcher",
    },
    "analysis": {"analyst", "analytics"},
    "design": {"designer", "design", "ux", "ui"},
    "management": {"manager", "director", "head", "vp", "president", "chief"},
    "sales": {"sales", "account", "marketing", "growth", "partnerships", "recruiter", "talent"},
    "support": {"support", "success", "operations", "coordinator", "administrator"},
}
_PRODUCT_MANAGEMENT_RE = re.compile(r"\bproduct (?:manager|management|owner|lead)\b")


def role_function(role: str) -> str | None:
    """Function named by the title itself; team qualifiers ("..., Growth") only as a fallback."""
    text = (role or "").lower()
    head = re.split(r"[,(|:]|\s[-–—]\s", text, maxsplit=1)[0]
    for part in (head, text):
        if _PRODUCT_MANAGEMENT_RE.search(part):
            return "product_management"
        words = re.findall(r"[a-z]+", part)
        if _ROLE_FUNCTIONS["management"] & set(words):
            return "management"
        for word in reversed(words):  # "Sales Engineer" is an engineer
            for function, names in _ROLE_FUNCTIONS.items():
                if word in names:
                    return function
    return None


def role_tokens(role: str) -> set[str]:
    text = (role or "").lower()
    text = re.sub(r"[^a-z0-9+#./ ]+", " ", text)
    for phrase, replacement in sorted(_ROLE_PHRASE_MAP.items(), key=lambda kv: -len(kv[0])):
        text = re.sub(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", replacement, text)
    tokens = set()
    for tok in text.replace("/", " ").split():
        if tok in _ROLE_STOPWORDS:
            continue
        if tok in {"sde", "swe"}:
            tokens.add("sde")
            continue
        tokens.add(_ROLE_PHRASE_MAP.get(tok, tok))
    return tokens


def _domain_similarity(job_tokens: set[str], target_tokens: set[str]) -> int:
    shared = job_tokens & target_tokens
    if shared:
        # Extra words in the job title are usually a team name, so judge by target coverage.
        return int(70 + 30 * len(shared) / len(target_tokens))
    return max(
        (_RELATED_DOMAINS.get(frozenset((j, t)), 0) for j in job_tokens for t in target_tokens),
        default=0,
    )


def role_similarity(job_title: str, target_roles: list[str] | None) -> int:
    """0-100 similarity of a job title against the candidate's target roles.

    Domain (backend, ai, design...) sets the score; a different function (engineer vs
    manager vs designer) caps it, so a shared domain word alone never looks like a match.
    """
    if not target_roles:
        return 50
    job_norm = normalize_location(job_title)
    job_tokens = role_tokens(job_title) - {"sde"}
    job_function = role_function(job_title)
    best = 0
    for role in target_roles:
        target_tokens = role_tokens(role) - {"sde"}
        target_function = role_function(role)
        if job_norm and job_norm == normalize_location(role):
            return 100
        same_function = job_function is not None and job_function == target_function
        if job_tokens and target_tokens:
            score = _domain_similarity(job_tokens, target_tokens)
            # e.g. "Software Engineer, Payments" for a backend engineer: right function,
            # and the title names a team rather than a conflicting specialisation.
            if not score and same_function and not (job_tokens & _KNOWN_DOMAINS):
                score = 55
        elif same_function:
            # One side is generic ("Software Engineer"): plausible, not specific.
            score = 90 if not job_tokens and not target_tokens else 65
        elif job_function is None or target_function is None:
            score = 50 if not job_tokens else 0
        else:
            score = 0
        if job_function and target_function and job_function != target_function:
            score = min(score, 35)
        best = max(best, score)
    return best


def normalize_company_name(name: str) -> str:
    if not name:
        return ""
    s = name.lower().strip()
    s = re.sub(r"[^a-z0-9& ]+", " ", s)
    suffixes = [
        "private limited",
        "pvt ltd",
        "pvt. ltd.",
        "pvt limited",
        "ltd",
        "limited",
        "inc",
        "inc.",
        "incorporated",
        "llc",
        "l.l.c.",
        "corp",
        "corporation",
        "co",
        "technologies",
        "technology",
        "technologies pvt ltd",
        "labs",
        "solutions",
        "software",
        "systems",
        "group",
        "gmbh",
        "plc",
        "company",
    ]
    changed = True
    while changed:
        changed = False
        for suffix in suffixes:
            pattern = r"\b" + re.escape(suffix) + r"\b$"
            new = re.sub(pattern, "", s).strip(" .,&-")
            if new and new != s:
                s = new
                changed = True
    return re.sub(r"\s+", " ", s).strip()


AGENCY_KEYWORDS = [
    "staffing",
    "recruitment",
    "recruiting",
    "consultancy",
    "consulting services",
    "talent solutions",
    "talent acquisition",
    "manpower",
    "placement",
    "hr solutions",
    "executive search",
    "on behalf of our client",
    "on behalf of a client",
    "our client is hiring",
    "for one of our clients",
]

KNOWN_AGENCY_LIST = [
    "turing",
    "toptal",
    "andela",
    "crossover",
    "deel",
    "remote",
    "upwork",
    "randstad",
    "adecco",
    "hays",
    "manpowergroup",
    "recruitee",
    "gusto",
]


def is_agency_text(text: str | None, company_name: str | None = None) -> bool:
    blob = f"{company_name or ''} {text or ''}".lower()
    if any(k in blob for k in AGENCY_KEYWORDS):
        return True
    normalized = normalize_company_name(company_name or "")
    return normalized in KNOWN_AGENCY_LIST
