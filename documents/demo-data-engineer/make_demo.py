"""Regenerate the demo JD and resumes (PDF + plain text).

    cd backend && uv run python ../documents/demo-data-engineer/make_demo.py

All people, companies and contact details are fictional.
"""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

OUT = Path(__file__).parent

# --- styles -----------------------------------------------------------------
INK = colors.HexColor("#1f2328")
MUTED = colors.HexColor("#57606a")
S_NAME = ParagraphStyle("name", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=INK, alignment=TA_CENTER)
S_SUB = ParagraphStyle("sub", fontName="Helvetica", fontSize=9.5, leading=13, textColor=MUTED, alignment=TA_CENTER)
S_H = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=INK, spaceBefore=9, spaceAfter=2)
S_ROLE = ParagraphStyle("role", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=INK, spaceBefore=5)
S_META = ParagraphStyle("meta", fontName="Helvetica-Oblique", fontSize=9, leading=12, textColor=MUTED)
S_BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=13, textColor=INK)

# --- tiny document DSL -----------------------------------------------------
# ("title", name, subtitle) | ("h", heading) | ("role", title, meta) | ("p", text) | ("ul", [items])
Doc = list[tuple]


def render_pdf(name: str, doc: Doc) -> None:
    pdf = SimpleDocTemplate(
        str(OUT / name),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=name,
        creator="jd-scorer demo set",
        invariant=1,  # byte-identical on regeneration
    )
    flow = []
    for block in doc:
        kind = block[0]
        if kind == "title":
            flow += [Paragraph(block[1], S_NAME), Paragraph(block[2], S_SUB), Spacer(1, 4)]
        elif kind == "h":
            flow += [Paragraph(block[1].upper(), S_H), HRFlowable(width="100%", thickness=0.6, color=MUTED, spaceAfter=3)]
        elif kind == "role":
            flow += [Paragraph(block[1], S_ROLE), Paragraph(block[2], S_META)]
        elif kind == "p":
            flow.append(Paragraph(block[1], S_BODY))
        elif kind == "ul":
            items = [ListItem(Paragraph(t, S_BODY), leftIndent=10) for t in block[1]]
            flow.append(ListFlowable(items, bulletType="bullet", start="•", leftIndent=10, bulletFontSize=8))
    pdf.build(flow)


def render_txt(name: str, doc: Doc) -> None:
    lines: list[str] = []
    for block in doc:
        kind = block[0]
        if kind == "title":
            lines += [block[1], block[2], ""]
        elif kind == "h":
            lines += ["", block[1], ""]
        elif kind == "role":
            lines += [block[1], block[2]]
        elif kind == "p":
            lines += [block[1]]
        elif kind == "ul":
            lines += [f"- {t}" for t in block[1]]
    text = "\n".join(lines).replace("&amp;", "&").strip() + "\n"
    (OUT / name).write_text(text, encoding="utf-8")


# --- the job description -----------------------------------------------------
JD: Doc = [
    ("title", "Senior Data Engineer", "LumenPay &middot; Bengaluru, India (Hybrid, 3 days in office) &middot; Full-time"),
    ("h", "About LumenPay"),
    ("p", "LumenPay is a payments platform for small and mid-sized businesses in India. We process about "
          "40 million transactions a month across UPI, cards and net banking, and our data powers fraud "
          "detection, settlement reconciliation and the analytics our merchants see every day."),
    ("h", "About the role"),
    ("p", "You will own the batch and streaming pipelines that feed our risk models, finance reporting and "
          "merchant analytics. You will work closely with data scientists, the finance team and product "
          "engineers, and you will be on the on-call rotation for the data platform."),
    ("h", "What you will do"),
    ("ul", [
        "Design, build and operate batch and streaming data pipelines that move transaction data from "
        "Kafka and PostgreSQL into our Snowflake warehouse",
        "Own core data models in Snowflake using dbt, including tests and documentation",
        "Deliver low-latency features for the fraud and risk models together with the risk team",
        "Improve data quality with data contracts, automated tests and alerting",
        "Review designs and mentor two to three data engineers",
    ]),
    ("h", "Requirements"),
    ("ul", [
        "5+ years of experience in data engineering, or in backend engineering with substantial data work",
        "Strong Python and advanced SQL (window functions, query tuning, data modelling)",
        "Production experience with Apache Spark (PySpark) or a similar distributed processing engine",
        "Workflow orchestration with Apache Airflow (Dagster or Prefect also fine)",
        "Hands-on experience with a cloud data warehouse: Snowflake, BigQuery or Redshift",
        "Experience running data infrastructure on AWS or GCP",
    ]),
    ("h", "Nice to have"),
    ("ul", [
        "Streaming with Kafka or Kinesis, using Flink or Spark Structured Streaming",
        "dbt in production",
        "Payments, fintech or other regulated-domain data (PCI DSS, handling of personal data)",
        "Infrastructure as code with Terraform",
        "Experience as a tech lead or mentor",
    ]),
    ("h", "Not a fit"),
    ("ul", [
        "Roles focused only on BI dashboards and reporting, with no pipeline engineering",
        "Candidates looking for a fully remote position",
    ]),
    ("h", "What we offer"),
    ("p", "Competitive salary and ESOPs, health insurance for you and your family, a yearly learning budget "
          "and a modern data stack you can help shape."),
]

