import re

# canonical name -> aliases (lowercase, matched on word boundaries)
SKILLS: dict[str, list[str]] = {
    # languages
    "python": ["python"],
    "java": ["java"],
    "javascript": ["javascript", "js"],
    "typescript": ["typescript"],
    "c++": ["c++", "cpp"],
    "c#": ["c#"],
    "golang": ["golang"],
    "rust": ["rust"],
    "kotlin": ["kotlin"],
    "swift": ["swift"],
    "ruby": ["ruby"],
    "php": ["php"],
    "html": ["html", "html5"],
    "css": ["css", "css3"],
    "bash": ["bash", "shell scripting"],
    # data stores
    "sql": ["sql"],
    "mysql": ["mysql"],
    "postgresql": ["postgresql", "postgres"],
    "sqlite": ["sqlite"],
    "mongodb": ["mongodb", "mongo"],
    "redis": ["redis"],
    "nosql": ["nosql"],
    # web / backend
    "react": ["react", "react.js", "reactjs"],
    "angular": ["angular"],
    "vue": ["vue", "vue.js"],
    "node.js": ["node.js", "nodejs"],
    "flask": ["flask"],
    "django": ["django"],
    "fastapi": ["fastapi"],
    "spring": ["spring boot", "spring framework"],   # bare "spring" would match "Spring 2024"
    "rest api": ["rest api", "rest apis", "restful", "restful api", "restful apis"],
    "graphql": ["graphql"],
    # tools / infra
    "git": ["git"],
    "github": ["github"],
    "gitlab": ["gitlab"],
    "docker": ["docker", "containerized", "containerised", "containers"],
    "kubernetes": ["kubernetes", "k8s"],
    "aws": ["aws", "amazon web services"],
    "azure": ["azure"],
    "gcp": ["gcp", "google cloud"],
    "linux": ["linux"],
    "ci/cd": ["ci/cd", "continuous integration"],
    "jira": ["jira"],
    "agile": ["agile", "scrum"],
    # testing
    "unit testing": ["unit test", "unit tests", "unit testing"],
    "pytest": ["pytest"],
    "junit": ["junit"],
    # CS fundamentals
    "data structures": ["data structures"],
    "algorithms": ["algorithms"],
    "computer science": ["computer science", "cs"],
    # ML / data
    "machine learning": ["machine learning", "ml"],
    "deep learning": ["deep learning"],
    "scikit-learn": ["scikit-learn", "sklearn"],
    "tensorflow": ["tensorflow"],
    "pytorch": ["pytorch"],
    "nlp": ["nlp", "natural language processing"],
    "pandas": ["pandas"],
    "numpy": ["numpy"],
    "matplotlib": ["matplotlib"],
    "jupyter": ["jupyter"],
    "spark": ["spark", "pyspark"],
    "airflow": ["airflow"],
    "statistics": ["statistics", "statistical"],
    "a/b testing": ["a/b testing", "a/b test", "a/b tests", "ab testing"],
    "etl": ["etl"],
    "excel": ["excel", "microsoft excel"],
    "tableau": ["tableau"],
    "power bi": ["power bi", "powerbi"],
    "looker": ["looker"],
    "data visualization": ["data visualization", "data visualisation"],
    # design
    "figma": ["figma"],
    # more frameworks / platforms
    "next.js": ["next.js", "nextjs"],
    "react native": ["react native"],
    "express.js": ["express.js", "expressjs"],
    "redux": ["redux"],
    "tailwind": ["tailwind", "tailwind css"],
    "firebase": ["firebase"],
    "supabase": ["supabase"],
    "terraform": ["terraform"],
    "github actions": ["github actions"],
    "playwright": ["playwright"],
    "selenium": ["selenium"],
    "cypress": ["cypress"],
    "oauth": ["oauth", "oauth 2.0", "oauth2"],
    "assembly": ["assembly language", "assembly", "mips"],
    # concepts: job descriptions often list these instead of specific tools
    "distributed systems": ["distributed systems", "distributed system", "distributed computing"],
    "cloud computing": ["cloud computing", "cloud environment", "cloud environments", "cloud"],
    "infrastructure": ["infrastructure"],
    "scalability": ["scalability", "scalable", "large-scale", "large scale", "high availability"],
    "microservices": ["microservices", "microservice"],
    "caching": ["caching", "cache"],
    "devops": ["devops"],
    "operating systems": ["operating systems", "operating system", "os"],
    "systems programming": ["systems programming", "system programming", "low level", "low-level",
                            "system software", "systems software"],
    "embedded systems": ["embedded systems", "embedded", "microcontroller", "microcontrollers",
                         "esp32", "arduino", "raspberry pi"],
    "firmware": ["firmware"],
    "networking": ["networking", "computer networks", "network protocols", "tcp/ip", "sockets",
                   "mesh network"],
    "hardware": ["hardware"],
    "software testing": ["testing", "tests", "test automation", "end-to-end tests",
                         "end-to-end testing", "integration tests", "integration testing", "e2e"],
    "debugging": ["debugging", "debugger", "debug"],
    "object-oriented programming": ["object-oriented programming", "object oriented programming", "oop"],
    "ai tools": ["ai productivity tools", "ai tools", "ai-assisted", "github copilot", "copilot",
                 "chatgpt", "claude", "llm", "llms", "large language models"],
}

