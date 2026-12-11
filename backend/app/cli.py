"""Command line entry point (PLAN.md 1.14).

uv run python -m app.cli score JD.pdf RESUME.pdf [--model openrouter/...] [--json]
uv run python -m app.cli replay RUN_ID
uv run python -m app.cli prices sync [--model openrouter/...]
uv run python -m app.cli prices list
uv run python -m app.cli demo [--reset]
uv run python -m app.cli timings [--days 30]
uv run python -m app.cli openings sync | rederive | show <id|url> | check | import
uv run python -m app.cli openings global-search [--calls 20]
uv run python -m app.cli users add EMAIL NAME [--admin] | role EMAIL admin|recruiter | list
"""

import argparse
import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from app.core.call_context import CallContext, calls_for, set_context
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.db.models import ScoringRun
from app.db.session import dispose_engine, get_sessionmaker
from app.llm.client import LLMClient
from app.llm.pricing import split_model_id
from app.repositories import llm_calls as calls_repo
from app.repositories import prices as prices_repo
from app.repositories import rubrics as rubrics_repo
from app.services import price_service
from app.services.run_view import money
from app.services.scoring_service import PdfInput, ScoringService
from app.storage import get_storage


def _service(settings: Settings) -> ScoringService:
    sessionmaker = get_sessionmaker()
    storage = get_storage()
    return ScoringService(
        settings, sessionmaker, storage, LLMClient(settings, sessionmaker, storage)
    )


async def _run_summary(run: ScoringRun) -> dict[str, Any]:
    async with get_sessionmaker()() as session:
        calls = await calls_repo.list_for_run(session, run.id)
        rubric = await rubrics_repo.get(session, run.rubric_id) if run.rubric_id else None
    reported = [
        c.provider_reported_cost_usd for c in calls if c.provider_reported_cost_usd is not None
    ]
    provider_total = sum(reported, Decimal(0)) if reported else None
    return {
        "run_id": str(run.id),
        "status": run.status,
        "score": str(run.score),
        "role": rubric.title if rubric else None,
        "model": run.model,
        "engine_version": run.engine_version,
        "replay_of_run_id": str(run.replay_of_run_id) if run.replay_of_run_id else None,
        "pros": run.pros,
        "cons": run.cons,
        "criteria": (run.breakdown or {}).get("criteria", []),
        "warnings": run.warnings,
        "cost": {
            "run_llm_cost_usd": money(run.llm_cost_usd),
            "run_provider_reported_usd": money(provider_total),
            "rubric_cost_share_usd": money(run.rubric_cost_share_usd),
            "calls": [
                {
                    "purpose": c.purpose,
                    "status": c.status,
                    "cache_hit": c.cache_hit,
                    "input_tokens": c.input_tokens,
                    "output_tokens": c.output_tokens,
                    "cost_usd": money(c.cost_usd),
                    "provider_reported_cost_usd": money(c.provider_reported_cost_usd),
                }
                for c in calls
            ],
        },
        "latency_ms": run.latency_ms,
    }


def _print_summary(summary: dict[str, Any]) -> None:
    print(f"\nScore: {summary['score']} / 100   ({summary['role']})")
    print(f"Run:   {summary['run_id']}   model={summary['model']}")
    print(f"Engine: {summary['engine_version']}")
    if summary["replay_of_run_id"]:
        print(f"Replay of: {summary['replay_of_run_id']}")
    print("\nPros:")
    for p in summary["pros"] or []:
        print(f"  + [{p['source']}] {p['text']}")
    print("\nCons:")
    for c in summary["cons"] or []:
        print(f"  - [{c['source']}] {c['text']}")
    print("\nCriteria:")
    for c in summary["criteria"]:
        forced = f"  (forced: {c['forced']})" if c["forced"] else ""
        print(
            f"  {c['key']:<32} {c['operator']:<13} {c['importance']:<7} "
            f"{c['outcome']:<13} {c['earned']:>6}/{c['weight']:<6}{forced}"
        )
    if summary["warnings"]:
        print("\nWarnings:", *summary["warnings"], sep="\n  ")
    cost = summary["cost"]
    reported = cost["run_provider_reported_usd"]
    reported_text = f"provider-reported ${reported}" if reported is not None else "no provider cost"
    print(
        f"\nCost: run ${cost['run_llm_cost_usd']} ({reported_text})"
        f"  + JD-parse share ${cost['rubric_cost_share_usd']}"
    )


