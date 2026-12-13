"""Tema escuro azul comum aos apps *Scope (DiskScope, HWScope, PrintScope, NetScope...)."""
import os
import tempfile

BG = "#1b2838"
HEADER = "#171a21"
PANEL = "#16202d"
PANEL_ALT = "#1a2533"
INPUT = "#0f1620"
BORDER = "#2a3f5a"
TEXT = "#c7d5e0"
MUTED = "#8f98a0"
TITLE = "#ffffff"
ACCENT = "#66c0f4"
GREEN = "#a4d007"
WARN = "#ffcf6b"
ERROR = "#ff6b6b"

FONT = '"Motiva Sans", "Noto Sans", "Segoe UI", "Cantarell", "Arial"'
MONO = '"JetBrains Mono", "DejaVu Sans Mono", monospace'

_ARROWS = {}


def _arrow_png(direction: str) -> str:
    """Gera uma seta PNG (em ACCENT) em tempo de execução; bordas CSS viram quadrados no Qt."""
    if direction in _ARROWS:
        return _ARROWS[direction]
    from PySide6.QtGui import QImage, QPainter, QColor, QPolygonF
    from PySide6.QtCore import QPointF, Qt
    img = QImage(12, 12, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(ACCENT))
    if direction == "down":
        pts = [QPointF(2, 4), QPointF(10, 4), QPointF(6, 9)]
    elif direction == "up":
        pts = [QPointF(2, 8), QPointF(10, 8), QPointF(6, 3)]
    elif direction == "right":
        pts = [QPointF(4, 2), QPointF(9, 6), QPointF(4, 10)]
    else:
        pts = [QPointF(8, 2), QPointF(3, 6), QPointF(8, 10)]
    p.drawPolygon(QPolygonF(pts))
    p.end()
    d = os.path.join(tempfile.gettempdir(), f"scopekit-{os.getuid()}")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"arrow-{direction}.png")
    img.save(path)
    _ARROWS[direction] = path.replace("\\", "/")
    return _ARROWS[direction]


def _mark_png(kind: str) -> str:
    """Tick (caixa de marcar) ou ponto (escolha única) em verde, desenhados em tempo de execução."""
    if kind in _ARROWS:
        return _ARROWS[kind]
    from PySide6.QtGui import QImage, QPainter, QColor, QPen, QPainterPath
    from PySide6.QtCore import Qt, QPointF
    size = 32  # desenhado maior e reduzido pelo Qt: fica nítido em telas com escala
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    if kind == "check":
        pen = QPen(QColor(GREEN), 4.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        path = QPainterPath(QPointF(7, 16.5))
        path.lineTo(QPointF(13.5, 23))
        path.lineTo(QPointF(25.5, 9.5))
        p.drawPath(path)
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(GREEN))
        p.drawEllipse(QPointF(16, 16), 7.5, 7.5)
    p.end()
    d = os.path.join(tempfile.gettempdir(), f"scopekit-{os.getuid()}")
    os.makedirs(d, exist_ok=True)
    path_ = os.path.join(d, f"mark-{kind}.png")
    img.save(path_)
    _ARROWS[kind] = path_.replace("\\", "/")
    return _ARROWS[kind]