# --- resumes -----------------------------------------------------------------
# 1. Strong fit: every must-have plus most nice-to-haves, payments domain.
PRIYA: Doc = [
    ("title", "Priya Raman", "Bengaluru, India &middot; priya.raman@example.com &middot; +91 90000 11111 &middot; github.com/priya-raman-example"),
    ("h", "Summary"),
    ("p", "Senior data engineer with 8 years of experience building batch and streaming pipelines, most "
          "recently for a payments company. I enjoy making data reliable and fast enough for real-time "
          "fraud decisions, and I have led a team of four engineers."),
    ("h", "Experience"),
    ("role", "Senior Data Engineer, Razorlink Payments", "Bengaluru &middot; March 2022 - Present"),
    ("ul", [
        "Built a fraud-feature pipeline with Kafka and Spark Structured Streaming that serves 120 features "
        "to the risk models with p99 latency under 2 seconds",
        "Led the migration of 300+ Airflow DAGs to Airflow 2 on Amazon MWAA with zero missed settlement runs",
        "Own 450 dbt models in Snowflake for settlement reconciliation and merchant analytics",
        "Introduced data contracts and Great Expectations tests; data incidents dropped by 70% in two quarters",
        "Tech lead for a team of four; ran design reviews and mentored two engineers to senior level",
        "Reduced PCI DSS scope by tokenising card data before it reaches the warehouse",
    ]),
    ("role", "Data Engineer, Cartwheel Commerce", "Bengaluru &middot; July 2018 - February 2022"),
    ("ul", [
        "Wrote PySpark ETL jobs on AWS EMR processing about 2 TB of order and clickstream data per day",
        "Moved the warehouse from Redshift to Snowflake, cutting query costs by 35%",
        "Managed the AWS data infrastructure (S3, EMR, Glue, IAM) with Terraform",
    ]),
    ("role", "Software Engineer, Infobyte Solutions", "Chennai &middot; June 2016 - June 2018"),
    ("ul", [
        "Built Python and Django REST APIs backed by PostgreSQL for a logistics client",
        "Wrote the nightly reporting jobs in Python and SQL",
    ]),
    ("h", "Skills"),
    ("p", "Python, SQL, PySpark, Spark Structured Streaming, Kafka, Airflow, dbt, Snowflake, Redshift, "
          "PostgreSQL, AWS (S3, EMR, MWAA, Glue, Kinesis), Terraform, Great Expectations, Docker"),
    ("h", "Education"),
    ("p", "B.Tech in Computer Science, National Institute of Technology, Tiruchirappalli, 2016"),
]

