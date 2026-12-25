"""Saved resume screening results, and screening the resumes that have none yet.

Opening the page only reads the database. The AI is called only when HR
clicks a button, and then only for a resume with no saved result for the
current job description and model (or for every resume on a full re-run).
"""

from dataclasses import dataclass, field
from sqlite3 import Connection

from app import config, db, llm, screening
from app.documents import DocumentError
from app.screening import Requirement, RequirementResult
from app.services import screening_files
from app.services.screening_files import ScreeningFile


@dataclass(frozen=True)
class ResumeColumn:
    """One resume's column on the page: its state, and its checked results by requirement id."""

    name: str
    state: str                       # "done", "failed", "not_screened" or "unreadable"
    message: str | None = None       # why it failed or could not be read
    results: dict[str, RequirementResult] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)   # lines that look like instructions to an AI


@dataclass(frozen=True)
class Overview:
    """Everything the page shows, read without calling the AI."""

    job_name: str | None
    job_problem: str | None
    requirements: list[Requirement]
    columns: list[ResumeColumn]

    @property
    def waiting(self) -> int:
        """How many resumes the next "Screen resumes" click would send to the AI."""
        return sum(column.state in ("not_screened", "failed") for column in self.columns)


def current_model() -> str:
    """The model in use, which is part of every saved result's key. No key means AI is off."""
    settings = config.llm_settings()
    if settings is None:
        raise llm.LLMDisabled(llm.DISABLED_MESSAGE)
    return settings.model


def saved_requirements(job_hash: str, model: str) -> list[Requirement]:
    """The requirement list saved for this job description and model, in order (empty if none)."""
    rows = db.fetch_all(
        "SELECT position, text FROM screening_requirements WHERE job_hash = ? AND model = ? ORDER BY position",
        (job_hash, model))
    return [Requirement(screening.requirement_id(row["position"]), row["text"]) for row in rows]


def save_requirements(job_hash: str, model: str, requirements: list[Requirement]) -> list[Requirement]:
    """Save a requirement list unless another request saved one first; return the list that is saved.

    Checking and inserting in one transaction means two clicks at the same
    moment cannot mix two different lists.
    """
    with db.transaction() as connection:
        exists = connection.execute(
            "SELECT 1 FROM screening_requirements WHERE job_hash = ? AND model = ?", (job_hash, model)).fetchone()
        if not exists:
            connection.executemany(
                "INSERT INTO screening_requirements (job_hash, model, position, text) VALUES (?, ?, ?, ?)",
                [(job_hash, model, position, requirement.text)
                 for position, requirement in enumerate(requirements, start=1)])
    return saved_requirements(job_hash, model)


def requirements_for(job: ScreeningFile, model: str) -> list[Requirement]:
    """The saved list for this job description and model; asked of the AI and saved the first time."""
    saved = saved_requirements(job.content_hash, model)
    if saved:
        return saved
    return save_requirements(job.content_hash, model, screening.extract_requirements(job.text))


def replace_run(connection: Connection, job_hash: str, model: str, resume_hash: str,
                error: str | None) -> None:
    """Remove any earlier outcome for this resume (its results go with it) and record the new one."""
    key = (job_hash, model, resume_hash)
    connection.execute("DELETE FROM screening_runs WHERE job_hash = ? AND model = ? AND resume_hash = ?", key)
    connection.execute(
        "INSERT INTO screening_runs (job_hash, model, resume_hash, status, error) VALUES (?, ?, ?, ?, ?)",
        (*key, "failed" if error else "done", error))


def save_results(job_hash: str, model: str, resume_hash: str, results: list[RequirementResult]) -> None:
    """Save one resume's checked results. They are in requirement order, so position is the list index + 1."""
    with db.transaction() as connection:
        replace_run(connection, job_hash, model, resume_hash, None)
        connection.executemany(
            "INSERT INTO screening_results (job_hash, model, resume_hash, position, verdict, quote, note)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(job_hash, model, resume_hash, position, result.verdict, result.quote, result.note)
             for position, result in enumerate(results, start=1)])


