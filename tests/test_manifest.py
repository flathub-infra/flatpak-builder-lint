import os
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from _pytest.monkeypatch import MonkeyPatch

from flatpak_builder_lint.checks.finish_args import FinishArgsCheck
from tests.testlib import create_git_repo, create_large_file, run_checks, set_git_remote_url


@pytest.fixture(autouse=True)
def mock_runtime_data(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(
        "flatpak_builder_lint.domainutils.get_active_runtimes_on_flathub",
        set,
    )
    monkeypatch.setattr(
        "flatpak_builder_lint.domainutils.get_eol_runtimes_on_flathub",
        set,
    )


@pytest.fixture(scope="module")
def tests_subdir() -> str:
    return "manifests"


@pytest.fixture(scope="module")
def eol_runtimes() -> set[str]:
    return {"org.gnome.Sdk//40"}


def test_appid_too_few_cpts() -> None:
    ret = run_checks("tests/manifests/domain_checks/com.github.json")
    errors = set(ret["errors"])
    assert {"appid-less-than-3-components"} == errors


def test_appid_wrong_syntax() -> None:
    ret = run_checks("tests/manifests/domain_checks/com.--github--.flathub.json")
    errors = set(ret["errors"])
    assert {"appid-component-wrong-syntax"} == errors


def test_appid_too_many_cpts() -> None:
    ret = run_checks("tests/manifests/domain_checks/org.gnome.gitlab.user.project.foo.bar.json")
    errors = set(ret["errors"])
    assert {"appid-too-many-components-for-app"} == errors


def test_appid_url_not_reachable(mock_domainutils: dict[str, MagicMock]) -> None:
    mock_domainutils["check_url"].return_value = (False, "Status: 404 | Body: Not Found")
    mock_domainutils["is_app_on_flathub_summary"].return_value = False

    test_cases = [
        (
            "tests/manifests/domain_checks/io.github.wwwwwwwwwwwww.bar.json",
            "https://github.com/wwwwwwwwwwwww/bar",
        ),
        (
            "tests/manifests/domain_checks/io.github.wwwwwwwwwwwww.foo.bar.json",
            "https://github.com/wwwwwwwwwwwww/foo",
        ),
        ("tests/manifests/domain_checks/io.github.ghost.bar.json", "https://github.com/ghost/bar"),
        (
            "tests/manifests/domain_checks/io.gitlab.wwwwwwwwwwwww.bar.json",
            "https://gitlab.com/wwwwwwwwwwwww/bar",
        ),
        (
            "tests/manifests/domain_checks/io.sourceforge.wwwwwwwwwwwwwwww.bar.json",
            "https://sourceforge.net/projects/wwwwwwwwwwwwwwww/",
        ),
        ("tests/manifests/domain_checks/ch.wwwwww.bar.json", "https://wwwwww.ch"),
        (
            "tests/manifests/domain_checks/org.gnome.gitlab.wwwwwwwwwwwww.bar.json",
            "https://gitlab.gnome.org/wwwwwwwwwwwww/bar",
        ),
        (
            "tests/manifests/domain_checks/org.freedesktop.gitlab.wwwwwwwwwwwww.bar.json",
            "https://gitlab.freedesktop.org/wwwwwwwwwwwww/bar",
        ),
        (
            "tests/manifests/domain_checks/io.frama.wwwwwwwwwwwww.bar.json",
            "https://framagit.org/wwwwwwwwwwwww/bar",
        ),
        (
            "tests/manifests/domain_checks/page.codeberg.wwwwwwwwwwwww.foo.json",
            "https://codeberg.org/wwwwwwwwwwwww/foo",
        ),
    ]

    for manifest_file, expected_url in test_cases:
        mock_domainutils["check_url"].reset_mock()

        ret = run_checks(manifest_file)
        errors = set(ret["errors"])

        assert "appid-url-not-reachable" in errors, f"Failed for {manifest_file}"

        mock_domainutils["check_url"].assert_called_once()
        actual_url = mock_domainutils["check_url"].call_args[0][0]
        assert actual_url == expected_url, (
            f"Expected {expected_url}, got {actual_url} for {manifest_file}"
        )


def test_appid_url_unreachable_but_domain_resolves(
    mock_domainutils: dict[str, MagicMock],
) -> None:
    mock_domainutils["check_url"].return_value = (
        False,
        "Status: 403 | Body: <!DOCTYPE html><html><head><title>Just a moment...</title>",
    )
    mock_domainutils["domain_resolves"].return_value = True

    ret = run_checks("tests/manifests/domain_checks/ch.wwwwww.bar.json")

    assert "errors" not in ret
    mock_domainutils["domain_resolves"].assert_called_once_with("wwwwww.ch")


def test_appid_url_uses_manual_verification_domain(
    mock_domainutils: dict[str, MagicMock],
) -> None:
    mock_domainutils["_get_manual_verification_domains"].return_value = {
        "ch.wwwwww.bar": "aztlan.fciencias.unam.mx"
    }

    ret = run_checks("tests/manifests/domain_checks/ch.wwwwww.bar.json")

    assert "errors" not in ret
    mock_domainutils["check_url"].assert_called_once_with(
        "https://aztlan.fciencias.unam.mx", strict=False
    )


def test_appid_url_is_reachable(mock_domainutils: dict[str, MagicMock]) -> None:
    mock_domainutils["check_url"].return_value = (True, None)
    mock_domainutils["is_app_on_flathub_summary"].return_value = False

    test_cases = [
        (
            "tests/manifests/domain_checks/io.github.flatpak.flatpak.json",
            "https://github.com/flatpak/flatpak",
        ),
        (
            "tests/manifests/domain_checks/org.gnome.gitlab.YaLTeR.Identity.json",
            "https://gitlab.gnome.org/YaLTeR/Identity",
        ),
        (
            "tests/manifests/domain_checks/org.gnome.design.VectorSlicer.json",
            "https://gnome.org",
        ),
        (
            "tests/manifests/domain_checks/org.freedesktop.gitlab.drm_hwcomposer.drm-hwcomposer.json",
            "https://gitlab.freedesktop.org/drm-hwcomposer/drm-hwcomposer",
        ),
        (
            "tests/manifests/domain_checks/io.frama.flopedt.FlOpEDT.json",
            "https://framagit.org/flopedt/FlOpEDT",
        ),
        (
            "tests/manifests/domain_checks/page.codeberg.forgejo.code-of-conduct.json",
            "https://codeberg.org/forgejo/code-of-conduct",
        ),
        (
            "tests/manifests/domain_checks/io.sourceforge.xampp.bar.json",
            "https://sourceforge.net/projects/xampp/",
        ),
    ]

    for manifest_file, expected_url in test_cases:
        mock_domainutils["check_url"].reset_mock()

        ret = run_checks(manifest_file)

        assert "errors" not in ret, f"Unexpected errors for {manifest_file}: {ret.get('errors')}"
        mock_domainutils["check_url"].assert_called_once()
        actual_url = mock_domainutils["check_url"].call_args[0][0]
        assert actual_url == expected_url, (
            f"Expected {expected_url}, got {actual_url} for {manifest_file}"
        )


def test_appid_on_flathub(mock_domainutils: dict[str, MagicMock]) -> None:
    mock_domainutils["is_app_on_flathub_summary"].return_value = True

    # encom.eu.org does not exist, but since it's "on flathub", no check happens
    ret = run_checks("tests/manifests/domain_checks/org.eu.encom.spectral.json")
    assert "errors" not in ret


def test_appid_skip_domain_checks_extension() -> None:
    ret = run_checks("tests/manifests/domain_checks/org.gtk.Gtk33theme.Helium-dark.json")
    assert "errors" not in ret


def test_appid_skip_domain_checks_baseapp() -> None:
    ret = run_checks("tests/manifests/domain_checks/org.electronjs.Electron200.BaseApp.json")
    assert "errors" not in ret


def test_manifest_toplevel() -> None:
    errors = {
        "toplevel-no-command",
        "toplevel-cleanup-debug",
        "toplevel-no-modules",
    }

    not_founds = {
        "toplevel-no-command",
        "toplevel-unnecessary-branch",
    }

    ret = run_checks("tests/manifests/toplevel.json")
    found_errors = set(ret["errors"])

    assert errors.issubset(found_errors)

    ret = run_checks("tests/manifests/base_app.json")
    found_errors = set(ret["errors"])

    for e in not_founds:
        assert e not in found_errors

    assert "toplevel-cleanup-debug" in found_errors


def test_manifest_appid() -> None:
    errors = {
        "appid-filename-mismatch",
        "appid-uses-code-hosting-domain",
    }
    ret = run_checks("tests/manifests/appid.json")
    found_errors = set(ret["errors"])
    assert errors.issubset(found_errors)


def test_manifest_appid_too_few_cpts() -> None:
    errors = {
        "appid-code-hosting-too-few-components",
    }
    ret = run_checks("tests/manifests/appid-too-few-cpts.json")
    found_errors = set(ret["errors"])
    assert errors.issubset(found_errors)


def test_manifest_flathub_json() -> None:
    errors = {
        "flathub-json-skip-appstream-check",
        "flathub-json-eol-rebase-target-not-on-flathub",
        "flathub-json-excluded-all-arches",
    }

    with patch(
        "flatpak_builder_lint.checks.flathub_json.domainutils.get_all_flatpak_ids_on_flathub",
        return_value={"org.example.foo"},
    ):
        ret = run_checks("tests/manifests/flathub_json.json")
        found_errors = set(ret["errors"])

    assert errors.issubset(found_errors)


def test_manifest_finish_args() -> None:
    errors = {
        "finish-args-arbitrary-dbus-access",
        "finish-args-incorrect-dbus-gvfs",
        "finish-args-wildcard-freedesktop-talk-name",
        "finish-args-wildcard-kde-talk-name",
        "finish-args-has-nodevice-dri",
        "finish-args-has-unshare-network",
        "finish-args-has-nosocket-cups",
        "finish-args-freedesktop-dbus-talk-name",
        "finish-args-freedesktop-dbus-system-talk-name",
        "finish-args-wildcard-kde-system-talk-name",
        "finish-args-x11-without-ipc",
        "finish-args-contains-both-x11-and-fallback",
        "finish-args-unnecessary-appid-talk-name",
        "finish-args-legacy-icon-folder-permission",
        "finish-args-legacy-font-folder-permission",
        "finish-args-incorrect-theme-folder-permission",
        "finish-args-uses-no-talk-name",
        "finish-args-plasmashell-system-talk-name",
        "finish-args-system-own-name-org.freedesktop.login1",
        "finish-args-full-home-cache-access",
        "finish-args-full-home-local-access",
        "finish-args-host-root-filesystem-access",
        "finish-args-metadata-key",
        "finish-args-unnecessary-appid-own-name",
        "finish-args-unnecessary-appid-mpris-own-name",
        "finish-args-mpris-flatpak-id-talk-name",
    }

    expected_absents = {
        "finish-args-absolute-run-media-path",
        "finish-args-has-nodevice-shm",
        "finish-args-has-nosocket-fallback-x11",
        "finish-args-no-required-flatpak",
        "finish-args-insufficient-required-flatpak",
    }

    ret = run_checks("tests/manifests/finish_args.json")
    found_errors = set(ret["errors"])

    assert errors.issubset(found_errors)
    for a in expected_absents:
        assert a not in found_errors
    for err in found_errors:
        assert not err.startswith("finish-args-arbitrary-xdg-")
    assert "finish-args-flatpak-spawn-access" in set(ret["warnings"])


@pytest.mark.parametrize(
    ("filesystems", "redundant"),
    [
        (["home", "host"], True),
        (["home:ro", "host:ro"], True),
        (["home:rw", "host:rw"], True),
        (["home:rw", "host:ro"], False),
        (["home:ro", "host:rw"], False),
        (["home"], False),
        (["host"], False),
    ],
)
def test_manifest_redundant_home_and_host(filesystems: list[str], redundant: bool) -> None:
    check = FinishArgsCheck()
    check.check_manifest({"finish-args": [f"--filesystem={fs}" for fs in filesystems]})
    assert ("finish-args-redundant-home-and-host" in check.errors) == redundant


@pytest.mark.parametrize(
    ("devices", "redundant"),
    [
        (["all", "dri"], True),
        (["all", "kvm"], True),
        (["all"], False),
        (["dri", "kvm"], False),
        (["all", "shm"], False),
        (["all", "dri", "shm"], False),
        (["dri", "if:all:!has-input-device"], False),
        (["all", "if:all:!has-input-device", "dri", "input"], False),
        (["all", "if:all:!has-usb-device", "usb"], False),
        (["all", "if:usb:!has-usb-portal", "usb"], True),
    ],
)
def test_manifest_redundant_device_all(devices: list[str], redundant: bool) -> None:
    check = FinishArgsCheck()
    check.check_manifest(
        {
            "finish-args": [
                f"--device-if={device.removeprefix('if:')}"
                if device.startswith("if:")
                else f"--device={device}"
                for device in devices
            ]
        }
    )
    assert ("finish-args-redundant-device-all" in check.warnings) == redundant
    assert "finish-args-redundant-device-all" not in check.errors


@pytest.mark.parametrize(
    ("finish_args", "errors", "warnings"),
    [
        (
            [
                "--share=ipc",
                "--share-if=ipc:!has-wayland",
                "--socket=wayland",
                "--socket=fallback-x11",
            ],
            {"finish-args-share-ipc-and-conditional"},
            set(),
        ),
        (
            ["--share=ipc", "--socket=wayland", "--socket=fallback-x11"],
            set(),
            {"finish-args-share-ipc-should-use-conditional-with-fallback-x11"},
        ),
        (
            ["--share-if=ipc:!has-wayland", "--socket=x11"],
            {"finish-args-share-ipc-conditional-with-x11"},
            set(),
        ),
        (
            ["--share-if=ipc:!has-wayland", "--socket=wayland"],
            {"finish-args-share-ipc-conditional-without-x11-fallback"},
            set(),
        ),
        (
            ["--share-if=ipc:!has-wayland", "--socket=wayland", "--socket=fallback-x11"],
            set(),
            set(),
        ),
    ],
)
def test_manifest_share_ipc_conditional(
    finish_args: list[str], errors: set[str], warnings: set[str]
) -> None:
    check = FinishArgsCheck()
    check.check_manifest({"finish-args": finish_args})
    assert {e for e in check.errors if "ipc" in e} == errors
    assert {w for w in check.warnings if "ipc" in w} == warnings


def test_manifest_finish_args_fs_negative() -> None:
    ret = run_checks("tests/manifests/finish_args_fs_negative.json")
    found_errors = set(ret["errors"])
    absents = {
        "finish-args-full-home-config-access",
        "finish-args-full-home-cache-access",
        "finish-args-full-home-local-access",
        "finish-args-full-home-local-share-access",
    }
    for err in absents:
        assert err not in found_errors


def test_manifest_finish_args_new_metadata() -> None:
    ret = run_checks("tests/manifests/finish_args-new-metadata.json")
    found_errors = set(ret["errors"])
    errors = {
        "finish-args-insufficient-required-flatpak",
    }
    for err in errors:
        assert err in found_errors


def test_manifest_finish_args_issue_wayland_x11() -> None:
    ret = run_checks("tests/manifests/finish_args-wayland-x11.json")
    assert "finish-args-contains-both-x11-and-wayland" in set(ret["warnings"])


def test_manifest_finish_args_incorrect_secret_talk_name() -> None:
    ret = run_checks("tests/manifests/finish_args-incorrect_secrets-talk-name.json")
    found_errors = set(ret["errors"])
    assert "finish-args-incorrect-secret-service-talk-name" in found_errors


def test_manifest_display_stuff() -> None:
    absents = {
        "finish-args-fallback-x11-without-wayland",
    }

    for file in (
        "display-supported2.json",
        "display-supported3.json",
    ):
        ret = run_checks(f"tests/manifests/{file}")
        found_errors = set(ret["errors"])
        for a in absents:
            assert a not in found_errors

    ret = run_checks("tests/manifests/display-only-wayland.json")
    assert "finish-args-only-wayland" in set(ret["warnings"])


def test_manifest_finish_args_empty() -> None:
    ret = run_checks("tests/manifests/finish_args_empty.json")
    found_errors = set(ret["errors"])
    assert "finish-args-not-defined" not in found_errors

    ret = run_checks("tests/manifests/finish_args_missing.json")
    found_errors = set(ret["errors"])
    assert "finish-args-not-defined" in found_errors


def test_manifest_modules(monkeypatch: MonkeyPatch) -> None:
    errors = {
        "module-module1-source-sha1-deprecated",
        "module-module1-cleanup-debug",
        "module-module1-source-dir-not-allowed",
    }

    # Source dir not allowed only in flathub context.
    monkeypatch.setenv("REPO", "https://github.com/flathub/org.flatpak.Builder")
    ret = run_checks("tests/manifests/modules.json")
    found_errors = set(ret["errors"])

    assert "appid-unprefixed-bundled-extension-org.flathub.example.BundledExtension" in found_errors
    assert (
        "appid-unprefixed-bundled-extension-org.flathub.modules.BundledExtension"
        not in found_errors
    )
    assert (
        "appid-unprefixed-bundled-extension-org.freedesktop.LinuxAudio.Plugins.sample"
        not in found_errors
    )
    for i in errors:
        assert i in found_errors


def test_manifest_modules_git_allowed() -> None:
    ret = run_checks("tests/manifests/modules_git_allowed.json")
    found_errors = set(ret["errors"])
    assert not [x for x in found_errors if x.startswith("module-")]


def test_manifest_modules_git_disallowed() -> None:
    ret = run_checks("tests/manifests/modules_git_disallowed.json")
    errors = {
        "module-module1-source-git-no-url",
        "module-module2-source-git-no-url",
        "module-module3-source-git-url-not-http",
        "module-module4-source-git-no-tag-commit-branch",
        "module-module5-source-git-branch",
        "module-module6-multiple-git-sources-stacked",
    }
    found_errors = set(ret["errors"])
    for e in errors:
        assert e in found_errors

    warnings = {
        "module-module3-source-git-no-commit-with-tag",
    }
    found_warnings = set(ret["warnings"])
    for w in warnings:
        assert w in found_warnings


def test_manifest_exceptions() -> None:
    ret = run_checks("tests/manifests/exceptions.json", enable_exceptions=True)
    found_errors = ret["errors"]
    found_warnings = ret.get("warnings", [])

    assert "appid-filename-mismatch" not in found_errors
    assert "toplevel-no-command" not in found_errors
    assert "flathub-json-deprecated-i386-arch-included" not in found_warnings


def test_manifest_exceptions_wildcard() -> None:
    ret = run_checks("tests/manifests/exceptions_wildcard.json", enable_exceptions=True)
    assert ret == {}


def test_manifest_xdg_dir_finish_arg() -> None:
    ret = run_checks("tests/manifests/xdg-dirs-access.json")
    errors = {
        "finish-args-arbitrary-xdg-config-ro-access",
        "finish-args-arbitrary-xdg-cache-ro-access",
        "finish-args-arbitrary-xdg-data-ro-access",
        "finish-args-arbitrary-xdg-config-rw-access",
        "finish-args-arbitrary-xdg-cache-rw-access",
        "finish-args-arbitrary-xdg-data-rw-access",
        "finish-args-arbitrary-xdg-config-create-access",
        "finish-args-arbitrary-xdg-cache-create-access",
        "finish-args-arbitrary-xdg-data-create-access",
    }
    found_errors = ret["errors"]
    for e in errors:
        assert e in found_errors


def test_manifest_nightly_checker() -> None:
    ret = run_checks("tests/manifests/module-nightly-x-checker.json")
    found_errors = ret["errors"]
    errors = {
        "module-module1-checker-tracks-commits",
    }
    for e in errors:
        assert e in found_errors


def test_manifest_symlink() -> None:
    ret = run_checks("tests/manifests/symlinks/symlink.json")
    found_errors = ret["errors"]
    assert "manifest-file-is-symlink" in found_errors
    ret = run_checks("tests/manifests/symlinks/source.json")
    found_errors = ret["errors"]
    assert "manifest-file-is-symlink" not in found_errors


@patch("flatpak_builder_lint.domainutils.get_eol_runtimes_on_flathub")
@patch("flatpak_builder_lint.domainutils.get_active_runtimes_on_flathub")
def test_manifest_eol_runtime(mock_active: MagicMock, mock_eol: MagicMock) -> None:
    mock_active.return_value = {
        "org.gnome.Platform//45",
        "org.gnome.Sdk//45",
        "org.gnome.Platform//46",
    }
    mock_eol.return_value = {
        "org.gnome.Sdk//40",
    }

    ret = run_checks("tests/manifests/eol_runtime.json")
    found_errors = ret["errors"]
    assert "runtime-is-eol-org.gnome.Sdk-40" in found_errors


@patch("flatpak_builder_lint.domainutils.get_eol_runtimes_on_flathub")
@patch("flatpak_builder_lint.domainutils.get_active_runtimes_on_flathub")
def test_manifest_runtime_update_available(
    mock_active: MagicMock,
    mock_eol: MagicMock,
) -> None:
    mock_eol.return_value = set()

    mock_active.return_value = {
        "org.gnome.Platform//45",
        "org.gnome.Platform//46",
        "org.gnome.Sdk//45",
        "org.gnome.Sdk//46",
    }

    ret = run_checks("tests/manifests/eol_runtime.json")

    found_warnings = set(ret.get("warnings", []))
    found_errors = set(ret.get("errors", []))

    assert "runtime-update-available-to-org.gnome.Sdk-46" in found_warnings
    assert "runtime-is-eol-org.gnome.Sdk-40" not in found_errors


def test_manifest_in_git_repo(tmp_testdir: str) -> None:
    repo_path = os.path.abspath(os.path.join(tmp_testdir, "tests", "manifests", "git-repo-checks"))
    create_large_file(repo_path, 30)
    create_git_repo(repo_path)
    ret = run_checks("tests/manifests/git-repo-checks/git-repo-checks.json")
    found_errors = set(ret["errors"])
    errors = {
        "external-gitmodule-url-found",
        "manifest-directory-too-large",
    }
    for err in errors:
        assert err in found_errors

    from flatpak_builder_lint import gitutils, manifest  # noqa: PLC0415

    manifest.show_manifest.cache_clear()
    gitutils.is_git_directory.cache_clear()
    gitutils.get_git_toplevel.cache_clear()
    gitutils.get_github_repo_namespace.cache_clear()
    gitutils.get_repo_tree_size.cache_clear()

    set_git_remote_url(repo_path, "https://example.org/foobar.git")
    ret = run_checks("tests/manifests/git-repo-checks/git-repo-checks.json")
    found_errors = set(ret["errors"])
    for err in errors:
        assert err not in found_errors


def test_manifest_unknown_properties() -> None:
    ret = run_checks("tests/manifests/unknown-properties-1.json")
    found_errors = ret["errors"]
    assert "manifest-unknown-properties" in found_errors
    ret = run_checks("tests/manifests/unknown-properties-2.json")
    found_errors = ret["errors"]
    assert "manifest-unknown-properties" not in found_errors


def test_manifest_json_warnings() -> None:
    ret = run_checks("tests/manifests/com.example.json_warnings.json")
    found_errors = ret["errors"]
    assert "manifest-json-warnings" in found_errors


def test_manifest_yaml() -> None:
    ret = run_checks("tests/manifests/yaml/invalid/manfiest-invalid.yml")
    found_errors = ret["errors"]
    assert "manifest-invalid-yaml" in found_errors
    ret = run_checks("tests/manifests/yaml/valid/manfiest-valid.yml")
    found_errors = ret["errors"]
    assert "manifest-invalid-yaml" not in found_errors


def test_manifest_json() -> None:
    invalid_path = "tests/manifests/json/invalid/org.gnome.Totem.json"
    valid_path = "tests/manifests/json/valid/org.kde.peruse.json"

    fixed_today = datetime(2026, 12, 30, tzinfo=timezone.utc)

    mock_datetime = MagicMock()
    mock_datetime.now.return_value = fixed_today

    with (
        patch(
            "flatpak_builder_lint.policy.datetime",
            mock_datetime,
        ),
        patch(
            "flatpak_builder_lint.policy.TimedSeverityPolicy.is_enforced",
            return_value=False,
        ),
    ):
        ret = run_checks(invalid_path)

        assert "manifest-invalid-json" in ret["warnings"]
        assert "manifest-invalid-json" not in ret.get("errors", set())

        info = ret["info"]
        assert any("manifest-invalid-json:" in msg for msg in info)
        assert any("will become an error after" in msg for msg in info)
        assert any("'1' day remaining" in msg for msg in info)
        assert any("Manifest(s) must be valid JSON per RFC 7159" in msg for msg in info)

    mock_datetime = MagicMock()
    mock_datetime.now.return_value = fixed_today

    with (
        patch(
            "flatpak_builder_lint.policy.datetime",
            mock_datetime,
        ),
        patch(
            "flatpak_builder_lint.policy.TimedSeverityPolicy.is_enforced",
            return_value=True,
        ),
    ):
        ret = run_checks(invalid_path)

        assert "manifest-invalid-json" in ret["errors"]
        assert "manifest-invalid-json" not in ret.get("warnings", set())

    ret = run_checks(valid_path)

    assert "manifest-invalid-json" not in ret.get("errors", set())
    assert "manifest-invalid-json" not in ret.get("warnings", set())


def test_manifest_build_network_access(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("REPO", "https://github.com/flathub/org.flatpak.Builder")
    ret = run_checks("tests/manifests/network_access.json")
    found_errors = ret["errors"]
    errors = {
        "manifest-toplevel-build-network-access",
        "module-abracadabra-build-network-access",
    }
    for e in errors:
        assert e in found_errors


def test_manifest_finish_args_conditional_permissions() -> None:
    cases = [
        (
            "tests/manifests/finish_args_invalid_conditional_permission.json",
            {
                "finish-args-conditional-permission-not-allowed-if-network-true",
            },
            set(),
        ),
        (
            "tests/manifests/finish_args_conditional_input_without_input_device.json",
            {
                "finish-args-conditional-permission-input-no-restriction",
            },
            set(),
        ),
        (
            "tests/manifests/finish_args_conditional_usb_without_usb_device.json",
            {
                "finish-args-conditional-permission-usb-no-restriction",
            },
            set(),
        ),
        (
            "tests/manifests/finish_args_conditional_input_skips_legacy_errors.json",
            set(),
            {
                "finish-args-no-required-flatpak",
                "finish-args-insufficient-required-flatpak",
                "finish-args-has-dev-input",
            },
        ),
        (
            "tests/manifests/finish_args_conditional_usb_skips_legacy_errors.json",
            set(),
            {
                "finish-args-no-required-flatpak",
                "finish-args-insufficient-required-flatpak",
                "finish-args-has-dev-usb",
            },
        ),
    ]

    for manifest, expected, absents in cases:
        ret = run_checks(manifest)
        found_errors = set(ret["errors"])

        assert expected.issubset(found_errors)

        for err in absents:
            assert err not in found_errors
