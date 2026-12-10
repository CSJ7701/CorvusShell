from typing import Dict, Any, Optional, Callable
from gi.repository import GLib, Gtk4LayerShell, Gsk, Gdk
from corvus.logger import get_logger

class AnimationEngine:
    """Central engine to interpolate widget/wing properties using cubic bezier curves."""

    @staticmethod
    def cubic_bezier(t: float, x1: float, y1: float, x2: float, y2: float) -> float:
        """
        Calculates the Y value of a cubic bezier curve for a given X progress (t in [0, 1])
        defined by control points (x1, y1) and (x2, y2). Uses Newton-Raphson iteration.
        """
        if t <= 0.0:
            return 0.0
        if t >= 1.0:
            return 1.0

        def sample_curve_x(t_val):
            return ((1-t_val) ** 3 * 0.0 +
                    3 * (1-t_val) ** 2 * t_val * x1 +
                    3 * (1-t_val) * t_val ** 2 * x2 +
                    t_val ** 3 * 1.0)
        def sample_curve_y(t_val):
            return ((1 - t_val) ** 3 * 0.0 +
                    3 * (1-t_val) ** 2 * t_val * y1 +
                    3 * (1-t_val) * t_val ** 2 * y2 +
                    t_val ** 3 * 1.0)
        def sample_curve_derivative_x(t_val):
            return (3 * (1-t_val) ** 2 * x1 +
                    6 * (1-t_val) * t_val * (x2-x1) +
                    3 * t_val ** 2 * (1.0-x2))

        t_guess = t
        for _ in range(5):
            current_x = sample_curve_x(t_guess) - t
            if abs(current_x) < 1e-5:
                break
            derivative = sample_curve_derivative_x(t_guess)
            if abs(derivative) < 1e-6:
                break
            t_guess -= current_x/derivative
        return sample_curve_y(t_guess)
        

        

    @classmethod
    def animate(cls, target_object: Any, anim_config: Dict[str,Any], on_complete: Optional[Callable]=None):
        """
        Runs an animation on a target object based on configuration parametrs:
        {
           "property": "margin-top",
           "from": -200,
           "to": 0,
           "duration": 300, #ms
           "curve": [0.1, 0.9, 0.2, 1] # x1, y1, x2, y2
        }
        """

        # Cancel ongoing timers to prevent race condition
        existing_id = getattr(target_object, "_active_anim_source_id", None)
        if existing_id is not None:
            GLib.source_remove(existing_id)
            target_object._active_anime_source_id = None
            
        duration_ms = anim_config.get("duration", 250)
        duration_sec = duration_ms / 1000.0 # Convert to seconds
        start_val = anim_config["from"]
        end_val = anim_config["to"]
        prop = anim_config["property"]
        x1, y1, x2, y2 = anim_config.get("curve", [0.25, 0.1, 0.25, 1.0])

        start_time = GLib.get_monotonic_time() / 1_000_000.0

        def _on_tick():
            current_time = GLib.get_monotonic_time() / 1_000_000.0
            elapsed = current_time - start_time
            progress = min(1.0, elapsed / duration_sec)

            eased_progress = cls.cubic_bezier(progress, x1, y1, x2, y2)
            current_val = start_val + (end_val - start_val) * eased_progress

            cls._apply_property(target_object, prop, current_val)

            if progress >= 1.0:
                target_object._active_anim_source_id = None
                if on_complete:
                    on_complete()
                return False
            return True

        target_object._active_anim_source_id = GLib.timeout_add(16, _on_tick)


    @staticmethod
    def _apply_property(obj, prop, val):
        logger = get_logger("corvus.animation")
        logger.debug(f"Animating {prop}: {val}")
        if prop.startswith("margin-"):
            # Map to Gtk4LayerShell margins if it's a wing
            edge_map = {
                "margin-top": Gtk4LayerShell.Edge.TOP,
                "margin-bottom": Gtk4LayerShell.Edge.BOTTOM,
                "margin-left": Gtk4LayerShell.Edge.LEFT,
                "margin-right": Gtk4LayerShell.Edge.RIGHT,
            }
            if prop in edge_map:
                logger.debug("Margin!")
                Gtk4LayerShell.set_margin(obj, edge_map[prop], int(val))
        elif prop == "opacity":
            logger.debug("Opacity!")
            obj.set_opacity(val)
        elif prop in ("width", "height"):
            w = int(val) if prop == "width" else obj.get_width()
            h = int(val) if prop == "height" else obj.get_height()
            logger.debug(f"Height/Width: {h}, {w}")
            obj.set_size_request(w, h)
        elif prop == "translate-x":
            transform = Gsk.Transform.translate(None, Gdk.graphene.Point(val, 0)) if val != 0 else None
            
