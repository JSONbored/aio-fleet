from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from aio_fleet import github_policy


def test_github_policy_requires_active_checks_from_trusted_producers() -> None:
    root = Path(__file__).resolve().parents[1]
    manifest = github_policy.load_policy(root / "infra/github/github-policy.yml")
    repos = manifest["repositories"]

    expected_repos = {
        "aio-fleet",
        "awesome-unraid",
        "unraid-aio-template",
        "sure-aio",
        "simplelogin-aio",
        "khoj-aio",
        "mem0-aio",
        "infisical-aio",
        "penpot-aio",
        "dify-aio",
        "signoz-aio",
        "nanoclaw-aio",
    }
    assert set(repos) == expected_repos  # nosec B101
    template = repos["unraid-aio-template"]
    assert template["repository"]["visibility"] == "public"  # nosec B101
    assert "branch_protection" not in template  # nosec B101
    expected_checks = {
        "aio-fleet": {
            "test": 15368,
            "infra": 15368,
            "Analyze (actions)": 15368,
            "Analyze (python)": 15368,
        },
        "awesome-unraid": {
            "validate-catalog": 15368,
            "CodeQL": 57789,
            "Analyze (actions)": 15368,
        },
    }
    for name, repo in repos.items():
        app_ids = repo.get("required_check_app_ids", {})
        actual = {
            check: app_ids.get(check, repo.get("required_check_app_id"))
            for check in repo["required_checks"]
        }
        assert actual == expected_checks.get(name, {"aio-fleet / required": 3565017})  # nosec B101


def test_validate_github_policy_detects_required_check_and_action_drift(
    tmp_path: Path,
    monkeypatch,
) -> None:
    policy = tmp_path / "github-policy.yml"
    policy.write_text("""
owner: JSONbored
defaults:
  repository:
    visibility: public
    homepage_url: https://aethereal.dev
    has_issues: true
    has_projects: false
    has_wiki: false
    delete_branch_on_merge: true
    allow_auto_merge: false
    allow_rebase_merge: false
  branch_protection:
    strict_required_status_checks: true
    enforce_admins: false
    require_conversation_resolution: true
    require_signed_commits: true
    required_approving_review_count: 0
  actions:
    enabled: true
    allowed_actions: selected
    github_owned_allowed: true
    verified_allowed: true
    sha_pinning_required: true
    patterns_allowed:
      - JSONbored/aio-fleet/.github/workflows/aio-*.yml@*
repositories:
  example-aio:
    required_checks:
      - aio-build / validate-template
    required_check_app_id: 12345
""")

    def fake_gh_json(args: list[str]) -> Any:
        joined = " ".join(args)
        if joined == "api repos/JSONbored/example-aio":
            return {
                "visibility": "public",
                "homepage": "https://aethereal.dev",
                "has_issues": True,
                "has_projects": False,
                "has_wiki": False,
                "delete_branch_on_merge": True,
                "allow_auto_merge": False,
                "allow_rebase_merge": True,
            }
        if joined == "api repos/JSONbored/example-aio/branches/main/protection":
            return {
                "required_status_checks": {
                    "contexts": [],
                    "checks": [],
                    "strict": True,
                },
                "enforce_admins": {"enabled": False},
                "required_conversation_resolution": {"enabled": True},
                "required_signatures": {"enabled": True},
                "required_pull_request_reviews": {"required_approving_review_count": 0},
            }
        if joined == "api repos/JSONbored/example-aio/actions/permissions":
            return {
                "enabled": True,
                "allowed_actions": "selected",
                "sha_pinning_required": True,
            }
        if (
            joined
            == "api repos/JSONbored/example-aio/actions/permissions/selected-actions"
        ):
            return {
                "github_owned_allowed": True,
                "verified_allowed": True,
                "patterns_allowed": [],
            }
        raise AssertionError(args)

    monkeypatch.setattr(github_policy, "_gh_json", fake_gh_json)

    failures = github_policy.validate_github_policy(
        policy, repos=["example-aio"], check_secrets=False
    )

    assert any("required checks drift" in failure for failure in failures)  # nosec B101
    assert any(
        "allow_rebase_merge expected False" in failure for failure in failures
    )  # nosec B101
    assert any(
        "required check 'aio-build / validate-template' app_id expected 12345"
        in failure
        for failure in failures
    )  # nosec B101
    assert any(
        "selected action patterns drift" in failure for failure in failures
    )  # nosec B101


