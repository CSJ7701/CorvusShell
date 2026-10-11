import importlib.util
import inspect
from pathlib import Path
from typing import TYPE_CHECKING, Dict, Type
from corvus.logger import get_logger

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

    def load_all(self):
        """Sequential loading sequence. Match component dependency order:

        1. Pinions (data)
        2. Feathers (UI Widgets)
        3. Wings (Surface windows/containers)
        """

        self.logger.info(f"Loading components from {self.config_dir}...")
        self.register_themes()
        self.load_category("pinions")
        self.load_category("feathers")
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

    def load_category(self, category: str):
        """Scan directory for .py files and load them into corvus_user module space."""
        target_dir = self.config_dir / category
        if not target_dir.exists():
            self.logger.debug(f"Component directory {target_dir} does not exist. Skipping...")
            return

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
        """Imports python file without modifying sys.path."""
        spec = importlib.util.spec_from_file_location(module_name, filepath)
        if spec is None or spec.loader is None:
            raise ImportError(f"Could not create spec for {filepath}")

        module = importlib.util.module_from_spec(spec)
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
                if hasattr(obj, "is_wing") and obj.is_wing:
                    instance = obj(self.app)
                    instance.__filepath__ = str(filepath)
                    wing_name = getattr(instance, "name", name.lower())
                    self.app.wings[wing_name] = instance

                    # Pre render unless configured for lazy loading
                    if getattr(instance, "preload", True):
                        if hasattr(instance, "ensure_built"):
                            instance.ensure_built()
                            
                    self.logger.info(f"Registered Wing: {wing_name}")
                
    
