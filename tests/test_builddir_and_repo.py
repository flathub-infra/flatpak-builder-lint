import gzip
import os
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from pytest import MonkeyPatch

from tests.testlib import (
    create_app_icon,
    create_catalogue,
    create_catalogue_icon,
    create_elf,
    create_file,
    move_files,
    run_checks,
)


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


def rc(
    path: str,
    check_type: str,
    tmp_testdir: str,
) -> dict[str, Any]:
    return run_checks(path, check_type, tmp_root=tmp_testdir)


MANIFEST_URL = (
    "https://raw.githubusercontent.com/Ghost/wwww/master/"
    "org.flathub.appstream_manifest_url_unreachable.yml"
)


def manifest_url_calls(mock_check_url: MagicMock) -> list[Any]:
    return [call for call in mock_check_url.call_args_list if MANIFEST_URL in call.args]


def test_appid(check_type: str, tmp_testdir: str) -> None:
    errors = {"appid-ends-with-lowercase-desktop", "appid-uses-code-hosting-domain"}
    ret = rc("tests/builddir/appid", check_type, tmp_testdir)
    found_errors = set(ret["errors"])
    assert errors.issubset(found_errors)
    assert "appstream-metainfo-missing" in found_errors


def test_url_not_reachable(
    check_type: str, tmp_testdir: str, mock_domainutils: dict[str, MagicMock]
) -> None:
    mock_domainutils["check_url"].return_value = (False, "Status: 404 | Body: Not Found")
    mock_domainutils["is_app_on_flathub_summary"].return_value = False

    ret = rc("tests/builddir/wrong-rdns-appid", check_type, tmp_testdir)
    assert "appid-url-not-reachable" in set(ret["errors"])


def test_finish_args(check_type: str, tmp_testdir: str) -> None:
    errors = {
        "finish-args-arbitrary-dbus-access",
        "finish-args-incorrect-dbus-gvfs",
        "finish-args-wildcard-freedesktop-talk-name",
        "finish-args-portal-talk-name",
        "finish-args-absolute-run-media-path",
        "finish-args-has-nodevice-dri",
        "finish-args-has-unshare-network",
        "finish-args-has-nosocket-cups",
        "finish-args-freedesktop-dbus-talk-name",
        "finish-args-freedesktop-dbus-system-talk-name",
        "finish-args-x11-without-ipc",
        "finish-args-legacy-icon-folder-permission",
        "finish-args-legacy-font-folder-permission",
        "finish-args-incorrect-theme-folder-permission",
        "finish-args-uses-no-talk-name",
        "finish-args-plasmashell-talk-name",
        "finish-args-system-own-name-wildcard-org.gnome",
        "finish-args-full-home-cache-access",
        "finish-args-full-home-local-access",
        "finish-args-host-root-filesystem-access",
        "finish-args-unnecessary-appid-own-name",
        "finish-args-unnecessary-appid-mpris-own-name",
        "finish-args-mpris-flatpak-id-talk-name",
    }
    expected_absents = {
        "finish-args-has-nodevice-shm",
        "finish-args-has-nosocket-fallback-x11",
    }

    ret = rc("tests/builddir/finish_args", check_type, tmp_testdir)
    found_errors = set(ret["errors"])

    assert errors.issubset(found_errors)
    for a in expected_absents:
        assert a not in found_errors
    for err in found_errors:
        assert not err.startswith("finish-args-arbitrary-xdg-")
    assert "finish-args-flatpak-spawn-access" in set(ret["warnings"])


def test_finish_args_new_metadata(check_type: str, tmp_testdir: str) -> None:
    ret = rc("tests/builddir/finish_args_new_metadata", check_type, tmp_testdir)
    assert "finish-args-no-required-flatpak" in set(ret["errors"])


def test_finish_args_conditional_ipc(check_type: str, tmp_testdir: str) -> None:
    ret = rc("tests/builddir/finish_args_conditional_ipc", check_type, tmp_testdir)
    assert "finish-args-share-ipc-and-conditional" not in set(ret["errors"])
    assert "finish-args-share-ipc-should-use-conditional-with-fallback-x11" not in set(
        ret.get("warnings", [])
    )


def test_finish_args_share_ipc_fallback_x11(check_type: str, tmp_testdir: str) -> None:
    ret = rc("tests/builddir/finish_args_share_ipc_fallback_x11", check_type, tmp_testdir)
    assert "finish-args-share-ipc-should-use-conditional-with-fallback-x11" in set(ret["warnings"])


