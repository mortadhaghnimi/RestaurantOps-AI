"""Regression tests for Azure CD revision verification (observed live payloads)."""

from __future__ import annotations

from scripts.azure_cd_revision import (
    expected_revision_name,
    make_revision_suffix,
    verify_intended_revision,
)

APP = "restoai-api"
SLIM = "restoai27wucr.azurecr.io/restaurantops-api:slim"
NEW = "restoai27wucr.azurecr.io/restaurantops-api:deadbeef-r1-a1"


def _app(
    *,
    template_image: str,
    latest_revision: str = "restoai-api--latest",
    latest_ready: str | None = None,
    mode: str = "Single",
    provisioning: str = "Succeeded",
    running: str = "Running",
) -> dict:
    return {
        "name": APP,
        "properties": {
            "provisioningState": provisioning,
            "runningStatus": running,
            "latestRevisionName": latest_revision,
            "latestReadyRevisionName": latest_ready,
            "configuration": {"activeRevisionsMode": mode},
            "template": {"containers": [{"name": "api", "image": template_image}]},
        },
    }


def _rev(
    name: str,
    image: str,
    *,
    active: bool = True,
    provisioning: str = "Provisioned",
    health: str | None = "Healthy",
    replicas: int = 1,
    weight: int = 100,
    fqdn: str | None = None,
    running_state: str = "Running",
) -> dict:
    return {
        "name": name,
        "properties": {
            "active": active,
            "provisioningState": provisioning,
            "healthState": health,
            "runningState": running_state,
            "replicas": replicas,
            "trafficWeight": weight,
            "fqdn": fqdn or f"{name}.grayground-dbccf0de.canadacentral.azurecontainerapps.io",
            "template": {"containers": [{"name": "api", "image": image}]},
        },
    }


def test_suffix_unique_per_run_and_attempt():
    s1 = make_revision_suffix("48940000001", "1", kind="d")
    s2 = make_revision_suffix("48940000001", "2", kind="d")
    sb = make_revision_suffix("48940000001", "1", kind="b")
    assert s1 == "d48940000001a1"
    assert s2 == "d48940000001a2"
    assert sb == "b48940000001a1"
    assert s1 != s2 != sb
    assert expected_revision_name(APP, s1) == f"{APP}--{s1}"


def test_observed_live_payload_latest_ready_null_succeeds_with_suffix():
    """Exact shape from first live deploy aftermath / Single-mode inspection."""
    suffix = "d48940000001a1"
    name = expected_revision_name(APP, suffix)
    app = _app(template_image=NEW, latest_revision=name, latest_ready=None)
    revisions = [
        _rev(name, NEW, health="Healthy", weight=100, replicas=1),
    ]
    result = verify_intended_revision(
        app_payload=app,
        revisions_payload=revisions,
        expected_image=NEW,
        expected_suffix=suffix,
        app_name=APP,
    )
    assert result.ok, result.reason
    assert result.revision_name == name
    assert result.revision_fqdn is not None
    assert result.diagnostics["latestReadyRevisionName"] is None


def test_revision_show_health_none_is_not_failure():
    suffix = "d1a1"
    name = expected_revision_name(APP, suffix)
    app = _app(template_image=NEW, latest_revision=name, latest_ready=None)
    revisions = [_rev(name, NEW, health=None)]
    result = verify_intended_revision(
        app_payload=app,
        revisions_payload=revisions,
        expected_image=NEW,
        expected_suffix=suffix,
        app_name=APP,
    )
    assert result.ok, result.reason


def test_wrong_image_active_is_not_success_even_if_healthy():
    """HTTP 200 from previous slim image must not count as new deploy success."""
    suffix = "d2a1"
    intended = expected_revision_name(APP, suffix)
    app = _app(template_image=SLIM, latest_revision="restoai-api--latest", latest_ready=None)
    revisions = [
        _rev("restoai-api--latest", SLIM, health="Healthy", weight=100),
        _rev(intended, NEW, active=False, health="Healthy", weight=0),
    ]
    result = verify_intended_revision(
        app_payload=app,
        revisions_payload=revisions,
        expected_image=NEW,
        expected_suffix=suffix,
        app_name=APP,
    )
    assert not result.ok
    assert "template image" in result.reason or "wrong image" in result.reason or "not found" in result.reason


