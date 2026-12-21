"""Theme definitions and stylesheet generator for Kinetic Cut.

Three workspace palettes: Default, Obsidian and Ableton Grey.
Saved IDs remain stable; retired or unknown IDs safely resolve to Default.

Includes comprehensive component styling, seamless tree highlights without
branch boxes, dynamic icon color tokens, and theme-matched canvas/timeline tokens.
"""
from typing import Any

PALETTES: dict[str, dict[str, Any]] = {
    "default": {
        "id": "default",
        "name": "DaVinci Dark (Default)",
        "tagline": "Professional post-production charcoal dark workspace",
        "is_light": False,
        "bg_main": "#1b1c20",
        "bg_topbar": "#1d1e22",
        "bg_panel": "#202126",
        "bg_viewer": "#1f2024",
        "bg_timeline": "#1b1c20",
        "bg_surface": "#24252a",
        "bg_input": "#1d1e22",
        "bg_selected": "#404550",
        "bg_hover": "#32343a",
        "border": "#111216",
        "border_subtle": "#282b32",
        "text_main": "#f2f3f5",
        "text_sub": "#9397a0",
        "text_selected": "#ffffff",
        "accent": "#dc7465",
        "accent_hover": "#ed8878",
        "slider_groove": "#15161a",
        "slider_handle": "#96999e",
        "scroll_handle": "#555a64",
        "icon_color": "#d8dae0",
        "icon_sub_color": "#9397a0",
        "effect_icon_color": "#8ba2bd",
        "viewer_bg": "#191a1d",
        "timeline_bg": "#191a1e",
        "timeline_track_bg": "#202126",
        "timeline_track_alt": "#1c1d22",
        "timeline_header_bg": "#2b2c31",
        "timeline_ruler_bg": "#26272c",
        "timeline_divider": "#0b0c0f",
        "timeline_text": "#eef0f3",
        "swatch1": "#1b1c20",
        "swatch2": "#202126",
        "swatch3": "#dc7465",
        "swatch4": "#f2f3f5",
        "bg_tool_checked": "#2c303c",
        "text_tool_checked": "#ffffff",
        "nav_edit_color": "#e0796b",
        "nav_deliver_color": "#68a8df",
        "nav_phone_color": "#8bbce3",
        "nav_inactive_color": "#8b919e",
    },
    "ableton_gray": {
        "id": "ableton_gray",
        "name": "Ableton Studio Gray",
        "tagline": "Authentic matte neutral studio gray inspired by Ableton Live",
        "is_light": True,
        "bg_main": "#8c8c8c",
        "bg_topbar": "#808080",
        "bg_panel": "#888888",
        "bg_viewer": "#767676",
        "bg_timeline": "#7a7a7a",
        "bg_surface": "#969696",
        "bg_input": "#707070",
        "bg_selected": "#5c5c5c",
        "bg_hover": "#767676",
        "border": "#4c4c4c",
        "border_subtle": "#606060",
        "text_main": "#101010",
        "text_sub": "#262626",
        "text_selected": "#ffffff",
        "accent": "#ff764d",
        "accent_hover": "#ff8d69",
        "bg_tool_checked": "#ff764d",
        "text_tool_checked": "#101010",
        "slider_groove": "#545454",
        "slider_handle": "#222222",
        "scroll_handle": "#4a4a4a",
        "icon_color": "#141414",
        "icon_sub_color": "#2c2c2c",
        "effect_icon_color": "#1a1a1a",
        "viewer_bg": "#727272",
        "timeline_bg": "#7a7a7a",
        "timeline_track_bg": "#6a6a6a",
        "timeline_track_alt": "#646464",
        "timeline_header_bg": "#585858",
        "timeline_ruler_bg": "#6e6e6e",
        "timeline_divider": "#444444",
        "timeline_text": "#ffffff",
        "swatch1": "#8c8c8c",
        "swatch2": "#808080",
        "swatch3": "#ff764d",
        "swatch4": "#101010",
        "nav_edit_color": "#c2451b",
        "nav_deliver_color": "#c2451b",
        "nav_phone_color": "#c2451b",
        "nav_inactive_color": "#303030",
    },
    "final_cut_obsidian": {
        "id": "final_cut_obsidian",
        "name": "Final Cut Obsidian",
        "tagline": "Deep macOS obsidian dark with refined cool graphite panels",
        "is_light": False,
        "bg_main": "#121214",
        "bg_topbar": "#161619",
        "bg_panel": "#1b1b1f",
        "bg_viewer": "#0c0c0e",
        "bg_timeline": "#121214",
        "bg_surface": "#222226",
        "bg_input": "#161619",
        "bg_selected": "#283b54",
        "bg_hover": "#2e2e34",
        "border": "#0a0a0c",
        "border_subtle": "#2a2a30",
        "text_main": "#f0f0f4",
        "text_sub": "#8c8c94",
        "text_selected": "#ffffff",
        "accent": "#388bfd",
        "accent_hover": "#58a6ff",
        "bg_tool_checked": "#388bfd",
        "text_tool_checked": "#ffffff",
        "slider_groove": "#0e0e11",
        "slider_handle": "#909098",
        "scroll_handle": "#484850",
        "icon_color": "#f0f0f4",
        "icon_sub_color": "#8c8c94",
        "effect_icon_color": "#388bfd",
        "viewer_bg": "#0e0e10",
        "timeline_bg": "#101012",
        "timeline_track_bg": "#18181c",
        "timeline_track_alt": "#141417",
        "timeline_header_bg": "#202026",
        "timeline_ruler_bg": "#19191e",
        "timeline_divider": "#09090a",
        "timeline_text": "#f0f0f4",
        "swatch1": "#121214",
        "swatch2": "#1b1b1f",
        "swatch3": "#388bfd",
        "swatch4": "#f0f0f4",
        "nav_edit_color": "#388bfd",
        "nav_deliver_color": "#388bfd",
        "nav_phone_color": "#388bfd",
        "nav_inactive_color": "#8c8c94",
    },
}