async def _score(args: argparse.Namespace) -> int:
    settings = get_settings()
    jd, resume = Path(args.jd), Path(args.resume)
    run = await _service(settings).score_pdfs(
        PdfInput(jd.name, await asyncio.to_thread(jd.read_bytes)),
        PdfInput(resume.name, await asyncio.to_thread(resume.read_bytes)),
        model=args.model,
    )
    summary = await _run_summary(run)
    print(json.dumps(summary, indent=2)) if args.json else _print_summary(summary)
    return 0


async def _replay(args: argparse.Namespace) -> int:
    run = await _service(get_settings()).replay(UUID(args.run_id))
    summary = await _run_summary(run)
    print(json.dumps(summary, indent=2)) if args.json else _print_summary(summary)
    return 0


async def _prices_sync(args: argparse.Namespace) -> int:
    settings = get_settings()
    model = args.model or settings.llm_default_model
    provider, provider_model = split_model_id(model)
    if provider == "anthropic":
        published = price_service.anthropic_price(provider_model)
    elif provider == "openrouter":
        with calls_for("price_lookup"):
            published = await price_service.fetch_openrouter_price(settings, provider_model)
    else:
        print(f"No price source for provider {provider!r}")
        return 2
    async with get_sessionmaker()() as session:
        result = await price_service.upsert_price(session, published)
        await session.commit()
    state = "added" if result.changed else "unchanged"
    print(
        f"{provider}/{provider_model}: in ${published.input_per_m}/M  "
        f"cached ${published.cached_input_per_m}/M  out ${published.output_per_m}/M  [{state}]"
    )
    return 0


async def _prices_list(_: argparse.Namespace) -> int:
    async with get_sessionmaker()() as session:
        rows = await prices_repo.list_prices(session)
    for r in rows:
        print(
            f"{r.provider}/{r.model}  in={r.input_per_m} cached={r.cached_input_per_m} "
            f"out={r.output_per_m}  from={r.effective_from:%Y-%m-%d %H:%M} "
            f"to={r.effective_to or '-'}"
        )
    return 0


async def _demo(args: argparse.Namespace) -> int:
    from app.services import demo_service

    settings = get_settings()
    async with get_sessionmaker()() as session:
        summary = await demo_service.seed(session, get_storage(), settings, reset=args.reset)
    print(
        f"Demo account ready: {settings.demo_email} / {settings.demo_password.get_secret_value()}\n"
        f"  {summary.candidates} candidates in the database, {summary.jobs} jobs, "
        f"{summary.queued} candidates on jobs (scored in the background by the running API)"
    )
    return 0


async def _demo_candidates(args: argparse.Namespace) -> int:
    from app.services import demo_candidates

    settings = get_settings()
    async with get_sessionmaker()() as session:
        summary = await demo_candidates.seed(session, get_storage(), settings)
    print(
        f"{summary.accounts} demo candidate accounts (password "
        f"{settings.demo_password.get_secret_value()}, emails @{demo_candidates.EMAIL_DOMAIN}), "
        f"{summary.applications} matches checked, activity added to {summary.activity_added}."
    )
    for line in summary.waiting:
        print(f"  waiting: {line}")
    if summary.waiting:
        print("  Run `make demo-candidates` again once the API has finished; it adds the rest.")
    return 0


async def _timings(args: argparse.Namespace) -> int:
    from app.services import timing_report

    async with get_sessionmaker()() as session:
        print(timing_report.render(await timing_report.build(session, args.days), args.days))
    return 0


