import sys
import signal
import inspect
from typing import Optional
from pathlib import Path
import json
import argparse
import logging
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Gdk, Adw, Gio, GLib

from corvus.loader import ComponentLoader
from corvus.logger import setup_logging, get_logger

logger = get_logger("app")

def _get_wing_filepath(wing) -> str:
    """Safely resolve the source file path of a wing instace or class."""
    explicit = getattr(wing, "__filepath__", None)
    if explicit:
        return str(explicit)
    try:
        return inspect.getfile(wing.__class__)
    except (TypeError, OSError):
        return "Unknown"

class CorvusApp(Adw.Application):
    """Core Corvus Shell daemon process."""

    supported_compositors: dict[str, str] = {
        "hyprland": "hyprctl activeworkspace -j",
        "sway": "swaymsg -t get_outputs -r",
        "niri": "niri msg -j focused-output",
        "mango": "mmsg get last_open_surface",
    }

    def __init__(self, application_id: str = "org.corvus.Shell", log_level: str = "INFO"):
        super().__init__(
            application_id = application_id,
            flags=Gio.ApplicationFlags.FLAGS_NONE,
        )

        self.log_level = log_level
        self.wings = {}
        self.pinions = {}
        self.loader = None
        self.css_provider = None
        self.registered_themes = {}

        # Keeps daemon running in background without needing an active window
        self.hold()

    def _get_wing_list(self, name: str) -> list:
        """Normalize a registry entry into a list of Wing instances."""
        entry = self.wings.get(name)
        if not entry:
            return []
        return entry if isinstance(entry, list) else [entry]

    def _for_each_wing_instance(self, name: str, callback) -> bool:
        """Run callback on each Wing instance for `name`. Returns True if found."""
        instances = self._get_wing_list(name)
        if not instances:
            return False
        for wing in instances:
            callback(wing)
        return True

    def do_startup(self):
        """Runs once when application process initializes on DBus."""
        Adw.Application.do_startup(self)
        logger.info(f"Starting Corvus shell daemon ({self.get_application_id()})")

        self._setup_actions()
        self._register_dbus_interface()

        self.loader = ComponentLoader(self)
        self.loader.load_all()
        self._init_css()

    def do_activate(self):
        """Called on daemon activation."""
        logger.info("Corvus shell daemon active.")
        for name in list(self.wings.keys()):
            for wing in self._get_wing_list(name):
                wing_name = getattr(wing, "name", name)
                logger.debug(f"Checking wing: {wing.name}")
                if getattr(wing, "preload", True):
                    logger.debug(f"Preloading wing: {wing.name}")
                    if hasattr(wing, "ensure_built"):
                        wing.ensure_built()
                if getattr(wing, "autostart", True):
                    logger.debug(f"Starting wing: {wing.name}")
                    if hasattr(wing, "show_wing"):
                        wing.show_wing()

    def reload_config(self):
        """Clear existing storage/references and reload"""
        logger.info("Reloading configuration...")

        def _iter_all_wings(app):
            for entry in app.wings.values():
                if isinstance(entry, list):
                    yield from entry
                elif entry is not None:
                    yield entry

        for wing in list(_iter_all_wings(self)):
            if hasattr(wing, "kill"):
                wing.kill()

        for pinion in self.pinions.values():
            logger.debug("Attempting to stop pinion: {pinion.name}")
            if hasattr(pinion, "stop"):
                pinion.stop()

        self.wings.clear()
        self.pinions.clear()

        if self.loader:
            self.loader.load_all()
        self.do_activate()

    def get_pinion(self, name: str):
        """Safe accessor for Feathers/Wings to connect to Pinion."""
        return self.pinions.get(name)

    def get_wings_summary(self) -> list[dict]:
        """Returns summary info for all registered wings."""
        summary = []
        for name in self.wings:
            instances = self._get_wing_list(name)
            if not instances:
                continue
            primary = instances[0]
            visible_count = sum(
                1 for w in instances if getattr(w, "is_visible", lambda: False)()
            )
            summary.append({
                "name": name,
                "visible": visible_count > 0,
                "visible_count": visible_count,
                "monitor_count": len(instances),
                "filepath": _get_wing_filepath(primary),
            })
        return summary

    def get_wing_details(self, name: str) -> dict | None:
        """Returns detailed information for a single Wing."""
        instances = self._get_wing_list(name)
        if not instances:
            logger.debug(f"No Wing found with name {name}")
            return None

        primary = instances[0]

        anchors = []
        if hasattr(primary, "config") and hasattr(primary.config, "anchors"):
            anchors = primary.config.anchors
        elif hasattr(primary, "anchor"):
            anchors = primary.anchor

        monitors_spec = "Not Specified - default all"
        if hasattr(primary, "config") and hasattr (primary.config, "monitors"):
            monitors_spec = primary.config.monitors

        feathers = [
            getattr(f, "name", f.__class__.__name__)
            for f in getattr(primary, "feathers", [])
        ]
        # Track all pinions across instances
        pinion_objs = set()
        for w in instances:
            if hasattr(w, "get_all_pinions"):
                pinion_objs.update(w.get_all_pinions())
            else:
                pinion_objs.update(getattr(w, "pinions", []))

        pinions = [
            getattr(p, "name", p.__class__.__name__)
            for p in pinion_objs
        ]
        # Old. Track only pinion names, not all instances
        #pinions = [
        #    getattr(p, "name", p.__class__.__name__)
        #    for p in primary.get_all_pinions()
        #]

        actions = primary.list_actions() if hasattr(primary, "list_actions") else {}

        return {
            "name": name,
            "filepath": _get_wing_filepath(primary),
            "preload": getattr(primary, "preload", True),
            "autostart": getattr(primary, "autostart", False),
            "layer": getattr(primary, "layer", "top"),
            "anchor": anchors,
            "monitors": monitors_spec,
            "instance_count": len(instances),
            "feathers": feathers,
            "pinions": pinions,
            "actions": actions,
        }

    def _init_css(self):
        """Load default and user CSS stylesheets into GTK."""
        display = Gdk.Display.get_default()
        if not display:
            return

        self.css_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            display, self.css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.load_theme("default")

    def resolve_theme_path(self, theme_spec: str, comp_filepath: Optional[str] = None) -> Optional[Path]:
        path = Path(theme_spec)
        if path.is_absolute():
            logger.info(f"Loading theme from absolute path: {path}")
            return path
        # Check 'filepath' of component against relative path
        if comp_filepath and (theme_spec.startswith(".") or "/" in theme_spec or "\\" in theme_spec):
            local_path = Path(comp_filepath).parent / theme_spec
            if local_path.exists():
                logger.info(f"Loading theme from relative path: {local_path}")
                return local_path
            else:
                logger.info(f"Theme not found at {local_path}")

        key = path.stem if theme_spec.endswith(".css") else theme_spec
        if key in self.registered_themes:
            logger.info(f"Loading theme from theme dir: {key}")
            return self.registered_themes[key]

        logger.error(f"Theme not recognized: {theme_spec}")

    def load_theme(self, theme_spec: str):
        """Dynamically load or switch the app-wide CSS theme."""
        if not self.css_provider:
            return

        resolved_path = self.resolve_theme_path(theme_spec)
        if resolved_path and resolved_path.exists():
            logger.info(f"Loading app-wide theme from {resolved_path}")
            self.css_provider.load_from_path(str(resolved_path))
        else:
            logger.debug(f"Theme not found: {theme_spec}")

    def _setup_actions(self):
        """Register application-wide GActions exposed over DBus."""

        # Reload
        reload_action = Gio.SimpleAction.new("reload", None)
        reload_action.connect("activate", lambda action, param: self.reload_config())
        self.add_action(reload_action)

        # Wing Show
        show_action = Gio.SimpleAction.new("wing-show", GLib.VariantType.new("s"))
        show_action.connect("activate", self._on_wing_show)
        self.add_action(show_action)

        # Wing Hide
        hide_action = Gio.SimpleAction.new("wing-hide", GLib.VariantType.new("s"))
        hide_action.connect("activate", self._on_wing_hide)
        self.add_action(hide_action)

        # Wing Toggle
        toggle_action = Gio.SimpleAction.new("wing-toggle", GLib.VariantType.new("s"))
        toggle_action.connect("activate", self._on_wing_toggle)
        self.add_action(toggle_action)

    # TODO will need refactor for new wing structure
    def _on_wing_show(self, action, parameter):
        name = parameter.get_string()
        found = self._for_each_wing_instance(name, lambda w: w.show_wing())
        if found:
            logger.debug(f"Showed Wing '{name}'")
        else:
            logger.debug(f"Found no Wing with name {name}")

    # TODO will need refactor for new wing structure
    def _on_wing_hide(self, action, parameter):
        name = parameter.get_string()
        found = self._for_each_wing_instance(name, lambda w: w.hide_wing())        
        if found:
            logger.debug(f"Hid Wing: {name}")
        else:
            logger.debug(f"Found no Wing with name {name}")

    # TODO will need refactor for new wing structure
    def _on_wing_toggle(self, action, parameter):
        name = parameter.get_string()
        found = self._for_each_wing_instance(name, lambda w: w.toggle_wing())
        if found:
            logger.debug(f"Toggled Wing: {name}")
        else:
            logger.debug(f"Found no Wing with name {name}")

    NODE_INFO_XML = """
    <node>
      <interface name="org.corvus.Shell">
        <method name="ListWings">
          <arg type="s" name="json_data" direction="out"/>
        </method>
        <method name="GetWingInfo">
          <arg type="s" name="wing_name" direction="in"/>
          <arg type="s" name="json_data" direction="out"/>
        </method>
        <method name="RunWingAction">
          <arg type="s" name="wing_name" direction="in"/>
          <arg type="s" name="action_name" direction="in"/>
          <arg type="s" name="result_json" direction="out"/>
        </method>
      </interface>
    </node>
    """

    # TODO will need refactor for new wing structure    
    def _register_dbus_interface(self):
        node_info = Gio.DBusNodeInfo.new_for_xml(self.NODE_INFO_XML)
        interface_info = node_info.lookup_interface("org.corvus.Shell")

        def handle_method_call(connection, sender, object_path, interface_name, method_name, parameters, invocation):
            if method_name == "ListWings":
                data = json.dumps(self.get_wings_summary())
                invocation.return_value(GLib.Variant("(s)", (data,)))
            elif method_name == "GetWingInfo":
                wing_name = parameters.get_child_value(0).get_string()
                details = self.get_wing_details(wing_name)
                data = json.dumps(details) if details else "{}"
                invocation.return_value(GLib.Variant("(s)", (data,)))
            elif method_name == "RunWingAction":
                wing_name = parameters.get_child_value(0).get_string()
                action_name = parameters.get_child_value(1).get_string()
                wing = self.wings.get(wing_name)

                result = {"success": False, "message": f"Wing '{wing_name}' not found."}
                if instances:
                    try:
                        results = [w.run_action(action_name) for w in instances]
                        final_res = results[-1] if len(results) == 1 else results
                        result = {"success": True, "result": str(final_res) if res is not None else "OK"}
                    except Exception as e:
                        result = {"success": False, "message": str(e)}

                invocation.return_value(GLib.Variant("(s)", (json.dumps(result),)))

        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.register_object(
            "/org/corvus/Shell",
            interface_info,
            handle_method_call,
            None,
            None)

    def detect_compositor(self) -> str | None:
        """Identify the active compositorf rom environment/registry."""
        # Prefer an explicit override if configured on app/env instance
        explicit = getattr(self, "compositor", None)
        if explicit:
            return str(explicit).lower()

        import os
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            return "hyprland"
        if os.environ.get("SWAYSOCK"):
            return "sway"
        if os.environ.get("NIRI_SOCKET"):
            return "niri"
        if os.environ.get("MANGO_INSTANCE_SIGNATURE"):
            return "mango"

        desktop = (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()
        for name in self.supported_compositors:
            if name in desktop:
                return name
        return None

def build_parser() -> argparse.ArgumentParser:
    """Construct CLI argument parser for corvus daemon."""
    parser = argparse.ArgumentParser(
        prog="corvus",
        description="Corvus Shell Daemon - Desktop interface shell process."
    )
    parser.add_argument(
        "-l", "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Set daemon logging verbosity level (default: INFO)."
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Replace any existing instance of the Corvus Shell daemon."
    )
    return parser

def main():
    parser = build_parser()
    args, unknown = parser.parse_known_args()

    log_level = getattr(logging, args.log_level.upper(), logging.INFO)
    setup_logging(level=log_level)
    
    app = CorvusApp(log_level=args.log_level)

    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, app.quit)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, app.quit)

    sys_args = [sys.argv[0]] + unknown
    return app.run(sys_args)

if __name__ == "__main__":
    sys.exit(main())