# Keep persisted IDs stable; retired IDs deliberately fall back to Default.
PALETTES = {key: PALETTES[key] for key in ('default', 'final_cut_obsidian', 'ableton_gray')}
PALETTES['default'].update(name='Default', tagline='Familiar charcoal, warm coral accents.')
PALETTES['final_cut_obsidian'].update(name='Obsidian', tagline='Deep graphite, crisp blue accents.')
PALETTES['ableton_gray'].update(
    name='Ableton Grey', tagline='Matte studio grey, dark ink, orange accents.',
    bg_main='#999999', bg_topbar='#969696', bg_panel='#a3a3a3', bg_surface='#adadad',
    bg_input='#b9b9b9', bg_hover='#bcbcbc', bg_viewer='#858585',
    text_sub='#303030', icon_sub_color='#303030',
    timeline_header_bg='#969696', timeline_ruler_bg='#a3a3a3', timeline_text='#101010',
    slider_handle='#242424', viewer_bg='#505050',
)
for _p in PALETTES.values():
    _light = _p['is_light']
    _p.update(
        text_disabled='#505050' if _light else '#858991',
        accent_text='#101010',
        accent_ink='#762600' if _light else _p['accent'],
        info='#0b2c4d' if _light else '#8fbbe7',
        success='#06351a' if _light else '#75d99c',
        warning='#492900' if _light else '#f3cf7c',
        danger='#5b1018' if _light else '#ff9399',
        success_bg='#a8b9ab' if _light else '#192d23',
        danger_bg='#c7aaa9' if _light else '#302027',
        on_badge='#ffffff', badge_bg='#245c38' if _light else '#25663e',
        warning_badge='#775000' if _light else '#775716',
        on_dark='#c6ceda',
        tab_icon=_p['icon_color'],
        progress_fill=_p['accent'] if _light else '#205ba4' if _p['id']=='final_cut_obsidian' else '#a64739',
        # Refined controls: the gap colour between panels, a pressed shade and a stronger line for hover.
        bg_gap={'default': '#151619', 'final_cut_obsidian': '#0a0a0c', 'ableton_gray': '#8a8a8a'}[_p['id']],
        bg_pressed={'default': '#2a2c32', 'final_cut_obsidian': '#26262c', 'ableton_gray': '#b0b0b0'}[_p['id']],
        nav_checked_text=_p['text_main'] if _light else _p['text_selected'],
        nav_text=_p['text_main'] if _light else _p['text_sub'],
        line_strong={'default': '#454953', 'final_cut_obsidian': '#3c3c44', 'ableton_gray': '#5e5e5e'}[_p['id']],
    )
    # Translucent tints (badges, soft buttons, notices): the colour over whatever panel it sits on.
    for _name in ('accent', 'success', 'warning', 'danger', 'info'):
        _hex = _p[_name].lstrip('#'); _rgb = ','.join(str(int(_hex[i:i+2], 16)) for i in (0, 2, 4))
        _p[_name + '_soft'] = f'rgba({_rgb},{0.22 if _light else 0.15})'
        _p[_name + '_line'] = f'rgba({_rgb},{0.65 if _light else 0.45})'

THEME_DEFINITIONS = [
    {
        "id": p["id"],
        "name": p["name"],
        "tagline": p["tagline"],
        "swatches": [p["swatch1"], p["swatch2"], p["swatch3"], p["swatch4"]],
    }
    for p in PALETTES.values()
]


def get_active_theme_palette(theme_key: str = "default") -> dict[str, Any]:
    """Retrieve color palette dictionary for the given theme key."""
    return PALETTES.get(theme_key) or PALETTES["default"]


def get_icon_color(theme_key: str = "default") -> str:
    """Retrieve primary icon color for the given theme."""
    p = get_active_theme_palette(theme_key)
    return str(p.get("icon_color", "#d8dae0"))