# 2. Good fit: meets the must-haves on GCP; no streaming, no payments, little mentoring.
ARJUN: Doc = [
    ("title", "Arjun Mehta", "Pune, India (open to relocating to Bengaluru) &middot; arjun.mehta@example.com &middot; +91 90000 22222"),
    ("h", "Summary"),
    ("p", "Data engineer with 5.5 years of experience on Google Cloud. I build batch pipelines and "
          "warehouse models for e-commerce and media analytics."),
    ("h", "Experience"),
    ("role", "Data Engineer II, ShopSphere", "Pune &middot; January 2023 - Present"),
    ("ul", [
        "Built and maintain about 80 Airflow DAGs on Cloud Composer that load orders, returns and "
        "marketing data into BigQuery",
        "Rewrote the daily product-catalogue job in PySpark on Dataproc; runtime went from 5 hours to 40 minutes",
        "Introduced dbt for the marketing models (120 models) with tests in CI",
        "Tuned BigQuery partitioning and clustering, saving about 30% on monthly query costs",
    ]),
    ("role", "Data Engineer, StreamNest Media", "Pune &middot; June 2021 - December 2022"),
    ("ul", [
        "Built Python ingestion jobs for viewing logs from Cloud Storage into BigQuery",
        "Wrote SQL models for the content team's weekly engagement reports",
        "Onboarded one new graduate to the team's pipeline codebase",
    ]),
    ("role", "Associate Software Engineer, Tekvista", "Pune &middot; July 2019 - May 2021"),
    ("ul", [
        "Python scripts and MySQL stored procedures for a client's billing reports",
    ]),
    ("h", "Skills"),
    ("p", "Python, SQL, PySpark, Airflow (Cloud Composer), dbt, BigQuery, GCP (Dataproc, Cloud Storage, "
          "Pub/Sub), MySQL, Git, Docker"),
    ("h", "Education"),
    ("p", "B.E. in Information Technology, Pune University, 2019"),
    ("h", "Certifications"),
    ("p", "Google Cloud Professional Data Engineer, 2023"),
]

# 3. Adjacent: strong backend engineer in payments with Kafka, but no Spark or warehouse.
DANIEL: Doc = [
    ("title", "Daniel Fernandes", "Bengaluru, India &middot; daniel.fernandes@example.com &middot; +91 90000 33333"),
    ("h", "Summary"),
    ("p", "Backend engineer with 7 years in payments. I build high-throughput services in Java and Python "
          "and I want to move into data engineering."),
    ("h", "Experience"),
    ("role", "Senior Backend Engineer, PayQuick Gateway", "Bengaluru &middot; April 2021 - Present"),
    ("ul", [
        "Own the transaction-routing service in Java (Spring Boot) handling 1,500 payments per second",
        "Designed the Kafka event model for payment status changes, used by eight downstream teams",
        "Built a Python job that copies daily settlement data from PostgreSQL to S3 for the finance team, "
        "scheduled with cron",
        "Worked on PCI DSS audits and card-data encryption for the gateway",
    ]),
    ("role", "Software Engineer, FinEdge Systems", "Mumbai &middot; August 2017 - March 2021"),
    ("ul", [
        "Built Python (Flask) APIs for loan origination backed by PostgreSQL",
        "Optimised slow reporting queries in PostgreSQL with indexes and materialised views",
        "Deployed services on AWS ECS with CloudFormation",
    ]),
    ("h", "Skills"),
    ("p", "Java, Spring Boot, Python, Flask, SQL, PostgreSQL, Kafka, Redis, AWS (ECS, S3, RDS), Docker, Kubernetes"),
    ("h", "Education"),
    ("p", "B.E. in Computer Engineering, University of Mumbai, 2017"),
]

# 4. Partial: senior BI analyst - strong SQL, light Python, a few Airflow DAGs, no Spark.
NEHA: Doc = [
    ("title", "Neha Kapoor", "Bengaluru, India &middot; neha.kapoor@example.com &middot; +91 90000 44444"),
    ("h", "Summary"),
    ("p", "Senior data analyst with 4 years of experience in fintech. I write advanced SQL every day and "
          "have started building pipelines in Python and Airflow."),
    ("h", "Experience"),
    ("role", "Senior Data Analyst, CrediMint", "Bengaluru &middot; February 2023 - Present"),
    ("ul", [
        "Build Looker dashboards on BigQuery for collections and loan-performance tracking",
        "Wrote complex SQL (window functions, CTEs) for the monthly regulatory reports to the RBI",
        "Built four Airflow DAGs in Python to refresh reporting tables, with help from the data engineering team",
    ]),
    ("role", "Data Analyst, QuickBasket", "Bengaluru &middot; August 2021 - January 2023"),
    ("ul", [
        "Built Tableau dashboards for delivery operations",
        "Automated weekly Excel reports with Python (pandas)",
    ]),
    ("h", "Skills"),
    ("p", "SQL, BigQuery, Looker, Tableau, Python (pandas), Airflow (basic), Excel"),
    ("h", "Education"),
    ("p", "B.Sc. in Statistics, Christ University, Bengaluru, 2021"),
]

