"""Per-window colours for the Pad5Light Tk dashboard and its dialogs."""
import ctypes
from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk


FONT = '맑은 고딕'


@dataclass(frozen=True)
class Palette:
    bg: str
    card: str
    soft: str
    border: str
    fg: str
    muted: str
    disabled: str
    inactive: str
    accent: str
    tint: str
    hover: str
    primary: str
    primary_hover: str
    on_primary: str
    good: str
    bad: str
    warning: str
    warning_bg: str
    track: str
    switch_off: str
    slider_disabled: str


LIGHT = Palette(
    bg='#F1F5FA', card='#FFFFFF', soft='#F5F8FC', border='#D8E3F0',
    fg='#152641', muted='#526785', disabled='#72839B', inactive='#EFF3F8',
    accent='#205EE5', tint='#E7EFFF', hover='#D4E5FF',
    primary='#205EE5', primary_hover='#124CD3', on_primary='#FFFFFF',
    good='#007961', bad='#B52944', warning='#955111', warning_bg='#FFF2DF',
    track='#DFE8F4', switch_off='#8799B6', slider_disabled='#B5C3D9')

DARK = Palette(
    bg='#11151C', card='#1B212B', soft='#252E3B', border='#384454',
    fg='#E5EBF3', muted='#AFBED1', disabled='#8999AE', inactive='#202733',
    accent='#94BFFF', tint='#253F63', hover='#304E76',
    primary='#3265C8', primary_hover='#386BCF', on_primary='#F7FAFF',
    good='#69DDB6', bad='#FF94A1', warning='#FFC579', warning_bg='#493321',
    track='#364459', switch_off='#586980', slider_disabled='#64748A')


def palette(widget):
    return getattr(widget._root(), '_pad_palette', LIGHT)


def themed(widget, **roles):
    """Remember colour roles for classic Tk controls that don't use ttk styles."""
    widget._pad_roles = roles
    p = palette(widget)
    widget.configure(**{option: getattr(p, role) for option, role in roles.items()})
    return widget


def _title_bar(window, dark):
    # Windows may keep the system caption on older builds or in high contrast.
    if window.tk.call('tk', 'windowingsystem') != 'win32' or window.overrideredirect():
        return
    try:
        hwnd = ctypes.c_void_p(int(window.wm_frame(), 0))
        enabled = ctypes.c_int(dark)
        # DWMWA_USE_IMMERSIVE_DARK_MODE affects just this window.
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 20, ctypes.byref(enabled), ctypes.sizeof(enabled))
    except (AttributeError, OSError, ValueError, tk.TclError):
        pass


def _mapped(event):
    if isinstance(event.widget, tk.Wm) and palette(event.widget) is DARK:
        _title_bar(event.widget, True)


def _refresh(widget, p):
    if isinstance(widget, tk.Wm):
        widget.configure(bg=p.card if isinstance(widget, tk.Toplevel) else p.bg)
        _title_bar(widget, p is DARK)
    elif isinstance(widget, tk.Text):
        widget.configure(bg=p.soft, fg=p.fg, insertbackground=p.fg,
                         selectbackground=p.primary, selectforeground=p.on_primary)
    elif isinstance(widget, tk.Menu):
        widget.configure(bg=p.card, fg=p.fg, activebackground=p.tint,
                         activeforeground=p.accent, disabledforeground=p.disabled)
    elif isinstance(widget, ttk.Combobox):
        # Tk creates this Tcl listbox lazily and keeps it between openings.
        box = f'{widget}.popdown.f.l'
        if widget.tk.call('winfo', 'exists', box):
            widget.tk.call(box, 'configure', '-background', p.card, '-foreground', p.fg,
                           '-selectbackground', p.primary, '-selectforeground', p.on_primary)
    if hasattr(widget, '_pad_roles'):
        themed(widget, **widget._pad_roles)
    for child in widget.children.values():
        _refresh(child, p)


