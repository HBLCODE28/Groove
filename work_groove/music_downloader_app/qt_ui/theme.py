from __future__ import annotations

from dataclasses import dataclass

SPACING_XS = 4
SPACING_SM = 8
SPACING_MD = 16
SPACING_LG = 24
SPACING_XL = 32


@dataclass(frozen=True, slots=True)
class ThemePalette:
    name: str
    main_bg: str
    sidebar_bg: str
    content_bg: str
    card_bg: str
    hover_bg: str
    selected_bg: str
    accent: str
    accent_secondary: str
    accent_text: str
    text_primary: str
    text_secondary: str
    border: str
    input_bg: str
    success: str
    error: str
    warning: str
    muted_badge_bg: str
    skeleton_bg: str
    skeleton_hi: str
    overlay_bg: str
    scrollbar_handle: str


DARK_PALETTE = ThemePalette(
    name="dark",
    main_bg="#101014",
    sidebar_bg="#19191E",
    content_bg="#1A1A20",
    card_bg="#25252B",
    hover_bg="#303036",
    selected_bg="#30263E",
    accent="#A78BFA",
    accent_secondary="#8B5CF6",
    accent_text="#0F0D15",
    text_primary="#F5F5F5",
    text_secondary="#B3B3B3",
    border="#36363E",
    input_bg="#141419",
    success="#22C55E",
    error="#EF4444",
    warning="#F59E0B",
    muted_badge_bg="#2E2E36",
    skeleton_bg="#23232A",
    skeleton_hi="#2F2F38",
    overlay_bg="rgba(16, 16, 20, 215)",
    scrollbar_handle="#3B3B45",
)

LIGHT_PALETTE = ThemePalette(
    name="light",
    main_bg="#F2F3F7",
    sidebar_bg="#FFFFFF",
    content_bg="#F7F8FB",
    card_bg="#FFFFFF",
    hover_bg="#EFEFF5",
    selected_bg="#EDE9FE",
    accent="#7C3AED",
    accent_secondary="#6D28D9",
    accent_text="#FFFFFF",
    text_primary="#14141A",
    text_secondary="#5A5D6C",
    border="#E2E4EC",
    input_bg="#FFFFFF",
    success="#16A34A",
    error="#DC2626",
    warning="#D97706",
    muted_badge_bg="#E8EAF2",
    skeleton_bg="#E6E8F0",
    skeleton_hi="#F0F2F8",
    overlay_bg="rgba(20, 20, 26, 200)",
    scrollbar_handle="#C7CAD6",
)


def get_palette(theme_name: str = "dark") -> ThemePalette:
    return DARK_PALETTE