# 5. Keyword stuffer: long skills list, but 2 years of junior work that does not back it up.
VIKRAM: Doc = [
    ("title", "Vikram Rao", "Hyderabad, India &middot; vikram.rao@example.com &middot; +91 90000 55555"),
    ("h", "Summary"),
    ("p", "Results-driven, passionate data engineer and expert in big data, real-time streaming, cloud and AI. "
          "Proven track record of delivering scalable, world-class data solutions."),
    ("h", "Skills"),
    ("p", "Python, SQL, Spark, PySpark, Kafka, Flink, Airflow, Dagster, Prefect, dbt, Snowflake, BigQuery, "
          "Redshift, Databricks, AWS, GCP, Azure, Terraform, Kubernetes, Docker, Hadoop, Hive, MongoDB, "
          "Cassandra, Elasticsearch, Machine Learning, Generative AI, Data Mesh, Data Governance"),
    ("h", "Experience"),
    ("role", "Associate Data Engineer, Nimbus IT Services", "Hyderabad &middot; July 2024 - Present"),
    ("ul", [
        "Write SQL queries for client reports in Snowflake",
        "Updated one existing Airflow DAG to add a new source table",
        "Attended internal training on Spark and Kafka",
    ]),
    ("role", "Data Engineering Intern, Nimbus IT Services", "Hyderabad &middot; January 2024 - June 2024"),
    ("ul", [
        "Cleaned CSV files with Python and loaded them into PostgreSQL",
    ]),
    ("h", "Education"),
    ("p", "B.Tech in Electronics and Communication, JNTU Hyderabad, 2024"),
    ("h", "Certifications"),
    ("p", "Online courses: Big Data with Spark, Kafka for Beginners, AWS Cloud Practitioner"),
]

# 6. Poor fit: front-end engineer, fully remote preference.
SARA: Doc = [
    ("title", "Sara Thomas", "Kochi, India &middot; sara.thomas@example.com &middot; +91 90000 66666"),
    ("h", "Summary"),
    ("p", "Front-end engineer with 6 years of experience building fast, accessible web apps in React and "
          "TypeScript. Looking for a fully remote role."),
    ("h", "Experience"),
    ("role", "Senior Frontend Engineer, Pixelcraft Labs", "Remote &middot; May 2022 - Present"),
    ("ul", [
        "Led the rebuild of the merchant dashboard in React 18 and TypeScript; page load time fell by 45%",
        "Built a shared design system of 60 components with Storybook",
        "Added charts to the analytics pages using D3 and data from a GraphQL API",
    ]),
    ("role", "Frontend Developer, WebNova", "Kochi &middot; June 2020 - April 2022"),
    ("ul", [
        "Built marketing sites and a booking app in Vue.js",
        "Improved Lighthouse accessibility scores from 70 to 98",
    ]),
    ("h", "Skills"),
    ("p", "JavaScript, TypeScript, React, Vue.js, Next.js, GraphQL, CSS, Tailwind, Jest, Cypress, Storybook, D3"),
    ("h", "Education"),
    ("p", "B.Tech in Computer Science, Cochin University of Science and Technology, 2020"),
]

RESUMES = {
    "01_priya_raman": PRIYA,
    "02_arjun_mehta": ARJUN,
    "03_daniel_fernandes": DANIEL,
    "04_neha_kapoor": NEHA,
    "05_vikram_rao": VIKRAM,
    "06_sara_thomas": SARA,
}

if __name__ == "__main__":
    (OUT / "resumes").mkdir(exist_ok=True)
    render_pdf("jd_senior_data_engineer.pdf", JD)
    render_txt("jd_senior_data_engineer.txt", JD)
    for stem, doc in RESUMES.items():
        render_pdf(f"resumes/{stem}.pdf", doc)
    print(f"wrote JD + {len(RESUMES)} resumes to {OUT}")
