"""Named skills: the languages, frameworks, databases and tools a job asks for, and how
many of them a resume has. Sorts the student feed by "Best fit" and labels each opening
"Many / Some / Few of your skills" with what is missing. A keyword measure, never a score
(no model reads it).

An opening's skills are worked out once (openings_service.derive) and stored, so ranking
thousands is set arithmetic. After changing SKILLS run `make openings-rederive`.

Calibrated 27 Dec 2026 on 10,127 open openings against a senior backend resume: median
0.0, top quarter from 0.20, top 10% of software jobs from 0.40, best 0.80.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

# Shown name -> pattern (case-insensitive; not inside a longer word, "+", "#" or ".").
SKILLS: dict[str, str] = {
    "Python": r"python",
    "Java": r"java(?!\s*script)",
    "JavaScript": r"javascript",
    "TypeScript": r"typescript",
    "Go": r"golang|go(?=\s*(?:lang|developer|engineer|programming|microservices|services))",
    "Ruby": r"ruby",
    "Rails": r"rails",
    "C++": r"c\+\+",
    "C#/.NET": r"c#|\.net|dotnet",
    "Scala": r"scala",
    "Kotlin": r"kotlin",
    "Rust": r"rust",
    "PHP": r"php",
    "Node.js": r"node\.?js",
    "React": r"react(?:\.js|js)?",
    "Angular": r"angular",
    "Vue": r"vue(?:\.js|js)?",
    "Spring": r"spring(?:\s*boot)?",
    "Django": r"django",
    "Flask": r"flask",
    "FastAPI": r"fastapi",
    "PostgreSQL": r"postgres(?:ql)?",
    "MySQL": r"mysql",
    "MongoDB": r"mongo(?:db)?",
    "Redis": r"redis",
    "Elasticsearch": r"elastic\s?search",
    "Cassandra": r"cassandra",
    "DynamoDB": r"dynamo(?:db)?",
    "Oracle": r"oracle",
    "SQL": r"sql",
    "Snowflake": r"snowflake",
    "Databricks": r"databricks",
    "Spark": r"(?:py)?spark",
    "Hadoop": r"hadoop",
    "Airflow": r"airflow",
    "Kafka": r"kafka",
    "RabbitMQ": r"rabbitmq",
    "SQS": r"sqs",
    "Sidekiq": r"sidekiq",
    "AWS": r"aws|amazon web services",
    "GCP": r"gcp|google cloud",
    "Azure": r"azure",
    "Kubernetes": r"kubernetes|k8s",
    "Docker": r"docker",
    "Terraform": r"terraform",
    "Jenkins": r"jenkins",
    "GitHub Actions": r"github actions",
    "CI/CD": r"ci\s*/\s*cd",
    "Microservices": r"micro-?services",
    "REST APIs": r"rest(?:ful)?(?:\s+apis?)?(?=\s|,|\))",
    "GraphQL": r"graphql",
    "gRPC": r"grpc",
    "Distributed systems": r"distributed systems?",
    "System design": r"system design",
    "Event-driven": r"event[- ]driven",
    "LLMs": r"llms?|large language models?",
    "Machine learning": r"machine learning|ml",
    "Agentic AI": r"agentic|ai agents?",
    "Linux": r"linux",
    "Selenium": r"selenium",
    "Salesforce": r"salesforce",
    "SAP": r"sap",
}
_RX = {
    name: re.compile(rf"(?<![\w+#.])(?:{pattern})(?![\w+#])", re.IGNORECASE)
    for name, pattern in SKILLS.items()
}
# A skill named in the title is the job's core: it outweighs several mentions in the text.
TITLE_WEIGHT = 5
TEXT_CAP = 3  # mentions in the description that count, per skill
# Jobs that name few skills can't show much fit: this much weight is added to the total.
DAMPING = 8
MANY = 0.40  # the top 10% of software jobs
SOME = 0.20  # the top quarter of all openings


def named(text: str) -> set[str]:
    """The skills a text (e.g. a resume) names."""
    return {name for name, rx in _RX.items() if rx.search(text)}


def weights(title: str, description: str | None) -> dict[str, int]:
    """What an opening asks for: skill -> weight (mentions in the text, capped, plus
    TITLE_WEIGHT when the title names it)."""
    out: dict[str, int] = {}
    for name, rx in _RX.items():
        n = min(len(rx.findall(description or "")), TEXT_CAP)
        if rx.search(title):
            n += TITLE_WEIGHT
        if n:
            out[name] = n
    return out


@dataclass(frozen=True)
class Fit:
    share: float  # 0..1, damped: few named skills can't give a high share
    missing: list[str]  # most wanted first

    @property
    def label(self) -> Literal["many", "some", "few"]:
        return "many" if self.share >= MANY else "some" if self.share >= SOME else "few"


def fit(have: Iterable[str], wanted: Mapping[str, int] | None) -> Fit | None:
    """How much of what the opening asks for the resume names. None when the opening
    names no skills (nothing to say)."""
    if not wanted:
        return None
    mine = set(have)
    total = sum(wanted.values())
    got = sum(w for name, w in wanted.items() if name in mine)
    missing = sorted((n for n in wanted if n not in mine), key=lambda n: (-wanted[n], n))
    return Fit(share=got / (total + DAMPING), missing=missing)