def test_validate_github_policy_accepts_required_check_app_id(
    tmp_path: Path,
    monkeypatch,
) -> None:
    policy = tmp_path / "github-policy.yml"
    policy.write_text("""
owner: JSONbored
defaults:
  repository:
    visibility: public
    allow_rebase_merge: false
  branch_protection:
    strict_required_status_checks: true
    require_signed_commits: true
  actions:
    enabled: true
repositories:
  example-aio:
    required_checks:
      - aio-fleet / required
    required_check_app_id: 3565017
""")

    def fake_gh_json(args: list[str]) -> Any:
        joined = " ".join(args)
        if joined == "api repos/JSONbored/example-aio":
            return {
                "visibility": "public",
                "allow_rebase_merge": False,
            }
        if joined == "api repos/JSONbored/example-aio/branches/main/protection":
            return {
                "required_status_checks": {
                    "contexts": ["aio-fleet / required"],
                    "checks": [{"context": "aio-fleet / required", "app_id": 3565017}],
                    "strict": True,
                },
                "required_signatures": {"enabled": True},
            }
        if joined == "api repos/JSONbored/example-aio/actions/permissions":
            return {"enabled": True}
        if (
            joined
            == "api repos/JSONbored/example-aio/actions/permissions/selected-actions"
        ):
            return {}
        raise AssertionError(args)

    monkeypatch.setattr(github_policy, "_gh_json", fake_gh_json)

    assert (  # nosec B101
        github_policy.validate_github_policy(
            policy, repos=["example-aio"], check_secrets=False
        )
        == []
    )


def test_validate_github_policy_reports_all_actions_without_selected_endpoint(
    tmp_path: Path,
    monkeypatch,
) -> None:
    policy = tmp_path / "github-policy.yml"
    policy.write_text("""
owner: JSONbored
defaults:
  repository:
    visibility: public
  branch_protection:
    strict_required_status_checks: true
  actions:
    enabled: true
    allowed_actions: selected
    github_owned_allowed: true
    verified_allowed: true
    sha_pinning_required: true
    patterns_allowed:
      - JSONbored/aio-fleet/.github/workflows/aio-*.yml@*
repositories:
  example-aio:
    required_checks:
      - aio-fleet / required
    required_check_app_id: 3565017
""")

    def fake_gh_json(args: list[str]) -> Any:
        joined = " ".join(args)
        if joined == "api repos/JSONbored/example-aio":
            return {"visibility": "public"}
        if joined == "api repos/JSONbored/example-aio/branches/main/protection":
            return {
                "required_status_checks": {
                    "contexts": ["aio-fleet / required"],
                    "checks": [{"context": "aio-fleet / required", "app_id": 3565017}],
                    "strict": True,
                }
            }
        if joined == "api repos/JSONbored/example-aio/actions/permissions":
            return {
                "enabled": True,
                "allowed_actions": "all",
                "sha_pinning_required": True,
            }
        if "selected-actions" in joined:
            raise AssertionError("selected-actions endpoint should not be called")
        raise AssertionError(args)

    monkeypatch.setattr(github_policy, "_gh_json", fake_gh_json)

    failures = github_policy.validate_github_policy(
        policy, repos=["example-aio"], check_secrets=False
    )

    assert failures == [  # nosec B101
        "example-aio: actions allowed_actions expected 'selected', got 'all'",
        "example-aio: selected actions cannot be validated while actions allowed_actions is 'all'",
    ]


def test_validate_github_policy_reports_selected_actions_api_error(
    tmp_path: Path,
    monkeypatch,
) -> None:
    policy = tmp_path / "github-policy.yml"
    policy.write_text("""
owner: JSONbored
defaults:
  repository:
    visibility: public
  branch_protection:
    strict_required_status_checks: true
  actions:
    enabled: true
    allowed_actions: selected
    github_owned_allowed: true
    verified_allowed: true
    sha_pinning_required: true
    patterns_allowed:
      - JSONbored/aio-fleet/.github/workflows/aio-*.yml@*
repositories:
  example-aio:
    required_checks:
      - aio-fleet / required
    required_check_app_id: 3565017
""")

    def fake_gh_json(args: list[str]) -> Any:
        joined = " ".join(args)
        if joined == "api repos/JSONbored/example-aio":
            return {"visibility": "public"}
        if joined == "api repos/JSONbored/example-aio/branches/main/protection":
            return {
                "required_status_checks": {
                    "contexts": ["aio-fleet / required"],
                    "checks": [{"context": "aio-fleet / required", "app_id": 3565017}],
                    "strict": True,
                }
            }
        if joined == "api repos/JSONbored/example-aio/actions/permissions":
            return {
                "enabled": True,
                "allowed_actions": "selected",
                "sha_pinning_required": True,
            }
        if "selected-actions" in joined:
            raise RuntimeError("conflict")
        raise AssertionError(args)

    monkeypatch.setattr(github_policy, "_gh_json", fake_gh_json)

    failures = github_policy.validate_github_policy(
        policy, repos=["example-aio"], check_secrets=False
    )

    assert failures == [  # nosec B101
        "example-aio: selected actions unavailable: conflict"
    ]


