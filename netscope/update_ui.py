"""Atualizações automáticas (GitHub Releases): verificação, download, barra de aviso e notas da versão."""
import os
import sys
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QLabel, QProgressBar, QTextBrowser,
                               QApplication)

from scopekit import updater, anim
from scopekit.ui import btn, ScopeDialog, tx
from . import store, actions, VERSION, GITHUB_REPO

CHECK_EVERY = 6 * 3600  # verificação automática no máximo a cada 6 horas


def releases_page():
    return f"https://github.com/{GITHUB_REPO}/releases/latest"


def restart_app(path=None):
    """Reabre o NetScope (o AppImage atualizado, ou o próprio script quando roda do código-fonte)."""
    path = path or updater.appimage_path()
    if path:
        updater.restart(path)
    else:
        import subprocess
        subprocess.Popen([sys.executable, *sys.argv], start_new_session=True, close_fds=True)
    app = QApplication.instance()
    for w in app.topLevelWidgets():
        if hasattr(w, "monitor"):
            w._really_quit = True
            w.close()
    app.quit()


# ------------------------------------------------------------------ verificação em segundo plano
class Updater(QObject):
    """Procura, baixa e instala versões novas sem travar a interface."""
    found = Signal(object)            # info do lançamento
    uptodate = Signal()
    failed = Signal(str)
    progress = Signal(int, int)       # baixados, total
    installed = Signal(object, str)   # info, caminho do AppImage novo

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy = False
        self.info = None
        self.ready_path = None
        self._cancel = False

    def check(self, auto=False):
        if self.busy:
            return
        self.busy = True

        def run():
            try:
                info = updater.check(GITHUB_REPO, VERSION)
            except updater.UpdateError as e:
                self.busy = False
                self.failed.emit(str(e))
                return
            s = store.settings()
            s["update_last_check"] = time.time()
            store.save_settings(s)
            self.busy = False
            if info is None:
                self.uptodate.emit()
                return
            self.info = info
            self.found.emit(info)
            if auto and s.get("auto_install", True) and info.get("asset_url"):
                self.download(info)
        threading.Thread(target=run, daemon=True, name="update-check").start()

    def download(self, info):
        if self.busy:
            return
        self.busy = True
        self._cancel = False

        def run():
            try:
                tmp = updater.download(info, lambda d, t: self.progress.emit(d, t), lambda: self._cancel)
                path = updater.install(tmp)
            except (updater.UpdateError, OSError) as e:
                self.busy = False
                self.failed.emit(str(e))
                return
            self.busy = False
            self.ready_path = path
            self.installed.emit(info, path)
        threading.Thread(target=run, daemon=True, name="update-download").start()

    def cancel(self):
        self._cancel = True


def should_auto_check():
    s = store.settings()
    if not s.get("auto_update", True):
        return False
    return time.time() - float(s.get("update_last_check", 0) or 0) > CHECK_EVERY


# ------------------------------------------------------------------ barra de aviso na janela principal
class UpdateBar(QWidget):
    """Mensagem em linha (como o InlineMessage do Kirigami) avisando de versão nova."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setObjectName("Updatebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 8, 16, 8)
        h.setSpacing(10)
        self.text = QLabel("")
        self.text.setTextFormat(Qt.RichText)
        h.addWidget(self.text, 1)
        self.prog = QProgressBar()
        self.prog.setFixedWidth(160)
        self.prog.hide()
        h.addWidget(self.prog)
        self.notes_b = btn("Novidades", "tool", self.show_notes)
        h.addWidget(self.notes_b)
        self.action_b = btn("Atualizar agora", "blue", self.do_action)
        h.addWidget(self.action_b)
        self.later_b = btn("✕", "tool", self.dismiss, tip="Lembrar depois")
        h.addWidget(self.later_b)
        self.hide()
        self.mode = None
        self.info = None
        self.path = None

    def _open(self):
        if not self.isVisible():
            anim.slide_open(self)

    def show_found(self, info):
        self.info = info
        self.mode = "download" if info.get("asset_url") else "page"
        self.text.setText(f"<b>NetScope {info['version']}</b> está disponível (você usa a {VERSION}).")
        self.action_b.setText(tx("Atualizar agora") if self.mode == "download" else tx("Baixar no GitHub"))
        self.action_b.show()
        self.prog.hide()
        self._open()

    def show_progress(self, done, total):
        if self.mode != "downloading":
            self.mode = "downloading"
            self.action_b.hide()
            self.prog.show()
            self.text.setText(f"Baixando o NetScope {self.info['version'] if self.info else ''}…")
            self._open()
        self.prog.setMaximum(max(1, total))
        self.prog.setValue(min(done, total) if total else 0)
        if total:
            mb = 1024 * 1024
            self.text.setText(f"Baixando o NetScope {self.info['version'] if self.info else ''}… "
                              f"{done / mb:.1f} de {total / mb:.1f} MB ({100 * done // total}%)".replace(".", ","))

    def show_installed(self, info, path):
        self.info, self.path, self.mode = info, path, "restart"
        self.prog.hide()
        where = "" if path == updater.appimage_path() else f" em {path.replace(os.path.expanduser('~'), '~')}"
        self.text.setText(f"<b>NetScope {info['version']}</b> foi baixado e instalado{where}. "
                          "Reinicie para usar a versão nova.")
        self.action_b.setText(tx("Reiniciar agora"))
        self.action_b.show()
        self._open()

    def show_failed(self, err):
        if self.mode != "downloading":
            return
        self.mode = "page"
        self.prog.hide()
        self.text.setText(f"Não foi possível atualizar: {err}")
        self.action_b.setText(tx("Baixar no GitHub"))
        self.action_b.show()

    def do_action(self):
        if self.mode == "download":
            self.win.updater.download(self.info)
            self.show_progress(0, self.info.get("size") or 0)
        elif self.mode == "restart":
            restart_app(self.path)
        else:
            actions.open_url((self.info or {}).get("page") or releases_page())

    def show_notes(self):
        if self.info:
            NotesDialog(self.win, self.info).exec()

    def dismiss(self):
        anim.slide_close(self)


class NotesDialog(ScopeDialog):
    def __init__(self, parent, info):
        super().__init__(parent, f"Novidades do NetScope {info['version']}", info.get("published", "")[:10], 560)
        t = QTextBrowser()
        t.setOpenExternalLinks(True)
        t.setMarkdown(info.get("notes") or "Sem notas para este lançamento.")
        t.setMinimumHeight(280)
        self.body.addWidget(t, 1)
        self.add_buttons("Fechar", "blue", cancel_text=None)
        self.resize(600, 460)


def open_prefs(win):
    """As preferências agora são a página Configurações, dentro da janela."""
    win.go("settings")
