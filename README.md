# NetScope

Scanner e monitor de rede para Linux — **Desenvolvido por Samuel Gomes**.

Descubra todos os aparelhos da sua rede, veja o que cada um oferece (web, SSH, RDP, compartilhamentos,
impressoras, câmeras…), vigie quedas e descubra se o problema é na sua rede ou no provedor.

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

O NetScope se **atualiza sozinho**: ao abrir, procura versões novas aqui no GitHub, baixa, confere a soma
SHA-256 e troca o AppImage. A versão nova vale ao reiniciar. Dá para desligar em ⚙ Preferências.

## Visual do KDE Plasma 6

O tema padrão é o **Breeze** do Plasma 6. No modo automático o NetScope acompanha o esquema de cores
(claro/escuro), a cor de destaque e a velocidade das animações configurados no Plasma. Em ⚙ Preferências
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
2. Crie e envie a tag:

```bash
git tag v1.4.0
```

```bash
git push origin v1.4.0
```

O workflow **Lançamento (AppImage)** monta o AppImage (`packaging/build-appimage.sh`), cria o lançamento e
anexa o AppImage e o `.sha256`. Os NetScope instalados encontram a versão nova sozinhos.

## Licença

GPL-3.0 — veja [LICENSE](LICENSE).