def test_validate_github_policy_accepts_per_check_app_ids(
    tmp_path: Path,
    monkeypatch,
) -> None:
    policy = tmp_path / "github-policy.yml"
    policy.write_text("""
owner: JSONbored
defaults:
  repository:
    visibility: public
  branch_protection:
    strict_required_status_checks: true
  actions:
    enabled: true
repositories:
  example-aio:
    required_checks:
      - aio-fleet / required
      - CodeQL
      - Analyze (actions)
    required_check_app_id: 3565017
    required_check_app_ids:
      CodeQL: 57789
      Analyze (actions): 15368
""")

    def fake_gh_json(args: list[str]) -> Any:
        joined = " ".join(args)
        if joined == "api repos/JSONbored/example-aio":
            return {"visibility": "public"}
        if joined == "api repos/JSONbored/example-aio/branches/main/protection":
            return {
                "required_status_checks": {
                    "contexts": [
                        "aio-fleet / required",
                        "CodeQL",
                        "Analyze (actions)",
                    ],
                    "checks": [
                        {"context": "aio-fleet / required", "app_id": 3565017},
                        {"context": "CodeQL", "app_id": 57789},
                        {"context": "Analyze (actions)", "app_id": 15368},
                    ],
                    "strict": True,
                }
            }
        if joined == "api repos/JSONbored/example-aio/actions/permissions":
            return {"enabled": True}
        if (
            joined
            == "api repos/JSONbored/example-aio/actions/permissions/selected-actions"
        ):
            return {}
        raise AssertionError(args)

    monkeypatch.setattr(github_policy, "_gh_json", fake_gh_json)

    assert (  # nosec B101
        github_policy.validate_github_policy(
            policy, repos=["example-aio"], check_secrets=False
        )
        == []
    )


def test_validate_github_policy_rejects_unknown_per_check_app_id(
    tmp_path: Path,
    monkeypatch,
) -> None:
    policy = tmp_path / "github-policy.yml"
    policy.write_text("""
owner: JSONbored
defaults:
  repository:
    visibility: public
  branch_protection:
    strict_required_status_checks: true
  actions:
    enabled: true
repositories:
  example-aio:
    required_checks:
      - aio-fleet / required
    required_check_app_id: 3565017
    required_check_app_ids:
      CodeQL: 57789
""")

    def fake_gh_json(args: list[str]) -> Any:
        joined = " ".join(args)
        if joined == "api repos/JSONbored/example-aio":
            return {"visibility": "public"}
        if joined == "api repos/JSONbored/example-aio/branches/main/protection":
            return {
                "required_status_checks": {
                    "contexts": ["aio-fleet / required"],
                    "checks": [{"context": "aio-fleet / required", "app_id": 3565017}],
                    "strict": True,
                }
            }
        if joined == "api repos/JSONbored/example-aio/actions/permissions":
            return {"enabled": True}
        if (
            joined
            == "api repos/JSONbored/example-aio/actions/permissions/selected-actions"
        ):
            return {}
        raise AssertionError(args)

    monkeypatch.setattr(github_policy, "_gh_json", fake_gh_json)

    failures = github_policy.validate_github_policy(
        policy, repos=["example-aio"], check_secrets=False
    )

    assert failures == [  # nosec B101
        "example-aio: required_check_app_ids declares unknown required check 'CodeQL'"
    ]


