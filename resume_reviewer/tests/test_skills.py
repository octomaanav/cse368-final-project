from backend.skills import SKILLS, display, find_skills, hedged_skills, supported_skills


def test_aliases_map_to_canonical_names():
    assert find_skills("Built with JS, Postgres and k8s") == {"javascript", "postgresql", "kubernetes"}


def test_word_boundaries():
    # "java" must not match "javascript", "ml" must not match "html", "sql" not "mysql"
    assert find_skills("JavaScript and HTML") == {"javascript", "html"}
    assert find_skills("MySQL") == {"mysql"}


def test_symbols_in_skill_names():
    assert find_skills("C++, C# and Node.js") == {"c++", "c#", "node.js"}


def test_spring_semester_is_not_the_framework():
    assert "spring" not in find_skills("Teaching assistant, Spring 2024")


def test_implications():
    supported = supported_skills("Skills: MySQL, GitHub, pytest")
    assert {"sql", "git", "unit testing"} <= supported


def test_hedged_mentions_are_not_evidence():
    resume = "Skills: Python\nPlanning to learn Docker and AWS next semester."
    assert hedged_skills(resume) == {"docker", "aws"}
    assert "docker" not in supported_skills(resume)
    assert "python" in supported_skills(resume)


def test_machine_learning_is_not_a_hedge_cue():
    # the word "learning" inside "machine learning" must not mark the line as hedged
    resume = "Trained machine learning models in Python"
    assert hedged_skills(resume) == set()
    assert "machine learning" in supported_skills(resume)


def test_solid_mention_beats_hedged_mention():
    resume = "Skills: Docker\nWant to learn more Docker"
    assert "docker" in supported_skills(resume)


def test_uncertain_mention_is_hedged():
    assert "flask" in hedged_skills("used flask i think")


def test_display_names():
    assert display("aws") == "AWS"
    assert display("github") == "GitHub"
    assert display("data structures") == "Data Structures"


def test_vocabulary_aliases_are_lowercase():
    for canon, aliases in SKILLS.items():
        assert canon == canon.lower()
        assert all(a == a.lower() for a in aliases)


def test_canonicalize():
    from backend.skills import canonicalize
    assert canonicalize("knows some ML and JS") == "knows some machine learning and javascript"


def test_longer_phrase_wins_over_its_parts():
    assert find_skills("Ran A/B testing on the checkout page") == {"a/b testing"}
    assert find_skills("Built with Node.js") == {"node.js"}
    assert find_skills("Set up GitHub Actions") == {"github actions"}


def test_concept_terms_in_job_descriptions():
    jd = ("Experience building large-scale infrastructure or distributed systems in a cloud "
          "environment. Low level system software, OS, firmware, networking, or hardware.")
    assert {"scalability", "infrastructure", "distributed systems", "cloud computing",
            "systems programming", "operating systems", "firmware", "networking",
            "hardware"} <= find_skills(jd)


def test_implications_follow_chains():
    supported = supported_skills("Wrote JUnit tests; firmware for an ESP32 board; deployed on AWS")
    assert {"unit testing", "software testing", "embedded systems", "hardware",
            "cloud computing"} <= supported
    assert "distributed systems" not in supported
