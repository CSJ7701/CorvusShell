# import importlib.sys
import importlib.util
import inspect
import sys
import json
import shlex
import subprocess
from types import ModuleType
from pathlib import Path
from typing import TYPE_CHECKING, Dict, Type
from corvus.logger import get_logger
from gi.repository import Gdk

if TYPE_CHECKING:
    from corvus.app import CorvusApp

class ComponentLoader:
    """Handles dynamic loading of user components from ~/.corvus-shell/

    Uses isolated importlib spec resolution to avoid global sys.path mutation.
    """

    def __init__(self, app: "CorvusApp", config_dir: Path | None = None):
        self.app = app
        self.logger = get_logger("loader")
        self.config_dir = (
            config_dir or Path.home() / ".config" / "corvus-shell"
        )
        self.loaded_modules: Dict[str, object] = {}

    def _ensure_namespace_package(self, package_name: str, path: Path) -> ModuleType:
        """Register a package with __path__ in sys.modules if not already present."""
        pkg = sys.modules.get(package_name)
        if pkg is None:
            pkg = ModuleType(package_name)
            pkg.__path__ = [str(path)]
            sys.modules[package_name] = pkg
        return pkg

    def load_all(self):
        """Sequential loading sequence. Match component dependency order:

        1. Pinions (data)
        2. Feathers (UI Widgets)
        3. Wings (Surface windows/containers)
        """

        self.logger.info(f"Loading components from {self.config_dir}...")
        self._ensure_namespace_package("corvus_user", self.config_dir)
        self.register_themes()
        self.load_category("pinions")
        # No longer loading feathers to prevent double imports
        # self.load_category("feathers")
        self.load_category("wings")

    def register_themes(self):
        """Scan config_dir/themes for .css files."""
        themes_dir = self.config_dir / "themes"
        self.app.registered_themes = {}

        if not themes_dir.exists():
            self.logger.debug(f"Themes directory {themes_dir} does not exist. Skipping theme registration.")
            return
        for filepath in sorted(themes_dir.glob("*.css")):
            theme_name = filepath.stem
            self.app.registered_themes[theme_name] = filepath
            self.logger.info(f"Registered Theme: '{theme_name}' -> {filepath}")

    def _parse_monitor_output(self, raw: str) -> str | None:
        text = raw.strip()
        if not text:
            return None
        # If it's json
        if text.startswith("{"):
            try:
                data = json.loads(text)
                if isinstance(data, dict) and data.get("monitor"):
                    return str(data["monitor"]).strip()
            except ValueError:
                return None
        # otherwise, treat as plaintext
        first_line = text.splitlines()[0].strip()
        return first_line or None

    def _query_compositor_focused_connector(self) -> str | None:
        """Query a supported Wayland compositor CLI for the focused monitor connector."""
        compositor = self.app.detect_compositor()
        if not compositor:
            return None

        cmd_str = self.app.supported_compositors.get(compositor)
        if not cmd_str:
            return None

        try:
            args = shlex.split(cmd_str)
            res = subprocess.run(
                args, capture_output=True, text=True, timeout=0.5, check=False,
            )
            if res.returncode != 0:
                return None
            return self._parse_monitor_output(res.stdout)
        except (FileNotFoundError, subprocess.SubprocessError, ValueError):
            return None

    def make_focused_monitor_lambda(self, all_monitors: list[Gdk.Monitor]):
        """Returns a zero-arg callable that resolves the currently focused Gdk.Monitor."""
        def _resolve_focused() -> list[Gdk.Monitor]:
            display = Gdk.Display.get_default()
            if not display:
                return []

            model = display.get_monitors()
            current_monitors = [model.get_item(i) for i in range(model.get_n_items())]
            if not current_monitors:
                return []

            focused_name = self._query_compositor_focused_connector()
            if focused_name:
                for mon in current_monitors:
                    connector = getattr(mon, "get_connector", lambda: None)()
                    if connector == focused_name:
                        return [mon]

            return [current_monitors[0]]
        return _resolve_focused
                 

    def resolve_monitors(self, wing_name, wing_spec, all_monitors: list[Gdk.Monitor]):
        """
        Returns either:
        - a list[Gdk.Monitor] for static ("all" or specific list) criteria or
        - a zero-arg callable returning list[Gdk.Monitor] when criterion == "focused"
        """
        if not all_monitors:
            return []
        print(f"{wing_name}: {getattr(wing_spec, 'monitors', None)}")
        criterion = getattr(wing_spec, "monitors", None) or "all"
        fallback = getattr(wing_spec, "monitor_fallback", "focused")
        self.logger.debug(f"Attempting to register wing {wing_name} with monitor spec: {criterion}")

        if criterion == "all":
            return all_monitors
        if criterion == "focused":
            return self.make_focused_monitor_lambda(all_monitors)

        if isinstance(criterion, list):
            resolved = []
            for name in criterion:
                matched = next(
                    (
                        mon
                        for mon in all_monitors
                        if getattr(mon, "get_connector", lambda: None)() == name
                        or str(mon) == name
                    ),
                    None,
                )
                if matched:
                    resolved.append(matched)
                else:
                    self.logger.warning(f"Monitor '{name}' specified for wing did not resolve.")
            if not resolved:
                self.logger.warning(f"No monitors resolved from list {criterion}. Applying fallback: {fallback}")
                if fallback == "raise":
                    raise RuntimeError(f"Wing configuration failed: none of the specified monitors {criterion} resolved")
                fallback_spec = type("FallbackSpec", (), {"monitors": fallback, "monitor_fallback": None})()
                return self.resolve_monitors(wing_name, fallback_spec, all_monitors)
            return resolved
        return all_monitors
                                        

    def resolve_monitors_old(self, wing_spec) -> list[Gdk.Monitor]:
        display = Gdk.Display.get_default()
        if not display:
            self.logger.warning("No default GdkDisplay found.")
            return []

        model = display.get_monitors()
        all_monitors = [model.get_item(i) for i in range(model.get_n_items())]

        criterion = getattr(wing_spec, "monitors", "all")
        fallback = getattr(wing_spec, "monitor_fallback", "focused")

        # All monitors
        if criterion == "all":
            return all_monitors

        # Focused
        if criterion == "focused":
            app = getattr(self, "app", None)
            if app and hasattr(app, "get_windows"):
                for win in app.get_windows():
                    if win.is_visible() and (win.is_active() or hasattr(win, "has_toplevel_focus") and win.has_toplevel_focus()):
                        surface = win.get_surface()
                        if surface:
                            mon = display.get_monitor_at_surface(surface)
                            if mon:
                                return [mon]
            fallback_mon = all_monitors[0] if all_monitors else None
            return [fallback_mon] if fallback_mon else []

        # Specific list - e.g. ["DP-1", "HDMI-1"]
        if isinstance(criterion, list):
            resolved = []
            for name in criterion:
                matched = None
                for mon in all_monitors:
                    connector = getattr(mon, "get_connector", lambda: None)()
                    if connector == name or str(mon) == name:
                        matched = mon
                        break
                if matched:
                    resolved.append(matched)
                else:
                    self.logger.warning(f"Monitor '{name}' specified for wing did not resolve.")

            if not resolved:
                self.logger.warning(f"No monitors resolved from list {criterion}. Applying fallback: {fallback}")
                if fallback == "raise":
                    raise RuntimeError(f"Wing configuration failed: none of the specified monitors {criterion} resolved")

                fallback_spec = type("FallbackSpec", (), {"monitors": fallback, "monitor_fallback": None})()
                return self.resolve_monitors(fallback_spec)

            return resolved
        return all_monitors

    def load_category(self, category: str):
        """Scan directory for .py files and load them into corvus_user module space."""
        target_dir = self.config_dir / category
        if not target_dir.exists():
            self.logger.debug(f"Component directory {target_dir} does not exist. Skipping...")
            return

        self._ensure_namespace_package("corvus-user", self.config_dir)
        category_pkg_name = f"corvus_user.{category}"
        self._ensure_namespace_package(category_pkg_name, target_dir)

        for filepath in sorted(target_dir.glob("*.py")):
            if filepath.name.startswith("_"):
                continue

            module_name = f"corvus_user.{category}.{filepath.stem}"
            self.logger.info(f"Trying to load {module_name}")
            try:
                module = self._import_file(module_name, filepath)
                self.logger.debug(f"Successfully loaded module: {module}")
                self.loaded_modules[module_name] = module
                self._register_components_from_module(module, category, filepath)
            except Exception as e:
                self.logger.debug(f"Error loading {filepath}: {e}")
                raise(e)

    def _import_file(self, module_name: str, filepath: Path):
        """
        Imports python file without modifying sys.path.
        Registers imported modules in sys.modules to prevent double imports
        """
        if module_name in sys.modules:
            return sys.modules[module_name]
        
        spec = importlib.util.spec_from_file_location(module_name, filepath)
        if spec is None or spec.loader is None:
            raise ImportError(f"Could not create spec for {filepath}")

        module = importlib.util.module_from_spec(spec)
        # Cache in sys.modules *before* executing (in case of circular import)
        sys.modules[module_name] = module
        # Inject global daemon reference into user module scope
        module.__dict__["app"] = self.app
        self.logger.debug(f"Loading module: {module}")
        spec.loader.exec_module(module)
        return module

    def _register_components_from_module(self, module, category: str, filepath: Path):
        """Inspects module for defined subclasses and registers them on CorvusApp."""
        for name, obj in inspect.getmembers(module, inspect.isclass):
            # Ignore classes imported from elsewhere
            if obj.__module__ != module.__name__:
                continue

            if category == "pinions":
                # Instantiated immediately on daemon start
                if hasattr(obj, "is_pinion") and obj.is_pinion:
                    instance = obj(self.app)
                    instance.__filepath__ = str(filepath)
                    pinion_name = getattr(instance, "name", name.lower())
                    self.app.pinions[pinion_name] = instance
                    if hasattr(instance, "start"):
                        instance.start()
                    self.logger.info(f"Registered Pinion: {pinion_name}")
            elif category == "wings":
                if not hasattr(obj, "is_wing") and obj.is_wing:
                    raise ValueError(f"Component {name} cannot register properly as a wing.")
                wing_name = getattr(obj, "name", name.lower())
                display = Gdk.Display.get_default()
                model = display.get_monitors() if display else None
                all_monitors = [model.get_item(i) for i in range(model.get_n_items())] if model else []
                result = self.resolve_monitors(wing_name, obj.config, all_monitors)

                if callable(result):
                    instance = obj(self.app, monitor=all_monitors[0] if all_monitors else None)
                    instance.__filepath__ = str(filepath)
                    instance.focused_monitor_fn = result
                    if getattr(instance, "preload", True) and hasattr(instance, "ensure_built"):
                        instance.ensure_built()
                    self.app.wings[wing_name] = instance
                    self.logger.info(f"Registered Wing: {wing_name} to follow focus.")
                else:
                    if not result:
                        self.logger.warning(f"Wing '{wing_name}' resolved 0 monitors. Skipping instantiation.")
                        continue
                    instances = []
                    for mon in result:
                        instance = obj(self.app, monitor=mon)
                        instance.__filepath__ = str(filepath)
                        instance.monitor = mon
                        if getattr(instance, "preload", True) and hasattr(instance, "ensure_built"):
                            instance.ensure_built()
                        instances.append(instance)

                    self.app.wings[wing_name] = instances[0] if len(instances) == 1 else instances
                    self.logger.info(f"Registered Wing: {wing_name} across {len(instances)} monitor(s)")
                # if hasattr(obj, "is_wing") and obj.is_wing:
                #     wing_name = getattr(obj, "name", name.lower())
                #     try:
                #         resolved_monitors = self.resolve_monitors(obj.config)
                #     except Exception as e:
                #         self.logger.error(f"Failed to resolved monitors for wing '{wing_name}': {e}")
                #         continue
                #     if not resolved_monitors:
                #         self.logger.warning(f"Wing '{wing_name}' resolved 0 monitors. Skipping instantiation.")
                #         return

                #     instances = []
                #     for monitor in resolved_monitors:
                #         instance = obj(self.app, monitor=monitor)
                #         instance.__filepath__ = str(filepath)
                #         instance.monitor = monitor

                #         # Pre render unless configured for lazy loading
                #         if getattr(instance, "preload", True):
                #             if hasattr(instance, "ensure_built"):
                #                 instance.ensure_built()
                #         instances.append(instance)

                #     # If only one instance, store directly
                #     # If multiple, store all so actions can iterate
                #     self.app.wings[wing_name] = instances[0] if len(instances) == 1 else instances 
                #     self.logger.info(f"Registered Wing: {wing_name} across {len(instances)} monitor(s)")    

                
    