def configure_theme(root, dark=False):
    """Repaint in place. Keep the same ttk theme, widget tree, focus and values."""
    initial = not hasattr(root, '_pad_palette')
    p = root._pad_palette = DARK if dark else LIGHT
    style = ttk.Style(root)
    if initial:
        style.theme_use('clam')
        root.bind_class(root.winfo_class(), '<Map>', _mapped, add='+')
        root.bind_class('Toplevel', '<Map>', _mapped, add='+')
    style.configure('.', font=(FONT, 10), background=p.card, foreground=p.fg,
                    selectbackground=p.primary, selectforeground=p.on_primary,
                    focuscolor=p.accent, bordercolor=p.border, troughcolor=p.track,
                    lightcolor=p.card, darkcolor=p.card, arrowcolor=p.muted)
    style.map('.', background=[('disabled', p.card), ('active', p.soft)],
              foreground=[('disabled', p.disabled)],
              selectbackground=[('!focus', p.tint)], selectforeground=[('!focus', p.fg)])
    style.configure('TFrame', background=p.card)
    style.configure('TNotebook', background=p.bg, borderwidth=0)
    style.configure('TNotebook.Tab', background=p.card, foreground=p.muted, padding=(12, 4))
    style.map('TNotebook.Tab', background=[('selected', p.tint), ('active', p.soft)],
              lightcolor=[('selected', p.tint), ('!selected', p.card)],
              foreground=[('selected', p.accent), ('active', p.fg)])
    # Visible navigation lives in the fixed toolbar, even when a page scrolls.
    style.layout('Pages.TNotebook.Tab', [])
    style.configure('Pages.TNotebook.Tab', padding=0, borderwidth=0)
    style.configure('Pages.TNotebook', tabmargins=0, borderwidth=0)
    style.configure('Muted.TLabel', foreground=p.muted, font=(FONT, 9))
    style.configure('Hint.TLabel', foreground=p.accent, background=p.tint, font=('Segoe UI', -13, 'bold'))
    style.configure('Heading.TLabel', foreground=p.fg, font=(FONT, -17, 'bold'))
    style.configure('Sub.TLabel', foreground=p.fg, font=(FONT, -14, 'bold'))
    style.configure('Warning.TLabel', foreground=p.warning)
    style.configure('Accent.TLabel', foreground=p.accent)
    style.configure('TButton', padding=(9, 5), relief='flat')
    for name, base, ink, hover, edge in (
            ('TButton', p.soft, p.fg, p.tint, p.border),
            ('Accent.TButton', p.primary, p.on_primary, p.primary_hover, p.primary),
            ('Selected.TButton', p.tint, p.accent, p.hover, p.accent),
            ('Danger.TButton', '#B52944', p.on_primary, '#99223A', '#B52944'),
            ('Link.TButton', p.card, p.accent, p.tint, p.card),
            ('Nav.TButton', p.card, p.muted, p.soft, p.card),
            ('Active.Nav.TButton', p.tint, p.accent, p.hover, p.tint)):
        style.configure(name, background=base, foreground=ink, bordercolor=edge,
                        lightcolor=base, darkcolor=base)
        style.map(name, background=[('disabled', p.inactive), ('pressed', hover), ('active', hover)],
                  bordercolor=[('disabled', p.border), ('focus', p.accent)],
                  foreground=[('disabled', p.disabled)],
                  lightcolor=[('disabled', p.inactive)], darkcolor=[('disabled', p.inactive)])
    for name in ('Nav.TButton', 'Active.Nav.TButton', 'Link.TButton'):
        style.configure(name, font=(FONT, -14, 'bold'), padding=(10, 5))
    for name in ('Run.Accent.TButton', 'Stop.TButton', 'Stop.Danger.TButton'):
        style.configure(name, font=(FONT, -15, 'bold'), padding=(15, 9))
    for name in ('TCombobox', 'TSpinbox', 'TEntry'):
        style.configure(name, fieldbackground=p.soft, background=p.card, foreground=p.fg,
                        arrowcolor=p.muted, insertcolor=p.fg, bordercolor=p.border,
                        padding=(6, 3) if name != 'TSpinbox' else (5, 1))
        style.map(name, fieldbackground=[('disabled', p.inactive), ('readonly', p.soft)],
                  background=[('disabled', p.inactive), ('active', p.tint)],
                  foreground=[('disabled', p.disabled), ('readonly', p.fg)],
                  arrowcolor=[('disabled', p.disabled)], bordercolor=[('focus', p.accent)])
    for name in ('TCheckbutton', 'TRadiobutton'):
        style.configure(name, background=p.card, foreground=p.fg, indicatorbackground=p.card)
        # Clam draws a black mark, independent of the label foreground.
        style.map(name, foreground=[('disabled', p.disabled)], background=[('active', p.card)],
                  indicatorbackground=[('disabled', 'selected', p.disabled if dark else p.track),
                                       ('disabled', p.inactive), ('selected', p.accent if dark else p.tint),
                                       ('active', p.soft)],
                  bordercolor=[('selected', p.accent), ('!selected', p.disabled)])
    style.configure('Horizontal.TScale', background=p.accent, troughcolor=p.track,
                    bordercolor=p.border, lightcolor=p.accent, darkcolor=p.accent, sliderlength=17)
    style.map('Horizontal.TScale', background=[('disabled', p.slider_disabled), ('active', p.accent)])
    style.configure('TScrollbar', background=p.border, troughcolor=p.bg, arrowcolor=p.fg)
    style.map('TScrollbar', background=[('active', p.switch_off)])
    style.configure('TProgressbar', background=p.accent)
    style.configure('TMenubutton', background=p.soft)
    style.map('Toolbutton', background=[('disabled', p.inactive), ('selected', p.tint), ('active', p.soft)],
              lightcolor=[('pressed', p.tint)], darkcolor=[('pressed', p.tint)])
    style.configure('Treeview', background=p.card, fieldbackground=p.card, foreground=p.fg, rowheight=24)
    style.map('Treeview', background=[('selected', p.tint)], foreground=[('selected', p.accent)])
    style.configure('Remap.Treeview', rowheight=26)
    style.configure('Treeview.Heading', background=p.bg, foreground=p.fg)
    for kind, options in {
        'Toplevel': dict(background=p.card),
        # tkinter.simpledialog uses classic widgets for names and shortcuts.
        'Frame': dict(background=p.card),
        'Label': dict(background=p.card, foreground=p.fg),
        'Button': dict(background=p.soft, foreground=p.fg, activeBackground=p.tint,
                       activeForeground=p.accent, highlightBackground=p.card),
        'Entry': dict(background=p.soft, foreground=p.fg, insertBackground=p.fg,
                      selectBackground=p.primary, selectForeground=p.on_primary),
        'Text': dict(background=p.soft, foreground=p.fg, insertBackground=p.fg,
                     selectBackground=p.primary, selectForeground=p.on_primary),
        'Menu': dict(background=p.card, foreground=p.fg, activeBackground=p.tint,
                     activeForeground=p.accent, disabledForeground=p.disabled),
        'TCombobox*Listbox': dict(background=p.card, foreground=p.fg,
                                  selectBackground=p.primary, selectForeground=p.on_primary),
    }.items():
        for key, value in options.items():
            root.option_add(f'*{kind}.{key}', value)
    if initial:
        root.configure(bg=p.bg)
    else:
        _refresh(root, p)