def get_theme_stylesheet(theme_key: str = "default") -> str:
    from .icons import resource_path
    p = PALETTES.get(theme_key) or PALETTES["default"]
    is_light = bool(p.get("is_light", False))
    tab_border = p["accent"]
    combo_arrow = resource_path('assets', 'icons', 'dropdown-chevron' + ('-dark' if is_light else '') + '.svg').as_posix()
    check_icon = resource_path('assets', 'icons', 'check.svg').as_posix()

    return f"""
/* --- Core Base --- */
* {{ font-family: "Segoe UI", "Segoe UI Variable", sans-serif; font-size: 11px; }}
QMainWindow, QWidget {{ background: {p["bg_main"]}; color: {p["text_main"]}; }}
QLabel {{ background: transparent; color: {p["text_main"]}; }}

/* --- Toolbars & Panels --- */
QFrame#topbar {{ background: {p["bg_topbar"]}; border-bottom: 1px solid {p["border"]}; }}
QWidget#viewerPanel {{ background: {p["bg_viewer"]}; }}
QWidget#timelinePanel {{ background: {p["bg_timeline"]}; border-top: 1px solid {p["border"]}; }}
QWidget#pageFooter {{ background: {p["bg_topbar"]}; border-top: 1px solid {p["border"]}; }}

/* --- Media Pool & Power Bins Headers & Trees --- */
QLabel#mediaPoolTitle {{
    color: {p["text_main"]};
    font-size: 14px;
    font-weight: 700;
    padding: 7px 6px;
    border-bottom: 1px solid {p["border"]};
}}
QLabel#powerBinsTitle, QLabel#panelTitle, QLabel#inspectorFilename {{
    background: {p["bg_panel"]};
    border-bottom: 1px solid {p["border"]};
    color: {p["text_main"]};
    font-size: 13px;
    font-weight: 700;
    padding: 6px 8px;
}}

/* --- Continuous Selection Tree Widgets (Zero empty branch boxes) --- */
QTreeWidget {{
    show-decoration-selected: 1;
    background: {p["bg_surface"]};
    color: {p["text_main"]};
    border: none;
    font-size: 13px;
    font-weight: 500;
}}
QTreeWidget#poolFolderTree, QTreeWidget#powerFolderTree {{
    show-decoration-selected: 1;
    background: {p["bg_surface"]};
    border: none;
    font-size: 13px;
    font-weight: 500;
}}
QTreeWidget::branch {{
    background: transparent;
}}
QTreeWidget::branch:selected,
QTreeWidget#poolFolderTree::branch:selected,
QTreeWidget#powerFolderTree::branch:selected {{
    background: {p["bg_selected"]};
}}
QTreeWidget::branch:hover,
QTreeWidget#poolFolderTree::branch:hover,
QTreeWidget#powerFolderTree::branch:hover {{
    background: {p["bg_hover"]};
}}
QTreeWidget::item,
QTreeWidget#poolFolderTree::item,
QTreeWidget#powerFolderTree::item {{
    height: 25px;
    padding: 3px 5px;
    margin: 0px;
    border: none;
    border-radius: 0px;
    color: {p["text_main"]};
}}
QTreeWidget::item:hover,
QTreeWidget#poolFolderTree::item:hover,
QTreeWidget#powerFolderTree::item:hover {{
    background: {p["bg_hover"]};
    color: {p["text_main"]};
    border: none;
    border-radius: 0px;
}}
QTreeWidget::item:selected,
QTreeWidget#poolFolderTree::item:selected,
QTreeWidget#powerFolderTree::item:selected {{
    background: {p["bg_selected"]};
    color: {p["text_selected"]};
    border: none;
    border-radius: 0px;
}}

/* --- Controls & ToolButtons --- */
QToolButton {{ background: {p["bg_panel"]}; border: 0; padding: 5px; color: {p["text_main"]}; border-radius: 4px; }}
QToolButton:hover {{ background: {p["bg_hover"]}; }}
QToolButton:checked {{ background: {p["bg_selected"]}; color: {p["text_selected"]}; border-bottom: 2px solid {p["accent"]}; }}
QToolButton[editorTool="true"]:checked {{ background: {p.get("bg_tool_checked", p["bg_selected"])}; border: 1px solid {p["accent"]}; color: {p.get("text_tool_checked", p["text_selected"])}; }}
QToolButton[panelToggle="true"] {{ background: {p["bg_panel"]}; color: {p["text_main"]}; padding: 7px 9px; }}
QToolButton[panelToggle="true"]:hover {{ background: {p["bg_hover"]}; color: {p["text_main"]}; }}
QToolButton[panelToggle="true"]:checked {{ background: {p["bg_selected"]}; border-bottom: 2px solid {p["accent"]}; color: {p["text_selected"]}; }}
QToolButton[pageNav="true"] {{ background: transparent; color: {p["text_sub"]}; padding: 3px 12px; }}
QToolButton[pageNav="true"]:hover {{ background: {p["bg_hover"]}; color: {p["text_main"]}; }}
QToolButton[pageNav="true"]:checked {{ background: {p["bg_selected"]}; border-bottom: 2px solid {p["accent"]}; color: {p["text_selected"]}; }}
QToolButton:disabled {{ color: {p["text_sub"]}; background: transparent; border-color: transparent; }}

/* --- Buttons --- */
QPushButton {{
    border: 1px solid {p["border_subtle"]};
    background: {p["bg_panel"]};
    color: {p["text_main"]};
    border-radius: 4px;
    padding: 6px 12px;
    font-weight: 500;
}}
QPushButton:hover {{ background: {p["bg_hover"]}; border-color: {p["accent"]}; }}
QPushButton:pressed {{ background: {p["bg_input"]}; border-color: {p["accent"]}; }}
QPushButton[accent="true"] {{
    background: {p["accent"]};
    color: {p['accent_text']};
    border-color: {p["accent_hover"]};
    font-weight: 600;
}}
QPushButton[accent="true"]:hover {{ background: {p["accent_hover"]}; }}
QPushButton[quiet="true"] {{ background: transparent; border: 0; color: {p["text_main"]}; font-weight: 500; }}
QPushButton[quiet="true"]:hover {{ background: {p["bg_hover"]}; color: {p["text_main"]}; }}
QPushButton:disabled {{ background: {p["bg_input"]}; color: {p["text_sub"]}; border-color: {p["border"]}; }}

/* --- Inputs --- */
QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit {{
    background: {p["bg_input"]};
    color: {p["text_main"]};
    border: 1px solid {p["border"]};
    border-radius: 3px;
    padding: 4px 6px;
    selection-background-color: {p["bg_selected"]};
    selection-color: {p["text_selected"]};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{
    border-color: {p["accent"]};
}}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    color: {p["text_sub"]};
    background: {p["bg_panel"]};
    border-color: {p["border"]};
}}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{
    background: {p["bg_panel"]};
    width: 16px;
    border-color: {p["border"]};
}}

/* --- ComboBox --- */
QComboBox {{
    background: {p["bg_input"]};
    color: {p["text_main"]};
    border: 1px solid {p["border"]};
    border-radius: 4px;
    padding: 4px 8px;
    padding-right: 28px;
    min-height: 20px;
    selection-background-color: {p["bg_selected"]};
    selection-color: {p["text_selected"]};
}}
QComboBox:hover {{
    border-color: {p["accent"]};
    background: {p["bg_hover"]};
}}
QComboBox:focus, QComboBox:on {{
    border-color: {p["accent"]};
}}
QComboBox:disabled {{
    color: {p["text_sub"]};
    background: {p["bg_panel"]};
    border-color: {p["border"]};
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 26px;
    border: none;
    background: transparent;
}}
QComboBox::drop-down:hover {{
    background: transparent;
}}
QComboBox::down-arrow {{
    image: url("{combo_arrow}");
    width: 14px;
    height: 14px;
    border: none;
    background: transparent;
    margin: 0;
}}
QComboBox QAbstractItemView {{
    background-color: {p["bg_surface"]};
    color: {p["text_main"]};
    border: 1px solid {p["border"]};
    selection-background-color: {p["bg_selected"]};
    selection-color: {p["text_selected"]};
    selection-color: {p["text_selected"]};
    outline: 0;
    padding: 4px;
}}
QComboBox QAbstractItemView::item {{
    min-height: 22px;
    padding: 3px 8px;
    border-radius: 3px;
    color: {p["text_main"]};
    background: transparent;
}}
QComboBox QAbstractItemView::item:hover {{
    background: {p["bg_hover"]};
    color: {p["text_main"]};
}}
QComboBox QAbstractItemView::item:selected {{
    background: {p["bg_selected"]};
    color: {p["text_selected"]};
}}

/* --- Views, Lists, Tables, Trees --- */
QListWidget, QTableWidget {{
    background: {p["bg_surface"]};
    color: {p["text_main"]};
    border: 1px solid {p["border"]};
    font-size: 12px;
}}
QListWidget::item {{
    padding: 5px;
    margin: 1px;
    border-radius: 3px;
    color: {p["text_main"]};
}}
QListWidget::item:hover {{
    background: {p["bg_hover"]};
    color: {p["text_main"]};
}}
QListWidget::item:selected {{
    background: {p["bg_selected"]};
    color: {p["text_selected"]};
}}
QTreeWidget {{
    background: {p["bg_surface"]};
    color: {p["text_main"]};
    border: 1px solid {p["border"]};
    font-size: 12px;
    show-decoration-selected: 1;
    outline: 0;
}}
QTreeWidget::item {{
    padding: 4px 6px;
    border-radius: 3px;
    color: {p["text_main"]};
    border: none;
    outline: 0;
}}
QTreeWidget::item:hover {{
    background: {p["bg_hover"]};
    color: {p["text_main"]};
}}
QTreeWidget::item:selected {{
    background: {p["bg_selected"]};
    color: {p["text_selected"]};
    border: none;
    outline: 0;
}}
QTreeWidget::branch {{
    background: transparent;
    border: none;
    outline: 0;
}}
QTreeWidget::branch:selected {{
    background: {p["bg_selected"]};
    border: none;
    outline: 0;
}}
QHeaderView::section {{
    background: {p["bg_panel"]};
    color: {p["text_sub"]};
    border: none;
    border-bottom: 1px solid {p["border"]};
    padding: 5px 8px;
    font-weight: 600;
}}

/* --- Sliders --- */
QSlider::groove:horizontal {{ background: {p["slider_groove"]}; height: 4px; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {p["slider_handle"]};
    border: 0;
    width: 12px;
    margin: -4px 0;
    border-radius: 6px;
}}
QSlider::handle:horizontal:hover {{ background: {p["accent"]}; }}
QSlider::handle:horizontal:pressed {{ background: {p["accent_hover"]}; }}

/* --- ScrollBars --- */
QScrollBar:vertical, QScrollBar:horizontal {{ background: {p["bg_main"]}; border: none; }}
QScrollBar:vertical {{ width: 10px; }}
QScrollBar:horizontal {{ height: 10px; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background: {p["scroll_handle"]};
    border-radius: 4px;
    min-height: 20px;
    min-width: 20px;
}}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
    background: {p["accent"]};
}}
QScrollBar::add-line, QScrollBar::sub-line {{ border: none; background: none; }}

/* --- Splitters, Menus, ToolTips --- */
QSplitter::handle {{ background: {p["border"]}; width: 3px; height: 3px; }}
QMenuBar {{ background: {p["bg_topbar"]}; color: {p["text_main"]}; }}
QMenuBar::item:selected {{ background: {p["bg_hover"]}; color: {p["text_selected"]}; }}
QMenu {{
    background: {p["bg_panel"]};
    color: {p["text_main"]};
    border: 1px solid {p["border_subtle"]};
    padding: 4px;
}}
QMenu::item {{ padding: 6px 24px 6px 12px; border-radius: 3px; }}
QMenu::item:selected {{ background: {p["bg_selected"]}; color: {p["text_selected"]}; }}
QMenu::item:disabled {{ color: {p["text_sub"]}; }}
QMenu::separator {{ height: 1px; background: {p["border"]}; margin: 4px 6px; }}
QToolTip {{
    background: {p["bg_panel"]};
    color: {p["text_main"]};
    border: 1px solid {p["border_subtle"]};
    padding: 6px;
    border-radius: 4px;
}}

/* --- Tabs --- */
QTabBar::tab {{
    background: {p["bg_panel"]};
    color: {p["text_sub"]};
    padding: 8px 12px;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{ color: {p["text_main"]}; border-bottom-color: {tab_border}; font-weight: 600; }}
QTabBar::tab:disabled {{ color: {p["text_sub"]}; }}

/* --- Status & Progress --- */
QStatusBar {{ background: {p["bg_main"]}; border-top: 1px solid {p["border"]}; color: {p["text_sub"]}; }}
QProgressBar {{
    background: {p["bg_input"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 3px;
    color: {p["text_main"]};
    text-align: center;
}}
QProgressBar::chunk {{ background: {p['progress_fill']}; border-radius: 2px; }}

/* --- Effect Library & Special Widgets --- */
QListWidget#effectLibrary::item {{
    background: {p["bg_panel"]};
    border: 1px solid {p["border"]};
    border-radius: 3px;
    margin: 2px 3px;
    padding: 5px 7px;
}}
QListWidget#effectLibrary::item:hover {{ background: {p["bg_hover"]}; border-color: {p["accent"]}; }}
QListWidget#effectLibrary::item:selected {{ background: {p["bg_selected"]}; border-color: {p["accent"]}; }}
QLabel#reviewBadge {{ color: {p["accent_ink"]}; font-size: 11px; padding-left: 8px; }}
QToolButton#jobStatus {{ color: {p["text_sub"]}; background: transparent; border: 1px solid transparent; padding: 0 7px; }}
QToolButton#jobStatus:hover, QToolButton#jobStatus:focus {{ color: {p["info"]}; background: {p["bg_hover"]}; }}
QToolButton#jobStatus:focus {{ border-color: {p["info"]}; }}
QToolButton#sectionEnabled {{ background: {p["bg_panel"]}; color: {p["text_sub"]}; border: 0; border-radius: 8px; padding: 0; margin-left: 4px; }}
QToolButton#sectionEnabled:checked {{ color: {p["accent_ink"]}; }}
QToolButton#sectionEnabled:hover {{ background: {p["bg_hover"]}; }}

/* --- Phone Connect Theming --- */
QWidget#phoneConnect {{ background: {p["bg_main"]}; }}
QFrame.panelCard {{ background: {p["bg_panel"]}; border: 1px solid {p["border_subtle"]}; border-radius: 8px; }}
QFrame#connectedCard {{ background: {p["bg_surface"]}; border: 1px solid {p["accent"]}; border-radius: 8px; }}
QFrame#phoneDrop {{ border: 1px dashed {p["border_subtle"]}; border-radius: 8px; background: {p["bg_panel"]}; }}
QFrame#phoneDrop[hover="true"] {{ border: 2px solid {p["accent"]}; background: {p["bg_hover"]}; }}

QPushButton.segmentedBtn {{
    padding: 8px 16px;
    font-size: 13px;
    font-weight: 600;
    border-radius: 6px;
    border: 1px solid {p["border_subtle"]};
    background: {p["bg_panel"]};
    color: {p["text_main"]};
}}
QPushButton.segmentedBtn:hover {{
    background: {p["bg_hover"]};
    border-color: {p["accent"]};
    color: {p["text_main"]};
}}
QPushButton.segmentedBtn:checked {{
    border: 1px solid {p["accent"]};
    background: {p["bg_selected"]};
    color: {p["text_selected"]};
}}

QPushButton.actionCard {{
    text-align: left;
    padding: 10px 14px;
    border-radius: 8px;
    border: 1px solid {p["border_subtle"]};
    background: {p["bg_panel"]};
    color: {p["text_main"]};
    font-weight: 500;
}}
QPushButton.actionCard:hover {{
    background: {p["bg_hover"]};
    border-color: {p["accent"]};
    color: {p["text_main"]};
}}

QFrame#driveCard {{
    background: {p["bg_panel"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 8px;
}}
QFrame#driveCard:hover {{
    background: {p["bg_hover"]};
    border-color: {p["accent"]};
}}

QPushButton.crumbBtn {{
    background: transparent;
    border: 1px solid transparent;
    color: {p["text_sub"]};
    font-size: 12px;
    font-weight: 500;
    padding: 3px 8px;
    border-radius: 4px;
}}
QPushButton.crumbBtn:hover {{
    background: {p["bg_hover"]};
    border-color: {p["accent"]};
    color: {p["text_main"]};
}}

QPushButton.chipBtn {{
    padding: 5px 12px;
    font-size: 11px;
    font-weight: 500;
    border-radius: 6px;
    border: 1px solid {p["border_subtle"]};
    background: {p["bg_panel"]};
    color: {p["text_main"]};
}}
QPushButton.chipBtn:hover {{
    background: {p["bg_hover"]};
    border-color: {p["accent"]};
    color: {p["text_main"]};
}}

QPushButton.utilityBtn {{
    padding: 6px 12px;
    border-radius: 6px;
    background: {p["bg_panel"]};
    border: 1px solid {p["border_subtle"]};
    color: {p["text_main"]};
    font-size: 12px;
    font-weight: 500;
}}
QPushButton.utilityBtn:hover {{
    background: {p["bg_hover"]};
    border-color: {p["accent"]};
    color: {p["text_main"]};
}}

QPushButton.primaryActionBtn {{
    padding: 6px 14px;
    border-radius: 6px;
    background: {p["accent"]};
    border: 1px solid {p["accent_hover"]};
    color: {p['accent_text']};
    font-size: 12px;
    font-weight: 600;
}}
QPushButton.primaryActionBtn:hover {{
    background: {p["accent_hover"]};
}}

QProgressBar#storageBar {{
    border: none;
    border-radius: 3px;
    background: {p["slider_groove"]};
}}
QProgressBar#storageBar::chunk {{
    border-radius: 3px;
    background: {p["accent"]};
}}

/* Shared states, including native dialogs and controls without local styles. */
QWidget:disabled {{ color: {p['text_disabled']}; }}
QAbstractItemView {{ selection-color: {p['text_selected']}; selection-background-color: {p['bg_selected']}; }}
QTextEdit, QPlainTextEdit {{ background: {p['bg_input']}; color: {p['text_main']}; selection-color: {p['text_selected']}; }}
QTabWidget::pane {{ border: 1px solid {p['border_subtle']}; }}
QTabBar#inspectorTabs::tab {{ padding: 8px 6px; }}
QWidget[inspectorSectionHeader="true"] {{ background: {p['bg_panel']}; border-bottom: 1px solid {p['border_subtle']}; }}
QToolButton[sectionToggle="true"] {{ text-align: left; color: {p['text_main']}; }}
QToolButton[sectionToggle="true"]:checked {{ background: {p['bg_panel']}; color: {p['text_main']}; border: none; }}
QGroupBox {{ border: 1px solid {p['border_subtle']}; border-radius: 4px; margin-top: 12px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; color: {p['text_main']}; padding: 0 5px; }}
QSlider::groove:vertical {{ background: {p['slider_groove']}; width: 4px; border-radius: 2px; }}
QSlider::handle:vertical {{ background: {p['slider_handle']}; height: 12px; margin: 0 -4px; border-radius: 6px; }}
QToolButton:focus, QPushButton:focus {{ border: 1px solid {p['accent_ink']}; }}
QPushButton[compact="true"] {{ padding: 2px; }}

/* ===== Refined controls (21 Dec 2026): rounded tiles, quiet borders, clear hover / pressed / checked / focus states ===== */
QWidget#appRoot, QSplitter#timelineMainSplit, QSplitter#workspaceSplit {{ background: {p['bg_gap']}; }}
QSplitter::handle {{ background: {p['bg_gap']}; }}
QFrame[card="true"], QWidget[card="true"] {{ background: {p['bg_panel']}; border: 1px solid {p['border_subtle']}; border-radius: 10px; }}
QWidget#pageFooter {{ background: {p['bg_gap']}; border-top: none; }}
QStatusBar {{ background: {p['bg_gap']}; border-top: none; padding-left: 6px; }}
QMenuBar {{ background: {p['bg_gap']}; padding: 0 4px; }}
QMenuBar::item {{ padding: 4px 10px; border-radius: 6px; background: transparent; }}
QMenuBar::item:selected, QMenuBar::item:pressed {{ background: {p['bg_hover']}; color: {p['text_main']}; }}

/* Push buttons */
QPushButton {{ border: 1px solid {p['border_subtle']}; background: {p['bg_surface']}; border-radius: 7px; padding: 6px 13px; }}
QPushButton:hover {{ background: {p['bg_hover']}; border-color: {p['line_strong']}; }}
QPushButton:pressed {{ background: {p['bg_pressed']}; border-color: {p['accent_line']}; }}
QPushButton:checked {{ background: {p['accent_soft']}; border-color: {p['accent_line']}; color: {p['text_main']}; }}
QPushButton:focus {{ border: 1px solid {p['accent_line']}; }}
QPushButton:default {{ border-color: {p['accent_line']}; }}
QPushButton[accent="true"], QDialogButtonBox QPushButton:default {{ background: {p['accent']}; color: {p['accent_text']}; border: 1px solid {p['accent']}; font-weight: 600; }}
QPushButton[accent="true"]:hover, QDialogButtonBox QPushButton:default:hover {{ background: {p['accent_hover']}; border-color: {p['accent_hover']}; }}
QPushButton[accent="true"]:pressed, QDialogButtonBox QPushButton:default:pressed {{ background: {p['accent']}; border-color: {p['accent_ink']}; }}
QPushButton[outline="true"] {{ background: transparent; color: {p['accent_ink']}; border: 1px solid {p['accent_line']}; font-weight: 600; }}
QPushButton[outline="true"]:hover {{ background: {p['accent_soft']}; border-color: {p['accent']}; }}
QPushButton[quiet="true"] {{ background: transparent; border: 1px solid transparent; border-radius: 6px; }}
QPushButton[quiet="true"]:hover {{ background: {p['bg_hover']}; border-color: transparent; }}
QPushButton[quiet="true"]:pressed {{ background: {p['bg_pressed']}; }}
QPushButton:disabled, QPushButton[accent="true"]:disabled, QPushButton[outline="true"]:disabled {{ background: {p['bg_panel']}; color: {p['text_disabled']}; border-color: {p['border_subtle']}; }}
QPushButton[compact="true"] {{ padding: 2px; border-radius: 5px; }}

/* Tool buttons: editor tools, panel tiles, page navigation */
QToolButton {{ border-radius: 7px; border: 1px solid transparent; background: transparent; }}
QToolButton:hover {{ background: {p['bg_hover']}; }}
QToolButton:pressed {{ background: {p['bg_pressed']}; }}
QToolButton:checked {{ background: {p['bg_selected']}; border: 1px solid transparent; border-bottom: 2px solid {p['accent']}; }}
QToolButton:focus {{ border: 1px solid {p['accent_line']}; }}
QToolButton[editorTool="true"] {{ padding: 5px; }}
QToolButton[editorTool="true"]:hover {{ background: {p['bg_hover']}; border-color: {p['border_subtle']}; }}
QToolButton[editorTool="true"]:checked {{ background: {p['accent_soft']}; border: 1px solid {p['accent_line']}; color: {p['text_main']}; }}
QToolButton[editorTool="true"]:checked:hover {{ border-color: {p['accent']}; }}
QToolButton[panelToggle="true"], QToolButton[libraryTile="true"] {{ background: {p['bg_surface']}; border: 1px solid {p['border_subtle']}; border-radius: 9px; padding: 6px 10px; color: {p['text_main']}; }}
QToolButton[panelToggle="true"]:hover, QToolButton[libraryTile="true"]:hover {{ background: {p['bg_hover']}; border-color: {p['line_strong']}; }}
QToolButton[panelToggle="true"]:pressed, QToolButton[libraryTile="true"]:pressed {{ background: {p['bg_pressed']}; }}
QToolButton[panelToggle="true"]:checked {{ background: {p['bg_selected']}; border: 1px solid {p['accent_line']}; border-bottom: 2px solid {p['accent']}; color: {p['text_selected']}; font-weight: 600; }}
QToolButton[headerButton="true"] {{ background: {p['bg_surface']}; border: 1px solid {p['border_subtle']}; border-radius: 8px; padding: 4px 11px; }}
QToolButton[headerButton="true"]:hover {{ background: {p['bg_hover']}; border-color: {p['line_strong']}; }}
QToolButton[headerButton="true"]:checked {{ background: {p['bg_selected']}; border: 1px solid {p['accent_line']}; border-bottom: 2px solid {p['accent']}; color: {p['text_selected']}; }}
QPushButton[headerButton="true"] {{ background: {p['bg_surface']}; border: 1px solid {p['border_subtle']}; border-radius: 8px; padding: 4px 11px; }}
QPushButton[headerButton="true"]:hover {{ background: {p['bg_hover']}; border-color: {p['line_strong']}; }}
QToolButton[pageNav="true"] {{ background: transparent; border: 1px solid transparent; border-radius: 10px; padding: 3px 14px; color: {p['nav_text']}; }}
QToolButton[pageNav="true"]:hover {{ background: {p['bg_hover']}; color: {p['text_main']}; }}
QToolButton[pageNav="true"]:checked {{ background: {p['bg_surface']}; border: 1px solid {p['accent_line']}; border-bottom: 2px solid {p['accent']}; color: {p['nav_checked_text']}; font-weight: 600; }}
QToolButton:disabled {{ background: transparent; border-color: transparent; color: {p['text_disabled']}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

/* Inputs */
QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{ border: 1px solid {p['border_subtle']}; border-radius: 6px; padding: 4px 6px; }}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QPlainTextEdit:hover, QTextEdit:hover {{ border-color: {p['line_strong']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {p['accent']}; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ background: transparent; border: none; border-top-right-radius: 6px; width: 16px; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ background: transparent; border: none; border-bottom-right-radius: 6px; width: 16px; }}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: {p['bg_hover']}; }}
/* Every drop-down opens its list BELOW the box (above only when there is no room), never on top of it.
   Fusion's default places the list over the box. This one app-wide rule covers every QComboBox, including
   ones added later; do not override combobox-popup or give a combo its own QStyle (tests/test_dropdowns.py). */
QComboBox {{ combobox-popup: 0; background: {p['bg_surface']}; border: 1px solid {p['border_subtle']}; border-radius: 7px; padding: 4px 9px; padding-right: 28px; }}
QComboBox:hover {{ background: {p['bg_hover']}; border-color: {p['line_strong']}; }}
QComboBox:focus, QComboBox:on {{ border-color: {p['accent']}; }}
QComboBox QAbstractItemView {{ border: 1px solid {p['border_subtle']}; border-radius: 8px; padding: 4px; }}
QComboBox QAbstractItemView::item {{ border-radius: 5px; min-height: 24px; }}

/* Check boxes and radio buttons */
QCheckBox, QRadioButton {{ spacing: 7px; background: transparent; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 15px; height: 15px; background: {p['bg_input']}; border: 1px solid {p['line_strong']}; }}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {p['accent']}; }}
QCheckBox::indicator:checked {{ background: {p['accent']}; border-color: {p['accent']}; image: url("{check_icon}"); }}
QCheckBox::indicator:indeterminate {{ background: {p['accent_soft']}; border-color: {p['accent']}; }}
QRadioButton::indicator:checked {{ background: {p['bg_input']}; border: 4px solid {p['accent']}; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ background: {p['bg_panel']}; border-color: {p['border_subtle']}; }}

/* Lists, trees, headers */
QListWidget, QTableWidget, QTreeWidget, QTreeView, QListView, QTableView {{ border: 1px solid {p['border_subtle']}; border-radius: 8px; }}
QTreeWidget#poolFolderTree, QTreeWidget#powerFolderTree {{ border: none; border-radius: 0; }}
QListWidget::item, QTreeWidget::item {{ border-radius: 6px; }}
QListWidget::item:selected {{ background: {p['bg_selected']}; }}
QHeaderView::section {{ background: transparent; border: none; border-bottom: 1px solid {p['border_subtle']}; padding: 6px 8px; }}
QTableCornerButton::section {{ background: transparent; border: none; }}

/* Tabs */
QTabBar::tab {{ background: transparent; border: none; border-bottom: 2px solid transparent; padding: 8px 10px; margin: 0; color: {p['text_sub']}; }}
QTabBar::tab:hover {{ color: {p['text_main']}; border-bottom-color: {p['line_strong']}; }}
QTabBar::tab:selected {{ color: {p['text_main']}; border-bottom-color: {p['accent']}; font-weight: 600; }}
QTabWidget::pane {{ border: 1px solid {p['border_subtle']}; border-radius: 8px; top: -1px; }}
QTabBar#inspectorTabs::tab, QTabBar#poolTabs::tab {{ background: {p['bg_surface']}; border: 1px solid {p['border_subtle']}; border-radius: 7px; margin: 4px 1px; padding: 5px 4px; color: {p['text_sub']}; }}
QTabBar#inspectorTabs::tab:hover, QTabBar#poolTabs::tab:hover {{ background: {p['bg_hover']}; border-color: {p['line_strong']}; color: {p['text_main']}; }}
QTabBar#inspectorTabs::tab:selected, QTabBar#poolTabs::tab:selected {{ background: {p['accent_soft']}; border: 1px solid {p['accent_line']}; border-bottom: 2px solid {p['accent']}; color: {p['text_main']}; font-weight: 600; }}
QTabBar#inspectorTabs::tab:first, QTabBar#poolTabs::tab:first {{ margin-left: 4px; }}
QTabBar#poolTabs::tab {{ padding: 5px 9px; }}
QToolButton[poolTool="true"] {{ background: {p['bg_surface']}; border: 1px solid {p['border_subtle']}; border-radius: 7px; padding: 4px 7px; margin: 3px 1px; }}
QToolButton[poolTool="true"]:hover {{ background: {p['bg_hover']}; border-color: {p['line_strong']}; }}
QToolButton[poolTool="true"]:pressed {{ background: {p['bg_pressed']}; }}

/* Sliders */
QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {p['slider_groove']}; }}
QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {p['accent']}; }}
QSlider {{ background: transparent; }}
QSlider::handle:horizontal {{ width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; background: {p['slider_handle']}; border: none; }}
QSlider::handle:horizontal:hover {{ background: {p['accent_hover']}; }}
QSlider::handle:horizontal:pressed {{ background: {p['accent']}; }}
QSlider::handle:horizontal:disabled {{ background: {p['text_disabled']}; }}
QSlider::sub-page:horizontal:disabled {{ background: {p['slider_groove']}; }}

/* Scroll bars: slim, on a clear track */
QScrollBar:vertical, QScrollBar:horizontal {{ background: transparent; border: none; margin: 2px; }}
QScrollBar:vertical {{ width: 10px; }}
QScrollBar:horizontal {{ height: 10px; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ background: {p['scroll_handle']}; border-radius: 3px; margin: 1px; }}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{ background: {p['line_strong']}; }}
QScrollBar::handle:vertical:pressed, QScrollBar::handle:horizontal:pressed {{ background: {p['accent']}; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* Menus, tool tips, progress, group boxes, dialogs */
QMenu {{ background: {p['bg_surface']}; border: 1px solid {p['border_subtle']}; border-radius: 10px; padding: 5px; }}
QMenu::item {{ padding: 6px 26px 6px 12px; border-radius: 6px; margin: 1px 0; }}
QMenu::item:selected {{ background: {p['bg_hover']}; color: {p['text_main']}; }}
QMenu::separator {{ height: 1px; background: {p['border_subtle']}; margin: 5px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: 4px; }}
QToolTip {{ background: {p['bg_surface']}; color: {p['text_main']}; border: 1px solid {p['border_subtle']}; border-radius: 6px; padding: 6px 8px; }}
QProgressBar {{ border: none; border-radius: 5px; background: {p['slider_groove']}; min-height: 10px; text-align: center; }}
QProgressBar::chunk {{ border-radius: 5px; background: {p['progress_fill']}; }}
QGroupBox {{ border: 1px solid {p['border_subtle']}; border-radius: 10px; margin-top: 14px; padding: 10px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; font-weight: 600; }}
QDialog {{ background: {p['bg_panel']}; }}
QDialog QLabel#dialogTitle {{ font-size: 15px; font-weight: 700; }}
QFrame#emptyCard {{ background: transparent; border: 1px dashed {p['line_strong']}; border-radius: 12px; }}
QFrame#emptyCard QLabel {{ background: transparent; }}
QLabel#emptyTitle {{ color: {p['text_main']}; font-size: 13px; font-weight: 600; }}
QLabel#emptyHint {{ color: {p['text_sub']}; }}
"""


STYLESHEET = get_theme_stylesheet("default")
