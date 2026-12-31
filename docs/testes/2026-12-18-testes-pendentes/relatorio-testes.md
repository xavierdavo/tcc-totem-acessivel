# Testes pendentes do TCC: relatório de execução

**Data:** 18/12/2026, entre 17h44 e 17h55 (1ª rodada) e entre 17h58 e 18h05 (2ª rodada, T03 e T04 com o backend reativado) e entre 18h10 e 18h25 (3ª rodada, T01 com voz sintetizada e T02 com leitor de tela), horário de Brasília
**Link testado:** https://totemacessivel.netlify.app/
**Backend usado pelo front:** https://totem-acessivel.onrender.com
**Executado por:** Claude (navegador automatizado no Chrome), sem operador humano falando ou segurando controle

## Ambiente

| Item | Valor |
|---|---|
| Sistema operacional | Windows 11 Home Single Language, versão 10.0.26300 (build 26300) |
| Navegador | Google Chrome 159.0.8154.112 (64 bits), janela 1920×911 px, escala 100% |
| Microfone | **Nenhum.** O Windows só lista a saída de áudio do monitor KG241Q S (NVIDIA High Definition Audio). O Chrome não encontrou nenhuma entrada de áudio (`enumerateDevices` sem `audioinput`). |
| Alto-falante | KG241Q S (NVIDIA High Definition Audio) |
| Entrada do totem | Touch do monitor (não disponível nesta máquina) |
| Leitor de tela | NVDA não instalado; anúncios lidos da árvore de acessibilidade do Chrome (ver T02) |

## 1ª rodada: backend fora do ar

Na primeira rodada, o backend no Render não respondeu ao front:

- `GET /` respondeu **HTTP 503**. Logo depois, o Cloudflare passou a responder **HTTP 429** com uma verificação anti-bot ("Executando verificação de segurança"). A verificação não foi contornada.
- No front, ao clicar em INICIAR, o console registrou `Error resetting memory: TypeError: Failed to fetch` (`POST /reset`).
- Na última tentativa (~17h55), o Chrome devolveu `net::ERR_HTTP_RESPONSE_CODE_FAILURE`.

Evidência: `evidencias/T03-T04-01-backend-verificacao-cloudflare.jpg`.

## 2ª rodada: backend reativado

Com o backend reativado, `GET /health` respondeu **200** (`{"status":"ok","db":"ok","produtos":43}`) em ~650 ms, e T03 e T04 foram executados.

**Como as perguntas entraram sem microfone.** O totem só aceita perguntas por voz. Por isso, duas funções do navegador foram trocadas só na aba de teste, sem mudar o código do projeto:

1. O microfone foi trocado por um sinal quase silencioso. Assim, o totem abre a sessão, grava, detecta o silêncio e chama `/query-audio` como faria com uma pessoa.
2. A chamada `/query-audio` foi redirecionada para `GET /query-text?q=<pergunta>`, com o mesmo `X-Session-Id`. As duas rotas chamam o mesmo `pipeline_processar()` no backend. O front desenhou o chat, os cards e o mapa com o código real.

Ficaram fora do teste a transcrição (Whisper) e a fala (TTS). Erros de transcrição de uma voz real, portanto, não aparecem aqui.

---

## T01: Voz

**Status: falhou** (fala normal, fala pausada, resposta em áudio, pausa e própria voz OK; **Retomar não volta a ouvir**; **silêncio vira frase inventada**; permissão negada sem aviso ao cliente)

**Como foi feito (3ª rodada, ~18h15).** Sem microfone na máquina, as falas foram geradas com a voz "Microsoft Maria" (pt-BR) do Windows e tocadas no lugar do microfone. A partir daí, o totem seguiu o caminho real completo: gravação → detecção de silêncio → `/query-audio` → transcrição (Whisper) → resposta → áudio da resposta (TTS) tocado pelo navegador.

