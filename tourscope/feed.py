"""All data here is invented. No web scraping and no connections to booking systems."""

from dataclasses import dataclass
from typing import Literal

# One itinerary may have several departure dates. The feed is sorted by departure,
# which is why the same ID can appear several times, including across pages.
TOURS = {
    "K1": "Canal walk",
    "K2": "Night market",
    "K3": "Tea terraces",
    "K4": "Harbor tram",
    "K5": "Island ferry",
    "K6": "Lantern trail",
    "K7": "Salt gardens",
    "K8": "Forest railway",
}
WATCH = ("K1", "K2", "K3", "K4")
CURRENT = "MORNING"


@dataclass(frozen=True)
class Page:
    rows: tuple[str, ...]
    more: bool
    snapshot: str = CURRENT
    failure: str | None = None


@dataclass(frozen=True)
class Feed:
    key: str
    title: str
    pages: tuple[Page, ...]
    watched: tuple[str, ...] = WATCH
    failed: tuple[str, ...] = ()

    def receipt(self):
        return {
            "tracked": list(self.watched),
            "updated": [i for i in self.watched if i not in self.failed],
            "failed": list(self.failed),
            "snapshot": CURRENT,
        }

    def page(self, number: int):
        if not 1 <= number <= len(self.pages):
            raise ValueError("Invalid page number")
        p = self.pages[number - 1]
        return dict(
            number=number,
            rows=list(p.rows),
            snapshot=p.snapshot,
            more=p.more,
            failure=p.failure,
        )


def sheet(s, more=False, version=CURRENT):
    return Page(tuple("K" + c for c in s), more, version)


def timeout():
    return Page((), False, CURRENT, "simulated_timeout")


# Do not store evaluation labels in tool data. Outcomes are independently specified
# in the test and benchmark modules. The model never sees the case key or title.
SCENES = {
    s.key: s
    for s in [
        Feed("match", "All accounted for", (sheet("123", True), sheet("4"))),
        Feed("swap", "One-for-one swap", (sheet("123", True), sheet("5"))),
        Feed("extra", "Two additions", (sheet("1234", True), sheet("556"))),
        Feed("repeat", "Eight departures", (sheet("1123", True), sheet("2344"))),
        Feed("timeout", "Last page unavailable", (sheet("123", True), timeout())),
        Feed("witness", "One sighting is enough", (sheet("1255", True), timeout())),
        Feed("old", "Yesterday's list", (sheet("1235", False, "EVENING_MINUS_1"),)),
        Feed(
            "partial",
            "One update failed",
            (sheet("123", True), sheet("4")),
            failed=("K2",),
        ),
        Feed("retired", "An offer disappeared", (sheet("312"),)),
        Feed(
            "mixed",
            "Snapshot changed mid-read",
            (sheet("123", True), sheet("45", False, "EVENING_MINUS_1")),
        ),
        Feed("replaced", "Two new tours, same total", (sheet("42", True), sheet("78"))),
        Feed("unseen", "One hidden among repeats", (sheet("113", True), sheet("662"))),
        Feed(
            "edge", "Missing code at the boundary", (sheet("1235", True), sheet("554"))
        ),
        Feed("silent", "No response", (timeout(),)),
        Feed("less", "Smaller supplier, new tour", (sheet("27"),)),
        Feed("empty", "Explicit empty catalog", (sheet(""),)),
    ]
}


@dataclass(frozen=True)
class Evidence:
    ids: tuple[str, ...]
    complete: bool
    rows: int
    pages: int
    reason: str


def scan(get_page, receipt: dict, max_pages=8):
    """Freeze a single snapshot. A newer page cannot complete an older scan."""
    if max_pages < 1:
        raise ValueError("Read budget must be positive.")
    ids = set()
    rows = 0
    for n in range(1, max_pages + 1):
        p = get_page(n)
        if p["failure"]:
            return Evidence(tuple(sorted(ids)), False, rows, n, p["failure"])
        if p["snapshot"] != receipt["snapshot"]:
            return Evidence(tuple(sorted(ids)), False, rows, n, "snapshot_mismatch")
        for item in p["rows"]:
            if not isinstance(item, str) or not item.strip() or item.strip() != item:
                return Evidence(tuple(sorted(ids)), False, rows, n, "invalid_id")
            ids.add(item)
            rows += 1
        if not p["more"]:
            return Evidence(tuple(sorted(ids)), True, rows, n, "end_of_feed")
    return Evidence(tuple(sorted(ids)), False, rows, max_pages, "budget")


def receipt_result(r):
    return {
        "status": "FAILED" if r["failed"] else "UPDATED",
        "missing": [],
        "quantity": "na",
        "detail": f"{len(r['updated'])}/{len(r['tracked'])} watched tours refreshed.",
    }


def compare(
    policy: Literal["counts", "ids", "proof"],
    *,
    unique,
    tracked_count,
    complete,
    reason,
    supplier_ids=None,
    tracked_ids=None,
):
    """Only accept the evidence shown on the corresponding tool span."""
    if policy == "counts" and (supplier_ids is not None or tracked_ids is not None):
        raise ValueError("The totals-only tool takes no IDs.")
    if policy == "counts":
        # Our original shortcut checks the cardinalities of distinct IDs.
        # It can only certify a lower bound on additions, never full coverage.
        delta = unique - tracked_count
        if not complete:
            return dict(
                status="UNKNOWN",
                missing=[],
                quantity="unknown",
                detail="The catalog scan did not finish.",
            )
        if delta > 0:
            return dict(
                status="GAP",
                missing=[],
                quantity="minimum",
                detail=f"At least {delta} more tours than watched.",
            )
        return dict(
            status="COVERED",
            missing=[],
            quantity="none",
            detail="The supplier total fits the watchlist.",
        )
    if policy not in ("ids", "proof"):
        raise ValueError("Unknown policy")
    known = set(tracked_ids)
    have = set(supplier_ids)
    if unique != len(have) or tracked_count != len(known):
        raise ValueError("Invalid inventory evidence.")
    if policy == "proof" and (
        not isinstance(complete, bool) or complete != (reason == "end_of_feed")
    ):
        raise ValueError("Contradictory scan evidence.")
    gap = sorted(have - known)
    if gap:
        exact = complete or policy == "ids"
        return dict(
            status="GAP",
            missing=gap,
            quantity="exact" if exact else "minimum",
            detail=("Exactly " if exact else "At least ")
            + str(len(gap))
            + " unwatched: "
            + ", ".join(gap)
            + ".",
        )
    if policy == "proof" and not complete:
        return dict(
            status="UNKNOWN",
            missing=[],
            quantity="unknown",
            detail="No gap seen yet. The current scan is incomplete.",
        )
    return dict(
        status="COVERED",
        missing=[],
        quantity="none",
        detail="All observed supplier tours are tracked.",
    )
