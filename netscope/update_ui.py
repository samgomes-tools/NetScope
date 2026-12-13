"""Atualizações automáticas (GitHub Releases) e janela de preferências (tema, animações, atualizações)."""
import sys
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal, QTimer
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QLabel, QComboBox, QCheckBox, QProgressBar, QTextBrowser,
                               QApplication)

from scopekit import theme, updater, anim
from scopekit.ui import btn, label, section, message, ScopeDialog, tx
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
            if auto and s.get("auto_install", True) and updater.can_self_update() and info.get("asset_url"):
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
        self.mode = "download" if updater.can_self_update() and info.get("asset_url") else "page"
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

    def show_installed(self, info, path):
        self.info, self.path, self.mode = info, path, "restart"
        self.prog.hide()
        self.text.setText(f"<b>NetScope {info['version']}</b> foi instalado. Reinicie para usar a versão nova.")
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


# ------------------------------------------------------------------ preferências
class PrefsDialog(ScopeDialog):
    def __init__(self, win):
        super().__init__(win, "Preferências", "Aparência e atualizações", 520)
        self.win = win
        s = store.settings()
        self.orig = {k: s.get(k, d) for k, d in (("theme", "auto"), ("kde_accent", True), ("animations", True))}

        self.body.addWidget(section("Aparência"))
        row = QHBoxLayout()
        row.addWidget(QLabel("Tema"))
        self.theme_cb = QComboBox()
        for key, name in theme.NAMES.items():
            self.theme_cb.addItem(name, key)
        self.theme_cb.setCurrentIndex(max(0, self.theme_cb.findData(self.orig["theme"])))
        row.addWidget(self.theme_cb, 1)
        self.body.addLayout(row)
        kde = theme.kde_info()
        if theme.is_plasma() or kde["dark"] is not None:
            how = "escuro" if kde["dark"] else "claro" if kde["dark"] is not None else "?"
            self.body.addWidget(label(f"Plasma detectado: esquema {how}" +
                                      (f", destaque {kde['accent']}" if kde["accent"] else "") + ".", muted=True))
        self.accent = QCheckBox("Usar a cor de destaque do Plasma")
        self.accent.setChecked(bool(self.orig["kde_accent"]))
        self.body.addWidget(self.accent)
        self.anims = QCheckBox("Animações (seguem a velocidade definida no Plasma)")
        self.anims.setChecked(bool(self.orig["animations"]))
        self.body.addWidget(self.anims)
        if kde["anim"] == 0:
            self.body.addWidget(label("As animações estão desligadas nas configurações do Plasma.", muted=True))

        self.body.addSpacing(6)
        self.body.addWidget(section("Atualizações"))
        self.auto = QCheckBox("Procurar atualizações automaticamente ao abrir")
        self.auto.setChecked(bool(s.get("auto_update", True)))
        self.body.addWidget(self.auto)
        self.inst = QCheckBox("Baixar e instalar sozinho (vale ao reiniciar o NetScope)")
        self.inst.setChecked(bool(s.get("auto_install", True)))
        self.body.addWidget(self.inst)
        self.auto.toggled.connect(self.inst.setEnabled)
        self.inst.setEnabled(self.auto.isChecked())
        if not updater.appimage_path():
            self.body.addWidget(label("Rodando a partir do código-fonte: o NetScope avisa das versões novas, "
                                      "mas a instalação automática só funciona no AppImage.", muted=True))
        elif not updater.can_self_update():
            self.body.addWidget(label("Sem permissão para gravar na pasta do AppImage: a versão nova será "
                                      "baixada pelo navegador.", muted=True))
        row = QHBoxLayout()
        last = s.get("update_last_check")
        self.state = label(f"Versão {VERSION} · última verificação: " +
                           (time.strftime("%d/%m/%Y %H:%M", time.localtime(last)) if last else "nunca"), muted=True)
        row.addWidget(self.state, 1)
        self.check_b = btn("Procurar agora", None, self.check_now)
        row.addWidget(self.check_b)
        self.body.addLayout(row)
        u = win.updater
        u.found.connect(self._found)
        u.uptodate.connect(self._uptodate)
        u.failed.connect(self._failed)
        self.add_buttons("Salvar", "green")

    def check_now(self):
        self.check_b.setEnabled(False)
        self.state.setText("Procurando no GitHub…")
        self.win.updater.check(auto=False)

    def _found(self, info):
        if self.isVisible():
            self.check_b.setEnabled(True)
            self.state.setText(f"Versão nova disponível: {info['version']}")

    def _uptodate(self):
        if self.isVisible():
            self.check_b.setEnabled(True)
            self.state.setText(f"Você já usa a versão mais recente ({VERSION}).")

    def _failed(self, err):
        if self.isVisible():
            self.check_b.setEnabled(True)
            self.state.setText(err)

    def done(self, r):
        u = self.win.updater
        for sig, slot in ((u.found, self._found), (u.uptodate, self._uptodate), (u.failed, self._failed)):
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        super().done(r)

    def save(self):
        s = store.settings()
        new = {"theme": self.theme_cb.currentData(), "kde_accent": self.accent.isChecked(),
               "animations": self.anims.isChecked()}
        s.update(new)
        s["auto_update"] = self.auto.isChecked()
        s["auto_install"] = self.inst.isChecked()
        store.save_settings(s)
        return new != self.orig


def open_prefs(win):
    d = PrefsDialog(win)
    if d.exec() and d.save():
        from scopekit.ui import ask
        if ask(win, "Aplicar aparência", "O novo visual é aplicado ao reiniciar o NetScope.", "Reiniciar agora",
               "blue", "info"):
            QTimer.singleShot(0, restart_app)


def about_check(parent, win):
    """Botão 'Procurar atualizações' da janela Sobre."""
    u = win.updater

    def found(info):
        disconnect()
        message(parent, "Atualização disponível", f"O NetScope {info['version']} está disponível.", "info",
                "Use a barra no topo da janela para atualizar.")

    def ok():
        disconnect()
        message(parent, "Atualizações", f"Você já usa a versão mais recente ({VERSION}).", "ok")

    def fail(err):
        disconnect()
        message(parent, "Atualizações", "Não foi possível procurar atualizações.", "error", err)

    def disconnect():
        for sig, slot in ((u.found, found), (u.uptodate, ok), (u.failed, fail)):
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
    u.found.connect(found)
    u.uptodate.connect(ok)
    u.failed.connect(fail)
    u.check(auto=False)

