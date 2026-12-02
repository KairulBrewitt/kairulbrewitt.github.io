"""Phase 01b, Write: the idea queue, drafts, and the Notion mirror of both."""

from __future__ import annotations

from . import store
from .config import NotConfigured, env
from .connectors import notion
from .util import next_week_label, week_label

DRAFT_KINDS = {
    "short_form_script": "Short-form script",
    "hook_set": "Hook set",
    "linkedin_post": "LinkedIn post",
    "newsletter": "Newsletter",
    "caption_set": "Caption set",
    "x_post": "X post",
    "shot_list": "Shot list",
    "research_brief": None,  # stays local
}
DRAFT_STATUSES = ["draft", "ready", "in_review", "approved", "published", "needs_edit", "dropped"]
NOTION_STATUS = {"draft": "Draft", "ready": "Ready", "in_review": "In review", "approved": "Approved",
                 "published": "Published", "needs_edit": "Needs edit"}
IDEA_STATUSES = ["queued", "in_production", "used", "dropped"]
IDEA_SOURCES = {"trend": "Trend", "question": "Buyer question", "keyword": "Keyword", "competitor": "Competitor",
                "news": "News", "crm": "CRM", "feedback": "Feedback loop", "manual": "Manual"}


# --- ideas -----------------------------------------------------------------

def idea_add(title: str, angle: str = "", source: str = "manual", evidence=None, score: float = 0,
             week: str | None = None, parent_package_id: int | None = None) -> dict:
    if source not in IDEA_SOURCES:
        raise ValueError(f"source must be one of {', '.join(IDEA_SOURCES)}")
    # research feeds this week's production; winners feed next week's queue
    week = week or (next_week_label() if source == "feedback" else week_label())
    iid = store.insert("ideas", title=title, angle=angle, source=source, evidence=evidence, score=score,
                       week=week, parent_package_id=parent_package_id, status="queued")
    store.log("agent", "idea.add", f"idea:{iid}", title=title, source=source)
    return store.get("ideas", iid)


def ideas(status: str | None = None, week: str | None = None, limit: int = 100) -> list[dict]:
    sql, args = "SELECT * FROM ideas WHERE 1=1", []
    if status:
        sql += " AND status=?"
        args.append(status)
    if week:
        sql += " AND week=?"
        args.append(week)
    return store.rows(sql + " ORDER BY score DESC, id DESC LIMIT ?", *args, limit)


def idea_update(idea_id: int, **fields) -> dict:
    if fields.get("status") and fields["status"] not in IDEA_STATUSES:
        raise ValueError(f"status must be one of {', '.join(IDEA_STATUSES)}")
    store.update("ideas", idea_id, **{k: v for k, v in fields.items() if v is not None})
    return store.get("ideas", idea_id)


# --- drafts ----------------------------------------------------------------

def draft_add(kind: str, title: str, body: str, idea_id: int | None = None, meta=None,
              status: str = "draft", week: str | None = None) -> dict:
    if kind not in DRAFT_KINDS:
        raise ValueError(f"kind must be one of {', '.join(DRAFT_KINDS)}")
    if status not in DRAFT_STATUSES:
        raise ValueError(f"status must be one of {', '.join(DRAFT_STATUSES)}")
    did = store.insert("drafts", kind=kind, title=title, body=body, idea_id=idea_id, meta=meta or {},
                       status=status, week=week or week_label())
    if idea_id:
        store.update("ideas", idea_id, status="in_production")
    store.log("agent", "draft.add", f"draft:{did}", kind=kind, title=title)
    return store.get("drafts", did)


def drafts(kind: str | None = None, status: str | None = None, week: str | None = None, limit: int = 200) -> list[dict]:
    sql, args = "SELECT * FROM drafts WHERE 1=1", []
    for col, val in (("kind", kind), ("status", status), ("week", week)):
        if val:
            sql += f" AND {col}=?"
            args.append(val)
    return store.rows(sql + " ORDER BY id DESC LIMIT ?", *args, limit)


