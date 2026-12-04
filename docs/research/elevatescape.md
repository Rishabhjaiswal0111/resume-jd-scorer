# Elevatescape — competitor teardown

> Researched 30 Nov 2026 by logging into the student portal (`my.elevatescape.com`) with a Welingkar (WeSchool) student account, plus the public site `elevatescape.com`.
> Browsing was read-only: no tests started, no forms submitted, no profile changes.
> All counts below come from the portal's own data calls on that date, not from their marketing.
> Screenshots: [elevatescape/](elevatescape/).

---

## 1. What the company is

Elevatescape (portal branded **"Career Toolkit"**) is a **pre-placement career-readiness content library for MBA/PGDM students in India**. It is a career-resources initiative of an unnamed "renowned Educational Group in India". The account we used belongs to Welingkar Institute (WeSchool) Mumbai, and several files are hosted on `courses.welingkaronline.org`, so Welingkar is the parent or anchor client.

Their promise: *"help you ace your interview, enhance your industry knowledge & learn essential skills that are not developed in colleges."*

| Item | Detail |
|---|---|
| Main users | Students preparing for campus placements (MBA programs such as E-Biz; programme and campus are stored on the account) |
| Who pays | **Institutions** (bulk "institutional membership", price on enquiry) and **individuals** (₹300/month, billed yearly ≈ ₹3,600/yr) |
| Other audiences on the marketing site | Recruiters ("get candidates screened"), young professionals (mentoring), industry partners. None of these have product surfaces in the portal. |
| Core idea | Pick a **sector** → get everything about that sector (intro, articles, news, companies, expert videos, quizzes) in one place |
| Public claims | 50 sectors, 25,000 active users, 1,200 company database, 75 contributing professionals, "400+ CEO interviews", "Largest Skill Enhancement Hub in India" |
| Tech | ASP.NET WebForms + AngularJS 1.x (2016-era), SQL Server stored procedures, videos on Linode object storage, PDFs on several domains. Android app (APK download + Play Store). |

### Model in one line
**A curated, sector-indexed content library + a generic aptitude test + a mobile mock-interview app with human assessment, sold to colleges per student.** Almost nothing is personalised; nothing reads the student's resume or a real job description.

---

## 2. Information architecture

```
Login
 └─ Landing: two doors
     ├─ Sector-wise Information ─► pick 1 of 49 sectors (grid or dropdown)
     │                              └─ Sector home ─► 11 modules (tabs)
     └─ Company-wise Information ─► type-ahead search over 1,842 companies
                                    └─ Company → its sector → the same 11 modules
```

Company-wise is **only a shortcut into the company's sector**. Apart from the Company Info tab, every module shows sector-level content, not company content.

The 11 modules on every sector:

| # | Module (page) | What it really is |
|---|---|---|
| 1 | Sectoral Introduction | 1 industry report PDF + 1 YouTube video + 2–4 in-house videos + 5 "quiz" PDFs (one per function) |
| 2 | Domain Dose | Curated in-house articles (PDF + image), ~weekly per sector |
| 3 | Interview Skills | General interview Q&A videos, case-interview videos, interview-tips PDFs |
| 4 | Career Coaches | Video interviews of industry leaders |
| 5 | Alumni Ambassador | Alumni videos ("WeShare", "WeChat" panels) |
| 6 | Recruiters Speak | Video interviews with recruiters / HR heads |
| 7 | Life Skills (Soft Skills) | Soft-skills videos with a PDF each, 7 categories |
| 8 | Newsfeed | Daily headlines per sector linking out to news sites |
| 9 | Company Info | Per-company overview PDF + MCQ PDF |
| 10 | Knowledge Hub | General career-skills videos/PDFs + an old "Emerging Tech" lecture series |
| 11 | Competency Test | Aptitude tests on a separate app (`aptitude.elevatescape.com`) |

Global elements: Help Desk (external ticket form), profile-completion meter (e.g. "75%"), Account Settings, "Click here to Contribute" (upload form for experts/alumni), Android app download.

---

## 3. Each feature in detail and how it works

### 3.1 Sector catalogue
- **49 sectors** (they claim 50), from Agri Business to Tyres. 2025–26 additions include AI & Data Science, Cybersecurity, EVs, Quick Commerce, Fintech, Green Energy, EdTech and Healthtech.
- Each sector has a code. All module data is fetched with `{sectorCode}`, so a sector is the main key of the whole product.
- The newer sectors are thin: **9 sectors have zero company packs**, including every new-age sector (AI, EVs, Quick Commerce, Cybersecurity, Green Energy, D2C, Healthtech, AgriTech, Sugar).