async def _api_calls(args: argparse.Namespace) -> int:
    from app.services import api_calls_report as report

    filters = report.Filters(
        days=args.days,
        service=args.service or None,
        user=args.user or None,
        job=UUID(args.job) if args.job else None,
        trigger=args.trigger or None,
        latest=args.latest,
    )
    async with get_sessionmaker()() as session:
        print(report.render(await report.build(session, get_settings(), filters), filters))
    return 0


async def _prep_recheck(_: argparse.Namespace) -> int:
    """Run the 30-day YouTube re-check now (the API's worker also runs it hourly)."""
    from app.services.prep_recheck import VideoRecheck
    from app.services.prep_service import PrepGatherer

    settings = get_settings()
    gatherer = PrepGatherer(settings, get_sessionmaker())
    try:
        recheck = VideoRecheck(settings, get_sessionmaker(), gatherer.http, gatherer.youtube_key)
        done = await recheck.housekeeping()
        print("expired / scrubbed:", ", ".join(f"{k} {v}" for k, v in done.items()))
        rechecked = 0
        while await recheck.run_due():
            rechecked += 1
        print(f"gatherings re-checked with YouTube: {rechecked}")
    finally:
        await gatherer.aclose()
    return 0


async def _openings_sync(_: argparse.Namespace) -> int:
    import logging

    from app.services import openings_service

    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per request is noise here
    settings = get_settings()
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        sync = await openings_service.start_sync(session, settings, trigger="cli")
    print(f"Gathering openings from the last {settings.openings_max_age_days} days ...")
    await openings_service.OpeningsSyncer(settings, sessionmaker).run(sync.id)
    async with sessionmaker() as session:
        status = await openings_service.sync_status(session, settings, results=True)
    assert status is not None  # noqa: S101
    for r in status.results:
        flag = "" if r.status == "ok" else f"  FAILED {r.error_code}"
        cut = "" if r.complete else " (cut off)"
        print(
            f"  {r.company:28s} {r.source:15s} {r.found:4d} found, {r.added:4d} new, "
            f"{r.closed:3d} closed  {r.requests:3d} req  {r.duration_ms / 1000:5.1f}s{cut}{flag}"
        )
    print(
        f"\n{status.seen} openings from {status.companies - status.companies_failed} of "
        f"{status.companies} companies ({status.added} new, {status.closed} closed) in "
        f"{(status.duration_ms or 0) / 1000:.0f}s, {status.requests} requests"
    )
    return 0


async def _openings_rederive(_: argparse.Namespace) -> int:
    from app.services import openings_service

    async with get_sessionmaker()() as session:
        changed = await openings_service.rederive(session, get_settings())
    total = changed.pop("openings")
    detail = ", ".join(f"{k} {n}" for k, n in changed.items() if n) or "nothing"
    print(f"{total} openings changed ({detail})")
    return 0


async def _openings_publish_jobs(_: argparse.Namespace) -> int:
    from app.services import openings_service

    async with get_sessionmaker()() as session:
        made, skipped = await openings_service.jobs_for_published(
            session, get_storage(), get_settings()
        )
    print(f"{made} jobs made for published openings (JD read and prep gathered by the worker)")
    for line in skipped:
        print(f"  skipped: {line}")
    return 0


async def _practice_backfill(_: argparse.Namespace) -> int:
    from app.services import practice_service

    if not get_settings().practice_enabled:
        print("Interview practice is switched off (PRACTICE_ENABLED=false)", file=sys.stderr)
        return 1
    async with get_sessionmaker()() as session:
        queued = await practice_service.backfill(session)
    print(f"{queued} practice question sets queued (written by the worker in the API process)")
    return 0


async def _openings_show(args: argparse.Namespace) -> int:
    from app.services import openings_service

    async with get_sessionmaker()() as session:
        found = await openings_service.describe(session, args.opening)
    if found is None:
        print(f"No opening with id or URL {args.opening!r}", file=sys.stderr)
        return 1
    print(json.dumps(found, indent=2, default=str, ensure_ascii=False))
    return 0


