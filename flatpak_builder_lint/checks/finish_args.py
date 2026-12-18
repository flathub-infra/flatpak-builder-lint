import re
import tempfile
from collections import defaultdict
from collections.abc import Mapping
from typing import Any

import gi

from .. import builddir, config, ostree
from . import Check

gi.require_version("AppStream", "1.0")
from gi.repository import AppStream  # noqa: E402


def _fs_value_matches_prefix(input_path: str, prefix: str, subdirs: bool = True) -> bool:
    if subdirs:
        pattern = rf"^{re.escape(prefix)}(?:/.*)?(?::(create|rw|ro))?$"
    else:
        pattern = rf"^{re.escape(prefix)}/?(?::(create|rw|ro))?$"

    return re.match(pattern, input_path) is not None


class FinishArgsCheck(Check):
    def _validate(self, appid: str | None, finish_args: dict[str, set[str]]) -> None:
        init_ver = finish_args.get("required-flatpak")
        flatpak_version = None
        if init_ver is not None:
            flatpak_version = next(iter(init_ver))

        allowed_cond_perms = {
            "if:all:!has-input-device": "fallback-dev-input-to-dev-all",
            "if:all:!has-usb-device": "fallback-dev-usb-to-dev-all",
            "if:usb:!has-usb-portal": "fallback-dev-usb-to-usb-portal",
            "if:x11:!has-wayland": "fallback-socket-x11-if-not-wayland",
            "if:ipc:!has-wayland": "fallback-share-ipc-if-not-wayland",
        }

        cond_perms = {
            cond
            for section in ("socket", "share", "device", "features")
            for cond in finish_args.get(section, [])
            if cond.startswith("if:") and cond.count(":") == 2
        }

        invalid_cond_perms = cond_perms - allowed_cond_perms.keys()

        for perm in invalid_cond_perms:
            normalized = perm.replace("!", "not-").replace(":", "-")

            self.errors.add(f"finish-args-conditional-permission-not-allowed-{normalized}")

        present_cond_perm_idents = {
            allowed_cond_perms[perm] for perm in cond_perms if perm in allowed_cond_perms
        }

        if "fallback-x11" in finish_args["socket"]:
            self.warnings.add("finish-args-fallback-x11-should-use-conditional")
            self.info.add(
                "finish-args-fallback-x11-should-use-conditional: Switch to"
                + " `--socket-if=x11:!has-wayland` instead of `--socket=x11`."
            )

        if (
            "ipc" in finish_args["share"] 
            and (
                "fallback-socket-x11-if-not-wayland" in present_cond_perm_idents 
                or "fallback-x11" in finish_args["socket"]
            )
        ):
            self.warnings.add("finish-args-share-ipc-should-use-conditional-with-x11")
            self.info.add(
                "finish-args-share-ipc-should-use-conditional-with-x11: Switch to"
                + " `--share-if=ipc:!has-wayland` instead of `--share=ipc`"
                + " if `--share=ipc` is used for X11 only"
            )

        if "fallback-socket-x11-if-not-wayland" in present_cond_perm_idents:
            if "x11" in finish_args["socket"]:
                self.errors.add("finish-args-socket-x11-and-conditional")
                self.info.add(
                    "finish-args-socket-x11-and-conditional: socket=x11" 
                    + " overrides the conditional. Remove one, depending on"
                    + " the intent"
                )

            if "fallback-share-ipc-if-not-wayland" not in present_cond_perm_idents:
                self.errors.add("finish-args-x11-conditional-without-ipc-fallback")
                self.info.add(
                    "finish-args-x11-conditional-without-ipc-fallback:"
                    + " Add `--share-if=ipc:!has-wayland`"
                )

        if (
            "fallback-dev-input-to-dev-all" in present_cond_perm_idents
            and "input" not in finish_args["device"]
        ):
            self.errors.add("finish-args-conditional-permission-input-no-restriction")

        if (
            "fallback-dev-usb-to-dev-all" in present_cond_perm_idents
            and "usb" not in finish_args["device"]
        ):
            self.errors.add("finish-args-conditional-permission-usb-no-restriction")

        if "x11" in finish_args["socket"] and "fallback-x11" in finish_args["socket"]:
            self.errors.add("finish-args-contains-both-x11-and-fallback")

        if "x11" in finish_args["socket"] and "wayland" in finish_args["socket"]:
            self.warnings.add("finish-args-contains-both-x11-and-wayland")

        if (
            "x11" in finish_args["socket"] or "fallback-x11" in finish_args["socket"]
        ) and "ipc" not in finish_args["share"]:
            self.errors.add("finish-args-x11-without-ipc")

        if "fallback-x11" in finish_args["socket"] and "wayland" not in finish_args["socket"]:
            self.errors.add("finish-args-fallback-x11-without-wayland")
            self.info.add(
                "finish-args-fallback-x11-without-wayland: finish-args has fallback-x11"
                + " but no wayland socket"
            )

        if "wayland" in finish_args["socket"] and (
            "x11" not in finish_args["socket"] and "fallback-x11" not in finish_args["socket"]
        ):
            self.warnings.add("finish-args-only-wayland")
            self.info.add(
                "finish-args-only-wayland: finish-args has only wayland socket"
                + " but no x11 or fallback-x11 socket"
            )

        for socket in finish_args["socket"]:
            if socket.startswith("!"):
                soc = socket.removeprefix("!")
                self.errors.add(f"finish-args-has-nosocket-{soc}")

        for share in finish_args["share"]:
            if share.startswith("!"):
                shr = share.removeprefix("!")
                self.errors.add(f"finish-args-has-unshare-{shr}")

        for dev in finish_args["device"]:
            if dev.startswith("!"):
                dv = dev.removeprefix("!")
                self.errors.add(f"finish-args-has-nodevice-{dv}")

            skip_checks = (
                (dev == "input" and "fallback-dev-input-to-dev-all" in present_cond_perm_idents)
                or (dev == "usb" and "fallback-dev-usb-to-dev-all" in present_cond_perm_idents)
                or (dev == "usb" and "fallback-dev-usb-to-usb-portal" in present_cond_perm_idents)
            )

            if dev in ("input", "usb") and not skip_checks:
                if "required-flatpak" not in finish_args:
                    self.errors.add("finish-args-no-required-flatpak")
                    self.info.add(
                        "finish-args-no-required-flatpak: finish-args has 'input' or 'usb'"
                        + " device but no minimum Flatpak version. Use conditional"
                        + " permissions or specify '--require-version='"
                    )
                if flatpak_version is not None and not AppStream.vercmp_test_match(
                    flatpak_version,
                    AppStream.RelationCompare.GE,
                    "1.16.0",
                    AppStream.VercmpFlags.NONE,
                ):
                    self.errors.add("finish-args-insufficient-required-flatpak")
                    self.info.add(
                        "finish-args-insufficient-required-flatpak: finish-args has"
                        + " 'input' or 'usb' device but 'require-version' is not >=1.16.0"
                    )

        if (
            "all" in finish_args["device"]
            and len(finish_args["device"]) > 1
            and "shm" not in finish_args["device"]
            and not any(dev.startswith("if:all:") for dev in finish_args["device"])
        ):
            self.warnings.add("finish-args-redundant-device-all")

        pairs = (("home", "host"), ("home:ro", "host:ro"), ("home:rw", "host:rw"))
        if any(all(k in finish_args["filesystem"] for k in p) for p in pairs):
            self.errors.add("finish-args-redundant-home-and-host")
            self.info.add(
                "finish-args-redundant-home-and-host: finish-args has both host and home"
                + " filesystem access"
            )

        modes = (":ro", ":rw", ":create")
        xdgdirs = ("xdg-data", "xdg-config", "xdg-cache")
        for xdg_dir in xdgdirs:
            regexp_arbitrary = f"^{xdg_dir}(:(create|rw|ro)?)?$"
            for fs in finish_args["filesystem"]:
                mode_suffix = "rw"
                if fs.startswith(xdgdirs) and fs.endswith(modes):
                    mode_src = next(i for i in modes if fs.endswith(i))
                    mode_suffix = mode_src.split(":", 1)[1]

                if re.match(regexp_arbitrary, fs):
                    self.errors.add(f"finish-args-arbitrary-{xdg_dir}-{mode_suffix}-access")

        for fs in finish_args["filesystem"]:
            for resv_dir in (
                "/.flatpak-info",
                "/app",
                "/bin",
                "/dev",
                "/etc",
                "/lib",
                "/lib32",
                "/lib64",
                "/proc",
                "/root",
                "/run/flatpak",
                "/run/host",
                "/sbin",
                "/usr",
            ):
                if _fs_value_matches_prefix(fs, resv_dir):
                    self.errors.add(f"finish-args-reserved-{resv_dir.lstrip('/')}")
                    self.info.add(
                        f"finish-args-reserved-{resv_dir.lstrip('/')}: finish-args has filesystem"
                        + f" access to {resv_dir} which is reserved internally for Flatpak"
                    )

            matched = re.fullmatch(r"^host-root(:rw|:create|:ro)?$", fs)
            if matched:
                if matched.group(1) == ":ro":
                    self.errors.add("finish-args-host-root-ro-filesystem-access")
                else:
                    self.errors.add("finish-args-host-root-filesystem-access")

            if any(
                _fs_value_matches_prefix(fs, prefix, False)
                for prefix in (
                    "~/.config",
                    "home/.config",
                )
            ):
                self.errors.add("finish-args-full-home-config-access")

            if any(
                _fs_value_matches_prefix(fs, prefix, False)
                for prefix in (
                    "~/.cache",
                    "home/.cache",
                )
            ):
                self.errors.add("finish-args-full-home-cache-access")

            if any(
                _fs_value_matches_prefix(fs, prefix, False)
                for prefix in (
                    "~/.local",
                    "home/.local",
                )
            ):
                self.errors.add("finish-args-full-home-local-access")

            if any(
                _fs_value_matches_prefix(fs, prefix, False)
                for prefix in (
                    "~/.local/share",
                    "home/.local/share",
                )
            ):
                self.errors.add("finish-args-full-home-local-share-access")

            if any(
                _fs_value_matches_prefix(fs, prefix)
                for prefix in (
                    "~/.config/systemd",
                    "home/.config/systemd",
                )
            ):
                self.errors.add("finish-args-systemd-filesystem-access")

            if any(
                _fs_value_matches_prefix(fs, prefix)
                for prefix in (
                    "/home",
                    "/var/home",
                )
            ):
                self.errors.add("finish-args-absolute-home-path")
                self.info.add(
                    "finish-args-absolute-home-path: finish-args has filesystem access"
                    + " starting with /home or /var/home"
                )

            if re.match(r"^/run/media(?=/\w).+$", fs):
                self.errors.add("finish-args-absolute-run-media-path")
                self.info.add(
                    "finish-args-absolute-run-media-path: finish-args has filesystem access"
                    + " that is a subdirectory of /run/media"
                )

            if any(
                _fs_value_matches_prefix(fs, prefix)
                for prefix in (
                    "~/.icons",
                    "home/.icons",
                )
            ):
                self.errors.add("finish-args-legacy-icon-folder-permission")

            if any(
                _fs_value_matches_prefix(fs, prefix)
                for prefix in (
                    "~/.fonts",
                    "home/.fonts",
                )
            ):
                self.errors.add("finish-args-legacy-font-folder-permission")

            if any(
                _fs_value_matches_prefix(fs, prefix)
                for prefix in (
                    "~/.themes",
                    "home/.themes",
                )
            ):
                self.errors.add("finish-args-incorrect-theme-folder-permission")

        for own_name in finish_args["own-name"]:
            if appid:
                if own_name == appid or (
                    own_name.startswith(appid) and own_name[len(appid)] == "."
                ):
                    self.errors.add("finish-args-unnecessary-appid-own-name")
                    self.info.add(
                        "finish-args-unnecessary-appid-own-name: This is granted by default"
                    )
                if own_name.startswith("org.mpris.MediaPlayer2."):
                    mpris_prefix = f"org.mpris.MediaPlayer2.{appid}"
                    if own_name == mpris_prefix or (
                        own_name.startswith(mpris_prefix) and own_name[len(mpris_prefix)] == "."
                    ):
                        self.errors.add("finish-args-unnecessary-appid-mpris-own-name")
                        self.info.add(
                            "finish-args-unnecessary-appid-mpris-own-name: This is granted "
                            + "by default"
                        )

        if finish_args.get("none-name"):
            self.errors.add("finish-args-uses-no-talk-name")

        for talk_name in finish_args["talk-name"]:
            # Values not allowed: appid or appid.*
            # An own-name implies talk-name
            # See https://docs.flatpak.org/en/latest/flatpak-command-reference.html
            # session bus policy
            # > The application can own the bus name or names (as well as all the above)
            # https://github.com/flatpak/flatpak/pull/5582#discussion_r1384797147
            if appid:
                if talk_name == appid or (
                    talk_name.startswith(appid) and talk_name[len(appid)] == "."
                ):
                    self.errors.add("finish-args-unnecessary-appid-talk-name")
                    self.info.add(
                        "finish-args-unnecessary-appid-talk-name: This is granted by default"
                    )
                if talk_name.startswith("org.mpris.MediaPlayer2."):
                    mpris_prefix = f"org.mpris.MediaPlayer2.{appid}"
                    if talk_name == mpris_prefix or (
                        talk_name.startswith(mpris_prefix) and talk_name[len(mpris_prefix)] == "."
                    ):
                        self.errors.add("finish-args-mpris-flatpak-id-talk-name")
                        self.info.add(
                            "finish-args-mpris-flatpak-id-talk-name: This is granted "
                            + "by default"
                        )
            if talk_name == "org.freedesktop.*":
                self.errors.add("finish-args-wildcard-freedesktop-talk-name")
            if talk_name == "org.gnome.*":
                self.errors.add("finish-args-wildcard-gnome-talk-name")
            if talk_name == "org.kde.*":
                self.errors.add("finish-args-wildcard-kde-talk-name")
            if talk_name.startswith("org.freedesktop.portal."):
                self.errors.add("finish-args-portal-talk-name")
                self.info.add(
                    "finish-args-portal-talk-name: finish-args has talk-name access"
                    + " to XDG Portal busnames"
                )
            if talk_name == "org.freedesktop.DBus" or talk_name.startswith("org.freedesktop.DBus."):
                self.errors.add("finish-args-freedesktop-dbus-talk-name")
                self.info.add(
                    "finish-args-freedesktop-dbus-talk-name: finish-args has talk-name access to"
                    + " org.freedesktop.DBus or its sub-bus name"
                )
            if talk_name == "org.gtk.vfs":
                self.errors.add("finish-args-incorrect-dbus-gvfs")
            if talk_name in ("org.freedesktop.Flatpak", "org.freedesktop.Flatpak.*"):
                self.warnings.add("finish-args-flatpak-spawn-access")
                self.info.add(
                    "finish-args-flatpak-spawn-access: finish-args has access" + " to flatpak-spawn"
                )
            if talk_name != "org.freedesktop.Flatpak.*" and talk_name.startswith(
                "org.freedesktop.Flatpak."
            ):
                self.errors.add("finish-args-flatpak-talk-name")

            if talk_name == "org.freedesktop.Secrets":
                self.errors.add("finish-args-incorrect-secret-service-talk-name")
                self.info.add(
                    "finish-args-incorrect-secret-service-talk-name: The name is in lower case"
                    + " org.freedesktop.secrets"
                )
            if talk_name == "org.kde.plasmashell" or talk_name.startswith("org.kde.plasmashell."):
                self.errors.add("finish-args-plasmashell-talk-name")

        for sys_own_name in finish_args["system-own-name"]:
            sys_own_name_prefix: str | None
            if sys_own_name.endswith(".*"):
                sys_own_name_prefix, sys_own_name_name = "wildcard", sys_own_name[:-2]
            else:
                sys_own_name_prefix, sys_own_name_name = None, sys_own_name

            sys_own_name_err_string = (
                f"finish-args-system-own-name-"
                f"{sys_own_name_prefix + '-' if sys_own_name_prefix else ''}{sys_own_name_name}"
            )
            self.errors.add(sys_own_name_err_string)

        for sys_talk_name in finish_args["system-talk-name"]:
            if sys_talk_name == "org.freedesktop.*":
                self.errors.add("finish-args-wildcard-freedesktop-system-talk-name")
            if sys_talk_name == "org.gnome.*":
                self.errors.add("finish-args-wildcard-gnome-system-talk-name")
            if sys_talk_name == "org.kde.*":
                self.errors.add("finish-args-wildcard-kde-system-talk-name")
            if sys_talk_name == "org.freedesktop.DBus" or sys_talk_name.startswith(
                "org.freedesktop.DBus."
            ):
                self.errors.add("finish-args-freedesktop-dbus-system-talk-name")
                self.info.add(
                    "finish-args-freedesktop-dbus-system-talk-name: finish-args has system"
                    + " talk-name access to org.freedesktop.DBus or its sub-bus name"
                )
            if appid and sys_talk_name == f"org.mpris.MediaPlayer2.{appid}":
                self.errors.add("finish-args-mpris-flatpak-id-system-talk-name")
            if sys_talk_name.startswith("org.freedesktop.impl.portal."):
                cpt = sys_talk_name.split(".")[-1].lower()
                self.errors.add(f"finish-args-portal-impl-{cpt}-system-talk-name")
            if sys_talk_name == "org.kde.KWin" or sys_talk_name.startswith("org.kde.KWin."):
                self.errors.add("finish-args-kwin-system-talk-name")
            if sys_talk_name == "org.kde.plasmashell" or sys_talk_name.startswith(
                "org.kde.plasmashell."
            ):
                self.errors.add("finish-args-plasmashell-system-talk-name")

        if "system-bus" in finish_args["socket"] or "session-bus" in finish_args["socket"]:
            for bus_socket in ("session-bus", "system-bus"):
                if bus_socket in finish_args["socket"]:
                    self.errors.add("finish-args-arbitrary-dbus-access")
            self.info.add(
                "finish-args-arbitrary-dbus-access: finish-args has socket access to"
                + " full system or session bus"
            )

    def check_manifest(self, manifest: Mapping[str, Any]) -> None:
        appid = manifest.get("id")

        is_baseapp = bool(
            isinstance(appid, str) and appid.endswith(config.FLATHUB_BASEAPP_IDENTIFIER)
        )

        finish_args_list = manifest.get("finish-args")
        build_extension = manifest.get("build-extension")

        if finish_args_list is None and not (build_extension or is_baseapp):
            self.errors.add("finish-args-not-defined")
            return

        if build_extension:
            return

        fa = defaultdict(set)
        if finish_args_list:
            for arg in finish_args_list:
                split = arg.split("=")
                key = split[0].removeprefix("--")
                value = "=".join(split[1:])
                if key == "metadata" and not value.startswith("X-DConf=migrate-path=/"):
                    self.errors.add("finish-args-metadata-key")
                    continue
                if key == "require-version":
                    key = "required-flatpak"
                if key == "nodevice":
                    key = "device"
                    value = "!" + value
                if key == "nosocket":
                    key = "socket"
                    value = "!" + value
                if key == "unshare":
                    key = "share"
                    value = "!" + value
                if key in ("no-talk-name", "system-no-talk-name"):
                    key = "none-name"
                if key == "socket-if":
                    key = "socket"
                    value = f"if:{value}"
                if key == "device-if":
                    key = "device"
                    value = f"if:{value}"
                if key == "share-if":
                    key = "share"
                    value = f"if:{value}"
                if key == "allow":
                    key = "features"
                if key == "allow-if":
                    key = "features"
                    value = f"if:{value}"
                fa[key].add(value)

        self._validate(appid, fa)

    def check_build(self, path: str) -> None:
        appid, ref_type = builddir.infer_appid(path), builddir.infer_type(path)
        if not (appid and ref_type) or ref_type == "runtime":
            return

        metadata = builddir.parse_metadata(path)
        if not metadata:
            return

        raw_perms = metadata.get("permissions")
        permissions: dict[str, set[str]] = raw_perms if isinstance(raw_perms, dict) else {}

        if not permissions and not appid.endswith(config.FLATHUB_BASEAPP_IDENTIFIER):
            self.errors.add("finish-args-not-defined")
            return

        self._validate(appid, permissions)

    def check_repo(self, path: str) -> None:
        self._populate_refs(path)
        refs = self.repo_primary_refs
        if not refs:
            return
        for ref in refs:
            appid = ref.split("/")[1]

            with tempfile.TemporaryDirectory() as tmpdir:
                ostree.extract_subpath(path, ref, "/metadata", tmpdir)
                metadata = builddir.parse_metadata(tmpdir)
                if not metadata:
                    return
                raw_perms = metadata.get("permissions")
                permissions: dict[str, set[str]] = raw_perms if isinstance(raw_perms, dict) else {}
                if not (permissions or appid.endswith(config.FLATHUB_BASEAPP_IDENTIFIER)):
                    self.errors.add("finish-args-not-defined")
                    return
                self._validate(appid, permissions)
