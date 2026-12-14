"""Componentes visuais comuns: botões, rótulos, diálogo base e mensagens."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QWidget,
                               QFrame, QLayout)

from . import theme, anim


def tx(text):
    """Texto de rótulo no padrão do tema (no Plasma: sem CAIXA ALTA)."""
    return theme.sentence(text)


class ScopeButton(QPushButton):
    """Botão que ajusta o texto ao tema (no Plasma, 'INICIAR TESTE' vira 'Iniciar teste' e o símbolo do
    início vira o ícone do tema Breeze, quando instalado)."""

    def setText(self, text):
        if self.property("kind") == "copy":  # IP/MAC: texto literal
            return super().setText(text)
        text = tx(text)
        if self.property("kind") not in ("star", "copy", "chip"):
            icon, rest = theme.theme_icon_for(text)
            if icon is not None:
                self.setIcon(icon)
                text = rest
        super().setText(text)


def btn(text, kind=None, slot=None, tip=None):
    b = ScopeButton()
    if kind:
        b.setProperty("kind", kind)
    b.setText(text)
    b.setCursor(Qt.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    return b


def label(text="", muted=False, danger=False, obj=None, wrap=True, sel=False):
    lb = QLabel(text)
    if muted:
        lb.setObjectName("Muted")
    if danger:
        lb.setObjectName("Danger")
    if obj:
        lb.setObjectName(obj)
    lb.setWordWrap(wrap)
    if sel:
        lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def section(text):
    return label(text if theme.is_breeze() else text.upper(), obj="SectionLabel", wrap=False)


def vsep():
    f = QFrame()
    f.setObjectName("ToolSep")
    f.setFixedWidth(1)
    f.setFixedHeight(22)
    return f


def repolish(w):
    w.style().unpolish(w)
    w.style().polish(w)


def clear_layout(layout):
    """Remove widgets antigos sem que fiquem sobrepostos por um instante."""
    while layout.count():
        it = layout.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif it.layout() is not None:
            clear_layout(it.layout())


class ScopeDialog(QDialog):
    """Diálogo base: cabeçalho em gradiente, corpo com margens de 22px e rodapé alinhado à direita."""

    def __init__(self, parent, title, subtitle="", width=460):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = QWidget()
        head.setObjectName("DlgHead")
        hl = QVBoxLayout(head)
        hl.setContentsMargins(22, 16, 22, 14)
        hl.setSpacing(3)
        t = QLabel(title if theme.is_breeze() else title.upper())
        t.setObjectName("DlgTitle")
        hl.addWidget(t)
        if subtitle:
            hl.addWidget(label(subtitle, muted=True))
        root.addWidget(head)
        inner = QWidget()
        self._inner = inner
        self._animated = False
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(22, 18, 22, 10)
        self.body.setSpacing(10)
        self.body.setSizeConstraint(QLayout.SetMinimumSize)
        root.addWidget(inner, 1)
        foot = QWidget()
        self.foot = QHBoxLayout(foot)
        self.foot.setContentsMargins(22, 8, 22, 18)
        self.foot.setSpacing(10)
        self.foot.addStretch(1)
        root.addWidget(foot)
        self.ok = None

    def showEvent(self, e):
        super().showEvent(e)
        if not self._animated:
            # o conteúdo surge subindo de leve, como as janelas e diálogos do Plasma
            self._animated = True
            QTimer.singleShot(0, lambda: anim.fade_in(self._inner, anim.LONG, offset=10))

    def add_buttons(self, ok_text="OK", kind="green", cancel_text="CANCELAR"):
        if cancel_text:
            c = btn(cancel_text, "cancel", self.reject)
            c.setMinimumWidth(120)
            self.foot.addWidget(c)
        self.ok = btn(ok_text, kind, self.accept)
        self.ok.setMinimumWidth(120)
        self.ok.setDefault(True)
        self.foot.addWidget(self.ok)
        return self.ok


_ICONS = {"info": ("ⓘ", "#66c0f4"), "warn": ("⚠", "#ffcf6b"), "error": ("✕", "#ff6b6b"), "ok": ("✓", "#a4d007")}


class MessageDialog(ScopeDialog):
    def __init__(self, parent, title, text, icon="info", details="", buttons=(("OK", "blue"),)):
        super().__init__(parent, title, "", 440)
        row = QHBoxLayout()
        sym, color = _ICONS.get(icon, _ICONS["info"])
        color = theme.c(color)
        if theme.is_breeze():
            sym = {"ⓘ": "i", "⚠": "!"}.get(sym, sym)
        ic = QLabel(sym)
        ic.setFixedSize(42, 42)
        ic.setAlignment(Qt.AlignCenter)
        if theme.is_breeze():
            # ícone cheio, como os do KMessageBox/Kirigami
            ic.setStyleSheet(f"background: {color}; border-radius: 21px; color: white; font-size: 17pt; font-weight: 700;")
        else:
            ic.setStyleSheet(f"border: 2px solid {color}; border-radius: 21px; color: {color}; font-size: 17pt;"
                             " font-weight: 700;")
        row.addWidget(ic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.addWidget(label(text, sel=True))
        if details:
            d = label(details, muted=True, sel=True)
            col.addWidget(d)
        row.addLayout(col, 1)
        row.setSpacing(16)
        self.body.addLayout(row)
        self.choice = None
        for i, (txt, kind) in enumerate(buttons):
            b = btn(txt, kind, lambda _=False, v=i: self._pick(v))
            b.setMinimumWidth(120)
            self.foot.addWidget(b)

    def _pick(self, v):
        self.choice = v
        self.accept()


def message(parent, title, text, icon="info", details=""):
    MessageDialog(parent, title, text, icon, details).exec()


def ask(parent, title, text, yes="CONFIRMAR", kind="green", icon="warn", details=""):
    d = MessageDialog(parent, title, text, icon, details, (("CANCELAR", "cancel"), (yes, kind)))
    d.exec()
    return d.choice == 1