O front foi servido localmente (`http://127.0.0.1:5500`), apontando para o backend do Render (`?backend=`). O código é idêntico ao do Netlify: o HTML só difere no comentário e no script de estatística que o Netlify injeta. Uma voz sintetizada é mais limpa que uma voz real, então a qualidade da transcrição com uma pessoa e o ruído de uma loja ainda precisam de um teste com microfone.

| # | Teste | O que foi falado / feito | O que o totem fez | Resultado |
|---|---|---|---|---|
| 1 | Boas-vindas em áudio | Tocar INICIAR | Status "FALANDO" e tocou o MP3 de boas-vindas (~4 s); depois "OUVINDO" | **OK** |
| 2 | Fala normal | "Quanto custa o tênis branco masculino?" (4 s) | Transcreveu **"quanto custa o tênis branco masculino"**, mostrou o card (R$ 249,90) e leu a resposta em voz alta (5,3 s de áudio) | **OK** (a resposta falada não diz o preço, só o card mostra) |
| 3 | Fala pausada | "Eu queria … uma calça … jeans … feminina", devagar e com pausas de 1,0–1,2 s (10 s) | Esperou a frase toda numa gravação só e transcreveu **"eu queria uma calça jeans feminina"**; mostrou as calças jeans | **OK** |
| 4 | Captar a própria voz | Ruído alto (300 Hz) injetado no microfone durante os 4 s em que o totem falava | Nada foi gravado nem enviado enquanto o totem falava; ele só voltou a ouvir quando o áudio terminou | **OK** |
| 5 | Pausar | Tocar Pausar e falar "Vocês têm boné branco?" | Status "PAUSADO", botão vira "Retomar" e a fala foi ignorada | **OK** |
| 6 | Retomar | Tocar Retomar e falar de novo | Status volta para **"OUVINDO", mas o totem não grava mais nada**. Esperei 30 s e nenhuma fala foi enviada | **Falhou** |
| 7 | Permissão negada | Microfone bloqueado (`NotAllowedError`) | Só o selo "ERRO MIC" no cabeçalho. O chat mostra "Bem-vindo… O que deseja para hoje?" como se estivesse ouvindo; nenhuma mensagem nem voz explica o problema | **Parcial** |
| 8 | Silêncio | Ninguém fala depois das boas-vindas | A cada ~3 s o totem envia o silêncio para a transcrição. O Whisper **inventa frases** ("." e "E aí"), e o totem responde a elas ("Olá! Como posso ajudar você hoje?", "Oi! Precisa de alguma roupa…") | **Falhou** |

**Causa do item 6** (pela leitura do código, sem correção): em `togglePausarSessao()` ([frontend/index.html:3053](../../../frontend/index.html)), ao retomar, `conversar()` é chamada enquanto `retomandoSessao` ainda vale `true`. A primeira linha de `conversar()` sai quando `retomandoSessao` é verdadeiro, e a variável só vira `false` na linha seguinte. Resultado: nenhuma gravação começa.

**Causa do item 8** (pela leitura do código): `detectarSilencio()` encerra a gravação depois de 3 s abaixo do volume 0,02, mesmo que ninguém tenha falado, e o áudio é enviado se tiver mais de 1000 bytes (3 s de silêncio dão ~48 KB). Falta verificar se houve voz antes de enviar.

**Observação:** enquanto o totem está "PENSANDO" ou "FALANDO", ele não ouve. Se o cliente falar nesse momento, a fala se perde (aconteceu no primeiro teste, quando a fala foi tocada durante a resposta a um silêncio).

Evidências: `evidencias/T01-01…` a `T01-08…` e `evidencias/T01-log-eventos.txt`.

## T02: Acessibilidade

**Status: parcial** (teclado OK; foco discreto; contraste falha no modo claro; INICIAR cortado no zoom de 200%; leitor de tela anuncia nomes de ícone)

### Navegação por teclado: OK, com ressalva

