from dataclasses import dataclass, field
from typing import TYPE_CHECKING, List, Set, Dict, Optional, Any, Union, Callable
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gtk, Gtk4LayerShell, Gdk
from corvus.logger import get_logger
from corvus.core.feather import Feather
from corvus.core.pinion import Pinion
from corvus.core.enums import ANCHOR_MAP, LAYER_MAP, KEYBOARD_MODE_MAP
from corvus.core.actions import Action, run_shell_command

if TYPE_CHECKING:
    from corvus.app import CorvusApp

@dataclass
class WingConfig:
    anchors: List[str] = field(default_factory=lambda: ["top", "left", "right"])
    layer: str = "top"
    keyboard_mode: str = "none"
    exclusive: bool = True
    exclusive_zone: int = -1 # -1 for auto
    width: Optional[int] = None
    height: Optional[int] = None
    margin_top: int = 0
    margin_bottom: int = 0
    margin_left: int = 0
    margin_right: int = 0

class Wing(Gtk.Window):
    """Base class for Wayland layer-shell surface windows."""

    is_wing: bool = True
    name: str = ""
    preload: bool = True # Whether to pre-render during daemon startup, or lazy load
    autostart: bool = False # Whether to display immediately on daemon start

    config: WingConfig = WingConfig()

    def __init__(self, app: "CorvusApp", namespace: str = "corvus-wing"):
        super().__init__(application=app)
        self.app = app
        self._is_built: bool = False

        self.feathers: List[Feather] = []
        self.pinions: Set[Pinion] = set()
        self.actions: Dict[str, Action] = {}

        if not self.name:
            self.name = self.__class__.__name__.lower()

        self.logger = get_logger(f"wing.{self.name}")
        self._theme_providers = []
        self.set_title(self.name)
        self.add_css_class("wing")
        self.add_css_class(f"wing-{self.name}")

        self._setup_layer_shell(namespace)

        self._root_layout = Gtk.CenterBox()
        self.set_child(self._root_layout)

        self._register_decorated_actions()

    def _register_decorated_actions(self):
        """Scan class methods for @_action decorators."""
        for attr_name in dir(self):
            try:
                attr = getattr(self, attr_name, None)
            except Exception as e:
                self.logger.debug(f"Failed to get attr '{attr_name}' in Wing: {self.name}")
            if callable(attr) and getattr(attr, "_is_action", False):
                act_name = getattr(attr, "_action_name")
                self.register_action(act_name, attr)

    def _setup_layer_shell(self, namespace: str):
        """Applies config settings to LayerShell"""
        if not Gtk4LayerShell.is_supported():
            self.logger.warning("Gtk4LayerShell is not supported on this display.")
            return

        cfg = self.config
        Gtk4LayerShell.init_for_window(self)
        Gtk4LayerShell.set_namespace(self, namespace)

        if cfg.layer in LAYER_MAP:
            Gtk4LayerShell.set_layer(self, LAYER_MAP[cfg.layer])
        if cfg.keyboard_mode in KEYBOARD_MODE_MAP:
            Gtk4LayerShell.set_keyboard_mode(self, KEYBOARD_MODE_MAP[cfg.keyboard_mode])
        for anchor_str in cfg.anchors:
            if anchor_str in ANCHOR_MAP:
                Gtk4LayerShell.set_anchor(self, ANCHOR_MAP[anchor_str], True)

        Gtk4LayerShell.set_margin(self, Gtk4LayerShell.Edge.TOP, cfg.margin_top)
        Gtk4LayerShell.set_margin(self, Gtk4LayerShell.Edge.BOTTOM, cfg.margin_bottom)                     
        Gtk4LayerShell.set_margin(self, Gtk4LayerShell.Edge.LEFT, cfg.margin_left)
        Gtk4LayerShell.set_margin(self, Gtk4LayerShell.Edge.RIGHT, cfg.margin_right)

        if cfg.width or cfg.height:
            self.set_default_size(cfg.width or -1, cfg.height or -1)
        if cfg.exclusive:
            if cfg.exclusive_zone == -1:
                Gtk4LayerShell.auto_exclusive_zone_enable(self)
            else:
                Gtk4LayerShell.set_exclusive_zone(self, cfg.exclusive_zone)
            
    def ensure_built(self):
        """Build UI contents if not already built."""
        if not self._is_built:
            self.logger.debug("Building wing")
            self.build_ui()
            self._is_built = True

    def build_ui(self):
        """Override this method in user Wing classes to assemble UI layout."""
        pass

    def load_theme(self, theme_spec: str):
        """Load a scoped CSS theme for this component."""
        if not hasattr(self, "_theme_providers"):
            self._theme_providers = []

        config_dir = getattr(self.app.loader, "config_dir", None)
        if not config_dir: raise ValueError("Wing cannot determine config dir.")
        registered_themes = getattr(self.app, "registered_themes", {})
        component_file = getattr(self, "__filepath__", None)

        resolved_path = self.app.resolve_theme_path(theme_spec, component_file)
        if not resolved_path or not resolved_path.exists():
            self.logger.warning(f"Theme file not found: {theme_spec}")
            return

        provider = Gtk.CssProvider()
        provider.load_from_path(str(resolved_path))

        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
            
        #self.get_style_context().add_provider(
        #provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self._theme_providers.append(provider)
        self.logger.info(f"Loaded theme from {resolved_path}")

    def show_wing(self):
        """Displays wing surface. Ensure construction first."""
        self.ensure_built()
        self.logger.info("Showing wing")
        self.present()

    def hide_wing(self):
        """Hides wing surface without destroying the window state."""
        self.logger.info("Hiding wing")
        self.set_visible(False)

    def toggle_wing(self):
        """Toggles wing visibility."""
        if self.get_visible():
            self.hide_wing()
        else:
            self.show_wing()

    def attach_feather(self, feather: Feather, slot: str = "center"):
        """
        High level abstraction for positioning Feathers inside the Wing.
        :param slot: "start", "center", "end" for positional layout.
        """
        self.feathers.append(feather)

        if slot == "start":
            self._root_layout.set_start_widget(feather)
        elif slot == "center":
            self._root_layout.set_center_widget(feather)
        elif slot == "end":
            self._root_layout.set_end_widget(feather)
        else:
            self._on_custom_feather_attach(feather, slot)

    def _on_custom_feather_attach(self, feather: Feather, slot: str):
        """Override point for custom layout structure."""
        raise NotImplementedError()

    def attach_pinion(self, pinion: Pinion, signal_name: str, callback):
        """Attach a Pinion directly to the Wing."""
        self.pinions.add(pinion)
        pinion.register_subscriber(self)
        pinion.connect(signal_name, callback)

    def get_attached_feathers(self) -> List[Feather]:
        """Return top-level attached feathers."""
        return list(self.feathers)

    def get_all_pinions(self) -> Set[Pinion]:
        """Recursively inspect and retrieve all pinions connected to this wing and all children."""
        all_pinions = set(self.pinions)
        for feather in self.feathers:
            all_pinions.update(feather.get_all_pinions(True))
        return all_pinions

    def inspect_tree(self) -> Dict[str, Any]:
        """Generate a hierarchical view of all attached Feathers and Pinions."""
        return {
            "wing": self.name,
            "feathers": [f.name for f in self.feathers],
            "pinions": [p.name for p in self.get_all_pinions()],
        }

    def register_action(self, name: str, callback: Callable, doc: str = ""):
        """Register a public wing action"""
        self.actions[name] = Action(name=name, callback=callback, doc=doc)
        self.logger.debug(f"Registered wing action '{name}'")

    def register_feather_action(self, feather: Feather, feather_action_name: str, public_name: Optional[str] = None):
        """Expose an internal Feather action publically as a Wing action."""
        pub_name = public_name or f"{feather.name}.{feather_action_name}"
        callback = lambda *args, **kwargs: feather.run_action(feather_action_name, *args, **kwargs)
        doc = f"Forwarded action to Feather '{feather.name}' -> '{feather_action_name}'"
        self.register_action(pub_name, callback, doc=doc)

    def list_actions(self) -> Dict[str, str]:
        return {name: act.doc for name, act in self.actions.items()}

    def run_action(self, action_name: str, *args, **kwargs) -> Any:
        if action_name not in self.actions:
            raise KeyError(f"Wing '{self.name}' has no action '{action_name}'. Available: {self.list_actions()}'")
        self.logger.info(f"Executing wing action '{action_name}'")
        return self.actions[action_name].execute(*args, **kwargs)
    


# TODO: generalize data structures for defining anchors, etc. Standardize our GTK interface - it's a prototype rn and I want to polish our API
# Should be able to define these parameters using strings - should have no need for gtk libraries in user implementation (user shouln't have to import gtk. should just be able to say "top" and have that refer to the gtk equivalent.
