"""Adapter and matching rules for approved local official-result captures."""

from dataclasses import dataclass
from hashlib import sha256
import json
from urllib.parse import urlsplit

from next_event_receipt import event_fields, validate_event
from observations import KEY, stamp, verify_url


# Entries are (local path, observed_at, SHA-256, per-game issuer registry).
# Each source's authority and organizational independence require separate review.
APPROVED_OFFICIAL = ()
FIELDS = {"game", "home", "away", "neutral", "tipoff", "division", "source", "status", "recorded_at"}
OPTIONAL = {"id", "url", "completed_at", "actual_tip_utc"}


@dataclass(frozen=True)
class OfficialCapture:
    observed_at: str
    sha256: str
    registry: dict
    rows: list

    def evidence(self):
        return {"observed_at": self.observed_at, "sha256": self.sha256,
                "registry": self.registry, "rows": self.rows}


POLICY_VERSION = "single-official-source-v1"
POLICY_FIELDS = {"version", "source", "organization", "url"}


def official_policy(source, organization, url):
    """Explicit opt-in declaration policy: exactly one pre-registered official issuer."""
    policy = {"version": POLICY_VERSION, "source": source, "organization": organization, "url": url}
    check_policy(policy)
    return policy


def check_policy(policy):
    if (not isinstance(policy, dict) or set(policy) != POLICY_FIELDS
            or policy["version"] != POLICY_VERSION or not isinstance(policy["source"], str)
            or not KEY.fullmatch(policy["source"])
            or not isinstance(policy["organization"], str) or not policy["organization"].strip()
            or not isinstance(policy["url"], str)):
        raise ValueError("invalid official-source policy")
    verify_url(policy["url"])


def registered_sources(sources, policy=None):
    if policy is not None:
        check_policy(policy)
        if sources != {policy["source"]: {"organization": policy["organization"], "url": policy["url"]}}:
            raise ValueError("official source is not the pre-registered authority")
        return
    if len(sources) < 2:
        raise ValueError("two or more registered official issuers required")
    organizations, hosts = set(), set()
    for key, source in sources.items():
        if not KEY.fullmatch(key) or set(source) != {"organization", "url"}:
            raise ValueError("invalid official-source registration")
        verify_url(source["url"])
        host = urlsplit(source["url"]).hostname
        org = source["organization"].strip().casefold()
        if not org or org in organizations or any(
            host == other or host.endswith("." + other) or other.endswith("." + host)
            for other in hosts
        ):
            raise ValueError("official-source independence requires distinct organizations and hosts")
        organizations.add(org)
        hosts.add(host)


def normalize(row, registry, observed_at, policy=None):
    """Accept tagged collector-shaped receipts and optional supported timing fields."""
    status = row["status"]
    required = FIELDS | ({"home_points", "away_points"} if status == "final" else set())
    if not required <= set(row) <= required | OPTIONAL or row["division"] != "NCAA-D1":
        raise ValueError("invalid official evidence fields")
    if status not in {"scheduled", "cancelled", "postponed", "final"}:
        raise ValueError("invalid official status")
    sources = registry[row["game"]]
    registered_sources(sources) if policy is None else registered_sources(sources, policy)
    source = sources[row["source"]]
    url = row.get("url", source["url"])
    verify_url(url)
    if urlsplit(url).netloc.lower() != urlsplit(source["url"]).netloc.lower():
        raise ValueError("official host mismatch")
    event = {key: row[key] for key in ("game", "home", "away", "neutral")}
    event["scheduled_tip_utc"] = row["tipoff"]
    if row["tipoff"] is None and status != "final":
        validate_event(event | {"scheduled_tip_utc": observed_at})
    else:
        validate_event(event)
    if stamp(row["recorded_at"]) > stamp(observed_at):
        raise ValueError("official row observed after its capture")
    timing = {key: row.get(key) for key in ("actual_tip_utc", "completed_at")}
    for value in timing.values():
        if value is not None:
            stamp(value)
    if status != "final" and any(value is not None for value in timing.values()):
        raise ValueError("non-final carries final timing")
    scores = {}
    if status == "final":
        home, away = row["home_points"], row["away_points"]
        if home == away or any(type(i) is not int or not 0 <= i <= 999 for i in (home, away)):
            raise ValueError("invalid official final score")
        scores = {"home_points": home, "away_points": away}
    return event | {"status": status, "source": row["source"], "url": url,
                    "recorded_at": row["recorded_at"]} | scores | timing


def load_official(path, observed_at, expected_digest, registry, policy=None):
    stamp(observed_at)
    content = path.read_bytes()
    if sha256(content).hexdigest() != expected_digest:
        raise ValueError("approved official artifact digest mismatch")
    rows = [normalize(json.loads(line), registry, observed_at, policy)
            for line in content.decode("utf-8-sig").splitlines() if line.strip()]
    if not rows:
        raise ValueError("empty approved official artifact")
    return OfficialCapture(observed_at, expected_digest, registry, rows)


def earliest_bad_final(final, locked_at, scheduled, reported_actual):
    actual = final["actual_tip_utc"]
    completion = final["completed_at"]
    observed = final["recorded_at"]
    if actual and actual <= locked_at:
        return "actual_tip_at_or_before_lock"
    if observed <= max(scheduled, reported_actual or scheduled):
        return "early_final"
    if completion and not (reported_actual or scheduled) < completion <= observed:
        return "invalid_completion_time"
    return None


def decision(lock, rows, policy=None):
    if any(event_fields(row) != lock["event"] or row["status"] not in {"final", "scheduled"}
           for row in rows):
        return "event_changed", None
    if policy is not None and any(row["source"] != policy["source"] for row in rows):
        return "unregistered_official_source", None
    latest_nonfinal = {}
    for row in rows:
        if row["status"] != "final":
            source, clock = row["source"], row["recorded_at"]
            latest_nonfinal[source] = max(clock, latest_nonfinal.get(source, ""))
    finals = [row for row in rows if row["status"] == "final"]
    actual_tips = {row["actual_tip_utc"] for row in finals if row["actual_tip_utc"]}
    reported_actual = max(actual_tips, default=None)
    for final in finals:
        reason = earliest_bad_final(final, lock["locked_at"], lock["event"]["scheduled_tip_utc"],
                                    reported_actual)
        if reason:
            return reason, None
        if latest_nonfinal.get(final["source"], "") >= final["recorded_at"]:
            return "final_status_revised", None
    scores = {(row["home_points"], row["away_points"]) for row in finals}
    if len(scores) > 1 or len(actual_tips) > 1:
        return "conflicting_finals", None
    if len({row["source"] for row in finals}) < (1 if policy is not None else 2):
        return "insufficient_official_issuers", None
    home, away = next(iter(scores))
    return None, home - away
