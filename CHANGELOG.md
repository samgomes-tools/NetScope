# Novidades do NetScope

## 1.4.2

### Bem mais leve (o PC não engasga mais)
- Com o app parado, o uso de CPU caiu de ~17% para menos de 1% na lista e de ~29% para menos de 1% no mapa
  (medido com 60 aparelhos).
- Animações simplificadas: os símbolos de status ficaram parados (cada estado continua com forma e cor
  próprias), e no mapa só piscam as molduras de alerta (ping alto e conflito de IP), duas vezes por segundo.
  Sem alerta na tela, o mapa não redesenha nada.
- A lista e a legenda não redesenham mais 25 vezes por segundo; só quando algo muda.
- Troca de páginas imediata (antes tirava duas "fotos" da página inteira a cada clique); sem entradas em
  cascata nas Configurações e no Sobre, sem esmaecer títulos, diálogos e painéis; barra lateral compacta e
  destaque do mouse sem animação.
- Mapa: desenho de cada quadro cerca de 4 vezes mais rápido; a legenda fica guardada junto com a imagem.

### Animações só onde ajudam (e leves)
- **Lista:** um aparelho recém-encontrado ou que muda de estado ganha um brilho na linha, na cor do estado
  (azul: novo, vermelho: ping alto, cinza: caiu…), que some em 1,5 s. Dá para ver na hora o que mudou.
- **Troca de página:** esmaecimento rápido (0,16 s), a partir de uma só "foto" da página antiga.
- **Mapa:** um pontinho de "tráfego" corre em cada ligação de aparelho que responde (rápido no verde, mais
  lento no ping médio, bem lento no ping alto; quem não pinga ou caiu fica parado), anel de radar saindo do
  roteador só enquanto a rede é varrida ou vigiada pelo monitor, moldura dos alertas (ping alto, conflito de IP) pulsando suave e aparelho sob o mouse crescendo de
  leve. Movimento fluido a 60 quadros/s (30 em redes com mais de 30 ligações animadas): cada quadro só
  redesenha a área onde algo se mexeu, por cima da imagem guardada (~1/3 do ritmo fora de foco, parado se
  minimizado).
- **Barra lateral e diálogos:** destaque do mouse e abertura de diálogos com transição curta.
- **Desligar as animações:** Configurações → Aparência → **Animações** ("Mostrar animações"). Vale na hora,
  sem reiniciar.
- Mesmo assim o uso de CPU fica baixo (lista 0,4%; mapa animado ~3–5% de um núcleo numa rede de casa).

### Abre em modo janela
- O NetScope não abre mais ocupando a tela toda: abre como janela, centralizado, com tamanho que cabe na
  tela (cerca de 80% da área livre, até 1280×800) e lembra a posição e o tamanho da última vez, se couberem.
  Tamanho mínimo menor (900×560), para telas de notebook.

## 1.4.1

### Ícone na bandeja do sistema (novo)
- O NetScope fica na bandeja do Plasma (perto do relógio). O ícone ganha um ponto com o estado da rede:
  verde (monitor ligado, tudo bem), azul (varrendo), laranja (alertas não lidos) e vermelho (internet, roteador
  ou favorito fora do ar, ou conflito de IP). Passando o mouse aparece o resumo.
- Clique abre ou esconde a janela; clique do meio varre a rede.
- Menu com varrer agora, ligar/desligar o monitor, testar a conexão, alertas, mapa, configurações e sair.
- Fechar a janela deixa o NetScope rodando na bandeja, vigiando a rede (Ctrl+Q ou "Sair do NetScope" fecha
  de vez). Com "abrir ao entrar no sistema", ele inicia só na bandeja.

### Notificações nativas do KDE (novo)
- Notificações pelo serviço do próprio Plasma, com botões: **Ver no Monitor**, **Ver o aparelho**, **Ver no
  mapa**, **Reiniciar agora**. Clicar abre o NetScope direto no lugar certo.
- Avisam: quedas e retornos (internet, roteador, favoritos), aparelho desconhecido, conflito de IP, DHCP não
  autorizado, fim da varredura com a janela em segundo plano e versão nova instalada.
- Vários alertas de uma vez viram uma notificação só ("3 alertas na rede"), sem encher a tela.
- Tudo configurável em Configurações → **Bandeja e notificações** (com botão de teste). Som e forma de exibir
  seguem Configurações do Sistema → Notificações.

### Mais leve
- O mapa ficou cerca de 3 vezes mais rápido: a parte parada (grade, ligações, grupos, aparelhos e nomes) é
  guardada como imagem e só é refeita quando algo muda; a cada quadro só é pintado o que se mexe.
- Nomes dos aparelhos guardados como imagem na resolução exata do zoom (nítidos e sem custo a cada quadro).
- Animações a 25 quadros/s; com a janela fora de foco caem para ~8 quadros/s e param com ela minimizada.
- A lista só repinta a coluna de status, e só quando há algum estado animado.

### Cada estado com forma própria (reconhecível de relance)
| Estado | Lista e legenda | Mapa |
|---|---|---|
| Responde rápido | ● verde parada | dois pacotes rápidos na ligação |
| Ping médio | ● laranja "respirando" | anel laranja respirando, pacote lento com rastro |
| Ping alto | ▲ vermelho tremendo | aparelho treme em rajadas com moldura vermelha, tráfego trava e anda |
| Não pinga | ◇ roxo girando | órbita tracejada girando, linha tracejada andando |
| Sem resposta | ✕ cinza apagando | ícone fantasma, pacote que se perde e vira um xis |
| Aparelho novo | ✦ azul piscando | estrelinhas em volta do aparelho |
| Conflito de IP | ●● rosa trocando de lugar | aparelho "dividido" em dois, pacotes que se chocam no meio |