- Ordem do Tab na tela inicial: Tema claro/escuro → ADMIN → **INICIAR** → Voltar → Início → Idiomas. A ordem é lógica.
- INICIAR é ativado pelo **Enter** e a sessão abre normalmente.
- Ressalva: o botão **Voltar** na tela inicial parece desativado (opacidade 50%, `cursor-not-allowed`), mas continua recebendo foco. Ele não tem `disabled` nem `aria-disabled`.
- Ressalva: depois de INICIAR, o foco não vai para nenhum elemento da tela de chat (fica no `body`).

### Visibilidade do foco: parcial

- O site não define estilo de foco próprio. Aparece o anel padrão do Chrome (`outline: auto`), fino, sobre fundo preto. Ele é visível, mas discreto, principalmente no botão amarelo INICIAR e no Voltar inativo (`evidencias/T02-01…`, `T02-02…`, `T02-03…`).

### Contraste (cálculo WCAG pelas cores do CSS): parcial

| Tema | Elemento | Cores | Razão | WCAG AA |
|---|---|---|---|---|
| Escuro | INICIAR | preto sobre amarelo #FACC15 | 13,71:1 | passa |
| Escuro | ADMIN, Idiomas | branco sobre preto | 21:1 | passa |
| Escuro | Início (ativo) | amarelo sobre #18181B | 11,57:1 | passa |
| Escuro | Voltar (inativo) | #71717A sobre preto, com 50% de opacidade | ~2:1 efetivo | isento por estar inativo, mas recebe foco |
| **Claro** | **Início (ativo)** | amarelo #FACC15 sobre #F0F0F0 | **1,34:1** | **falha** |
| **Claro** | **Ícone do tema / logo KIOSK** | amarelo sobre branco | **1,53:1** | **falha** |
| Claro | ADMIN, Idiomas | #1A1A1A sobre branco | 17,4:1 | passa |
| Claro | Voltar | #666 sobre branco | 5,74:1 | passa |

Evidências: `evidencias/T02-04-modo-claro-contraste.jpg` e `T02-05-modo-claro-logo-kiosk-detalhe.png`.

### Zoom de 200%: parcial

Não deu para redimensionar a janela do Chrome (maximizada). Por isso, o zoom foi reproduzido carregando o site num quadro de 960×455 px (metade de 1920×911) ampliado 2×. É o mesmo viewport que o Chrome usa com zoom de 200%.

- **Tela inicial:** o botão **INICIAR fica cortado pela barra inferior** (o botão vai até y=420 px e a barra começa em y=327 px) e a página não rola. O texto "INICIAR" fica quase todo escondido (`evidencias/T02-06-zoom-200-tela-inicial-iniciar-cortado.jpg`).
- **Tela de chat:** a mensagem do bot aparece inteira. O botão ADMIN fica levemente sobreposto ao balão, e o selo "Powered by Netlify" cobre parte do botão Idiomas (`evidencias/T02-07-zoom-200-tela-chat.jpg`).

### Leitor de tela: parcial

**Como foi feito.** O Narrador fala, mas não mostra texto na tela, então não dá para tirar print do que ele diz. Os prints mostram, numa caixa azul no topo, **o nome e o tipo que o Chrome entrega ao leitor de tela** para o elemento em foco, a mesma informação que o Narrador e o NVDA leem em voz alta. A caixa também mostra o texto que o chat anuncia sozinho (região `aria-live`). Os nomes foram conferidos com a árvore de acessibilidade do Chrome. A navegação foi feita com Tab, como faria uma pessoa cega.