def build_stylesheet(theme_name: str) -> str:
    p = get_palette(theme_name)
    return f"""
* {{
    font-family: "Segoe UI", "Inter", "Arial", sans-serif;
    font-size: 10pt;
}}

QMainWindow, QWidget#AppRoot {{
    background-color: {p.main_bg};
    color: {p.text_primary};
}}

QWidget#ContentShell, QWidget#Page, QWidget#TransparentWidget {{
    background-color: transparent;
}}

QFrame#ContentSurface {{
    background-color: {p.content_bg};
    border: none;
    border-radius: 12px;
}}

/* Sidebar */
QFrame#Sidebar {{
    background-color: {p.sidebar_bg};
    border-right: 1px solid {p.border};
}}

QFrame#SidebarDivider {{
    background-color: {p.border};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}

QPushButton#SidebarItem {{
    background-color: transparent;
    color: {p.text_secondary};
    border: none;
    border-radius: 10px;
    padding: 10px 12px;
    text-align: left;
    font-weight: 600;
}}

QPushButton#SidebarItem:hover {{
    background-color: {p.hover_bg};
    color: {p.text_primary};
}}

QPushButton#SidebarItem:focus {{
    border: 1px solid {p.accent};
}}

QPushButton#SidebarItem[active="true"] {{
    background-color: {p.selected_bg};
    color: {p.accent if p.name == "dark" else p.accent_secondary};
    font-weight: 700;
}}

QLabel#SidebarBadge {{
    background-color: {p.accent_secondary};
    color: #FFFFFF;
    border-radius: 9px;
    padding: 1px 7px;
    font-size: 8.5pt;
    font-weight: 700;
}}

/* Top Header */
QFrame#TopHeader {{
    background-color: {p.sidebar_bg};
    border-bottom: 1px solid {p.border};
}}

QFrame#SearchFieldWrap {{
    background-color: {p.input_bg};
    border: 1px solid {p.border};
    border-radius: 14px;
}}

QFrame#SearchFieldWrap:focus-within {{
    border: 1px solid {p.accent};
}}

QLineEdit#HeaderInput {{
    background-color: transparent;
    color: {p.text_primary};
    border: none;
    padding: 6px 4px;
}}

QLineEdit {{
    background-color: {p.input_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 10px;
    padding: 8px 12px;
}}

QLineEdit:focus {{
    border: 1px solid {p.accent};
}}

QComboBox {{
    background-color: {p.input_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 10px;
    padding: 8px 12px;
    min-height: 20px;
}}

QComboBox:focus {{
    border: 1px solid {p.accent};
}}

QComboBox QAbstractItemView {{
    background-color: {p.card_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    selection-background-color: {p.selected_bg};
    selection-color: {p.text_primary};
}}

/* Pills & Buttons */
QPushButton {{
    background-color: {p.card_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 10px;
    padding: 8px 14px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: {p.hover_bg};
}}

QPushButton:pressed {{
    background-color: {p.selected_bg};
}}

QPushButton:focus {{
    border: 1px solid {p.accent};
}}

QPushButton:disabled {{
    background-color: {p.content_bg};
    color: {p.text_secondary};
    border-color: {p.border};
}}

QPushButton#PrimaryButton {{
    background-color: {p.accent_secondary};
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 8px 16px;
    font-weight: 700;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {p.accent};
    color: {p.accent_text};
}}

QPushButton#PrimaryButton:disabled {{
    background-color: {p.muted_badge_bg};
    color: {p.text_secondary};
}}

QPushButton#GhostButton {{
    background-color: transparent;
    color: {p.text_secondary};
    border: none;
    border-radius: 8px;
    padding: 6px 10px;
    font-weight: 600;
}}

QPushButton#GhostButton:hover {{
    background-color: {p.hover_bg};
    color: {p.text_primary};
}}

QPushButton#DangerButton {{
    background-color: transparent;
    color: {p.error};
    border: 1px solid {p.error};
    border-radius: 10px;
    padding: 8px 14px;
    font-weight: 600;
}}

QPushButton#DangerButton:hover {{
    background-color: {p.error};
    color: #FFFFFF;
}}

QPushButton#FilterPill {{
    background-color: {p.card_bg};
    color: {p.text_secondary};
    border: 1px solid transparent;
    border-radius: 14px;
    padding: 6px 14px;
    font-weight: 600;
}}

QPushButton#FilterPill:hover {{
    background-color: {p.hover_bg};
    color: {p.text_primary};
}}

QPushButton#FilterPill[active="true"] {{
    background-color: {p.selected_bg};
    color: {p.accent if p.name == "dark" else p.accent_secondary};
    border: 1px solid {p.accent};
    font-weight: 700;
}}

QPushButton#SelectCircle {{
    background-color: {p.hover_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 14px;
    padding: 0px;
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
}}

QPushButton#SelectCircle:hover {{
    border-color: {p.accent};
}}

QPushButton#SelectCircle[selected="true"] {{
    background-color: {p.accent_secondary};
    border-color: {p.accent};
    color: #FFFFFF;
}}

/* Cards */
QFrame#SurfaceCard, QFrame#SettingsGroup, QFrame#HomeHero {{
    background-color: {p.card_bg};
    border: 1px solid {p.border};
    border-radius: 14px;
}}

QFrame#MediaCard {{
    background-color: {p.card_bg};
    border: 1px solid transparent;
    border-radius: 12px;
}}

QFrame#MediaCard:hover {{
    background-color: {p.hover_bg};
}}

QFrame#MediaCard[selected="true"] {{
    background-color: {p.selected_bg};
    border: 1px solid {p.accent};
}}

QFrame#SongRow {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
}}

QFrame#SongRow:hover {{
    background-color: {p.hover_bg};
}}

QFrame#SongRow[selected="true"] {{
    background-color: {p.selected_bg};
    border: 1px solid {p.accent};
}}

QFrame#DownloadRow, QFrame#HistoryRow {{
    background-color: {p.card_bg};
    border: 1px solid {p.border};
    border-radius: 12px;
}}

QFrame#DownloadRow:hover, QFrame#HistoryRow:hover {{
    background-color: {p.hover_bg};
}}

QFrame#SkeletonCard {{
    background-color: {p.skeleton_bg};
    border: none;
    border-radius: 12px;
}}

QFrame#SkeletonBlock {{
    background-color: {p.skeleton_hi};
    border: none;
    border-radius: 6px;
}}

/* Contextual Selection Bar */
QFrame#SelectionBar {{
    background-color: {p.selected_bg};
    border: 1px solid {p.accent};
    border-radius: 12px;
}}

/* Persistent Bottom Download Activity Bar */
QFrame#DownloadBar {{
    background-color: {p.sidebar_bg};
    border-top: 1px solid {p.border};
}}

/* Typography */
QLabel {{
    color: {p.text_primary};
    background-color: transparent;
}}

QLabel#BrandTitle {{
    font-size: 16pt;
    font-weight: 800;
    letter-spacing: 0.4px;
}}

QLabel#HeroTitle {{
    font-size: 24pt;
    font-weight: 800;
}}

QLabel#PageTitle {{
    font-size: 18pt;
    font-weight: 800;
}}

QLabel#SectionTitle {{
    font-size: 13pt;
    font-weight: 700;
}}

QLabel#CardTitle {{
    font-size: 10.5pt;
    font-weight: 700;
}}

QLabel#Muted {{
    color: {p.text_secondary};
}}

QLabel#SmallMuted {{
    color: {p.text_secondary};
    font-size: 9pt;
}}

QLabel#FormatPill {{
    background-color: {p.muted_badge_bg};
    color: {p.text_primary};
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 8.5pt;
    font-weight: 700;
}}

QLabel#StatusPill {{
    border-radius: 8px;
    padding: 3px 9px;
    font-size: 8.5pt;
    font-weight: 700;
}}

QLabel#OwnedPill {{
    background-color: rgba(34, 197, 94, 42);
    color: #4ADE80;
    border: 1px solid rgba(34, 197, 94, 115);
    border-radius: 7px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 700;
}}

QLabel#MissingPill {{
    background-color: rgba(245, 158, 11, 42);
    color: #FBBF24;
    border: 1px solid rgba(245, 158, 11, 120);
    border-radius: 7px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 700;
}}

QPushButton#SubtitlesButton {{
    background-color: rgba(59, 130, 246, 36);
    color: #60A5FA;
    border: 1px solid rgba(59, 130, 246, 115);
    border-radius: 7px;
    padding: 2px 9px;
    font-size: 8pt;
    font-weight: 700;
    min-height: 20px;
}}

QPushButton#SubtitlesButton:hover {{
    background-color: rgba(59, 130, 246, 68);
    border-color: rgba(96, 165, 250, 180);
}}

QPushButton#SubtitlesButton:disabled {{
    background-color: rgba(148, 163, 184, 24);
    color: {p.text_secondary};
    border-color: rgba(148, 163, 184, 60);
}}

QLabel#DurationOverlay {{
    background-color: {p.overlay_bg};
    color: #F5F5F5;
    border-radius: 5px;
    padding: 2px 6px;
    font-size: 8.5pt;
    font-weight: 700;
}}

/* Progress Bar */
QProgressBar {{
    background-color: {p.input_bg};
    border: none;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
    text-align: center;
}}

QProgressBar::chunk {{
    background-color: {p.accent_secondary};
    border-radius: 4px;
}}

QProgressBar#LoadingProgressBar {{
    background-color: {p.hover_bg};
    border: none;
    border-radius: 2px;
    min-height: 4px;
    max-height: 4px;
}}

QProgressBar#LoadingProgressBar::chunk {{
    background-color: {p.accent};
    border-radius: 2px;
}}

/* Scroll areas & lists */
QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 4px 0px;
}}

QScrollBar::handle:vertical {{
    background: {p.scrollbar_handle};
    border-radius: 4px;
    min-height: 28px;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 0px 4px;
}}

QScrollBar::handle:horizontal {{
    background: {p.scrollbar_handle};
    border-radius: 4px;
    min-width: 28px;
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

QListWidget {{
    background-color: {p.input_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 10px;
    padding: 6px;
}}

QListWidget::item {{
    padding: 6px 8px;
    border-radius: 6px;
}}

QListWidget::item:hover {{
    background-color: {p.hover_bg};
}}

QDialog, QMessageBox {{
    background-color: {p.content_bg};
    color: {p.text_primary};
}}

QMessageBox QLabel {{
    color: {p.text_primary};
}}

QFrame#ToastFrame {{
    background-color: {p.card_bg};
    border: 1px solid {p.accent};
    border-radius: 10px;
}}
"""
