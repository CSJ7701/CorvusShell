import sys
import click
import json
import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

APP_ID = "org.corvus.Shell"
OBJECT_PATH = "/org/corvus/Shell"

def get_dbus_proxy(interface_name: str = "org.gtk.Actions"):
    """Acquire a DBus proxy for the running corvus daemon."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        proxy = Gio.DBusProxy.new_sync(
            bus, Gio.DBusProxyFlags.NONE,
            None, APP_ID, OBJECT_PATH,
            interface_name, None)
        return proxy
    except GLib.Error as e:
        click.echo(f"Error connecting to corvus daemon over DBus: {e}", err=True)
        sys.exit(1)

def call_dbus_method(method_name: str, parameters: GLib.Variant=None, interface_name: str = "org.corvus.Shell"):
    """Helper to synchronously invoke a DBus method on the corvus daemon."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        proxy = Gio.DBusProxy.new_sync(
            bus, Gio.DBusProxyFlags.NONE,
            None, APP_ID, OBJECT_PATH,
            interface_name, None)
        return proxy.call_sync(
            method_name, parameters,
            Gio.DBusCallFlags.NONE, -1, None)
    except GLib.Error as e:
        click.echo(f"Error communicating with corvus daemon: {e}", err=True)
        sys.exit(1)

def activate_action(action_name: str, parameter=None):
    """Invokes a GAction on the corvus application over DBus."""
    # GAction parameter formatting: (action_name, parameter_variant_list, platform_data)
    param_variant = [parameter] if parameter is not None else []
    call_dbus_method(
        "Activate", GLib.Variant("(sava{sv})", (action_name, param_variant, {})),
        interface_name="org.gtk.Actions",)

@click.group()
def cli():
    """corvid - Command line interface & IPC controller for Corvus shell."""
    pass

@cli.command("list")
def list_wings():
    """List all defined wings and their current visibility state."""
    res = call_dbus_method("ListWings", None)
    json_raw = res.get_child_value(0).get_string()
    wings = json.loads(json_raw)

    if not wings:
        click.echo("No wings currently registered.")
        return

    click.echo("Registered Wings:")
    for w in wings:
        status = "[visible]" if w.get("visible") else "[hidden]"
        path_str = f" ({w['filepath']})" if w.get("filepath") != "Unknown" else ""
        click.echo(f"• {w['name']:<15} {status:<10}{path_str}")

@cli.command("reload")
def reload_config():
    """Reload components and CSS styles without restarting daemon."""
    click.echo("Reloading shell components...")
    activate_action("reload")

@cli.group()
def wing():
    """Manage and interact with specific Wings."""
    pass

@wing.command("show")
@click.argument("name")
def wing_show(name: str):
    """Show the specified wing."""
    click.echo(f"Showing wing '{name}'...")
    activate_action("wing-show", GLib.Variant("s", name))
    
@wing.command("hide")
@click.argument("name")
def wing_hide(name: str):
    """Hide the specified Wing."""
    click.echo(f"Hiding wing '{name}'...")
    activate_action("wing-hide", GLib.Variant("s", name))


@wing.command("toggle")
@click.argument("name")
def wing_toggle(name: str):
    """Toggle visibility state of the specified Wing."""
    click.echo(f"Toggling wing '{name}'...")
    activate_action("wing-toggle", GLib.Variant("s", name))


@wing.command("info")
@click.argument("name")
def wing_info(name: str):
    """Display detailed info and parameters for a Wing."""
    res = call_dbus_method("GetWingInfo", GLib.Variant("(s)", (name,)))
    json_raw = res.get_child_value(0).get_string()
    data = json.loads(json_raw)

    if not data:
        click.echo(f"Error: Wing '{name}' not found.", err=True)
        sys.exit(1)

    click.echo(f"Wing Info: {data.get('name')}")
    click.echo(f"  File Path: {data.get('filepath', 'Unknown')}")
    click.echo(f"  Preload:   {data.get('preload', True)}")
    click.echo(f"  Layer:     {data.get('layer', 'top')}")
    click.echo(f"  Anchors:   {data.get('anchor', [])}")

    feathers = data.get("feathers", [])
    click.echo(f"  Feathers:  {', '.join(feathers) if feathers else 'None'}")

    pinions = data.get("pinions", [])
    click.echo(f"  Pinions:   {', '.join(pinions) if pinions else 'None'}")

    actions = data.get("actions", {})
    click.echo("  Actions:")
    if actions:
        for act_name, doc in actions.items():
            doc_str = f" - {doc}" if doc else ""
            click.echo(f"    • {act_name}{doc_str}")
    else:
        click.echo("   None")


@wing.command("action")
@click.argument("name")
@click.argument("action_name")
def wing_action(name: str, action_name: str):
    """Trigger a custom action on a Wing."""
    click.echo(f"Triggering action '{action_name}' on wing '{name}'...")
    res = call_dbus_method("RunWingAction", GLib.Variant("(ss)", (name, action_name)))
    json_raw = res.get_child_value(0).get_string()
    response = json.loads(json_raw)

    if response.get("success"):
        click.echo(f"Success: {response.get('result')}")
    else:
        click.echo(f"Error executing action: {response.get('message')}", err=True)
        sys.exit(1)


def main():
    cli()


if __name__ == "__main__":
    main()
    
            