| # | Elemento em foco | O leitor anuncia | Esperado | Resultado |
|---|---|---|---|---|
| 1 | Botão de tema | "Alternar modo claro/escuro, botão" | igual | **OK** |
| 2 | ADMIN | "Abrir painel administrativo, botão" | igual | **OK** |
| 3 | INICIAR | "INICIAR, botão" | igual | **OK** |
| 4 | Voltar (inativo na tela inicial) | "**arrow_back** Voltar, botão" | "Voltar, botão, indisponível" | **Falhou** (lê o nome do ícone e não diz que está inativo) |
| 5 | Início | "**home** Início, botão" | "Início, botão" | **Falhou** (nome do ícone) |
| 6 | Idiomas | "**language** Idiomas, botão" | "Idiomas, botão" | **Falhou** (nome do ícone) |
| 7 | Mensagem de boas-vindas (automático) | "**smart_toy** Bem-vindo ao Kiosk. O que deseja para hoje?" | sem "smart_toy" | **Parcial** (anuncia sozinho, mas com o nome do ícone) |
| 8 | Resposta com card (automático) | "smart_toy Encontrei esta opcao para voce: Tênis Branco Masculino… Tênis Masculino R$ 249,90 Branco \| 36, 37… \| 1 em estoque" | resposta + produto | **Parcial** (lê a resposta e o card; o anúncio sai junto com a voz do totem, um por cima do outro) |
| 9 | Pausar | "**pause** Pausar, botão" | "Pausar, botão" | **Falhou** (nome do ícone) |
| 10 | Mesmo botão depois de pausar (na tela está escrito "Retomar") | "**pause Pausar**, botão" | "Retomar, botão" | **Falhou** (o `aria-label` ficou fixo em "pause Pausar"; a pessoa cega não sabe que precisa retomar) |
| 11 | Card do produto | "Ver produto Tênis Branco Masculino, botão" | igual | **OK** |

Outras observações:

- A fala do cliente também é anunciada com o nome do ícone no fim ("quanto custa o tênis branco masculino **person**").
- O status do cabeçalho ("OUVINDO", "PAUSADO", "ERRO MIC") não é anunciado: está fora da região `aria-live`.
- A página declara `lang="pt-BR"`, então o leitor usa a voz em português.

Evidências: `evidencias/T02-08-leitor-botao-tema.jpg` a `T02-18-leitor-card-produto.jpg`.

Para ter o áudio real do leitor, dá para instalar o NVDA, que tem o "Visualizador de fala": uma janela com o texto exato que ele fala, da qual dá para tirar print.

## T03: Catálogo

**Status: falhou** (preço, disponibilidade e produto inexistente OK; busca por cor + tamanho errada)

Executado na 2ª rodada, com as perguntas enviadas como texto (ver "2ª rodada"). O catálogo tinha 43 produtos.

| # | Pergunta | Resposta do totem | Esperado (banco) | Resultado |
|---|---|---|---|---|
| 1 | "Vocês têm calça preta no tamanho M?" | "Nao encontrei calca preta tamanho m…", depois mostra Calça Preta Feminina, Calça Preta Masculina e Calça Bege Masculina | As duas calças pretas têm M e estoque 1 | **Falhou** (falso negativo, e oferece calça bege) |
| 2 | "E calça preta feminina no tamanho M, tem?" (sessão nova) | "Nao encontrei calca preta tamanho m…", com a Calça Preta Feminina como 1º card | Calça Preta Feminina, M, estoque 1 | **Falhou** (falso negativo) |
| 3 | "Tem tênis preto masculino tamanho 40?" (2 sessões) | 1ª: "Não temos tênis preto masculino tamanho 40" e oferece o branco. 2ª: "Nao encontrei…", com o Tênis Preto como 1º card | Tênis Preto Masculino (id 38), 36–42, estoque 1 | **Falhou** (falso negativo) |
| 4 | "Quanto custa o tênis branco masculino e ele está disponível?" | "custa R$ 249,90 e está disponível em estoque"; card com R$ 249,90 e "1 em estoque" | 249,90, estoque 1 | **OK** (resposta e card iguais ao banco) |
| 5 | "Vocês vendem biquíni rosa?" (sessão nova) | "Não temos biquíni rosa no nosso catálogo no momento…", sem cards | Não existe | **OK**, com ressalva: oferece "biquínis em outras cores", que também não existem |
| 6 | "Vocês vendem biquíni rosa?" (logo depois de perguntar por calça) | "Nao encontrei **calca** vendem biquini rosa…" e mostra 3 calças | Não existe | **Falhou** (herdou "calça" da pergunta anterior) |
| 7 | "Quero o boné azul." (feito no T04) | "Nao encontrei bone azul." | Boné Azul (id 5), Acessórios, estoque 1 | **Falhou** (falso negativo) |