### 3.2 Sectoral Introduction
- **Reference literature**: one long industry PDF per sector. Banking's is "Banking Industry – 2024", hosted on Welingkar's course server.
- **Reference video**: one embedded YouTube video (Banking: "History of Banking in India").
- **Custom videos**: in-house lecture videos, 2–4 per sector (multi-part, mp4 on Linode).
- **Sectoral quiz**: 5 PDFs, one per function: Marketing, Finance, HR, Operations, Analytics. Despite the name these are **not quizzes**. They are lists of interview questions with a "Suggested Answer" for each (e.g. "What ratios would you analyse to evaluate a bank's financial health?" → CAR, NIM, ROA/ROE, LDR). Last updated Sep 2024.
- **Takeaway:** "sector × function" is a useful grid (Banking × Finance, FMCG × Marketing …). They deliver it as static PDFs.

### 3.3 Domain Dose
- In-house articles, each a 2–3 page PDF with a cover image and SEO-style keywords. Banking has about one a week (24 Nov, 19 Nov, 11 Nov …). The list API returns the latest 100 per sector.
- Content is generic explainer journalism ("How the RBI's 2026 repo-rate hike affects borrowers", "Cloud banking in India 2026").
- Older sectors get 100; new sectors have 32–53.

### 3.4 Newsfeed
- Daily headlines per sector from Business Standard, Economic Times etc. Each is a headline, source and date, linking to the original article. 50 per sector, paginated 10 at a time.
- No summary, no "why this matters for your interview", no company tagging.

### 3.5 Company Info (company packs)
- **1,842 companies** in the search list. Only **1,166 have a pack.** A pack is two PDFs:
  1. **Overview PDF**: "Company Overview and SWOT Analysis (2025)". It has About, Key facts & figures (CEO, HQ, branches, employees, market cap, advances, deposits, profit, CAR), Products & services by segment, and a SWOT against named competitors (e.g. HDFC vs ICICI, SBI, Axis).
  2. **MCQ PDF**: about 25 multiple-choice questions in sections (General info, Financial performance, Core business …). **The correct answer is printed right under each question.**
- Quality issue seen with our own eyes: HDFC's overview says FY25 net profit **₹67,347 cr**, while its MCQ marks **₹70,792 cr** as the correct answer. The packs are not cross-checked and carry no sources.
- Packs are dated mid-2025 (filenames `…2807 2025…`), so they are a yearly refresh at best.
- Pack count by sector is lopsided: Financial Services 136, FMCG 103, Operations 100, Consulting 82, Media 82, IT 68, Retail 65, Banking 52 … Steel 1, Shipping 1.

### 3.6 Interview Skills
- **Interview questions (custom videos)**: 60 short videos, each a single common question ("What steps do you follow when making an important decision?", "Is AI a threat to jobs?"), with a model-answer PDF.
- **Interview-tips articles**: 7 PDFs ("15 Great Interview Questions & Answers" …).
- **Case-interview videos**: 12 (business case, market sizing, …) by one presenter.
- **YouTube interview videos**: 15 embedded ("Good example of interview no. 2").
- The "Articles on case interview" call **fails** with a database error ("Could not find stored procedure"), so that tab is broken.
- The same content appears for every sector. It is not sector-specific.

### 3.7 Career Coaches / Alumni Ambassador / Recruiters Speak (video libraries)
- Long-form recorded interviews (15–40 min, multi-part) with industry leaders, alumni panels and recruiters / HR heads, all with name, title and company.
- Counts: Career Coaches "WeShare" library 353 videos; Alumni 70; leader videos 6 for Banking. Many are from **2017–2019**. Recruiters Speak has 2026 uploads.
- This is their **only asset that is hard to copy**: a network of real people on camera. It is also the oldest and least searchable content (no transcripts, no topics, no search).

### 3.8 Life Skills / Knowledge Hub
- Life Skills: 61 featured videos with PDFs (ownership mindset, burnout, workplace email/WhatsApp etiquette, managing up, data storytelling, design thinking …), 7 categories, plus 11 YouTube videos.
- Knowledge Hub: 26+ career topics (LinkedIn profile, resume for the future, campus placements, POSH, startup vs corporate, AI as a co-worker …) as video + PDF. There is also an old WeSchool "Emerging Technologies for Business Leaders" lecture series (35 slide decks on AI, IoT, RPA, AR/VR, blockchain, wearables).

