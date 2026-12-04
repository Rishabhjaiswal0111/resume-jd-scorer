# Demo set: Senior Data Engineer (LumenPay)

One job description and six resumes for demoing JD Scorer. All people, companies and contact
details are fictional (`example.com` emails, placeholder phone numbers).

## Files

| File | Use |
| --- | --- |
| `jd_senior_data_engineer.pdf` | Upload as the job description |
| `jd_senior_data_engineer.txt` | Same JD as plain text, to paste instead |
| `resumes/*.pdf` | Upload as candidates (one page each) |
| `make_demo.py` | Regenerates everything: `cd backend && uv run python ../documents/demo-data-engineer/make_demo.py` |

## The candidates and what each one shows

Expected order is by design. It has not yet been confirmed by a real scoring run.

| # | Candidate | Profile | What it shows in the demo |
| --- | --- | --- | --- |
| 1 | Priya Raman | 8 yrs data eng in payments: Spark streaming, Kafka, Airflow, Snowflake, dbt, AWS, Terraform, tech lead | Strong fit: every requirement and almost every nice-to-have, each backed by evidence |
| 2 | Arjun Mehta | 5.5 yrs on GCP: Airflow, PySpark, BigQuery, dbt; no streaming or payments | Good fit: meets all requirements but few nice-to-haves (GCP counts as allowed, not AWS) |
| 3 | Daniel Fernandes | 7 yrs backend in payments: Kafka, PostgreSQL, AWS, PCI DSS; no Spark or warehouse | Adjacent profile: strong engineer and domain, but misses the core data requirements |
| 4 | Neha Kapoor | 4 yrs BI analyst: advanced SQL, Looker, a few Airflow DAGs | Partial fit, close to the "BI-only" not-a-fit rule; short on years |
| 5 | Vikram Rao | 2 yrs junior; skills list names every tool in the JD | Keyword stuffing: the skills list matches the JD but the work history does not back it up |
| 6 | Sara Thomas | 6 yrs front-end React/TypeScript; wants fully remote | Poor fit: wrong discipline and hits the "fully remote" not-a-fit rule |

Suggested flow: create the job from the JD, upload all six resumes, then open Priya (strong),
Vikram (show that evidence beats keywords) and Sara (show the not-a-fit rules).