Outras observações:

- **Nos casos de falso negativo, o produto certo aparece no card**, quase sempre como primeira sugestão, mas o texto (e a fala) diz que ele não existe. Para quem só ouve, a resposta é "não temos".
- As respostas desse caminho vêm **sem acentos** ("Nao encontrei calca", "opcoes", "voce"), e a palavra "tamanho" e o valor (ex.: "m") aparecem soltos no texto. As respostas geradas pela IA (perguntas 4 e 5) vêm acentuadas.
- Os cards encurtam o nome e escondem a cor: "Calça Feminina" no lugar de "Calça Preta Feminina", "Tênis Masculino" no lugar de "Tênis Branco Masculino". A cor só aparece na linha de baixo.
- Dados do catálogo: alguns produtos estão sem cor (Calça Flare, Camisa Estampa Carro, Cinto, Óculos), e a Camisa Corinthians/Santos tem tamanhos com espaço sobrando ("EGG, M , P").
- Tempo de resposta do pipeline: 0,7 a 1,7 s por pergunta, sem contar transcrição e fala.
- A mensagem "Nao encontrei {tipo} {atributos}" é montada em `backend/services/pipeline_service.py:539`. Pela leitura do código, a conferência de atributos (`faltando`, linhas 498–502) usa o último produto adicionado à lista de sugestões, e não o mais parecido. Isso explica o aviso mesmo quando o 1º card atende. Não foi corrigido, conforme pedido.

Evidências: `evidencias/T03-02…` a `T03-08…` e `evidencias/T03-T04-log-consultas.txt`.

## T04: Rotas

**Status: parcial** (o trajeto completo funciona quando os produtos já foram mostrados antes; pedido numa frase só, os produtos somem)

| Tentativa | Pedido | Resultado |
|---|---|---|
| A (sessão nova) | "Quero pegar o tênis branco masculino e o boné azul, depois ir ao provador e por último ao caixa. Me mostra o caminho?" | **Falhou.** Responde "primeiro o provador e, se gostar, o caixa": só 2 etapas, os produtos sumiram. Insistir ("pode incluir os dois no trajeto antes do provador?") dá a mesma resposta. |
| B (sessão nova) | Pedir antes "Quero o tênis branco masculino." e "Quero a camisa polo preta masculina." e depois "Vou levar o tênis branco e a camisa polo preta. Agora me mostra o caminho até eles, depois o provador e o caixa." | **OK.** "Montei o seu trajeto no mapa: primeiro Tênis Branco Masculino e Camisa Polo Preta Masculina, depois o provador e, se gostar, o caixa." |

Conferência do mapa da tentativa B (`evidencias/T04-03-mapa-completo-4-etapas.jpg`):

- **Sequência:** Etapa 1, Sessão 3 (Calçados, Tênis Branco Masculino) → Etapa 2, Sessão 5 (Camisas, Camisa Polo Preta Masculina) → Etapa 3, Provadores → Etapa 4, Caixas. Bate com a lista "Seu trajeto – 4 etapas" e com os números 1–4 no mapa.
- **Continuidade:** a linha amarela sai do "VOCÊ" na entrada e passa por Calçados, pelo corredor central até Camisas, pela parte de cima até Provadores e pela lateral direita até Caixas. Não tem quebra, e o trajeto não volta pela entrada.
- A seção de cada produto fica destacada em amarelo no mapa.

Observações:

- O boné azul era o produto planejado para a 2ª seção (Acessórios), mas a busca por ele falhou (ver T03, item 7). Por isso a tentativa B usou a camisa polo preta (Camisas).
- Os produtos mostrados por voz não entram na "Lista de Interesse" (a lista ficou vazia o teste todo). O trajeto com produtos depende de o cliente repetir os nomes na frase do caminho.