### 3.9 Competency Test (aptitude)
- Separate app at `aptitude.elevatescape.com`, shown in a frame.
- **5 practice test sets**. The scorecard shows Verbal Ability, Logical Reasoning, Quantitative Ability, Negative Marks and Total, plus an "Exam Graph" of scores over time.
- An institution-controlled **Exam** mode and an **Exam Report**. Faculty accounts see "View Student Result", so colleges can run a graded exam and see results.
- Generic CAT-style aptitude. Not tied to sector, role or company.

### 3.10 Mobile Interview App (Android)
From the in-portal description:
> The app displays random interview questions. Answers are video-recorded on the phone camera. When all answers are recorded the app uploads them. **An expert assesses the answers and generates an Assessment Report**, shown in the app and sent by email.

So mock interviews are **graded by humans, asynchronously**. That is slow, costly per student and hard to scale.

### 3.11 Profile / Account Settings
- A LinkedIn-style profile: job categories, work time, preferred locations, commute distance, work eligibility, phone, headline, personal statement, **introductory video upload**, work experience (company, title, dates, current, volunteer, description), password change.
- A completion meter nudges students to fill it in.
- Nothing visible uses this profile: it does not drive recommendations, and there is no resume parsing or matching.

### 3.12 Contribute, Help Desk, analytics
- "Click here to Contribute" opens an upload form on their admin site, so experts and alumni can submit content.
- Help Desk opens an external ticket form with the student's details pre-filled.
- Every page sends a session-tracking ping (`LoginSessionTracking`) and Google Analytics. They log time-on-platform, probably for institution usage reports.
- A single-session token: logging in elsewhere logs you out (the token is compared on every navigation).

---

## 4. How it works under the hood (useful lessons)

| Observation | Meaning for us |
|---|---|
| Everything is a static file (PDF / mp4) attached to a sector or company row | Content is manual and hard to keep fresh. The value is in curation and coverage, not intelligence. |
| Sector code is the only personalisation key | They cannot answer "what should *I* prepare for *this* job". |
| Quizzes are PDFs with answers printed inline | No test-taking, no scoring, no progress, no weak-area detection. |
| Mock interview = human expert review | Slow turnaround and cost per review. AI scoring is a clear opening. |
| Content dates: videos 2017–2026, packs 2025, quizzes 2024 | Freshness is uneven, and nothing shows "last updated". |
| Broken tab (case articles), raw server stack traces returned to the browser, session state in browser storage, files on public URLs, student phone/email in a help-desk URL | Weak engineering. We should **not** copy these patterns; our ADRs on content safety and PII already go further. |
| Faculty/exam roles exist only inside the aptitude test | Institution-side analytics are thin; they sell to colleges anyway. |

---

## 5. Side-by-side with our system (as of Nov 2026)

| Capability | Elevatescape | Us (jd-scorer) |
|---|---|---|
| Resume ↔ JD fit score with evidence | ✗ | ✓ (core) |
| Real job openings from careers sites | ✗ | ✓ (76 companies, publish to Jobs) |
| Company profile for prep | ✓ PDF, yearly, unsourced, 1,166 cos | ✓ "About the company" per job (profile, finances, key results), sourced |
| Company/sector news | ✓ headlines per sector | ✓ news per job with checks |
| Video learning | ✓ large own library (experts, alumni, recruiters) | ✓ curated YouTube per job with content rules |
| Sector browsing | ✓ 49 sectors × 11 modules | ✗ (we are job-first) |
| Function-wise question banks with model answers | ✓ PDFs (5 functions × sector) | partial |
| Company MCQs | ✓ PDF, answers visible | ✗ |
| Aptitude test with scoring + history | ✓ 5 sets, V/L/Q, negative marks | ✗ |
| Mock interview | ✓ app, human-graded | ✗ |
| Soft skills / career skills library | ✓ ~90 videos+PDFs | ✗ |
| Candidate profile | ✓ manual form + intro video | ✓ accounts + per-job resumes |
| Institution / recruiter analytics | thin (exam results, usage) | ✓ team analytics, engagement drill-down |
| Roles | student, faculty | admin, recruiter, candidate |