def test_active_wrong_image_detected_when_template_already_updated():
    suffix = "d3a1"
    intended = expected_revision_name(APP, suffix)
    # Template shows new image but only old revision is active (transition / failure).
    app = _app(template_image=NEW, latest_revision=intended, latest_ready=None)
    revisions = [
        _rev("restoai-api--latest", SLIM, active=True, health="Healthy", weight=100),
        _rev(intended, NEW, active=False, provisioning="Provisioning", health=None, weight=0),
    ]
    result = verify_intended_revision(
        app_payload=app,
        revisions_payload=revisions,
        expected_image=NEW,
        expected_suffix=suffix,
        app_name=APP,
    )
    assert not result.ok
    assert result.active_image == SLIM or "not active" in result.reason or "not found" in result.reason or "wrong" in result.reason


def test_genuine_provisioning_failure():
    suffix = "d4a1"
    name = expected_revision_name(APP, suffix)
    app = _app(template_image=NEW, latest_revision=name, latest_ready=None)
    revisions = [
        _rev(name, NEW, active=True, provisioning="Failed", health="Unhealthy", replicas=0, weight=0),
    ]
    result = verify_intended_revision(
        app_payload=app,
        revisions_payload=revisions,
        expected_image=NEW,
        expected_suffix=suffix,
        app_name=APP,
    )
    assert not result.ok
    assert "provisioningState" in result.reason or "healthState" in result.reason


def test_successful_rollback_to_previous_slim_image():
    suffix = "b5a1"
    name = expected_revision_name(APP, suffix)
    app = _app(template_image=SLIM, latest_revision=name, latest_ready=None)
    revisions = [
        _rev(name, SLIM, active=True, health=None, weight=100, replicas=1),
        _rev("restoai-api--d4a1", NEW, active=False, health="Healthy", weight=0),
    ]
    result = verify_intended_revision(
        app_payload=app,
        revisions_payload=revisions,
        expected_image=SLIM,
        expected_suffix=suffix,
        app_name=APP,
    )
    assert result.ok, result.reason
    assert result.revision_name == name
    assert result.active_image == SLIM


def test_diagnostics_include_safe_metadata_on_failure():
    suffix = "d9a1"
    name = expected_revision_name(APP, suffix)
    app = _app(template_image=NEW, latest_revision=name, latest_ready=None)
    revisions = [
        _rev("restoai-api--latest", SLIM, active=True, health="Healthy"),
        _rev(name, NEW, active=False, provisioning="Provisioning", health=None),
    ]
    result = verify_intended_revision(
        app_payload=app,
        revisions_payload=revisions,
        expected_image=NEW,
        expected_suffix=suffix,
        app_name=APP,
    )
    assert not result.ok
    assert result.diagnostics is not None
    assert result.diagnostics["latestReadyRevisionName"] is None
    assert result.diagnostics["activeRevisionsMode"] == "Single"
    assert "revisions_summary" in result.diagnostics
    assert result.diagnostics["expected_revision_name"] == name


def test_scale_to_zero_stopped_replicas_still_ok_when_active_provisioned():
    suffix = "d6a1"
    name = expected_revision_name(APP, suffix)
    app = _app(template_image=NEW, latest_revision=name, latest_ready=None)
    revisions = [
        _rev(
            name,
            NEW,
            active=True,
            health=None,
            replicas=0,
            running_state="Stopped",
            weight=100,
        )
    ]
    result = verify_intended_revision(
        app_payload=app,
        revisions_payload=revisions,
        expected_image=NEW,
        expected_suffix=suffix,
        app_name=APP,
    )
    assert result.ok, result.reason


def test_import_path_for_pytest():
    # Ensure scripts/ is importable via tests conftest or path hack.
    import scripts.azure_cd_revision as mod

    assert callable(mod.verify_intended_revision)