async def _openings_global_search(args: argparse.Namespace) -> int:
    """Global search at a glance, for debugging: credits this month, the searches and
    schedule, and the latest real calls with what went wrong (docs/adr/0017)."""
    from app.services import global_search_service, jsearch_service

    settings = get_settings()
    async with get_sessionmaker()() as session:
        row = await global_search_service.feed_row(session, settings)
        credits = await global_search_service.credit_usage(session, settings, row)
        calls = await jsearch_service.recent_calls(session, args.calls)
    fields = global_search_service.fields_of(row)
    print(
        f"Credits this month: {credits.used} / {credits.limit} (since {credits.since:%Y-%m-%d})"
        f" · API key {'set' if credits.key_set else 'NOT SET'}"
        f" · cache {credits.cache_hours:g} h"
    )
    print(
        f"Searches ({'on' if fields.enabled else 'off'}, every {fields.every_hours} h,"
        f" {fields.pages_per_query} page(s) each, at most {credits.planned} credits a run):"
    )
    for q in fields.queries:
        print(f"  - {q}")
    print(f"Next run: {credits.next_run_at:%Y-%m-%d %H:%M} UTC" if credits.next_run_at else "Off")
    print(f"\nLatest {len(calls)} calls (newest first):")
    for c in calls:
        why = (c.response or {}).get("error") if c.status != "ok" else None
        print(
            f"  {c.created_at:%Y-%m-%d %H:%M} {c.trigger:<5} {c.status:<12} {c.credits} cr"
            f" {c.jobs:>2} jobs {c.duration_ms:>5} ms  p{c.page} {c.params.get('date_posted')}"
            f"  {c.query!r}" + (f"\n      {str(why)[:200]}" if why else "")
        )
    return 0


async def _openings_check(_: argparse.Namespace) -> int:
    from app.openings import config as openings_config

    settings = get_settings()
    cfg = openings_config.load(settings.openings_companies_file, settings.openings_roles_file)
    enabled = cfg.companies.enabled
    by_sector: dict[str, int] = {}
    for c in enabled:
        by_sector[c.sector] = by_sector.get(c.sector, 0) + 1
    print(f"companies.toml: {len(enabled)} enabled of {len(cfg.companies.company)}")
    for sector, n in sorted(by_sector.items()):
        print(f"  {n:3d}  {sector}")
    print(f"roles.toml: {len(cfg.roles.family)} role families, {len(cfg.roles.seniority)} levels")
    return 0


async def _openings_import(_: argparse.Namespace) -> int:
    from app.repositories import opening_companies as companies_repo

    async with get_sessionmaker()() as session:
        added = await companies_repo.import_file(session, get_settings())
    print(f"{added} companies added from companies.toml (existing ones are left as they are)")
    return 0


async def _users_add(args: argparse.Namespace) -> int:
    import getpass

    from app.services import auth_service

    password = getpass.getpass(f"Password for {args.email}: ")
    if len(password) < 8:
        print("Use at least 8 characters", file=sys.stderr)
        return 1
    role = "admin" if args.admin else "recruiter"
    async with get_sessionmaker()() as session:
        user = await auth_service.upsert_user(
            session, email=args.email, name=args.name, password=password, role=role
        )
    print(f"{user.email}: {user.role}")
    return 0


async def _users_role(args: argparse.Namespace) -> int:
    from app.services import auth_service

    async with get_sessionmaker()() as session:
        user = await auth_service.get_user_by_email(session, args.email)
        if user is None:
            print(f"No user {args.email}", file=sys.stderr)
            return 1
        user.role = args.role
        await session.commit()
    print(f"{args.email}: {args.role}")
    return 0


async def _users_list(_: argparse.Namespace) -> int:
    from sqlalchemy import select

    from app.db.models import User

    async with get_sessionmaker()() as session:
        for u in (await session.execute(select(User).order_by(User.email))).scalars():
            print(f"  {u.email:40s} {u.role:10s}{'  (demo)' if u.is_demo else ''}")
    return 0