**Their strength:** breadth of curated content and a sector-first browsing habit that colleges understand.
**Our strength:** everything is tied to a specific job and a specific candidate, and it is measured.

---

## 6. What we can add to make our product more valuable

Ordered by value ÷ effort. Each item says what it builds on.

### Tier 1: high value, builds directly on what we have
1. **Gap-driven prep plan** *(scoring + prep packs)*. After a resume is scored against a JD, turn each failed or partial criterion into a short prep list: what to read, what to practise, which questions to expect. Elevatescape cannot do this at all. It is our biggest edge.
2. **Interactive company quiz, auto-built from our company profile** *(About-the-company data)*. Generate 10–15 MCQs per company from the sourced profile, take them in the app, score them in code, show the correct answer **after** answering, and cite the source line for each answer. Never write a question whose answer is not in the profile, which avoids the HDFC-style contradiction.
3. **Role × company interview question bank with model answers** *(JD rubric)*. Questions come from the JD's own criteria plus the function (Finance / Marketing / HR / Ops / Analytics). Their "sectoral quiz" PDFs show students want this. We can make it job-specific.
4. **AI mock interview (text first, then video)**. Ask questions from item 3, record the answer, and grade it with our "LLM grades criteria, code scores" engine (structure, relevance to the JD, evidence/STAR, communication), with a report the same day. This replaces their slow human review. Keep a human-review option for colleges that want it.
5. **News that explains itself** *(prep news)*. For each headline, add one line on why it matters for this company and role, plus one likely interview question. Their newsfeed is bare headlines.

### Tier 2: institution (TPO / placement cell) features that sell to colleges
6. **Readiness score per candidate per job**. Combine fit score, prep completion, quiz scores and mock-interview score into one number. The placement cell sees who is ready for which drive.
7. **Cohort dashboard for colleges** *(team analytics)*. Batch-level readiness, weak skills across the batch, engagement, and who has not started. They sell institutional plans with very little of this.
8. **Placement drive mode**. A college publishes a company drive (one of our Openings). Every eligible student gets the prep pack, the quiz and the mock interview for that drive, with a deadline and a progress view.
9. **Aptitude tests** *(new)*. Practice sets with Verbal / Logical / Quant sections, negative marking and history. Generic but expected; colleges use it for shortlisting. Lower priority because it is commodity content.

### Tier 3: content breadth (match their library where it matters)
10. **Sector view on top of our jobs**. Group openings, companies, news and videos by sector, so students can browse the way they are used to ("show me FMCG").
11. **Soft-skills and career-skills micro-lessons**: resume, LinkedIn, workplace email, managing up, POSH basics. Make them short and quizzable, and only suggest them when the gap analysis points there.
12. **Expert / alumni video library with transcripts and search**. Their best asset is real people on video, but it is unsearchable. If we partner for such content, transcribe it, tag it by company/role/skill, and link a clip to the JD criterion it helps with. Use the existing contribute-and-approve rules (ADR-0010) for uploads.

### Tier 4: product hygiene where we already beat them (keep it that way)
- Show **"last updated" and the source** on every fact, profile and quiz answer. They show neither.
- Add a **freshness job** that flags packs older than N months (we already re-check YouTube data within 30 days).
- **No answer keys before the attempt, no raw errors to users, no PII in URLs.** Our ADRs already cover most of this.
- Track **time and completion per prep item**. They track logins; we can show learning outcomes.

### Positioning
> **Elevatescape tells a student about an industry. We prepare a specific student for a specific job, then show the college whether it worked.**

---

## 7. Raw numbers (30 Nov 2026, from their data calls)

| Metric | Value |
|---|---|
| Sectors | 49 |
| Companies in search | 1,842 |
| Companies with overview + MCQ pack | 1,166 (in 54 sector codes incl. legacy) |
| Sectors with no company pack | 9 |
| Domain Dose articles per sector | up to 100 returned (older sectors full; new ones 32–53) |
| Newsfeed headlines per sector | up to 50 |
| Interview-question videos | 60 (+15 YouTube, 12 case, 7 article PDFs) |
| Life-skills featured videos | 61 (+11 YouTube, 7 categories) |
| Career Coaches video library | 353 |
| Alumni videos | 70 |
| Sectoral quiz PDFs | 5 per sector (Mkt, Fin, HR, Ops, Analytics) |
| Aptitude practice sets | 5 |
| Individual price | ₹300/month, billed yearly |