### Varredura só quando você pedir
- O app não começa mais a varredura sozinho ao abrir: clique em **Varrer** (ou F5). Quem preferir o jeito
  antigo liga em Configurações → Varredura → "Varrer a rede ao abrir o NetScope".

## 1.4.0

### Mapa da rede (novo)
- Nova aba **Mapa**: o roteador no centro, a internet acima e os aparelhos agrupados por tipo ou por fabricante.
- A cor da ligação mostra a latência (verde, laranja, vermelho); aparelhos fora do ar ficam apagados com
  linha tracejada; aparelhos novos e conflitos de IP aparecem destacados.
- Duplo clique para a ação principal, botão direito para as ações e os detalhes do aparelho. Arraste o fundo para mover, use a roda do mouse para zoom e arraste os aparelhos
  para reposicioná-los (a posição fica salva). Busca para destacar aparelhos e exportação em PNG.
- Dois desenhos: **Círculo** (ligações curvas, roteador no centro) e **Árvore** (internet → roteador →
  grupos → aparelhos, em colunas).
- Mapa animado: "tráfego" correndo pelas ligações (cada estado com sua animação, veja abaixo), pulso de radar no
  roteador, aparelhos novos surgem do grupo, reorganização com transição suave, destaque ao passar o mouse.
- Controles flutuantes de zoom e legenda das cores; a internet mostra o nome do provedor depois do teste de conexão.

### Layout no padrão do KDE
- Página **Configurações** dentro da janela (rodapé da barra lateral), no estilo das Configurações do Sistema:
  aparência, barra lateral, varredura ao abrir e opções, mapa (desenho, agrupamento, legenda), monitor,
  atualizações, lista de atalhos de teclado e ajuda (página do projeto, informar um problema).
- Atalhos: F5 varre, Ctrl+1…5 troca de página, Ctrl+F busca, Ctrl+E exporta, Ctrl+T testa a conexão,
  F9 barra lateral, Ctrl+, configurações, Ctrl+Q sai.
- **Barra lateral** como a das Configurações do Sistema: seções Rede, Vigilância e Sistema, destaque que
  desliza até o item escolhido, contador de alertas no Monitor, Configurações e Sobre no rodapé.
  Pode ficar **compacta** (só ícones, com transição animada) ou ser ocultada com F9.
- Cabeçalho da página com título e descrição (troca com animação), estado e ações à direita.
- A lista e o mapa usam a largura toda; as ações dos aparelhos ficam no menu do botão direito, que ganhou
  **Detalhes do aparelho…** (serviços, compartilhamentos, tinta, etc.).
- Botões usam os ícones do tema Breeze quando estão instalados no sistema.
- **Sobre** abre dentro da janela (sem janela nova), com a seção de atualizações e os recursos.

### Animação própria para cada estado do aparelho
Na lista (bolinha de status), no mapa (ligação e ícone) e nas legendas, sempre com a mesma cor e movimento:
- **Responde rápido** (< 20 ms): verde, tráfego fluindo rápido.
- **Ping médio** (20 a 100 ms): laranja, halo "respirando" e um pacote lento com rastro.
- **Ping alto** (> 100 ms): vermelho, batimento duplo com onda, o aparelho treme e o tráfego trava e anda.
- **Não responde ao ping** (achado por ARP/porta): roxo, arco girando "sondando" e tracejado andando.
- **Sem resposta**: cinza, anel sumindo e voltando, ícone fantasma e um pacote que se perde no caminho.
- **Aparelho novo**: azul, ondas saindo da bolinha. **Conflito de IP**: vermelho piscando.

### Visual do KDE Plasma 6
- Novo tema **Breeze** (claro e escuro), igual ao do Plasma 6: cantos arredondados, contornos de foco e
  destaque na cor do sistema, rótulos sem CAIXA ALTA e fonte Noto Sans.
- Modo **Automático**: segue o esquema de cores do Plasma (claro/escuro) e a **cor de destaque** escolhida
  nas Configurações do Sistema. Fora do Plasma usa a preferência do GNOME/Qt.
- O tema clássico (azul) continua disponível em Configurações.

### Animações do Plasma
- Troca de abas deslizando e esmaecendo, como nas Configurações do Sistema.
- Indicador da aba ativa que desliza até a aba escolhida.
- Diálogos, avisos (toasts), painel de detalhes e barras de aviso surgem com animação.
- Menus, listas e dicas esmaecem ao abrir.
- Cartões do Monitor trocam de estado com transição; a tela Sobre entra em cascata.
- A duração segue a **velocidade das animações** do Plasma; em "Instantânea" (ou desligando em
  Configurações) as animações param.

### Atualização automática
- O NetScope procura versões novas nos lançamentos do GitHub ao abrir (no máximo a cada 6 horas).
- O próprio app **baixa e instala** a versão nova (com barra de progresso), confere a soma SHA-256 e troca o
  AppImage; basta reiniciar. Se o AppImage não puder ser substituído (ou rodando pelo código-fonte), a versão
  nova é instalada em `~/Applications`.
- Enquanto o app fica aberto, procura de novo a cada 6 horas.
- Botão "Procurar atualizações" na tela Sobre e opções em Configurações.
- O atualizador usa o último lançamento publicado no GitHub que tenha um AppImage anexado.

## 1.3.1
- Versão anterior (provedor de internet e DNS em uso, teste de conexão, monitor contínuo e mais).