def save_failure(job_hash: str, model: str, resume_hash: str, error: str) -> None:
    """Record that one resume failed, so the page can say which one and why."""
    with db.transaction() as connection:
        replace_run(connection, job_hash, model, resume_hash, error)


def clear(job_hash: str, model: str) -> None:
    """Forget everything saved for this job description and model, for a full re-run."""
    with db.transaction() as connection:
        connection.execute("DELETE FROM screening_runs WHERE job_hash = ? AND model = ?", (job_hash, model))
        connection.execute("DELETE FROM screening_requirements WHERE job_hash = ? AND model = ?",
                           (job_hash, model))


def saved_runs(job_hash: str, model: str) -> dict[str, str | None]:
    """Every saved outcome for this job and model: resume fingerprint -> None if done, else the error."""
    rows = db.fetch_all("SELECT resume_hash, error FROM screening_runs WHERE job_hash = ? AND model = ?",
                        (job_hash, model))
    return {row["resume_hash"]: row["error"] for row in rows}


def saved_results(job_hash: str, model: str, resume_hash: str) -> dict[str, RequirementResult]:
    """One resume's saved results, keyed by requirement id."""
    rows = db.fetch_all(
        "SELECT position, verdict, quote, note FROM screening_results"
        " WHERE job_hash = ? AND model = ? AND resume_hash = ? ORDER BY position",
        (job_hash, model, resume_hash))
    results = [RequirementResult(screening.requirement_id(row["position"]), row["verdict"], row["quote"], row["note"])
               for row in rows]
    return {result.requirement_id: result for result in results}


def screen_one(job_hash: str, model: str, requirements: list[Requirement], resume: ScreeningFile) -> bool:
    """Screen one resume and save the outcome, success or failure; tell whether it worked.

    A failure is saved instead of raised, so one bad resume never stops the
    others or loses their results.
    """
    try:
        results = screening.judge_resume(requirements, resume.text)
    except llm.LLMError as error:
        save_failure(job_hash, model, resume.content_hash, str(error))
        return False
    save_results(job_hash, model, resume.content_hash, results)
    return True


def run(rerun_all: bool = False) -> list[str]:
    """Screen every readable resume without a saved result; return the names of those that failed.

    rerun_all first forgets the saved requirements and results for the current
    job description and model, so everything is asked again.
    """
    model = current_model()
    job = screening_files.load_job()
    if rerun_all:
        clear(job.content_hash, model)
    requirements = requirements_for(job, model)
    done = {resume_hash for resume_hash, error in saved_runs(job.content_hash, model).items() if error is None}
    failed = []
    for resume in screening_files.load_resumes():
        if resume.problem or resume.content_hash in done:
            continue
        if not screen_one(job.content_hash, model, requirements, resume):
            failed.append(resume.name)
    return failed


def column_for(resume: ScreeningFile, key: tuple[str, str] | None,
               runs: dict[str, str | None]) -> ResumeColumn:
    """Describe one resume's column from what is saved; key is (job fingerprint, model), or None if AI is off.

    The warning about instruction-like lines is plain Python, so it is shown
    even before screening and without an API key.
    """
    warnings = screening.instruction_lines(resume.text)
    if resume.problem:
        return ResumeColumn(resume.name, "unreadable", resume.problem, warnings=warnings)
    if key is None or resume.content_hash not in runs:
        return ResumeColumn(resume.name, "not_screened", warnings=warnings)
    error = runs[resume.content_hash]
    if error is not None:
        return ResumeColumn(resume.name, "failed", error, warnings=warnings)
    return ResumeColumn(resume.name, "done", results=saved_results(*key, resume.content_hash), warnings=warnings)


def overview() -> Overview:
    """Build the page from files and saved rows only. Never calls the AI."""
    resumes = screening_files.load_resumes()
    try:
        job = screening_files.load_job()
    except DocumentError as error:
        return Overview(None, str(error), [], [column_for(resume, None, {}) for resume in resumes])
    settings = config.llm_settings()
    if settings is None:
        return Overview(job.name, None, [], [column_for(resume, None, {}) for resume in resumes])
    key = (job.content_hash, settings.model)
    runs = saved_runs(*key)
    return Overview(job.name, None, saved_requirements(*key), [column_for(resume, key, runs) for resume in resumes])
