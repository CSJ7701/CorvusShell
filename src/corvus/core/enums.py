import gi
gi.require_version('Gtk4LayerShell', '1.0')
from gi.repository import Gtk, Gtk4LayerShell

ANCHOR_MAP = {
    "top": Gtk4LayerShell.Edge.TOP,
    "bottom": Gtk4LayerShell.Edge.BOTTOM,
    "left": Gtk4LayerShell.Edge.LEFT,
    "right": Gtk4LayerShell.Edge.RIGHT,
}

LAYER_MAP = {
    "background": Gtk4LayerShell.Layer.BACKGROUND,
    "bottom": Gtk4LayerShell.Layer.BOTTOM,
    "top": Gtk4LayerShell.Layer.TOP,
    "overlay": Gtk4LayerShell.Layer.OVERLAY,
}

KEYBOARD_MODE_MAP = {
    "none": Gtk4LayerShell.KeyboardMode.NONE,
    "exclusive": Gtk4LayerShell.KeyboardMode.EXCLUSIVE,
    "on_demane": Gtk4LayerShell.KeyboardMode.ON_DEMAND,
}

ORIENTATION_MAP = {
    "horizontal": Gtk.Orientation.HORIZONTAL,
    "vertical": Gtk.Orientation.VERTICAL,
}

ALIGN_MAP = {
    "fill": Gtk.Align.FILL,
    "start": Gtk.Align.START,
    "end": Gtk.Align.END,
    "center": Gtk.Align.CENTER,
    "baseline": Gtk.Align.BASELINE,
}