Evidências: `evidencias/T04-01-frase-unica-produtos-descartados.jpg`, `T04-02-trajeto-4-etapas-lista.jpg`, `T04-03-mapa-completo-4-etapas.jpg`, `T04-04-mapa-detalhe-etapas.png` e `T03-T04-log-consultas.txt`.

## T05: Início pelo touch do monitor

**Status: não testado** (precisa do monitor touch do totem)

O atendimento começa pelo toque no monitor, e não pelo DualSense. O teste fica assim:

1. Tocar em INICIAR e ver se o atendimento começa (status "FALANDO", com a voz de boas-vindas).
2. Tocar duas vezes rápido em INICIAR e ver se aparece só **uma** mensagem de boas-vindas e se a voz toca só **uma** vez.
3. Manter o dedo pressionado em INICIAR por 2 s e conferir o mesmo.

Evidência: um print do chat depois de cada toque, mostrando quantas mensagens de boas-vindas apareceram.

Pela leitura do código, o risco de sessão dupla é baixo. O primeiro toque já leva para a tela do chat (`navigateTo('screen2')`), então o INICIAR some antes do segundo toque, e a página bloqueia gestos de zoom e seleção no toque (`touch-action: none`). O teste com teclado (Enter no INICIAR) e com clique abriu uma sessão só, mas isso não substitui o toque físico.

Observação: o código também aceita L3/R3 de um controle. Esse caminho foi simulado no navegador e não abriu sessões duplicadas (`evidencias/T05-01-log-simulacao-controle.txt`), mas não faz parte do totem.

---

## Retorno

- **T01 (Voz):** falhou (fala normal, pausada, áudio da resposta, pausa e própria voz OK; Retomar não volta a ouvir; silêncio vira frase inventada; permissão negada sem aviso)
- **T02 (Acessibilidade):** parcial (teclado OK; foco discreto; contraste falha no modo claro; INICIAR cortado no zoom de 200%; leitor de tela lê nomes de ícone e "Pausar" no botão Retomar)
- **T03 (Catálogo):** falhou no site publicado (preço, disponibilidade e inexistente OK; cor + tamanho e "boné azul" dão "não encontrei" para produtos que existem). A busca por cor + tamanho já foi corrigida no backend, mas a correção ainda não foi publicada no Render.
- **T04 (Rotas):** parcial (trajeto de 4 etapas certo e contínuo quando os produtos já foram mostrados; pedido numa frase só, os produtos somem)
- **T05 (Touch):** não testado (precisa do monitor touch)

**Navegador:** Google Chrome 159.0.8154.112 (64 bits)
**Sistema operacional:** Windows 11 Home Single Language 10.0.26300
**Microfone:** nenhum conectado. A voz foi gerada com "Microsoft Maria" (pt-BR, Windows) e tocada no lugar do microfone.

## Evidências por teste