def build_qss() -> str:
    down, up, right = _arrow_png("down"), _arrow_png("up"), _arrow_png("right")
    check, dot = _mark_png("check"), _mark_png("dot")
    return f"""
* {{ font-family: {FONT}; font-size: 10pt; color: {TEXT}; }}
QWidget {{ background: transparent; }}
QMainWindow, QDialog, QWidget#Root, QMessageBox, QFileDialog {{ background: {BG}; }}
QToolTip {{ background: #3d4450; color: {TEXT}; border: 1px solid #4e5664; padding: 4px 6px; }}

#Header {{ background: {HEADER}; border-bottom: 1px solid #0e141b; }}
#AppName {{ color: {TITLE}; font-size: 15pt; font-weight: 700; letter-spacing: 3px; }}
#Toolbar {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #1f2c3b, stop:1 {BG});
            border-bottom: 1px solid #0e141b; }}
#ToolSep {{ background: {BORDER}; max-width: 1px; min-width: 1px; }}
#Side {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #213449, stop:0.35 {BG}); border-left: 1px solid #0e141b; }}
#SideTitle {{ color: {TITLE}; font-size: 17pt; font-weight: 300; }}
#SectionLabel {{ color: {ACCENT}; font-size: 9pt; font-weight: 700; letter-spacing: 1px; }}
#Muted {{ color: {MUTED}; }}
#Danger {{ color: #ff8a8a; }}
#Warnbar {{ background: #3a2f1c; }}
#Warnbar QLabel {{ color: {WARN}; }}
#Card {{ background: {PANEL}; border: 1px solid #0e141b; }}
#BigNum {{ color: {TITLE}; font-size: 20pt; font-weight: 300; }}

#DlgHead {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #2a475e, stop:1 {BG}); }}
#DlgTitle {{ color: {TITLE}; font-size: 13pt; font-weight: 700; letter-spacing: 1.5px; }}

QPushButton {{ min-height: 32px; padding: 0 16px; border-radius: 3px; font-weight: 600;
               background: {BORDER}; color: {ACCENT}; border: none; }}
QPushButton:hover {{ background: {ACCENT}; color: white; }}
QPushButton:disabled {{ background: #232d39; color: #4f5a66; }}
QPushButton[kind="green"] {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #75b022, stop:1 #588a1b); color: white; font-weight: 700; }}
QPushButton[kind="green"]:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #8ed629, stop:1 #6aa621); }}
QPushButton[kind="green"]:disabled {{ background: #2c3a1d; color: #5b6a48; }}
QPushButton[kind="blue"] {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #47bfff, stop:1 #1a44c2); color: white; }}
QPushButton[kind="blue"]:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #66ccff, stop:1 #2a5ae0); }}
QPushButton[kind="blue"]:disabled {{ background: #1d2c44; color: #4f6080; }}
QPushButton[kind="danger"] {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #c43d3d, stop:1 #8f2424); color: white; }}
QPushButton[kind="danger"]:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #db4f4f, stop:1 #a62d2d); }}
QPushButton[kind="danger"]:disabled {{ background: #3a2222; color: #7a5050; }}
QPushButton[kind="cancel"] {{ background: #3d4450; color: #dcdedf; }}
QPushButton[kind="cancel"]:hover {{ background: #4e5664; color: white; }}
QPushButton[kind="tool"] {{ background: transparent; color: {TEXT}; min-height: 30px; padding: 0 10px; font-weight: 600; }}
QPushButton[kind="tool"]:hover {{ background: {BORDER}; color: white; }}
QPushButton[kind="tool"]:disabled {{ background: transparent; color: #4f5a66; }}
QPushButton[kind="nav"] {{ background: transparent; border-radius: 0; font-size: 11pt; font-weight: 700;
                          color: #dcdedf; min-height: 54px; padding: 0 11px; border-bottom: 3px solid transparent; }}
QPushButton[kind="nav"]:hover {{ color: white; background: transparent; }}
QPushButton[kind="nav"][active="true"] {{ color: {ACCENT}; border-bottom: 3px solid #1a9fff; }}
QPushButton[kind="big"] {{ min-height: 46px; font-size: 11.5pt; font-weight: 700; letter-spacing: 1px; color: white;
                          background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #75b022, stop:1 #588a1b); }}
QPushButton[kind="big"]:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #8ed629, stop:1 #6aa621); }}
QPushButton[kind="big"]:disabled {{ background: #2c3a1d; color: #5b6a48; }}
QPushButton[kind="side"] {{ min-height: 34px; padding: 0 8px; text-align: left; }}
QPushButton[kind="chip"] {{ min-height: 26px; max-height: 26px; padding: 0 12px; border-radius: 13px; font-weight: 600;
                           background: #1f2c3b; color: {TEXT}; border: 1px solid #2a3f5a; }}
QPushButton[kind="chip"]:hover {{ background: #2a3f5a; color: white; }}
QPushButton[kind="chip"]:checked {{ background: #2a475e; color: white; border: 1px solid {ACCENT}; }}
QPushButton[kind="chip"][alert="true"] {{ color: #ff8a8a; border: 1px solid #8f2424; }}
QPushButton[kind="chip"][alert="true"]:checked {{ background: #4a2020; color: white; border: 1px solid #ff6b6b; }}
QPushButton[kind="chip"]:disabled {{ background: transparent; color: #4f5a66; border: 1px solid #232d39; }}
QPushButton[kind="copy"] {{ min-height: 24px; max-height: 24px; padding: 0 9px; border-radius: 3px; font-weight: 600;
                           font-family: {MONO}; font-size: 9pt; background: #16202d; color: {TEXT}; border: 1px solid #2a3f5a; }}
QPushButton[kind="copy"]:hover {{ border: 1px solid {ACCENT}; color: white; background: #1f2c3b; }}
QPushButton[kind="star"] {{ min-height: 30px; max-height: 30px; min-width: 30px; max-width: 30px; padding: 0;
                           font-size: 15pt; background: transparent; color: #4f5a66; border-radius: 15px; }}
QPushButton[kind="star"]:hover {{ color: #ffcf6b; background: #2a3f5a; }}
QPushButton[kind="star"][on="true"] {{ color: #ffcf6b; }}
QPushButton[kind="more"] {{ min-height: 32px; text-align: center; background: transparent; color: {ACCENT};
                           border: 1px solid #2a3f5a; }}
QPushButton[kind="more"]:hover {{ background: #2a3f5a; color: white; }}
QPushButton[kind="more"]::menu-indicator {{ image: none; width: 0; }}
#SideCard {{ background: rgba(15, 22, 32, 0.55); border: 1px solid #0e141b; }}
#Badge {{ background: #c43d3d; color: white; border-radius: 8px; font-size: 7.5pt; font-weight: 700; padding: 0 5px;
          min-height: 16px; max-height: 16px; }}
#ThinBar {{ background: transparent; max-height: 3px; min-height: 3px; border: none; }}
#ThinBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #47bfff, stop:1 #1a44c2); }}
#StatusBar {{ background: #171a21; border-top: 1px solid #0e141b; }}
QLabel[kind="pill"] {{ border-radius: 13px; min-height: 26px; max-height: 26px; padding: 0 12px; font-weight: 700; }}
QLabel[kind="pill"][state="ok"] {{ background: #1f3a20; color: {GREEN}; }}
QLabel[kind="pill"][state="warn"] {{ background: #3a2f1c; color: {WARN}; }}
QLabel[kind="pill"][state="busy"] {{ background: #1c2f44; color: {ACCENT}; }}

QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background: {INPUT}; border: 1px solid {BORDER};
       border-radius: 0; padding: 5px 7px; selection-background-color: #3d6c8d; min-height: 20px; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit:disabled {{ color: #4f5a66; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url({down}); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: #3d4450; border: 1px solid #4e5664; selection-background-color: #dcdedf; selection-color: #171a21; }}
QSpinBox::up-button, QSpinBox::down-button {{ border: none; width: 18px; background: #1a2533; }}
QSpinBox::up-arrow {{ image: url({up}); width: 10px; height: 10px; }}
QSpinBox::down-arrow {{ image: url({down}); width: 10px; height: 10px; }}

#Console {{ font-family: {MONO}; font-size: 9pt; background: #0b0f14; color: #a7b6c2; border: 1px solid #0e141b; }}

QTreeView, QTableView, QListView, QTreeWidget, QTableWidget {{ background: {PANEL}; alternate-background-color: {PANEL_ALT};
       border: 1px solid #0e141b; outline: none; gridline-color: #223246; }}
QTreeView::item, QTableView::item {{ padding: 3px 4px; min-height: 26px; }}
QTreeView::item:hover, QTableView::item:hover {{ background: #223246; }}
QTreeView::item:selected, QTableView::item:selected, QListView::item:selected {{
       background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #3d6c8d, stop:1 #2a475e); color: white; }}
QTreeView::branch:has-children:closed {{ image: url({right}); }}
QTreeView::branch:has-children:open {{ image: url({down}); }}
QHeaderView {{ background: #1f2c3b; }}
QHeaderView::section {{ background: #1f2c3b; color: {MUTED}; font-size: 8pt; font-weight: 700; border: none;
       border-right: 1px solid #16202d; padding: 6px 6px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{ background: #3d4b5c; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: #4f6074; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea {{ border: none; }}

QMenu {{ background: #3d4450; border: 1px solid #4e5664; padding: 4px 0; }}
QMenu::item {{ padding: 6px 22px 6px 14px; color: #dcdedf; }}
QMenu::item:selected {{ background: #dcdedf; color: #171a21; }}
QMenu::item:disabled {{ color: #7a828d; }}
QMenu::separator {{ height: 1px; background: #4e5664; margin: 4px 8px; }}

QProgressBar {{ background: {INPUT}; border: none; max-height: 8px; min-height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #47bfff, stop:1 #1a44c2); }}
QProgressBar[level="high"]::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ff6b6b, stop:1 #c43d3d); }}

QCheckBox, QRadioButton {{ spacing: 8px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 15px; height: 15px; background: {INPUT}; border: 1px solid {BORDER}; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked {{ background: #16241a; border: 1px solid {GREEN}; image: url({check}); }}
QRadioButton::indicator:checked {{ background: #16241a; border: 1px solid {GREEN}; image: url({dot}); }}
QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled {{ border: 1px solid #4f5a66; }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: 6px; }}
QMenu::indicator:checked {{ image: url({check}); }}
QMenu::indicator:unchecked {{ image: none; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border: 1px solid {ACCENT}; }}
QSplitter::handle {{ background: #0e141b; }}
QGroupBox {{ border: 1px solid {BORDER}; margin-top: 14px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; color: {ACCENT}; font-weight: 700; }}
"""


def apply(app):
    """Aplica o tema completo: estilo Fusion, paleta escura (reserva) e a folha de estilo."""
    from PySide6.QtGui import QPalette, QColor
    app.setStyle("Fusion")
    pal = QPalette()
    for role, col in ((QPalette.Window, BG), (QPalette.WindowText, TEXT), (QPalette.Base, INPUT),
                      (QPalette.AlternateBase, PANEL_ALT), (QPalette.Text, TEXT), (QPalette.Button, BORDER),
                      (QPalette.ButtonText, ACCENT), (QPalette.ToolTipBase, "#3d4450"), (QPalette.ToolTipText, TEXT),
                      (QPalette.Highlight, "#3d6c8d"), (QPalette.HighlightedText, "#ffffff"),
                      (QPalette.PlaceholderText, "#5f6b78"), (QPalette.Link, ACCENT)):
        pal.setColor(role, QColor(col))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor("#4f5a66"))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor("#4f5a66"))
    app.setPalette(pal)
    app.setStyleSheet(build_qss())