def test_validate_github_policy_rejects_missing_per_check_app_id_coverage(
    tmp_path: Path,
    monkeypatch,
) -> None:
    policy = tmp_path / "github-policy.yml"
    policy.write_text("""
owner: JSONbored
defaults:
  repository:
    visibility: public
  branch_protection:
    strict_required_status_checks: true
  actions:
    enabled: true
repositories:
  example-aio:
    required_checks:
      - CodeQL
      - Analyze (actions)
    required_check_app_ids:
      CodeQL: 57789
""")

    def fake_gh_json(args: list[str]) -> Any:
        joined = " ".join(args)
        if joined == "api repos/JSONbored/example-aio":
            return {"visibility": "public"}
        if joined == "api repos/JSONbored/example-aio/branches/main/protection":
            return {
                "required_status_checks": {
                    "contexts": ["CodeQL", "Analyze (actions)"],
                    "checks": [
                        {"context": "CodeQL", "app_id": 57789},
                        {"context": "Analyze (actions)", "app_id": 999999},
                    ],
                    "strict": True,
                }
            }
        if joined == "api repos/JSONbored/example-aio/actions/permissions":
            return {"enabled": True}
        if (
            joined
            == "api repos/JSONbored/example-aio/actions/permissions/selected-actions"
        ):
            return {}
        raise AssertionError(args)

    monkeypatch.setattr(github_policy, "_gh_json", fake_gh_json)

    failures = github_policy.validate_github_policy(
        policy, repos=["example-aio"], check_secrets=False
    )

    assert failures == [  # nosec B101
        "example-aio: required check 'Analyze (actions)' is missing required_check_app_id coverage"
    ]


def test_validate_github_policy_rejects_same_context_wrong_app_id(
    tmp_path: Path,
    monkeypatch,
) -> None:
    policy = tmp_path / "github-policy.yml"
    policy.write_text("""
owner: JSONbored
defaults:
  repository:
    visibility: public
  branch_protection:
    strict_required_status_checks: true
  actions:
    enabled: true
repositories:
  example-aio:
    required_checks:
      - aio-fleet / required
    required_check_app_id: 3565017
""")

    def fake_gh_json(args: list[str]) -> Any:
        joined = " ".join(args)
        if joined == "api repos/JSONbored/example-aio":
            return {"visibility": "public"}
        if joined == "api repos/JSONbored/example-aio/branches/main/protection":
            return {
                "required_status_checks": {
                    "contexts": ["aio-fleet / required"],
                    "checks": [{"context": "aio-fleet / required", "app_id": 999999}],
                    "strict": True,
                }
            }
        if joined == "api repos/JSONbored/example-aio/actions/permissions":
            return {"enabled": True}
        if (
            joined
            == "api repos/JSONbored/example-aio/actions/permissions/selected-actions"
        ):
            return {}
        raise AssertionError(args)

    monkeypatch.setattr(github_policy, "_gh_json", fake_gh_json)

    failures = github_policy.validate_github_policy(
        policy, repos=["example-aio"], check_secrets=False
    )

    assert failures == [  # nosec B101
        "example-aio: required check 'aio-fleet / required' app_id expected 3565017, got 999999"
    ]


def test_infra_uses_rulesets_for_app_bound_required_checks() -> None:
    main_tf = (Path(__file__).resolve().parents[1] / "infra/github/main.tf").read_text()

    assert (  # nosec B101
        'resource "github_repository_ruleset" "trusted_required_checks"' in main_tf
    )
    assert "required_check_app_ids" in main_tf  # nosec B101
    assert "integration_id = lookup(" in main_tf  # nosec B101
    assert 'dynamic "required_status_checks"' in main_tf  # nosec B101
    assert "length(each.value.required_check_app_ids) == 0" in main_tf  # nosec B101


def test_registry_publish_gate_is_evidence_not_a_reviewer() -> None:
    root = Path(__file__).resolve().parents[1]
    main_tf = (root / "infra/github/main.tf").read_text()
    start = main_tf.index('resource "github_repository_environment" "registry_publish"')
    block = main_tf[start : main_tf.index("\n}\n", start)]

    assert "reviewers" not in block  # nosec B101
    assert re.search(r"can_admins_bypass\s*=\s*false", block)  # nosec B101
    assert re.search(r"protected_branches\s*=\s*true", block)  # nosec B101
    assert re.search(r"custom_branch_policies\s*=\s*false", block)  # nosec B101

    # With no reviewer, the evidence is the same run's validation of the commit:
    # every job that deploys to the environment requires it.
    workflow = yaml.safe_load(
        (root / ".github/workflows/control-plane.yml").read_text()
    )
    gated = {
        name: job
        for name, job in workflow["jobs"].items()
        if (job.get("environment") or {}).get("name") == "registry-publish"
    }
    assert set(gated) == {  # nosec B101
        "manual-registry-publish",
        "poll-registry-publish",
    }
    assert (  # nosec B101
        "needs.control-plane.outputs.manual_control_check_outcome == 'success'"
        in gated["manual-registry-publish"]["if"]
    )
    assert (  # nosec B101
        "needs.poll-checks.result == 'success'" in gated["poll-registry-publish"]["if"]
    )
