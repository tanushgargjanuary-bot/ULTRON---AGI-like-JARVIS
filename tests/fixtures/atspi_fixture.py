#!/usr/bin/env python3
"""Small GTK window used only to prove the Linux AT-SPI and X11 desktop path."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402


def main() -> int:
    window = Gtk.Window()
    window.set_title("ULTRON CI Accessibility Fixture")
    window.set_default_size(720, 420)
    window.set_position(Gtk.WindowPosition.CENTER)
    window.set_accept_focus(True)

    layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    layout.set_border_width(24)
    label = Gtk.Label(label="ULTRON accessibility proof fixture")
    entry = Gtk.Entry()
    entry.set_placeholder_text("Fixture input")
    button = Gtk.Button(label="Accessible fixture action")
    layout.pack_start(label, False, False, 0)
    layout.pack_start(entry, False, False, 0)
    layout.pack_start(button, False, False, 0)
    window.add(layout)
    window.connect("destroy", Gtk.main_quit)
    window.show_all()
    window.present()
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
