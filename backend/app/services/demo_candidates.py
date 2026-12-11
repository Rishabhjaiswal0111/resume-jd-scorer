"""Demo candidates: 12 candidate accounts on 3 published jobs, with analytics to look at.

Everything is synthetic (eval/stress/samples: generated JDs and resume PDFs, fictional
people and companies). It runs through the real pipeline like the main demo: the jobs are
read and the matches scored by the API's background worker, and prep is gathered from
YouTube / Google News. Only the candidates' prep *activity* (visits, videos watched,
articles opened, one reported video) is generated, spread over the last days, because
nobody has used the demo yet.

Idempotent: run it again after scoring and prep gathering have finished to add activity
for the jobs whose prep is now approved (`make demo-candidates`).
"""

import random
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import (
    Candidate,
    Job,
    JobCandidate,
    Opening,
    OpeningBoard,
    OpeningShare,
    PrepEvent,
    PrepInvite,
    PrepReport,
    PrepVisit,
    User,
)
from app.schemas.openings import OpeningCreate
from app.schemas.prep import PrepItem
from app.services import (
    applicant_service,
    auth_service,
    openings_service,
    prep_service,
    program_service,
    tenancy,
)
from app.services.scoring_service import PdfInput
from app.storage.base import Storage

log = get_logger(__name__)

CORPUS = Path(__file__).resolve().parents[3] / "eval" / "stress" / "samples"
EMAIL_DOMAIN = "students.example.edu"  # reserved for examples: never a real inbox


@dataclass(frozen=True)
class DemoOpening:
    key: str
    jd: str  # corpus JD file
    sector: str
    approve_prep: bool  # one is left for the team to approve (an action on the dashboard)


OPENINGS = (
    DemoOpening(
        "consulting", "jd_081_management_consultant_junior.txt", "Consulting", approve_prep=False
    ),
    DemoOpening("bizops", "jd_085_strategy_bizops_junior.txt", "Technology", approve_prep=True),
    DemoOpening("brand", "jd_093_brand_manager_junior.txt", "FMCG", approve_prep=True),
)


@dataclass(frozen=True)
class DemoCandidate:
    name: str
    program: str
    resume: str | None  # corpus resume id
    jobs: tuple[str, ...]  # DemoOpening keys checked
    activity: str  # none | light | active | keen


CANDIDATES = (
    DemoCandidate("Yuki Petrov", "MBA 2027 · Strategy", "cv_081", ("consulting", "bizops"), "keen"),
    DemoCandidate("Ananya Brennan", "MBA 2027 · Finance", "cv_082", ("consulting", "bizops"), "active"),  # noqa: E501
    DemoCandidate("Isla Mensah", "PGDM 2027 · General Management", "cv_083", ("consulting",), "light"),  # noqa: E501
    DemoCandidate("Tomas Thornton", "MBA 2027 · Operations", "cv_085", ("bizops",), "none"),
    DemoCandidate("Elena Kowal", "MBA 2027 · Operations", "cv_086", ("bizops",), "active"),
    DemoCandidate("Mateo Varga", "PGDM 2027 · Business Analytics", "cv_087", ("bizops", "consulting"), "light"),  # noqa: E501
    DemoCandidate("Noah Sutherland", "MBA 2027 · Marketing", "cv_093", ("brand",), "none"),
    DemoCandidate("Siobhán Ó Briain", "MBA 2027 · Marketing", "cv_094", ("brand",), "keen"),
    DemoCandidate("Leah Kaur", "PGDM 2027 · Marketing", "cv_095", ("brand",), "active"),
    DemoCandidate("Priya Tanaka", "MBA 2027 · Marketing", "cv_039", ("brand",), "light"),
    DemoCandidate("Kofi Brennan", "PGDM 2027 · Operations", "cv_078", ("bizops",), "none"),
    DemoCandidate("Fatima Okoye", "MBA 2027 · Product Management", None, (), "none"),
)  # fmt: skip

# (visits, active seconds per visit, videos, articles) by activity level
LEVELS = {
    "none": (0, 0, 0, 0),
    "light": (1, 150, 1, 0),
    "active": (2, 420, 2, 1),
    "keen": (4, 780, 3, 2),
}


@dataclass
class DemoCandidatesSummary:
    accounts: int
    applications: int
    activity_added: int
    waiting: list[str]