def draft_update(draft_id: int, *, body: str | None = None, title: str | None = None,
                 status: str | None = None, meta: dict | None = None) -> dict:
    d = store.get("drafts", draft_id)
    if not d:
        raise KeyError(f"no draft {draft_id}")
    fields = {}
    if body is not None:
        fields["body"] = body
    if title is not None:
        fields["title"] = title
    if status is not None:
        if status not in DRAFT_STATUSES:
            raise ValueError(f"status must be one of {', '.join(DRAFT_STATUSES)}")
        if status in ("approved", "published"):
            raise PermissionError("drafts become approved/published only through the approval desk")
        fields["status"] = status
    if meta:
        fields["meta"] = {**(d.get("meta") or {}), **meta}
    store.update("drafts", draft_id, **fields)
    return store.get("drafts", draft_id)


def week_summary(week: str | None = None) -> dict:
    week = week or week_label()
    counts = {k: 0 for k in ("short_form_script", "linkedin_post", "newsletter")}
    for r in store.rows("SELECT kind, COUNT(*) n FROM drafts WHERE week=? AND status IN ('ready','in_review','approved','published') "
                        "GROUP BY kind", week):
        counts[r["kind"]] = r["n"]
    return {"week": week, "counts": counts, "ready": sum(counts.values())}


# --- Notion mirror -----------------------------------------------------------

def notion_sync(scope: str = "all") -> dict:
    rep = {"step": "notion", "created": 0, "updated": 0, "skipped": [], "errors": []}
    try:
        drafts_db = env("NOTION_DRAFTS_DB")
        queue_db = env("NOTION_QUEUE_DB")
        notion._h()
        if not (drafts_db and queue_db):
            raise NotConfigured("Notion databases not set (run `python3 -m mkt notion setup --parent <page-id>`)")
    except NotConfigured as e:
        rep["skipped"].append(str(e))
        return rep
    if scope in ("all", "drafts"):
        for d in store.rows("SELECT * FROM drafts WHERE status != 'draft' AND status != 'dropped' ORDER BY id"):
            notion_type = DRAFT_KINDS.get(d["kind"])
            if not notion_type:
                continue
            status = notion.select(NOTION_STATUS.get(d["status"], "Draft"))
            try:
                if d["notion_page_id"]:
                    notion.update_page(d["notion_page_id"], {"Status": status})
                    rep["updated"] += 1
                else:
                    page = notion.create_page(drafts_db, {
                        "Name": notion.title(d["title"] or f"Draft {d['id']}"), "Type": notion.select(notion_type),
                        "Status": status, "Week": notion.rich(d["week"]), "mkt ID": notion.number(d["id"])}, d["body"])
                    store.update("drafts", d["id"], notion_page_id=page["id"])
                    rep["created"] += 1
            except Exception as e:
                rep["errors"].append(f"draft {d['id']}: {e}")
    if scope in ("all", "queue"):
        for i in store.rows("SELECT * FROM ideas WHERE status IN ('queued','in_production','used') ORDER BY id"):
            status = notion.select({"queued": "Queued", "in_production": "In production", "used": "Used"}[i["status"]])
            try:
                if i["notion_page_id"]:
                    notion.update_page(i["notion_page_id"], {"Status": status, "Score": notion.number(i["score"])})
                    rep["updated"] += 1
                else:
                    evidence = i.get("evidence")
                    body = evidence if isinstance(evidence, str) else "\n".join(f"- {e}" for e in (evidence or []))
                    page = notion.create_page(queue_db, {
                        "Name": notion.title(i["title"]), "Angle": notion.rich(i["angle"] or ""),
                        "Source": notion.select(IDEA_SOURCES.get(i["source"], "Manual")),
                        "Score": notion.number(i["score"]), "Week": notion.rich(i["week"] or ""),
                        "Status": status, "mkt ID": notion.number(i["id"])}, body)
                    store.update("ideas", i["id"], notion_page_id=page["id"])
                    rep["created"] += 1
            except Exception as e:
                rep["errors"].append(f"idea {i['id']}: {e}")
    return rep


def notion_setup(parent_page_id: str) -> dict:
    drafts_db = notion.create_database(parent_page_id, "Content Drafts", notion.DRAFTS_SCHEMA)
    queue_db = notion.create_database(parent_page_id, "Content Queue", notion.QUEUE_SCHEMA)
    return {"NOTION_DRAFTS_DB": drafts_db, "NOTION_QUEUE_DB": queue_db}