| Teste | Arquivo |
|---|---|
| Geral | `evidencias/T00-01-tela-inicial.jpg` |
| T01 | `evidencias/T01-01-sessao-sem-microfone-erro-mic.jpg` |
| T01 | `evidencias/T01-02-silencio-vira-frase-inventada.jpg` |
| T01 | `evidencias/T01-03-fala-normal-transcrita.jpg` |
| T01 | `evidencias/T01-04-fala-pausada-transcrita.jpg` |
| T01 | `evidencias/T01-05-propria-voz-ruido-durante-fala-do-totem.jpg` |
| T01 | `evidencias/T01-06-pausado-fala-ignorada.jpg` |
| T01 | `evidencias/T01-07-retomar-mostra-ouvindo-mas-nao-grava.jpg` |
| T01 | `evidencias/T01-08-permissao-negada-erro-mic.jpg` |
| T01 | `evidencias/T01-log-eventos.txt` |
| T02 | `evidencias/T02-01-foco-teclado-botao-tema.jpg` |
| T02 | `evidencias/T02-02-foco-teclado-botao-iniciar.jpg` |
| T02 | `evidencias/T02-03-foco-teclado-botao-voltar-inativo.jpg` |
| T02 | `evidencias/T02-04-modo-claro-contraste.jpg` |
| T02 | `evidencias/T02-05-modo-claro-logo-kiosk-detalhe.png` |
| T02 | `evidencias/T02-06-zoom-200-tela-inicial-iniciar-cortado.jpg` |
| T02 | `evidencias/T02-07-zoom-200-tela-chat.jpg` |
| T02 | `evidencias/T02-08-leitor-botao-tema.jpg` |
| T02 | `evidencias/T02-09-leitor-botao-admin.jpg` |
| T02 | `evidencias/T02-10-leitor-botao-iniciar.jpg` |
| T02 | `evidencias/T02-11-leitor-botao-voltar-arrow_back.jpg` |
| T02 | `evidencias/T02-12-leitor-botao-inicio-home.jpg` |
| T02 | `evidencias/T02-13-leitor-botao-idiomas-language.jpg` |
| T02 | `evidencias/T02-14-leitor-anuncio-boas-vindas-smart_toy.jpg` |
| T02 | `evidencias/T02-15-leitor-anuncio-resposta-com-card.jpg` |
| T02 | `evidencias/T02-16-leitor-botao-pausar.jpg` |
| T02 | `evidencias/T02-17-leitor-botao-retomar-anuncia-pausar.jpg` |
| T02 | `evidencias/T02-18-leitor-card-produto.jpg` |
| T03 / T04 | `evidencias/T03-T04-01-backend-verificacao-cloudflare.jpg` (1ª rodada) |
| T03 / T04 | `evidencias/T03-T04-log-consultas.txt` (todas as perguntas e respostas) |
| T03 | `evidencias/T03-02-cor-tamanho-calca-preta-M-falso-negativo.jpg` |
| T03 | `evidencias/T03-03-cor-tamanho-calca-preta-feminina-M-falso-negativo.jpg` |
| T03 | `evidencias/T03-04-cor-tamanho-tenis-preto-40-falso-negativo.jpg` |
| T03 | `evidencias/T03-05-preco-disponibilidade-tenis-branco-ok.jpg` |
| T03 | `evidencias/T03-06-inexistente-biquini-sessao-nova-ok.jpg` |
| T03 | `evidencias/T03-07-inexistente-biquini-apos-calca-resposta-errada.jpg` |
| T03 | `evidencias/T03-08-bone-azul-existente-nao-encontrado.jpg` |
| T04 | `evidencias/T04-01-frase-unica-produtos-descartados.jpg` |
| T04 | `evidencias/T04-02-trajeto-4-etapas-lista.jpg` |
| T04 | `evidencias/T04-03-mapa-completo-4-etapas.jpg` |
| T04 | `evidencias/T04-04-mapa-detalhe-etapas.png` |
| T05 | `evidencias/T05-01-log-simulacao-controle.txt` (controle; fora do escopo do totem) |

## Para fechar os itens pendentes

1. ~~Reativar o backend no Render~~ (feito; 2ª rodada OK).
2. Publicar no Render a correção da busca por cor + tamanho e repetir as perguntas 1 a 3 do T03.
3. No totem, com o monitor touch: fazer o T05 (toque simples, toque duplo e toque segurado em INICIAR) e tirar print do chat.
4. Opcional: repetir 2 ou 3 falas do T01 com uma pessoa no microfone do totem, para confirmar a transcrição com voz real e ruído de ambiente.

Código alterado durante os testes: só a correção da busca por cor + tamanho, em `backend/services/pipeline_service.py`, com testes em `backend/tests/test_pipeline_service.py`. Os bugs do T01 (Retomar e silêncio), do T02 e do T04 foram só registrados.