def test_display_supported(check_type: str, tmp_testdir: str) -> None:
    absents = {"finish-args-fallback-x11-without-wayland"}
    ret = rc("tests/builddir/display-supported", check_type, tmp_testdir)
    found_errors = set(ret["errors"])
    for a in absents:
        assert a not in found_errors


def test_finish_args_missing(check_type: str, tmp_testdir: str) -> None:
    ret = rc("tests/builddir/finish_args_missing", check_type, tmp_testdir)
    assert "finish-args-not-defined" in set(ret["errors"])


def test_flathub_json(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/flathub_json"
    move_files(testdir)

    with patch(
        "flatpak_builder_lint.checks.flathub_json.domainutils.get_all_flatpak_ids_on_flathub",
        return_value={"org.example.foo"},
    ):
        ret = rc(testdir, check_type, tmp_testdir)

    assert "flathub-json-skip-appstream-check" in set(ret["errors"])


def test_console(check_type: str, tmp_testdir: str) -> None:
    errors = {
        "finish-args-not-defined",
        "desktop-file-exec-key-absent",
        "desktop-file-is-hidden",
        "desktop-file-terminal-key-not-true",
    }
    testdir = "tests/builddir/console"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.example.console.xml")
    ret = rc(testdir, check_type, tmp_testdir)
    found_errors = set(ret["errors"])
    assert "appstream-unsupported-component-type" not in found_errors
    assert errors == found_errors


def test_appstream_unsupported_ctype(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/appstream-unsupported-ctype"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream_unsupported_ctype.xml")
    ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-unsupported-component-type" in set(ret["errors"])


def test_metadata_spaces(check_type: str, tmp_testdir: str) -> None:
    rc("tests/builddir/metadata-spaces", check_type, tmp_testdir)


def test_desktop_file(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/desktop-file"
    move_files(testdir)
    icons = ["com.github.flathub_infra.desktop-file.Devel.png", "org.flathub.foo.png"]
    create_catalogue(testdir, "com.github.flathub_infra.desktop-file.xml")
    for i in icons:
        create_app_icon(testdir, i)
    ret = rc(testdir, check_type, tmp_testdir)
    errors = {
        "desktop-file-icon-key-wrong-value",
        "desktop-file-is-hidden",
        "desktop-file-exec-has-flatpak-run",
        "desktop-file-icon-not-installed",
        "desktop-file-low-quality-category",
    }
    found_errors = set(ret["errors"])
    for err in errors:
        assert err in found_errors
    assert "appstream-missing-categories" not in found_errors


def test_misplaced_icons(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/misplaced-icons"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.example.misplaced-icons.xml")
    create_catalogue_icon(testdir, "org.flathub.example.misplaced-icons.png")
    create_app_icon(
        testdir, "org.flathub.example.misplaced-icons.png", scalable=True, hicolor=False
    )
    create_app_icon(testdir, "org.flathub.example.misplaced-icons.svg")
    ret = rc(testdir, check_type, tmp_testdir)
    found_errors = set(ret["errors"])
    assert "non-png-icon-in-hicolor-size-folder" in found_errors
    assert "non-svg-icon-in-scalable-folder" in found_errors


def test_quality_guidelines(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/appdata-quality"
    move_files(testdir)
    create_catalogue(testdir, "com.github.flathub.appdata-quality.xml")
    create_app_icon(testdir, "foo")
    ret = rc(testdir, check_type, tmp_testdir)
    found_errors = set(ret["errors"])
    # found_warnings = set(ret["warnings"])
    for e in (
        "appstream-missing-developer-name",
        "appstream-missing-project-license",
        "no-exportable-icon-installed",
        "appstream-launchable-file-missing",
    ):
        assert e in found_errors
    # assert "appstream-screenshot-missing-caption" in found_warnings
    # If present, it means a metainfo file that was validating
    # correctly broke and that should be fixed
    for e in (
        "appstream-failed-validation",
        "appstream-id-mismatch-flatpak-id",
        "metainfo-missing-launchable-tag",
    ):
        assert e not in found_errors


def test_broken_icon(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/appstream-broken-icon"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream_broken_icon.xml")
    create_file(os.path.join(testdir, "files/share/applications"), "org.foo.test.desktop")
    ret = rc(testdir, check_type, tmp_testdir)
    found_errors = set(ret["errors"])
    # found_warnings = set(ret["warnings"])
    for e in (
        # Expected failure with appstreamcli validate
        "appstream-failed-validation",
        "no-exportable-icon-installed",
        "metainfo-launchable-tag-wrong-value",
        "finish-args-not-defined",
        "desktop-file-not-installed",
    ):
        assert e in found_errors
    assert "appid-url-check-internal-error" not in found_errors
    # assert "appstream-missing-vcs-browser-url" in found_warnings


def test_broken_remote_icon(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/appstream-broken-remote-icon"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream_broken_remote_icon.xml")
    create_catalogue_icon(testdir, "org.flathub.appstream_broken_remote_icon.png")
    ret = rc(testdir, check_type, tmp_testdir)
    found_errors = set(ret["errors"])
    assert "appstream-remote-icon-not-mirrored" in found_errors
    assert "appstream-missing-categories" in found_errors
    assert "metainfo-launchable-tag-wrong-value" not in found_errors


def test_appstream_missing_launchable(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/appstream-missing-launchable"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream_missing_launchable.xml")
    ret = rc(testdir, check_type, tmp_testdir)
    assert "metainfo-missing-launchable-tag" in set(ret["errors"])


def test_appstream_no_icon_file(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/appstream-no-icon-file"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream_no_icon_file.xml")
    ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-missing-icon-file" in set(ret["errors"])


def test_appstream_icon_key_no_type(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/appstream-icon-key-no-type"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream_icon_key_no_type.xml")
    create_catalogue_icon(testdir, "org.flathub.appstream_icon_key_no_type.png")
    ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-icon-key-no-type" in set(ret["errors"])
    assert ret.get("warnings", []) == []


def test_min_success_metadata(check_type: str, tmp_testdir: str) -> None:
    # Illustrate the minimum metadata required to pass linter
    # These should not be broken
    for builddir in (
        "org.electronjs.Electron200.BaseApp",
        "org.gtk.Gtk33theme.Helium-dark",
        "org.flathub.gui",
    ):
        testdir = f"tests/builddir/min_success_metadata/{builddir}"

        if builddir == "org.flathub.gui":
            move_files(testdir)
            create_catalogue(testdir, "org.flathub.gui.xml")
            create_app_icon(testdir, "org.flathub.gui.png")
            create_catalogue_icon(testdir, "org.flathub.gui.png")
            create_file(os.path.join(testdir, "screenshots"), "org.flathub.gui-screenshot.png")

        ret = rc(testdir, check_type, tmp_testdir)
        assert "errors" not in ret

    cli_testdir = "tests/builddir/min_success_metadata/org.flathub.cli"
    move_files(cli_testdir)
    create_catalogue(cli_testdir, "org.flathub.cli.xml")
    ret = rc(cli_testdir, check_type, tmp_testdir)
    found_errors = set(ret["errors"])
    # CLI applications are allowed to have no finish-args with exceptions
    assert len(found_errors - {"finish-args-not-defined"}) == 0
    for n in (
        "appid-too-many-components-for-app",
        "metainfo-missing-launchable-tag",
        "appid-url-check-internal-error",
        "appid-url-not-reachable",
        "appstream-no-flathub-manifest-key",
        "appstream-flathub-manifest-url-not-reachable",
    ):
        assert n not in found_errors


def test_aps_cid_mismatch_flatpak_id(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/appstream-cid-mismatch-flatpak-id"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream-cid-mismatch-flatpak-id.xml")
    ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-id-mismatch-flatpak-id" in set(ret["errors"])


def test_xdg_dir_access(check_type: str, tmp_testdir: str) -> None:
    ret = rc("tests/builddir/finish_args_xdg_dirs", check_type, tmp_testdir)
    found_errors = set(ret["errors"])
    for e in (
        "finish-args-arbitrary-xdg-config-ro-access",
        "finish-args-arbitrary-xdg-cache-ro-access",
        "finish-args-arbitrary-xdg-data-ro-access",
        "finish-args-arbitrary-xdg-config-rw-access",
        "finish-args-arbitrary-xdg-cache-rw-access",
        "finish-args-arbitrary-xdg-data-rw-access",
        "finish-args-arbitrary-xdg-config-create-access",
        "finish-args-arbitrary-xdg-cache-create-access",
        "finish-args-arbitrary-xdg-data-create-access",
    ):
        assert e in found_errors


def test_appstream_missing_timestamp(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/appstream-missing-timestamp"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream_no_timestamp.xml")
    ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-release-tag-missing-timestamp" in set(ret["errors"])


def test_appstream_svg_screenshot(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/svg-screenshot"
    move_files(testdir)
    create_catalogue(testdir, "com.github.flathub.svg_screenshot.xml")
    ret = rc(testdir, check_type, tmp_testdir)
    assert "metainfo-svg-screenshots" in set(ret["errors"])


@patch("flatpak_builder_lint.domainutils.get_active_runtimes_on_flathub")
@patch("flatpak_builder_lint.domainutils.get_eol_runtimes_on_flathub")
def test_builddir_eol_runtime(
    mock_eol: MagicMock,
    mock_active: MagicMock,
    check_type: str,
    tmp_testdir: str,
) -> None:
    mock_eol.return_value = {"org.freedesktop.Platform//18.08"}
    mock_active.return_value = {"org.freedesktop.Platform//23.08"}

    testdir = "tests/builddir/eol_runtime"
    move_files(testdir)
    ret = rc(testdir, check_type, tmp_testdir)

    found_errors = set(ret["errors"])
    assert "runtime-is-eol-org.freedesktop.Platform-18.08" in found_errors


@patch("flatpak_builder_lint.domainutils.get_active_runtimes_on_flathub")
@patch("flatpak_builder_lint.domainutils.get_eol_runtimes_on_flathub")
def test_builddir_runtime_update_available(
    mock_eol: MagicMock,
    mock_active: MagicMock,
    check_type: str,
    tmp_testdir: str,
) -> None:
    mock_eol.return_value = set()

    mock_active.return_value = {
        "org.freedesktop.Platform//22.08",
        "org.freedesktop.Platform//23.08",
    }

    testdir = "tests/builddir/eol_runtime"
    move_files(testdir)

    ret = rc(testdir, check_type, tmp_testdir)

    found_warnings = set(ret.get("warnings", []))
    found_errors = set(ret.get("errors", []))

    assert "runtime-update-available-to-org.freedesktop.Platform-23.08" in found_warnings
    assert not any(e.startswith("runtime-is-eol") for e in found_errors)


# ELF check is disabled for repo check
# in flatpak_builder_lint/checks/elfarch.py
def test_wrong_elf_arch(tmp_testdir: str) -> None:
    testdir = "tests/builddir/wrong-elf-arch"
    create_elf(testdir, "aarch64")
    create_elf(testdir, "riscv64", "test2.elf")
    ret = rc(testdir, "builddir", tmp_testdir)
    found_errors = set(ret["errors"])
    assert "elf-arch-not-found" in found_errors


def test_appstream_manifest_url_unreachable(
    check_type: str, tmp_testdir: str, mock_domainutils: dict[str, MagicMock]
) -> None:
    mock_domainutils["check_url"].return_value = (False, "Status: 404 | Body: Not Found")
    with patch("flatpak_builder_lint.checks.flatmanager.is_direct_upload_build", return_value=True):
        testdir = "tests/builddir/appstream-manifest-url-unreachable"
        move_files(testdir)
        create_catalogue(testdir, "org.flathub.appstream_manifest_url_unreachable.xml")
        ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-flathub-manifest-url-not-reachable" in set(ret["errors"])


def test_appstream_manifest_url_checked_for_direct_upload(
    check_type: str, tmp_testdir: str, mock_domainutils: dict[str, MagicMock]
) -> None:
    mock_domainutils["check_url"].return_value = (True, None)
    with patch("flatpak_builder_lint.checks.flatmanager.is_direct_upload_build", return_value=True):
        testdir = "tests/builddir/appstream-manifest-url-unreachable"
        move_files(testdir)
        create_catalogue(testdir, "org.flathub.appstream_manifest_url_unreachable.xml")
        ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-flathub-manifest-url-not-reachable" not in set(ret.get("errors", []))
    assert manifest_url_calls(mock_domainutils["check_url"])


@pytest.fixture
def flathub_pipeline(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr("flatpak_builder_lint.config.is_flathub_pipeline", lambda: True)


@pytest.mark.usefixtures("flathub_pipeline")
def test_appstream_manifest_key_rejected_for_non_direct_upload(
    check_type: str, tmp_testdir: str, mock_domainutils: dict[str, MagicMock]
) -> None:
    with patch(
        "flatpak_builder_lint.checks.flatmanager.is_direct_upload_build", return_value=False
    ):
        testdir = "tests/builddir/appstream-manifest-url-unreachable"
        move_files(testdir)
        create_catalogue(testdir, "org.flathub.appstream_manifest_url_unreachable.xml")
        ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-flathub-manifest-key-not-allowed" in set(ret["errors"])
    assert not manifest_url_calls(mock_domainutils["check_url"])


@pytest.mark.usefixtures("flathub_pipeline")
def test_appstream_manifest_key_mixed_case_rejected(
    check_type: str, tmp_testdir: str, mock_domainutils: dict[str, MagicMock]
) -> None:
    testdir = "tests/builddir/appstream-manifest-url-unreachable"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream_manifest_url_unreachable.xml")
    xml_path = os.path.join(
        testdir, "files/share/app-info/xmls/org.flathub.appstream_manifest_url_unreachable.xml.gz"
    )
    with gzip.open(xml_path, "rt") as f:
        xml = f.read()
    with gzip.open(xml_path, "wt") as f:
        f.write(xml.replace("flathub::manifest", "flathub::Manifest"))

    with patch(
        "flatpak_builder_lint.checks.flatmanager.is_direct_upload_build", return_value=False
    ):
        ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-flathub-manifest-key-not-allowed" in set(ret["errors"])
    assert not manifest_url_calls(mock_domainutils["check_url"])


@pytest.mark.usefixtures("flathub_pipeline")
def test_appstream_manifest_key_rejected_when_provenance_unknown(
    check_type: str, tmp_testdir: str, mock_domainutils: dict[str, MagicMock]
) -> None:
    with patch(
        "flatpak_builder_lint.checks.flatmanager.get_build_extended", return_value=None
    ) as mock_build:
        testdir = "tests/builddir/appstream-manifest-url-unreachable"
        move_files(testdir)
        create_catalogue(testdir, "org.flathub.appstream_manifest_url_unreachable.xml")
        ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-flathub-manifest-key-not-allowed" in set(ret["errors"])
    assert not manifest_url_calls(mock_domainutils["check_url"])
    assert mock_build.called


def test_appstream_manifest_url_checked_outside_flathub_pipeline(
    check_type: str,
    tmp_testdir: str,
    mock_domainutils: dict[str, MagicMock],
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.delenv("REPO", raising=False)
    monkeypatch.delenv("FLAT_MANAGER_BUILD_ID", raising=False)
    mock_domainutils["check_url"].return_value = (False, "Status: 404 | Body: Not Found")
    testdir = "tests/builddir/appstream-manifest-url-unreachable"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream_manifest_url_unreachable.xml")
    ret = rc(testdir, check_type, tmp_testdir)
    errors = set(ret["errors"])
    assert "appstream-flathub-manifest-key-not-allowed" not in errors
    assert "appstream-flathub-manifest-url-not-reachable" in errors


def test_appstream_manifest_key_absent_is_allowed_for_non_direct_upload(
    check_type: str, tmp_testdir: str
) -> None:
    testdir = "tests/builddir/appstream-manifest-key-absent"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream_manifest_key_absent.xml")

    with patch(
        "flatpak_builder_lint.checks.flatmanager.is_direct_upload_build", return_value=False
    ):
        ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-flathub-manifest-key-not-allowed" not in set(ret.get("errors", []))


def test_appstream_proprietary_license_url(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/appstream-proprietary-license"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream-proprietary-license.xml")
    ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-proprietary-license-missing-url" in set(ret["errors"])

    testdir = "tests/builddir/appstream-proprietary-license-with-url"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream-proprietary-license-with-url.xml")
    ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-proprietary-license-missing-url" not in set(ret["errors"])


def test_appstream_proprietary_license_url_addon(check_type: str, tmp_testdir: str) -> None:
    testdir = "tests/builddir/appstream-proprietary-license-addon"
    move_files(testdir)
    create_catalogue(testdir, "org.flathub.appstream-proprietary-license-addon.xml")
    ret = rc(testdir, check_type, tmp_testdir)
    assert "appstream-proprietary-license-missing-url" in set(ret["errors"])


def test_finish_args_conditional_permissions(
    check_type: str,
    tmp_testdir: str,
) -> None:
    cases = [
        (
            "tests/builddir/finish_args_invalid_conditional_permission",
            {
                "finish-args-conditional-permission-not-allowed-if-network-true",
            },
            set(),
        ),
        (
            "tests/builddir/finish_args_conditional_input_without_input_device",
            {
                "finish-args-conditional-permission-input-no-restriction",
            },
            set(),
        ),
        (
            "tests/builddir/finish_args_conditional_usb_without_usb_device",
            {
                "finish-args-conditional-permission-usb-no-restriction",
            },
            set(),
        ),
        (
            "tests/builddir/finish_args_conditional_input_skips_legacy_errors",
            set(),
            {
                "finish-args-no-required-flatpak",
                "finish-args-insufficient-required-flatpak",
                "finish-args-has-dev-input",
            },
        ),
        (
            "tests/builddir/finish_args_conditional_usb_skips_legacy_errors",
            set(),
            {
                "finish-args-no-required-flatpak",
                "finish-args-insufficient-required-flatpak",
                "finish-args-has-dev-usb",
            },
        ),
    ]

    for manifest, expected, absents in cases:
        ret = rc(manifest, check_type, tmp_testdir)
        found_errors = set(ret["errors"])

        assert expected.issubset(found_errors)

        for err in absents:
            assert err not in found_errors
