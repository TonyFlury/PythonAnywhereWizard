"""Supply action icons for the desktop controls."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QPushButton


def _finish(name, light, middle, dark):
    """Return an SVG gradient with a highlight above the centre."""
    return (f'<linearGradient id="{name}" x2="0%" y2="100%">'
            f'<stop offset="0" stop-color="{light}"/>'
            f'<stop offset=".45" stop-color="{middle}"/>'
            f'<stop offset="1" stop-color="{dark}"/></linearGradient>')


_FINISHES = (
    _finish("blue", "#c2f4ff", "#51aff5", "#1259ad")
    + _finish("green", "#daff99", "#77ce40", "#258332")
    + _finish("gold", "#fff6ae", "#ffc852", "#d47c10")
    + _finish("steel", "#ffffff", "#dce6ef", "#839ab1")
    + _finish("glass", "#52788e", "#233f58", "#091b2b")
)


def _shape(path, finish="steel", edge="#445971"):
    """Return a solid SVG shape with a dark edge and the specified finish."""
    return f'<path d="{path}" fill="url(#{finish})" stroke="{edge}"/>'


def _line(path, colour="#304966", width=1.6):
    """Return an SVG line with the specified colour and width."""
    return f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="{width}"/>'


_PAGE = _shape("M4 2H15L20 7V21H4Z") + _shape("M15 2V7H20Z")
_PLAY = _shape("M7 3L21 12L7 21Z", "green", "#347530")
_FOLDER = (_shape("M2 19V4H10L12 6H21V19Z", "gold", "#a76313")
           + _shape("M2 20L5 9H23L20 20Z", "gold", "#a76313")
           + _line("M6 10H21", "#fffad2", 1))
_SAVE = (_shape("M3 2H18L21 5V21H3Z", "blue")
         + _shape("M7 2H17V9H7Z") + _line("M14 4V7")
         + _shape("M6 21V12H18V21Z") + _line("M8 15H16M8 18H14", "#74879a", 1))
_PENCIL = (_shape("M3 21L5 15L17 3L21 7L9 19Z", "gold", "#92551b")
           + _line("M5 15L9 19M15 5L19 9", "#724018", 1)
           + _line("M7 15L15 7", "#fff3ac", 1))
_REFRESH = _shape("M21 3V12H12L15.5 8.5A6 6 0 1 0 17 15H21A10 10 0 1 1 18 6Z", "blue")
_LENS = (_shape("M14 16L16 14L22 20L20 22Z", "glass")
         + _shape("M18 10A8 8 0 1 1 2 10A8 8 0 1 1 18 10Z", "blue")
         + _line("M5 10Q6 5 11 5", "white"))
_HELP = (_shape("M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12Z", "blue")
         + _line("M9 9A3 3 0 1 1 13 12Q12 12 12 14M12 17V17.2", "white", 2.4))
_ICONS = {
    "Installations": _shape("M3 2H21V10H3ZM3 12H21V20H3Z")
                     + _line("M6 6H8M6 16H8", "#168038", 2)
                     + _line("M12 6H18M12 16H18", "#42586b"),
    "Scripts": _PAGE + _shape("M8 7L17 13L8 19Z", "green", "#347530"),
    "Audit trail": _PAGE + _line("M7 7H12M7 11H16M7 15H12")
                   + _shape("M23 16A6 6 0 1 1 11 16A6 6 0 1 1 23 16Z", "blue")
                   + _line("M17 12V16L20 17", "white"),
    "Console": _shape("M9 16H15L16 20H19V21H5V20H8Z")
               + _shape("M1 3H23V18H1Z") + _shape("M3 5H21V16H3Z", "glass")
               + _line("M6 8L9 11L6 14M12 14H17", "#afffaf"),
    "Editor": _PAGE + _PENCIL,
    "Layout": _shape("M2 3H22V20H2Z") + _shape("M4 5H10V18H4Z", "blue")
              + _shape("M12 5H20V10H12Z", "gold") + _shape("M12 12H20V18H12Z", "blue"),
    "New installation": _shape("M2 3H19V10H2ZM2 11H19V18H2Z")
                        + _line("M5 6H7M5 14H7", "#168038", 2)
                        + _shape("M14 10H18V14H22V18H18V22H14V18H10V14H14Z", "green"),
    "What's this?": _HELP,
    "Script language help": _HELP,
    "Browse…": _FOLDER,
    "Open log files…": _FOLDER + _line("M8 13H18M8 16H15", "#754616"),
    "Import…": _PAGE + _shape("M22 11H14V7L6 13L14 19V15H22Z", "green"),
    "Export…": _PAGE + _shape("M7 11H15V7L23 13L15 19V15H7Z", "blue"),
    "Check syntax": _shape("M2 12L5 9L10 14L19 3L22 6L10 21Z", "green", "#347530"),
    "Save script": _SAVE,
    "Save as default": _SAVE,
    "Edit": _PENCIL,
    "Run script": _PLAY,
    "Manage": _shape("M2 5H22V8H2ZM2 15H22V18H2Z")
              + _shape("M6 2H11V11H6ZM14 12H19V21H14Z", "blue"),
    "Open PythonAnywhere": _shape("M2 5H19V21H2Z") + _shape("M4 9H17V19H4Z", "glass")
                            + _shape("M11 2H22V13L18 9L11 16L8 13L15 6Z", "green"),
    "Replace console…": _shape("M2 5H15V2L22 7L15 12V9H2Z", "blue")
                         + _shape("M22 15H9V12L2 17L9 22V19H22Z", "green"),
    "Read latest output": _REFRESH,
    "Find next": _LENS,
    "Root": _shape("M5 9H19V21H5Z") + _shape("M2 10L12 2L22 10V13L12 6L2 13Z", "gold")
            + _shape("M10 21V13H15V21Z", "blue"),
    "Up": _shape("M2 12L12 2L22 12H16V21H8V12Z", "blue"),
    "Refresh": _REFRESH,
    "Preview": _LENS,
    "Download…": _shape("M2 17H22V21H2Z") + _shape("M8 2H16V9H21L12 18L3 9H8Z", "green"),
}


def action_icon(title):
    """Return the icon for an action. Raise KeyError for an unknown title."""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<defs>{_FINISHES}</defs><g stroke-linecap="round" stroke-linejoin="round">'
           f'{_ICONS[title]}</g></svg>')
    image = QPixmap(60, 60)
    image.fill(Qt.transparent)
    with QPainter(image) as painter:
        QSvgRenderer(svg.encode()).render(painter)
    return QIcon(image)


def icon_button(title, description):
    """Return a button with a title for the tooltip and a description for help."""
    control = QPushButton()
    control.setIcon(action_icon(title))
    control.setIconSize(QSize(20, 20))
    control.setFixedSize(42, 36)
    control.setAutoDefault(False)
    control.setAccessibleName(title)
    control.setToolTip(title)
    control.setWhatsThis(description)
    return control