# Having the key skill is evidence for the listed skills too.
IMPLIES: dict[str, list[str]] = {
    "mysql": ["sql"],
    "postgresql": ["sql"],
    "sqlite": ["sql"],
    "github": ["git"],
    "gitlab": ["git"],
    "pytest": ["unit testing"],
    "junit": ["unit testing"],
    "scikit-learn": ["machine learning", "python"],
    "tensorflow": ["machine learning", "deep learning"],
    "pytorch": ["machine learning", "deep learning"],
    "pandas": ["python"],
    "numpy": ["python"],
    "matplotlib": ["python", "data visualization"],
    "tableau": ["data visualization"],
    "power bi": ["data visualization"],
    "flask": ["python"],
    "django": ["python"],
    "fastapi": ["python"],
    "react": ["javascript"],
    "node.js": ["javascript"],
    "pyspark": ["python"],
    "unit testing": ["software testing"],
    "playwright": ["software testing"],
    "selenium": ["software testing"],
    "cypress": ["software testing"],
    "aws": ["cloud computing"],
    "azure": ["cloud computing"],
    "gcp": ["cloud computing"],
    "firebase": ["cloud computing"],
    "supabase": ["cloud computing"],
    "terraform": ["infrastructure", "cloud computing"],
    "kubernetes": ["infrastructure"],
    "github actions": ["ci/cd", "github"],
    "redis": ["caching"],
    "embedded systems": ["hardware"],
    "firmware": ["embedded systems"],
    "assembly": ["systems programming"],
    "next.js": ["react"],
    "react native": ["react"],
    "express.js": ["node.js"],
}

# Lines containing these phrases describe skills the candidate does NOT (yet) have,
# or is unsure about, e.g. "Planning to learn Docker" or "used flask i think".
_HEDGE_CUES = re.compile(
    r"\b(learn|learning|plan|planning|want to|hope to|hoping to|interested in|"
    r"curious|not yet|have not|haven't|no experience|never|goal|goals|i think|maybe|"
    r"familiar with the concept)\b",
    re.IGNORECASE,
)


def _alias_pattern(alias: str) -> re.Pattern:
    # custom boundaries so "c++", "c#", "node.js" and "a/b testing" work
    return re.compile(r"(?<![\w+#.])" + re.escape(alias) + r"(?![\w+#])", re.IGNORECASE)


