# Novidades do NetScope

## 1.4.0

### Mapa da rede (novo)
- Nova aba **Mapa**: o roteador no centro, a internet acima e os aparelhos agrupados por tipo ou por fabricante.
- A cor da ligação mostra a latência (verde, laranja, vermelho); aparelhos fora do ar ficam apagados com
  linha tracejada; aparelhos novos e conflitos de IP aparecem destacados.
- Clique para ver os detalhes e ações no painel lateral, duplo clique para a ação principal, botão direito
  para o menu do aparelho. Arraste o fundo para mover, use a roda do mouse para zoom e arraste os aparelhos
  para reposicioná-los (a posição fica salva). Busca para destacar aparelhos e exportação em PNG.

### Layout no padrão do KDE
- Abas com ícones na barra superior, indicador deslizante e menu ☰ (Preferências, atualizações, Sobre),
  como no Dolphin e no Okular.
- Botões usam os ícones do tema Breeze quando estão instalados no sistema.

### Visual do KDE Plasma 6
- Novo tema **Breeze** (claro e escuro), igual ao do Plasma 6: cantos arredondados, contornos de foco e
  destaque na cor do sistema, rótulos sem CAIXA ALTA e fonte Noto Sans.
- Modo **Automático**: segue o esquema de cores do Plasma (claro/escuro) e a **cor de destaque** escolhida
  nas Configurações do Sistema. Fora do Plasma usa a preferência do GNOME/Qt.
- O tema clássico (azul) continua disponível em ⚙ Preferências.

### Animações do Plasma
- Troca de abas deslizando e esmaecendo, como nas Configurações do Sistema.
- Indicador da aba ativa que desliza até a aba escolhida.
- Diálogos, avisos (toasts), painel de detalhes e barras de aviso surgem com animação.
- Menus, listas e dicas esmaecem ao abrir.
- A duração segue a **velocidade das animações** do Plasma; em "Instantânea" (ou desligando em
  Preferências) as animações param.

### Atualização automática
- O NetScope procura versões novas nos lançamentos do GitHub ao abrir (no máximo a cada 6 horas).
- No AppImage, baixa a versão nova, confere a soma SHA-256 e troca o arquivo sozinho; basta reiniciar.
- Botão "Procurar atualizações" na janela Sobre e opções em ⚙ Preferências.
- O atualizador usa o último lançamento publicado no GitHub que tenha um AppImage anexado.

## 1.3.1
- Versão anterior (provedor de internet e DNS em uso, teste de conexão, monitor contínuo e mais).
