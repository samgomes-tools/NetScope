# NetScope

Scanner e monitor de rede para Linux.

Descubra todos os aparelhos da sua rede, veja o que cada um oferece (web, SSH, RDP, compartilhamentos,
impressoras, câmeras…), vigie quedas e descubra se o problema é na sua rede ou no provedor.

![Mapa da rede](docs/mapa.png)
![Breeze Escuro](docs/breeze-escuro.png)
![Breeze Claro](docs/breeze-claro.png)

## Download

Baixe o `NetScope-<versão>-x86_64.AppImage` na página de
[lançamentos](https://github.com/samgomes-tools/NetScope/releases/latest), torne executável e abra:

```bash
chmod +x NetScope-*-x86_64.AppImage
```

```bash
./NetScope-*-x86_64.AppImage
```

O NetScope se **atualiza sozinho**: procura versões novas aqui no GitHub, o próprio app baixa, confere a soma
SHA-256 e troca o AppImage (ou instala em `~/Applications` se não puder trocar). A versão nova vale ao
reiniciar. Dá para acompanhar em Sobre o NetScope e desligar em Configurações (barra lateral).

## Mapa da rede

A aba **Mapa** desenha a rede em **círculo** (roteador no centro) ou em **árvore**, com os aparelhos
agrupados por tipo ou fabricante. A cor de cada ligação mostra a latência, o "tráfego" anima as ligações,
cada estado tem forma própria (ping médio ganha um anel, ping alto uma moldura vermelha que pisca, quem não
pinga um círculo pontilhado, quem não responde fica apagado, aparelho novo ganha estrelinhas e conflito de IP
aparece duplicado) e dá para arrastar, aproximar, buscar e exportar o mapa em PNG.

## Bandeja e notificações

O NetScope fica na **bandeja do sistema** com um ponto colorido mostrando o estado da rede (verde tudo bem,
laranja alertas, vermelho algo caiu) e continua vigiando com a janela fechada. Os alertas chegam como
**notificações nativas do Plasma**, com botões que abrem o app direto no Monitor, no aparelho ou no mapa.
Ajuste em Configurações → Bandeja e notificações.

## Visual do KDE Plasma 6

O tema padrão é o **Breeze** do Plasma 6. No modo automático o NetScope acompanha o esquema de cores
(claro/escuro), a cor de destaque e a velocidade das animações configurados no Plasma. Em Configurações
dá para escolher Breeze Claro, Breeze Escuro ou o tema clássico.

## Rodar a partir do código

Precisa de Python 3.10+ e PySide6:

```bash
pip install pyside6-essentials
```

```bash
python3 run.py
```

Testes:

```bash
QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests
```

## Publicar uma versão nova

1. Suba `VERSION` em `netscope/__init__.py` e descreva as novidades no `CHANGELOG.md`.
2. Monte o AppImage (`packaging/build-appimage.sh`).
3. No GitHub, em **Releases → Draft a new release**, crie a tag `vX.Y.Z` (ex.: `v1.4.0`), escreva as notas e
   anexe o `NetScope-X.Y.Z-x86_64.AppImage` (e, se quiser, o `.sha256` para conferência).

O atualizador lê o último lançamento publicado: basta a tag ter a versão (`v1.4.0`) e o lançamento trazer
um arquivo `.AppImage` anexado. Lançamentos marcados como rascunho ou pré-lançamento são ignorados.

## Licença

GPL-3.0 — veja [LICENSE](LICENSE).
