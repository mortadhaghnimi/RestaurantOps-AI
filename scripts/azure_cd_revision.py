#!/usr/bin/env python3
"""Azure Container Apps revision helpers for RestaurantOps CD.

Pure logic over Azure CLI JSON so readiness/rollback can be unit-tested against
real observed payloads (including latestReadyRevisionName=null in Single mode).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from typing import Any

# Azure revision names are typically "<app>--<suffix>" (double dash).
_REV_NAME_SEP = "--"

# Provisioning states that mean the revision is usable.
_OK_PROVISIONING = {"Provisioned", "Succeeded"}
# Explicit bad health — null/None/Healthy/empty are allowed.
_BAD_HEALTH = {"Unhealthy", "Failed"}


@dataclass
class RevisionView:
    name: str
    image: str
    active: bool
    provisioning_state: str
    health_state: str | None
    running_state: str | None
    replicas: int | None
    fqdn: str | None
    traffic_weight: int | None

    @classmethod
    def from_azure(cls, item: dict[str, Any]) -> RevisionView:
        props = item.get("properties") or {}
        template = props.get("template") or {}
        containers = template.get("containers") or []
        image = ""
        if containers:
            image = str(containers[0].get("image") or "")
        health = props.get("healthState")
        if health is None or health == "None":
            health_norm: str | None = None
        else:
            health_norm = str(health)
        active_raw = props.get("active", False)
        if isinstance(active_raw, str):
            active = active_raw.lower() in {"true", "1", "yes"}
        else:
            active = bool(active_raw)
        replicas = props.get("replicas")
        weight = props.get("trafficWeight")
        return cls(
            name=str(item.get("name") or ""),
            image=image,
            active=active,
            provisioning_state=str(props.get("provisioningState") or ""),
            health_state=health_norm,
            running_state=(str(props["runningState"]) if props.get("runningState") else None),
            replicas=int(replicas) if replicas is not None else None,
            fqdn=(str(props["fqdn"]) if props.get("fqdn") else None),
            traffic_weight=int(weight) if weight is not None else None,
        )


@dataclass
class VerifyResult:
    ok: bool
    reason: str
    revision_name: str | None = None
    revision_fqdn: str | None = None
    active_image: str | None = None
    template_image: str | None = None
    diagnostics: dict[str, Any] | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, sort_keys=True)


def make_revision_suffix(run_id: str, attempt: str, *, kind: str = "d") -> str:
    """Build a unique Azure revision suffix from workflow run metadata.

    Azure rules: lowercase alphanumeric or single dashes; start with a letter;
    end alphanumeric; no consecutive dashes; max 64 chars.
    """
    rid = re.sub(r"[^0-9a-z]", "", str(run_id).lower())
    att = re.sub(r"[^0-9a-z]", "", str(attempt).lower()) or "1"
    kind_l = re.sub(r"[^a-z]", "", kind.lower()) or "d"
    suffix = f"{kind_l}{rid}a{att}"
    if len(suffix) > 64:
        # Keep kind + attempt; truncate middle of run id.
        keep = 64 - len(kind_l) - 1 - len(att)
        suffix = f"{kind_l}{rid[: max(keep, 1)]}a{att}"
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,62}[a-z0-9]", suffix) and not re.fullmatch(
        r"[a-z][a-z0-9]{0,63}", suffix
    ):
        raise ValueError(f"invalid revision suffix: {suffix}")
    if "--" in suffix:
        raise ValueError(f"revision suffix must not contain consecutive dashes: {suffix}")
    return suffix


def expected_revision_name(app_name: str, suffix: str) -> str:
    app = app_name.strip()
    suf = suffix.strip().lower()
    if not app or not suf:
        raise ValueError("app_name and suffix are required")
    return f"{app}{_REV_NAME_SEP}{suf}"


def normalize_revisions(payload: Any) -> list[RevisionView]:
    if payload is None:
        return []
    if isinstance(payload, dict):
        # Some CLI shapes wrap values.
        if "value" in payload and isinstance(payload["value"], list):
            items = payload["value"]
        else:
            items = [payload]
    elif isinstance(payload, list):
        items = payload
    else:
        raise TypeError("revisions payload must be list or object")
    return [RevisionView.from_azure(x) for x in items if isinstance(x, dict)]


def app_template_image(app_payload: dict[str, Any]) -> str:
    props = app_payload.get("properties") or {}
    template = props.get("template") or {}
    containers = template.get("containers") or []
    if not containers:
        return ""
    return str(containers[0].get("image") or "")


def app_mode(app_payload: dict[str, Any]) -> str:
    props = app_payload.get("properties") or {}
    cfg = props.get("configuration") or {}
    return str(cfg.get("activeRevisionsMode") or "")


def find_active_revisions(revisions: list[RevisionView]) -> list[RevisionView]:
    return [r for r in revisions if r.active]


def pick_revision(
    revisions: list[RevisionView],
    *,
    expected_name: str | None,
    expected_image: str,
) -> tuple[RevisionView | None, str]:
    """Prefer the named revision; otherwise the active revision serving expected_image."""
    by_name = {r.name: r for r in revisions if r.name}
    if expected_name and expected_name in by_name:
        return by_name[expected_name], "matched_expected_name"

    actives = find_active_revisions(revisions)
    matching = [r for r in actives if r.image == expected_image]
    if len(matching) == 1:
        return matching[0], "matched_active_image"
    if len(matching) > 1:
        # Prefer exact expected name substring / newest-looking name.
        if expected_name:
            for r in matching:
                if r.name == expected_name:
                    return r, "matched_active_image_and_name"
        return matching[0], "matched_active_image_ambiguous"
    return None, "not_found"


def health_is_blocking(health_state: str | None) -> bool:
    if health_state is None:
        return False
    if health_state.strip() == "":
        return False
    return health_state in _BAD_HEALTH


def verify_intended_revision(
    *,
    app_payload: dict[str, Any],
    revisions_payload: Any,
    expected_image: str,
    expected_suffix: str | None = None,
    app_name: str | None = None,
) -> VerifyResult:
    """Verify the intended image is the active provisioned revision.

    Does not use latestReadyRevisionName (observed null in Single mode).
    Does not treat healthState None/null alone as failure.
    """
    mode = app_mode(app_payload)
    template_image = app_template_image(app_payload)
    props = app_payload.get("properties") or {}
    diagnostics: dict[str, Any] = {
        "activeRevisionsMode": mode,
        "provisioningState": props.get("provisioningState"),
        "runningStatus": props.get("runningStatus"),
        "latestRevisionName": props.get("latestRevisionName"),
        "latestReadyRevisionName": props.get("latestReadyRevisionName"),
        "template_image": template_image,
        "expected_image": expected_image,
        "expected_suffix": expected_suffix,
    }

    if mode and mode != "Single":
        return VerifyResult(
            ok=False,
            reason=f"expected Single revision mode, found {mode}",
            template_image=template_image,
            diagnostics=diagnostics,
        )

    if not expected_image:
        return VerifyResult(
            ok=False,
            reason="expected_image is required",
            template_image=template_image,
            diagnostics=diagnostics,
        )

    if template_image != expected_image:
        return VerifyResult(
            ok=False,
            reason=(
                "template image does not match intended image "
                f"(template={template_image!r}, intended={expected_image!r})"
            ),
            template_image=template_image,
            active_image=_active_image_hint(revisions_payload),
            diagnostics=diagnostics,
        )

    revisions = normalize_revisions(revisions_payload)
    diagnostics["revision_count"] = len(revisions)
    diagnostics["revisions_summary"] = [
        {
            "name": r.name,
            "active": r.active,
            "image": r.image,
            "provisioningState": r.provisioning_state,
            "healthState": r.health_state,
            "runningState": r.running_state,
            "replicas": r.replicas,
            "trafficWeight": r.traffic_weight,
            "fqdn": r.fqdn,
        }
        for r in revisions
    ]

    expected_name = None
    if expected_suffix:
        name = app_name or str(
            (app_payload.get("name") or (app_payload.get("properties") or {}).get("name") or "")
        )
        if not name:
            # Fall back from nested ARM id if present.
            rid = str(app_payload.get("id") or "")
            if "/containerApps/" in rid:
                name = rid.rstrip("/").split("/")[-1]
        if name:
            expected_name = expected_revision_name(name, expected_suffix)
            diagnostics["expected_revision_name"] = expected_name

    picked, how = pick_revision(
        revisions, expected_name=expected_name, expected_image=expected_image
    )
    diagnostics["pick_strategy"] = how

    actives = find_active_revisions(revisions)
    if picked is None:
        active_images = sorted({r.image for r in actives})
        return VerifyResult(
            ok=False,
            reason=(
                "intended revision not found among active revisions; "
                f"active_images={active_images}"
            ),
            template_image=template_image,
            active_image=active_images[0] if len(active_images) == 1 else None,
            diagnostics=diagnostics,
        )

    diagnostics["picked_revision"] = picked.name

    if expected_name and picked.name != expected_name and how != "matched_expected_name":
        # If the named revision exists but is inactive/wrong, prefer explicit failure.
        named = next((r for r in revisions if r.name == expected_name), None)
        if named is not None and named.image != expected_image:
            return VerifyResult(
                ok=False,
                reason=(
                    f"expected revision {expected_name} has wrong image "
                    f"{named.image!r} (intended {expected_image!r})"
                ),
                revision_name=named.name,
                revision_fqdn=named.fqdn,
                template_image=template_image,
                active_image=picked.image if picked.active else named.image,
                diagnostics=diagnostics,
            )

    if picked.image != expected_image:
        return VerifyResult(
            ok=False,
            reason=(
                f"active revision {picked.name} serves {picked.image!r}, "
                f"not intended {expected_image!r}"
            ),
            revision_name=picked.name,
            revision_fqdn=picked.fqdn,
            template_image=template_image,
            active_image=picked.image,
            diagnostics=diagnostics,
        )

    if not picked.active:
        return VerifyResult(
            ok=False,
            reason=f"revision {picked.name} is not active",
            revision_name=picked.name,
            revision_fqdn=picked.fqdn,
            template_image=template_image,
            active_image=picked.image,
            diagnostics=diagnostics,
        )

    if picked.provisioning_state and picked.provisioning_state not in _OK_PROVISIONING:
        return VerifyResult(
            ok=False,
            reason=(
                f"revision {picked.name} provisioningState="
                f"{picked.provisioning_state!r} (not provisioned)"
            ),
            revision_name=picked.name,
            revision_fqdn=picked.fqdn,
            template_image=template_image,
            active_image=picked.image,
            diagnostics=diagnostics,
        )

    if health_is_blocking(picked.health_state):
        return VerifyResult(
            ok=False,
            reason=f"revision {picked.name} healthState={picked.health_state!r}",
            revision_name=picked.name,
            revision_fqdn=picked.fqdn,
            template_image=template_image,
            active_image=picked.image,
            diagnostics=diagnostics,
        )

    # Wrong-image active revision elsewhere should not happen in Single mode, but guard.
    wrong_active = [r for r in actives if r.image != expected_image]
    if wrong_active:
        return VerifyResult(
            ok=False,
            reason=(
                "another active revision serves a different image: "
                + ", ".join(f"{r.name}={r.image}" for r in wrong_active)
            ),
            revision_name=picked.name,
            revision_fqdn=picked.fqdn,
            template_image=template_image,
            active_image=wrong_active[0].image,
            diagnostics=diagnostics,
        )

    return VerifyResult(
        ok=True,
        reason="intended image is active and provisioned",
        revision_name=picked.name,
        revision_fqdn=picked.fqdn,
        template_image=template_image,
        active_image=picked.image,
        diagnostics=diagnostics,
    )


def _active_image_hint(revisions_payload: Any) -> str | None:
    try:
        actives = find_active_revisions(normalize_revisions(revisions_payload))
    except (TypeError, ValueError, KeyError):
        return None
    images = sorted({r.image for r in actives if r.image})
    if len(images) == 1:
        return images[0]
    return None


def _load_json_arg(path_or_dash: str) -> Any:
    if path_or_dash == "-":
        return json.load(sys.stdin)
    with open(path_or_dash, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_suffix = sub.add_parser("suffix", help="Print a unique revision suffix")
    p_suffix.add_argument("--run-id", required=True)
    p_suffix.add_argument("--attempt", required=True)
    p_suffix.add_argument("--kind", default="d", choices=["d", "b"])

    p_name = sub.add_parser("name", help="Print expected revision name")
    p_name.add_argument("--app", required=True)
    p_name.add_argument("--suffix", required=True)

    p_find = sub.add_parser("find-active", help="Print active revision name (and optional image)")
    p_find.add_argument("--revisions-json", required=True)
    p_find.add_argument("--prefer-image", default="")

    p_verify = sub.add_parser("verify", help="Verify intended revision from Azure JSON")
    p_verify.add_argument("--app-json", required=True, help="Path to az containerapp show JSON, or -")
    p_verify.add_argument(
        "--revisions-json", required=True, help="Path to az containerapp revision list JSON, or -"
    )
    p_verify.add_argument("--expected-image", required=True)
    p_verify.add_argument("--expected-suffix", default="")
    p_verify.add_argument("--app-name", default="")
    p_verify.add_argument(
        "--github-output",
        default="",
        help="If set, append revision_name/revision_fqdn lines for Actions",
    )
    p_verify.add_argument(
        "--output-prefix",
        default="new",
        help="Prefix for GitHub output keys (new_revision vs rollback_revision)",
    )

    args = parser.parse_args(argv)

    if args.cmd == "suffix":
        print(make_revision_suffix(args.run_id, args.attempt, kind=args.kind))
        return 0

    if args.cmd == "name":
        print(expected_revision_name(args.app, args.suffix))
        return 0

    if args.cmd == "find-active":
        revisions = normalize_revisions(_load_json_arg(args.revisions_json))
        actives = find_active_revisions(revisions)
        if args.prefer_image:
            matched = [r for r in actives if r.image == args.prefer_image]
            if matched:
                actives = matched
        if not actives:
            print("")
            return 1
        print(actives[0].name)
        return 0

    if args.cmd == "verify":
        app_payload = _load_json_arg(args.app_json)
        revisions_payload = _load_json_arg(args.revisions_json)
        result = verify_intended_revision(
            app_payload=app_payload,
            revisions_payload=revisions_payload,
            expected_image=args.expected_image,
            expected_suffix=args.expected_suffix or None,
            app_name=args.app_name or None,
        )
        print(result.to_json())
        if args.github_output and result.ok:
            prefix = args.output_prefix or "new"
            with open(args.github_output, "a", encoding="utf-8") as gh:
                if result.revision_name:
                    gh.write(f"{prefix}_revision={result.revision_name}\n")
                if result.revision_fqdn:
                    gh.write(f"revision_fqdn={result.revision_fqdn}\n")
        return 0 if result.ok else 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