def _email(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return ".".join(ascii_name.lower().split()) + f"@{EMAIL_DOMAIN}"


def _manifest_resumes(corpus: Path) -> dict[str, Path]:
    import json

    data = json.loads((corpus / "manifest.json").read_text())
    return {r["id"]: corpus / r["path"] for r in data["resumes"]}


def _opening_body(spec: DemoOpening, corpus: Path) -> OpeningCreate:
    """Title, company and city from the corpus manifest (the JD texts are deliberately
    messy: portal noise, one-paragraph pastes)."""
    import json

    jds = {
        j["path"].split("/")[-1]: j
        for j in json.loads((corpus / "manifest.json").read_text())["jds"]
    }
    meta = jds[spec.jd]["meta"]
    return OpeningCreate(
        title=meta["title"],
        company=meta["company"],
        sector=spec.sector,
        location=meta["city"],
        url=f"https://careers.example.com/{spec.key}",
        employment_type="Full time",
        closes_on=date.today() + timedelta(days=21),
        description=(corpus / "jds" / spec.jd).read_text()[:20_000],
        publish=True,
    )


async def _openings(
    session: AsyncSession, storage: Storage, settings: Settings, demo: User, corpus: Path
) -> dict[str, Opening]:
    out: dict[str, Opening] = {}
    for spec in OPENINGS:
        body = _opening_body(spec, corpus)
        existing = (
            await session.execute(
                select(Opening).where(Opening.url == body.url, Opening.source == "manual")
            )
        ).scalar_one_or_none()
        if existing is None:
            detail = await openings_service.create_manual(session, storage, settings, demo, body)
            existing = await session.get(Opening, detail.id)
        assert existing is not None  # noqa: S101 - just made
        # Keep the demo usable: an opening near its closing date stays open three more
        # weeks, and one nobody publishes any more is published again (it changes nothing
        # if it still is). Without this the demo candidates' jobs drop off every list.
        if existing.closes_at is not None and existing.closes_at < datetime.now(UTC) + timedelta(
            days=7
        ):
            existing.closes_at = datetime.now(UTC) + timedelta(days=21)
            await session.commit()
            log.info("demo_opening_kept_open", opening_id=str(existing.id))
        shared = (
            await session.execute(
                select(OpeningShare.opening_id).where(
                    OpeningShare.opening_id == existing.id,
                    OpeningShare.board_id.in_(
                        select(OpeningBoard.id).where(
                            OpeningBoard.owner_id.in_(tenancy.staff_ids(demo.organization_id))
                        )
                    ),
                )
            )
        ).first()
        if shared is None:
            await openings_service.publish(session, storage, settings, demo, existing.id)
            log.info("demo_opening_republished", opening_id=str(existing.id))
        out[spec.key] = existing
    return out


async def _account(
    session: AsyncSession, spec: DemoCandidate, password: str, organization_id: UUID
) -> User:
    user = await auth_service.upsert_user(
        session,
        email=_email(spec.name),
        name=spec.name,
        password=password,
        is_demo=True,
        role="candidate",
        organization_id=organization_id,
    )
    user.program_id = (
        await program_service.find_or_create(session, spec.program, organization_id)
    ).id
    await session.commit()
    await session.refresh(user, ["program_ref"])
    return user


def _items(content: Any) -> list[tuple[PrepItem, str, str | None]]:
    """(item, portal section, topic) for every video / article a candidate can see."""
    out: list[tuple[PrepItem, str, str | None]] = []
    out += [(v, "role", None) for v in content.role_videos]
    for t in content.topics:
        out += [(v, "skill", t.topic) for v in t.videos + t.news]
    for t in content.company_updates:
        out += [(n, "updates", t.topic) for n in t.news]
    return out


async def _activity(
    session: AsyncSession, jc: JobCandidate, job: Job, level: str, rng: random.Random
) -> bool:
    """Visits and events over the last days, as the portal would have recorded them."""
    visits, per_visit, videos, articles = LEVELS[level]
    if not visits:
        return False
    if (
        await session.execute(
            select(func.count()).select_from(PrepVisit).where(PrepVisit.job_candidate_id == jc.id)
        )
    ).scalar_one():
        return False
    content = await prep_service.candidate_content(session, job)
    items = _items(content)
    vids = [i for i in items if i[0].kind == "video"]
    news = [i for i in items if i[0].kind == "news"]
    if not items:
        return False
    now = datetime.now(UTC)
    first: datetime | None = None
    last: datetime | None = None
    for n in range(visits):
        start = now - timedelta(days=rng.randint(0, 9), hours=rng.randint(1, 20))
        seconds = int(per_visit * rng.uniform(0.6, 1.3))
        visit = PrepVisit(
            id=uuid.uuid4(),
            job_candidate_id=jc.id,
            started_at=start,
            last_seen_at=start + timedelta(seconds=seconds + 30),
            active_seconds=seconds,
            device=rng.choice(("phone", "phone", "desktop")),
            user_agent="demo",
        )
        session.add(visit)
        await session.flush()
        at = start

        def event(kind: str, **fields: Any) -> None:
            nonlocal at
            at = at + timedelta(seconds=rng.randint(5, 60))
            session.add(
                PrepEvent(
                    id=uuid.uuid4(),
                    visit_id=visit.id,  # noqa: B023 - used at once
                    job_candidate_id=jc.id,
                    type=kind,
                    at=at,
                    **fields,
                )
            )

        event("open")
        event("active", seconds=seconds)
        # An uneven split, as real visits are: mostly videos, some news, a glance at the rest.
        weights = {
            "role": rng.uniform(2, 5),
            "skill": rng.uniform(1, 4),
            "updates": rng.uniform(0.3, 1.5),
            "company": rng.uniform(0.1, 0.6),
        }
        total = sum(weights.values())
        for section, weight in weights.items():
            event("section", section=section, seconds=max(1, round(seconds * weight / total)))
        for item, section, topic in rng.sample(vids, min(len(vids), max(videos - n, 0))):
            watched = rng.randint(90, max(91, (item.duration_seconds or 600) - 30))
            share = dict(
                resource_id=item.id,
                item_kind="video",
                item_title=item.title,
                item_url=item.url,
                section=section,
                topic=topic,
            )
            event("video_play", **share)
            pct = min(100, round(100 * watched / (item.duration_seconds or watched)))
            event("video_watch", seconds=watched, position=watched, percent=pct, **share)
        for item, section, topic in rng.sample(news, min(len(news), max(articles - n, 0))):
            share = dict(
                resource_id=item.id,
                item_kind="news",
                item_title=item.title,
                item_url=item.url,
                section=section,
                topic=topic,
            )
            event("news_open", **share)
            event("news_return", seconds=rng.randint(40, 240), **share)
        first = start if first is None or start < first else first
        last = visit.last_seen_at if last is None or visit.last_seen_at > last else last
    invite = (
        await session.execute(select(PrepInvite).where(PrepInvite.job_candidate_id == jc.id))
    ).scalar_one_or_none()
    if invite is not None:
        invite.first_opened_at, invite.last_seen_at = first, last
    await session.commit()
    return True


async def seed(
    session: AsyncSession, storage: Storage, settings: Settings, *, corpus: Path = CORPUS
) -> DemoCandidatesSummary:
    demo = await auth_service.get_user_by_email(session, settings.demo_email)
    if demo is None:
        raise RuntimeError("Run `make demo` first: the demo account publishes the jobs")
    password = settings.demo_password.get_secret_value()
    openings = await _openings(session, storage, settings, demo, corpus)
    resumes = _manifest_resumes(corpus)

    accounts: dict[str, User] = {}
    applications = 0
    for spec in CANDIDATES:
        assert demo.organization_id is not None  # noqa: S101 - make demo puts it in one
        user = await _account(session, spec, password, demo.organization_id)
        accounts[spec.name] = user
        if spec.resume is None:
            continue
        if not await applicant_service.my_resumes(session, storage, user):
            path = resumes[spec.resume]
            await applicant_service.add_resume(
                session,
                storage,
                settings,
                user,
                PdfInput(path.name, path.read_bytes()),
                make_default=True,
            )
        for key in spec.jobs:
            await applicant_service.check_match(session, storage, settings, user, openings[key].id)
            applications += 1

    # Activity and prep approval: only for jobs whose prep has been gathered.
    activity = 0
    waiting: list[str] = []
    rng = random.Random(2027)  # noqa: S311 - demo data, the same every time
    for spec_open in OPENINGS:
        opening = openings[spec_open.key]
        job = (
            await session.execute(
                select(Job).where(Job.opening_id == opening.id, Job.owner_id == demo.id)
            )
        ).scalar_one_or_none()
        if job is None or job.status != "ready":
            waiting.append(f"{opening.title}: the job description is still being read")
            continue
        if (
            await prep_service.latest_fetch(session, job.id) is None
            or not (await prep_service.job_pack(session, settings, job)).fetched_at
        ):
            waiting.append(f"{opening.title}: prep material is still being gathered")
            continue
        if not spec_open.approve_prep:
            continue  # left for the team to approve: shows as an action
        if job.prep_approved_fetch_id is None:
            await prep_service.approve(session, job)
        for spec in CANDIDATES:
            if spec_open.key not in spec.jobs:
                continue
            app = await _application(session, job.id, accounts[spec.name].id)
            if app is not None:
                activity += await _activity(session, app, job, spec.activity, rng)
        # One reported video: something for the team to review.
        if spec_open.key == "brand":
            await _report(session, job, accounts["Leah Kaur"])
    log.info("demo_candidates_seeded", accounts=len(accounts), applications=applications)
    return DemoCandidatesSummary(
        accounts=len(accounts), applications=applications, activity_added=activity, waiting=waiting
    )


async def _application(
    session: AsyncSession, job_id: uuid.UUID, user_id: uuid.UUID
) -> JobCandidate | None:
    return (
        (
            await session.execute(
                select(JobCandidate)
                .join(Candidate, Candidate.id == JobCandidate.candidate_id)
                .where(JobCandidate.job_id == job_id, Candidate.user_id == user_id)
            )
        )
        .scalars()
        .first()
    )


async def _report(session: AsyncSession, job: Job, user: User) -> None:
    content = await prep_service.candidate_content(session, job)
    videos = [v for v, _, _ in _items(content) if v.kind == "video"]
    app = await _application(session, job.id, user.id)
    if not videos or app is None:
        return
    exists = (await session.execute(select(PrepReport).where(PrepReport.job_id == job.id))).first()
    if exists:
        return
    video = videos[-1]
    session.add(
        PrepReport(
            job_id=job.id,
            job_candidate_id=app.id,
            url=video.url,
            title=video.title,
            kind="video",
            reason="not_relevant",
        )
    )
    await session.commit()
