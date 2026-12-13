from typing import TYPE_CHECKING, List, Set, Optional, Callable, Dict, Any
import inspect
from gi.repository import Gtk, Gdk
from corvus.logger import get_logger
from corvus.core.pinion import Pinion
from corvus.core.enums import ORIENTATION_MAP, ALIGN_MAP
from corvus.core.actions import Action
from corvus.core.animation import AnimationEngine

if TYPE_CHECKING:
    from corvus.app import CorvusApp

class Feather(Gtk.Box):
    """Base class for reusable UI widgets and components."""

    # Marker used by ComponentLoader to detect valid UI components
    is_feather: bool = True
    name: str = ""

    def __init__(self, app: "CorvusApp",
                 orientation: str = "horizontal",
                 spacing: int = 0,
                 label: Optional[str] = None,
                 expand: bool = False,
                 halign: Optional[str] = None,
                 valign: Optional[str] = None,
                 name: Optional[str] = None,
                 ):
        gtk_orientation = ORIENTATION_MAP.get(orientation, Gtk.Orientation.HORIZONTAL)
        super().__init__(orientation=gtk_orientation, spacing=spacing)
        
        self.app = app
        self.attached_feathers: List["Feather"] = []
        self.attached_pinions: Set[Pinion] = set()
        self.animations: Dict[str, Dict[str, Any]] = {}
        self._signal_handlers: Dict[Pinion, List[int]] = {}
        self._actions: Dict[str, Action] = {}

        if not self.name:
            if name is not None:
                self.name = name
            else:
                self.name = self.__class__.__name__.lower()
        self.logger = get_logger(f"feather.{self.name}")
        
        self.__filepath__ = inspect.getfile(type(self))
        self.logger.debug(f"Hard setting filepath: {self.__filepath__}")        

        self.add_css_class("feather")
        self.add_css_class(f"feather-{self.name}")
        self._theme_providers = []

        if expand:
            self.set_hexpand(True)
            self.set_vexpand(True)
        if halign in ALIGN_MAP:
            self.set_halign(ALIGN_MAP[halign])
        if valign in ALIGN_MAP:
            self.set_valign(ALIGN_MAP[valign])

        self._label_widget: Optional[Gtk.Label] = None
        if label is not None:
            self.set_label(label)

        self._register_decorated_actions()

    def set_label(self, text: str):
        """Helper to create or update a primary label widget inside simple Feathers."""
        if self._label_widget is None:
            self._label_widget = Gtk.Label(label=text)
            self.append(self._label_widget)
        else:
            self._label_widget.set_text(text)

    def load_theme(self, theme_spec: str):
        """Load a scoped CSS theme for this component."""
        if not hasattr(self, "_theme_providers"):
            self._theme_providers = []

        config_dir = getattr(self.app.loader, "config_dir", None)
        if not config_dir:
            raise ValueError("Feather cannot determine config dir.")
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
        self._theme_providers.append(provider)
        self.logger.info(f"Loaded theme from {resolved_path}")            

    def attach_feather(self,
                       feather: "Feather",
                       position: str = "append",
                       expand: bool = False,
                       hexpand: Optional[bool] = None,
                       vexpand: Optional[bool] = None):
        """
        Attaches a child Feather and handles GTK container placement.
        Override this in subclasses for complex layout managers (Grid, CenterBox, etc).
        """
        self.attached_feathers.append(feather)

        if expand:
            feather.set_hexpand(True)
            feather.set_vexpand(True)
        else:
            if hexpand is not None:
                feather.set_hexpand(hexpand)
            if vexpand is not None:
                feather.set_vexpand(vexpand)

        if position == "prepend":
            self.prepend(feather)
        else:
            self.append(feather)

    def attach_pinion(self, pinion: Pinion, signal_name: str, callback: Callable):
        """Binds a pinion to a local callback and tracks the relationship."""
        self.attached_pinions.add(pinion)
        pinion.register_subscriber(self)

        handler_id = pinion.connect(signal_name, callback)
        if pinion not in self._signal_handlers:
            self._signal_handlers[pinion] = []
        self._signal_handlers[pinion].append(handler_id)

    def get_pinion(self, name: str):
        """Accessor to retrieve a registered Pinion instance."""
        pinion = self.app.get_pinion(name)
        if not pinion:
            self.logger.warning("Requested pinion '%s' was not found", name)
        return pinion

    def get_all_pinions(self, recursive: bool = False) -> Set[Pinion]:
        """Gather all pinions used by this feather. Optionally include those of child feathers."""
        all_pinions = set(self.attached_pinions)
        if recursive:
            for child in self.attached_feathers:
                all_pinions.update(child.get_all_pinions())
        return all_pinions

    def _register_decorated_actions(self):
        """Scan class methods for @_action decorators, and register internally."""
        for attr_name in dir(self):
            try:
                attr = getattr(self, attr_name, None)
            except Exception as e:
                self.logger.debug(f"Failed to get attr '{attr_name}' in Feather: {self.name}")
            if callable(attr) and getattr(attr, "_is_action", False):
                act_name = getattr(attr, "_action_name")
                self.register_action(act_name, attr)

    def register_action(self, name: str, callback: Callable, doc: str = ""):
        """Register an internal action by name."""
        self._actions[name] = Action(name=name, callback=callback, doc=doc)
        self.logger.debug(f"Registered feather action '{name}'")

    def list_actions(self) -> List[str]:
        return list(self._actions.keys())

    def run_action(self, action_name: str, *args, **kwargs) -> Any:
        """Executes a registered action by name."""
        if action_name not in self._actions:
            raise KeyError(f"Feather '{self.name}' has no action '{action_name}'. Available: {self.list_actions()}")
        self.logger.debug(f"Executing feather action '{action_name}'")
        return self._actions[action_name].execute(*args, **kwargs)

    def bind_action_to_widget(self, widget: Gtk.Widget, signal_name: str, action_name: str, *action_args):
        """Helper to attach a Feather action directly to a GTK Widget signal (e.g. Button 'clicked')."""
        def _on_signal(*_):
            self.run_action(action_name, *action_args)
        widget.connect(signal_name, _on_signal)

    def add_animation(self, name: str, config: Dict[str, Any]):
        """Registers a named animation configuration."""
        self.animations[name] = config
        self.logger.debug(f"Registered animation '{name}'")

    def animate(self, name: str, on_complete: Optional[Callable] = None):
        """Wrapper around AnimationEngine.animate using a registered animation name."""
        if name not in self.animations:
            self.logger.warning(f"Animation '{name}' not found on feather '{self.name}'.")
            if on_complete:
                on_complete()
            return
        AnimationEngine.animate(self, self.animations[name], on_complete=on_complete)

    def show(self):
        """Shows the feather, checking for "in" or "on_show" animations first."""
        anim_key = "in" if "in" in self.animations else ("on_show" if "on_show" in self.animations else None)
        super().show()
        if anim_key:
            self.animate(anim_key)

    def hide(self):
        """Hides the feather, checking for "out" or "on_hide" animations first."""
        anim_key = "out" if "out" in self.animations else ("on_hide" if "on_hide" in self.animations else None)
        if anim_key:
            def _finish_hide():
                super(Feather, self).hide()
            self.animate(anim_key, on_complete=_finish_hide)
        else:
            super().hide()
        
        


# TODO: define methods to support "actions" for feather objects. I probably need to come up with a different name though.
# Feather "actions" will essentially be publically callable functions that are made available and advertised to the parent, whether that's a wing or a feather
# The reason I'll need a different name is because I plan to implement "actions" on the wing objects as well, and while a feather's "actions" (pending new name) are intended to be internal only, a wing's "actions" will be advertised to the corvid executable and available for calling using "corvid wing action xxx".
        
    
    
    