async def _demo_plans(_: argparse.Namespace) -> int:
    from app.services import demo_plans
    from app.storage import get_storage

    async with get_sessionmaker()() as session:
        summary = await demo_plans.seed(session, get_storage(), get_settings())
    print(f"Made: {', '.join(summary.created) or 'nothing new'}")
    print(f"Jobs added: {summary.jobs_added}; fixes asked for: {summary.fixes_asked}")
    if summary.waiting:
        print(f"{summary.waiting} jobs are still being scored: run `make demo-plans` again after")
    return 0


async def _billing(args: argparse.Namespace) -> int:
    from app.billing import report

    async with get_sessionmaker()() as session:
        print(await report.report(session, args.who))
    return 0


async def _emails(args: argparse.Namespace) -> int:
    from app.billing import report

    async with get_sessionmaker()() as session:
        print(await report.emails(session, args.to))
    return 0


async def _billing_upkeep(_: argparse.Namespace) -> int:
    from app.billing import upkeep

    result = await upkeep.run(get_sessionmaker(), get_settings())
    print(result)
    return 0


async def _institute_add(args: argparse.Namespace) -> int:
    from app.services import institute_service

    async with get_sessionmaker()() as session:
        org = await institute_service.create_institute(
            session,
            None,
            name=args.name,
            plan_code=args.plan,
            seats=args.seats,
            reason="Made from the command line",
        )
    print(f"{org.name}: invite code {org.invite_code}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="JD x Resume scorer")
    sub = parser.add_subparsers(dest="command", required=True)

    score = sub.add_parser("score", help="score a resume PDF against a JD PDF")
    score.add_argument("jd")
    score.add_argument("resume")
    score.add_argument("--model", default=None)
    score.add_argument("--json", action="store_true")
    score.set_defaults(handler=_score)

    replay = sub.add_parser("replay", help="recompute a run's score without calling the LLM")
    replay.add_argument("run_id")
    replay.add_argument("--json", action="store_true")
    replay.set_defaults(handler=_replay)

    prices = sub.add_parser("prices", help="model price table")
    prices_sub = prices.add_subparsers(dest="prices_command", required=True)
    sync = prices_sub.add_parser("sync", help="fetch the current OpenRouter price for a model")
    sync.add_argument("--model", default=None)
    sync.set_defaults(handler=_prices_sync)
    prices_sub.add_parser("list").set_defaults(handler=_prices_list)

    demo = sub.add_parser("demo", help="create or refresh the demo account and its data")
    demo.add_argument("--reset", action="store_true", help="delete the demo data first")
    demo.set_defaults(handler=_demo)
    demo_cands = sub.add_parser(
        "demo-candidates", help="12 demo candidate accounts on 3 jobs, with prep activity"
    )
    demo_cands.set_defaults(handler=_demo_candidates)

    timings = sub.add_parser("timings", help="how long each stage takes (from stored data)")
    timings.add_argument("--days", type=int, default=30)
    timings.set_defaults(handler=_timings)

    calls = sub.add_parser(
        "api-calls", help="outside calls (YouTube, news, careers sites, LLM): who and why"
    )
    calls.add_argument("--days", type=int, default=7)
    calls.add_argument("--service", default=None, help="youtube, google_news, wikimedia, ...")
    calls.add_argument("--user", default=None, help="a user's email")
    calls.add_argument("--job", default=None, help="a job id")
    calls.add_argument("--trigger", default=None, help="refresh, recheck, jd_ready, ...")
    calls.add_argument("--latest", type=int, default=25, help="how many recent requests")
    calls.set_defaults(handler=_api_calls)

    sub.add_parser(
        "prep-recheck", help="re-check stored YouTube videos now (30-day rule, ADR-0011)"
    ).set_defaults(handler=_prep_recheck)

    openings = sub.add_parser("openings", help="job openings from careers sites")
    openings_sub = openings.add_subparsers(dest="openings_command", required=True)
    openings_sub.add_parser("sync", help="gather openings now").set_defaults(handler=_openings_sync)
    openings_sub.add_parser(
        "rederive",
        help="re-work out location, cities, job type and role from stored data "
        "(after editing the cities in companies.toml or roles.toml)",
    ).set_defaults(handler=_openings_rederive)
    show = openings_sub.add_parser(
        "show", help="everything stored about one opening: raw site data, derived, state"
    )
    show.add_argument("opening", help="the opening's id or careers-page URL")
    show.set_defaults(handler=_openings_show)
    openings_sub.add_parser("check", help="validate the config files").set_defaults(
        handler=_openings_check
    )
    openings_sub.add_parser(
        "import", help="add companies from companies.toml that the database lacks"
    ).set_defaults(handler=_openings_import)
    gs = openings_sub.add_parser(
        "global-search", help="Global search: credits, schedule and the latest calls"
    )
    gs.add_argument("--calls", type=int, default=20, help="how many recent calls to list")
    gs.set_defaults(handler=_openings_global_search)
    openings_sub.add_parser(
        "publish-jobs", help="make the job for every published opening that lacks one"
    ).set_defaults(handler=_openings_publish_jobs)

    practice = sub.add_parser("practice", help="interview practice questions (ADR-0016)")
    practice_sub = practice.add_subparsers(dest="practice_command", required=True)
    practice_sub.add_parser(
        "backfill", help="queue question sets for parsed jobs that have none"
    ).set_defaults(handler=_practice_backfill)

    users = sub.add_parser("users", help="recruiter / admin accounts")
    users_sub = users.add_subparsers(dest="users_command", required=True)
    add = users_sub.add_parser("add", help="create a user (asks for the password)")
    add.add_argument("email")
    add.add_argument("name")
    add.add_argument("--admin", action="store_true", help="may change the openings companies")
    add.set_defaults(handler=_users_add)
    role = users_sub.add_parser("role", help="make a user an admin or a recruiter")
    role.add_argument("email")
    role.add_argument("role", choices=["admin", "org_admin", "recruiter"])
    role.set_defaults(handler=_users_role)
    users_sub.add_parser("list").set_defaults(handler=_users_list)

    sub.add_parser(
        "demo-plans", help="demo institutes, students on their own plans and console history"
    ).set_defaults(handler=_demo_plans)

    billing = sub.add_parser("billing", help="plans and limits (docs/adr/0018)")
    billing_sub = billing.add_subparsers(dest="billing_command", required=True)
    show = billing_sub.add_parser("show", help="why a client has the limits it has")
    show.add_argument("who", help="an account email, an institute name or invite code")
    show.set_defaults(handler=_billing)
    billing_sub.add_parser(
        "upkeep", help="end due trials, roll periods, send warnings"
    ).set_defaults(handler=_billing_upkeep)
    mails = billing_sub.add_parser("emails", help="emails the app sent or logged")
    mails.add_argument("--to")
    mails.set_defaults(handler=_emails)
    inst = billing_sub.add_parser("institute", help="make an institute (a 30-day trial)")
    inst.add_argument("name")
    inst.add_argument("--plan", default="institute_trial")
    inst.add_argument("--seats", type=int)
    inst.set_defaults(handler=_institute_add)
    return parser


async def _main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    # Outside calls a command makes are recorded as this command's (ADR-0011).
    words = [a for a in argv if not a.startswith("-")][:2]
    set_context(CallContext(trigger="cli", origin="cli:" + " ".join(words)))
    configure_logging(settings.log_level, settings.log_json)
    try:
        code: int = await args.handler(args)
        return code
    except AppError as error:
        print(f"\nError {error.code}: {error.message}", file=sys.stderr)
        if error.details:
            print(json.dumps(error.details, indent=2, default=str), file=sys.stderr)
        return 1
    finally:
        await dispose_engine()


def main() -> None:
    sys.exit(asyncio.run(_main(sys.argv[1:])))


if __name__ == "__main__":
    main()
