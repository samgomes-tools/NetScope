"""Aba SOBRE."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea, QLayout

from scopekit.ui import label, section, ScopeDialog, btn
from scopekit import theme
from scopekit.theme import css
from .. import icons, oui, actions, VERSION, GITHUB_REPO

FEATURES = [
    "Varredura rápida de faixas, redes inteiras (/24 a /16) e listas de IPs",
    "Encontra aparelhos que bloqueiam ping (ARP e portas TCP)",
    "Nome, fabricante pelo MAC, tipo de aparelho e latência",
    "Modelo, local e nível de tinta/toner por SNMP; nome e modelo de TVs e roteadores por UPnP",
    "Monitor contínuo com notificações: quedas, internet, aparelhos desconhecidos",
    "Detecção de conflito de IP e de servidor DHCP não autorizado",
    "Favoritos (★) vigiados pelo monitor, com gráfico de disponibilidade (24 h, 7 e 30 dias)",
    "Teste de conexão: rede interna x provedor, DNS, provedor de internet e DNS em uso",
    "Colunas escolhíveis e reordenáveis",
    "Serviços: web, SSH, RDP, VNC, FTP, SMB, impressoras, câmeras",
    "Compartilhamentos de rede com abertura direta no gerenciador de arquivos",
    "Conexão por SSH, páginas web, FTP e compartilhamentos com um clique",
    "Wake-on-LAN e desligamento/reinício remoto de PCs Windows",
    "Aviso de aparelhos novos e dos que sumiram desde a última varredura",
    "Exportação em CSV (Excel/LibreOffice), HTML e JSON",
    "Mapa da rede: roteador no centro e aparelhos agrupados por tipo ou fabricante, com latência e quedas",
    "Visual Breeze do KDE Plasma 6 (claro, escuro ou automático) com a cor de destaque do sistema",
    "Animações no estilo do Plasma, seguindo a velocidade de animação configurada no sistema",
    "Atualização automática pelos lançamentos do GitHub",
]


class AboutDialog(ScopeDialog):
    """Janela 'Sobre' (abre por cima do app, sem trocar de aba)."""

    def __init__(self, parent):
        super().__init__(parent, "Sobre o NetScope", "Scanner e monitor de rede para Linux", 600)
        top = QHBoxLayout()
        lg = QLabel()
        lg.setPixmap(icons.logo_pixmap(88))
        top.addWidget(lg, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        n = QLabel("NetScope" if theme.is_breeze() else "NETSCOPE")
        n.setObjectName("AppName")
        n.setStyleSheet("font-size: 22pt;")
        col.addWidget(n)
        col.addWidget(label(f"Versão {VERSION}", muted=True))
        dev = QLabel("Desenvolvido por Samuel Gomes")
        dev.setStyleSheet(css("color: #66c0f4; font-weight: 700; font-size: 11pt;"))
        col.addWidget(dev)
        col.addStretch(1)
        top.addLayout(col, 1)
        top.setSpacing(20)
        self.body.addLayout(top)
        self.body.addWidget(label("Descubra todos os aparelhos da sua rede, veja o que cada um oferece, vigie quedas e "
                                  "descubra se o problema é na sua rede ou no provedor."))

        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 4, 8, 4)
        v.setSpacing(5)
        v.setSizeConstraint(QLayout.SetMinimumSize)
        v.addWidget(section("Recursos"))
        for f in FEATURES:
            v.addWidget(label("•  " + f))
        v.addSpacing(8)
        v.addWidget(section("Créditos"))
        v.addWidget(label(f"Base de fabricantes: registro OUI do IEEE ({len(oui._load()):,} prefixos)".replace(",", "."),
                          muted=True))
        v.addWidget(label("Interface: Qt / PySide6 · Compartilhamentos e desligamento remoto: Samba", muted=True))
        v.addWidget(label("Tema Breeze e animações inspirados no KDE Plasma 6 · Atualizações pelo GitHub", muted=True))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidget(box)
        sc.setMinimumHeight(300)
        self.body.addWidget(sc, 1)
        self.foot.insertWidget(0, btn("GitHub", "tool", lambda: actions.open_url(f"https://github.com/{GITHUB_REPO}"),
                                      tip=f"github.com/{GITHUB_REPO}"))
        if hasattr(parent, "updater"):
            from ..update_ui import about_check
            self.foot.insertWidget(1, btn("Procurar atualizações", None, lambda: about_check(self, parent)))
        self.add_buttons("FECHAR", "blue", cancel_text=None)
        self.resize(640, 640)