# All aliases, longest first. Each match is replaced before shorter aliases are tried,
# so "a/b testing" is not also read as "testing", or "node.js" as "js".
_ALIAS_PATTERNS = [
    (_alias_pattern(alias), canon)
    for alias, canon in sorted(((a, c) for c, aliases in SKILLS.items() for a in aliases),
                               key=lambda ac: len(ac[0]), reverse=True)
]
_TOKEN = re.compile(r"\x00(\d+)\x00")


def _scan(text: str) -> tuple[set[str], str]:
    """Return (skills found, text with each match replaced by a placeholder token)."""
    found = set()
    for i, (pattern, canon) in enumerate(_ALIAS_PATTERNS):
        text, n = pattern.subn(f"\x00{i}\x00", text)
        if n:
            found.add(canon)
    return found, text


def find_skills(text: str) -> set[str]:
    """Canonical names of every vocabulary skill mentioned in text."""
    return _scan(text)[0]


def canonicalize(text: str) -> str:
    """Replace every skill alias with its canonical name ("knows some ML" ->
    "knows some machine learning"), so text similarity is not fooled by abbreviations."""
    return _TOKEN.sub(lambda m: _ALIAS_PATTERNS[int(m.group(1))][1], _scan(text)[1])


def _strip_skill_mentions(line: str) -> str:
    return _TOKEN.sub(" ", _scan(line)[1])


def with_implications(skills: set[str]) -> set[str]:
    """Add everything the skills imply, following chains (JUnit -> unit testing -> testing)."""
    result, frontier = set(skills), list(skills)
    while frontier:
        for implied in IMPLIES.get(frontier.pop(), []):
            if implied not in result:
                result.add(implied)
                frontier.append(implied)
    return result


def hedged_skills(resume: str) -> set[str]:
    """Skills that appear in the resume ONLY on lines that say the candidate is
    planning to learn them, has not used them, or is unsure (e.g. "i think")."""
    solid, hedged = set(), set()
    for line in resume.splitlines():
        found = find_skills(line)
        if not found:
            continue
        # strip the skill names first so "machine learning" doesn't trigger "learning"
        if _HEDGE_CUES.search(_strip_skill_mentions(line)):
            hedged |= found
        else:
            solid |= found
    return hedged - solid


_DISPLAY = {
    "sql": "SQL", "aws": "AWS", "gcp": "GCP", "css": "CSS", "html": "HTML", "etl": "ETL",
    "nlp": "NLP", "php": "PHP", "ci/cd": "CI/CD", "nosql": "NoSQL", "rest api": "REST API",
    "mysql": "MySQL", "postgresql": "PostgreSQL", "sqlite": "SQLite", "mongodb": "MongoDB",
    "javascript": "JavaScript", "typescript": "TypeScript", "github": "GitHub",
    "gitlab": "GitLab", "fastapi": "FastAPI", "graphql": "GraphQL", "power bi": "Power BI",
    "a/b testing": "A/B testing", "jira": "Jira", "c++": "C++", "c#": "C#",
    "node.js": "Node.js", "scikit-learn": "scikit-learn", "pytest": "pytest",
    "numpy": "NumPy", "pandas": "pandas", "matplotlib": "matplotlib",
    "pytorch": "PyTorch", "tensorflow": "TensorFlow", "golang": "Go",
    "next.js": "Next.js", "react native": "React Native", "express.js": "Express.js",
    "github actions": "GitHub Actions", "oauth": "OAuth", "devops": "DevOps",
    "ai tools": "AI tools", "cloud computing": "Cloud computing", "esp32": "ESP32",
    "object-oriented programming": "Object-oriented programming",
}


def display(skill: str) -> str:
    """Pretty name for a canonical skill ("aws" -> "AWS", "github" -> "GitHub")."""
    return _DISPLAY.get(skill, skill.title())


def supported_skills(resume: str) -> set[str]:
    """Skills the resume gives real evidence for (direct mention or implied by
    another skill), excluding skills that are only mentioned as hedged/aspirational."""
    direct = find_skills(resume) - hedged_skills(resume)
    return with_implications(direct)
