
from typing import TYPE_CHECKING, Set, Any
from gi.repository import GObject
from corvus.logger import get_logger

if TYPE_CHECKING:
    from corvus.app import CorvusApp


class Pinion(GObject.Object):
    """Base class for background data services and system integration."""

    # Marker used by ComponentLoader to discover valid Pinions
    is_pinion: bool = True
    name: str = ""

    def __init__(self, app: "CorvusApp"):
        super().__init__()
        self.app = app
        self._attached_subscribers: Set[Any] = set()
        if not self.name:
            self.name = self.__class__.__name__.lower()
        self.logger = get_logger(f"pinion.{self.name}")

    def start(self):
        """Called automatically by ComponentLoader after instantiation."""
        self.logger.debug("Pinion started - no start logic defined.")

    def stop(self):
        """Called during daemon shutdown or configuration reload."""
        self.logger.debug("Pinion stopped - no stop logic defined.")

    def register_subscriber(self, subscriber: Any):
        """Track feathers and wings attached to this pinion."""
        self._attached_subscribers.add(subscriber)

    def unregister_subscriber(self, subscriber: Any):
        self._attached_subscribers.discard(subscriber)

    def get_subscribers(self) -> Set[Any]:
        return set(self._attached_subscribers)

    
