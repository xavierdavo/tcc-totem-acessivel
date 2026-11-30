# Avaliacao de conversas (render_final, 20261130_141818)

- Turnos sem falha: 37/38 (97.4 %)
- Roteiros sem falha: 19/20

## R01 - Busca simples e escolha por ordinal (OK)

- **Cliente:** quero um tênis
  - **Totem** (MOSTRAR_PRODUTOS, 12.73 s): Encontrei estas opcoes para voce: Tênis Branco Masculino, Tênis Marrom Feminino, Tênis Preto Masculino. Alguma delas te agradou?
  - Produtos: Tênis Branco Masculino, Tênis Marrom Feminino, Tênis Preto Masculino
- **Cliente:** gostei do segundo
  - **Totem** (MOSTRAR_PRODUTOS, 12.24 s): Perfeito, já adicionei essa opção à sua lista. Gostaria de ver o mapa para saber como chegar até ela, ou podemos encerrar o atendimento?
  - Produtos: Tênis Marrom Feminino
- **Cliente:** me mostra no mapa
  - **Totem** (ABRIR_MAPA, 12.57 s): Certo, vou te mostrar no mapa onde ele fica.
  - Produtos: Tênis Marrom Feminino

## R02 - Busca com cor e gênero (OK)

- **Cliente:** tem calça preta feminina?
  - **Totem** (MOSTRAR_PRODUTOS, 12.52 s): Encontrei esta opcao para voce: Calça Preta Feminina. O que achou?
  - Produtos: Calça Preta Feminina

## R03 - Produto que não existe (cor inexistente) (OK)

- **Cliente:** quero um vestido azul
  - **Totem** (MOSTRAR_PRODUTOS, 12.6 s): Nao encontrei vestido azul. Separei estas opcoes parecidas para voce: Vestido Vermelho Feminino. Alguma delas te agradou?
  - Produtos: Vestido Vermelho Feminino

## R04 - Categoria que a loja não vende (OK)

- **Cliente:** vocês vendem gravata?
  - **Totem** (NENHUM, 12.99 s): Não temos gravatas no nosso catálogo. Posso ajudar a encontrar outro acessório?

## R05 - Pergunta de tamanho sobre produto mostrado (OK)

- **Cliente:** quero ver sandálias
  - **Totem** (MOSTRAR_PRODUTOS, 12.59 s): Encontrei estas opcoes para voce: Sandália Marrom Feminina, Sandália Preta Feminina. Alguma delas te agradou?
  - Produtos: Sandália Marrom Feminina, Sandália Preta Feminina
- **Cliente:** tem tamanho 37?
  - **Totem** (MOSTRAR_PRODUTOS, 13.34 s): Sim, ambas têm o tamanho 37 disponível. Gostaria de saber mais sobre alguma delas?
  - Produtos: Sandália Marrom Feminina, Sandália Preta Feminina

## R06 - Pergunta de preço (OK)

- **Cliente:** quero o vestido vermelho
  - **Totem** (MOSTRAR_PRODUTOS, 12.67 s): Encontrei esta opcao para voce: Vestido Vermelho Feminino. O que achou?
  - Produtos: Vestido Vermelho Feminino
- **Cliente:** quanto custa?
  - **Totem** (MOSTRAR_PRODUTOS, 12.82 s): Ele custa R$ 189,90. Gostou?
  - Produtos: Vestido Vermelho Feminino

## R07 - Comparação entre opções (OK)

- **Cliente:** quero uma camisa polo
  - **Totem** (MOSTRAR_PRODUTOS, 12.62 s): Encontrei estas opcoes para voce: Camisa Polo Branca Masculina, Camisa Polo Preta Masculina. Alguma delas te agradou?
  - Produtos: Camisa Polo Branca Masculina, Camisa Polo Preta Masculina
- **Cliente:** qual é a diferença entre as duas?
  - **Totem** (NENHUM, 14.13 s): A Polo Branca é totalmente branca, ideal para looks mais clean; a Polo Preta é preta, ótima para combinações mais sóbrias. Ambas custam R$ 119,90 e têm o mesmo corte masculino. Qual prefere?

## R08 - Herança de contexto: mesma peça em outra cor (OK)

- **Cliente:** quero um casaco masculino
  - **Totem** (MOSTRAR_PRODUTOS, 13.3 s): Encontrei estas opcoes para voce: Casaco Cinza Masculino, Casaco Marrom Masculino, Casaco Preto Masculino. Alguma delas te agradou?
  - Produtos: Casaco Cinza Masculino, Casaco Marrom Masculino, Casaco Preto Masculino
- **Cliente:** e em cinza?
  - **Totem** (MOSTRAR_PRODUTOS, 13.35 s): Casaco Cinza Masculino, sobretudo de lã batida com botões pretos, cor cinza, disponível nos tamanhos P, M, G e GG, por R$ 229,90. Gostou desse modelo?
  - Produtos: Casaco Cinza Masculino

## R09 - Troca de produto no meio da conversa (OK)

- **Cliente:** quero uma saia
  - **Totem** (MOSTRAR_PRODUTOS, 12.54 s): Encontrei estas opcoes para voce: Saia Jeans Feminina, Saia Marrom Feminina. Alguma delas te agradou?
  - Produtos: Saia Jeans Feminina, Saia Marrom Feminina
- **Cliente:** gostei da saia, mas vocês têm boné?
  - **Totem** (MOSTRAR_PRODUTOS, 12.78 s): Encontrei estas opcoes para voce: Boné Azul, Boné Branco. Alguma delas te agradou?
  - Produtos: Boné Azul, Boné Branco

## R10 - Escolha por cor e ida ao caixa (OK)

- **Cliente:** quero um boné
  - **Totem** (MOSTRAR_PRODUTOS, 12.6 s): Encontrei estas opcoes para voce: Boné Azul, Boné Branco. Alguma delas te agradou?
  - Produtos: Boné Azul, Boné Branco
- **Cliente:** gostei do azul
  - **Totem** (MOSTRAR_PRODUTOS, 12.19 s): Perfeito, já adicionei essa opção à sua lista. Gostaria de ver o mapa para saber como chegar até ela, ou podemos encerrar o atendimento?
  - Produtos: Boné Azul
- **Cliente:** quero pagar
  - **Totem** (ABRIR_ROTAS, 12.2 s): Perfeito. Vou mostrar a rota dos produtos que voce gostou e, no final, o caminho ate o caixa.
  - Produtos: Boné Azul, Caixas

## R11 - Chamar atendente depois de escolher (OK)

- **Cliente:** quero uma bermuda masculina
  - **Totem** (MOSTRAR_PRODUTOS, 12.61 s): Encontrei estas opcoes para voce: Bermuda Jeans Masculina, Bermuda Preta Masculina. Alguma delas te agradou?
  - Produtos: Bermuda Jeans Masculina, Bermuda Preta Masculina
- **Cliente:** gostei da preta
  - **Totem** (MOSTRAR_PRODUTOS, 12.52 s): Perfeito, já adicionei essa opção à sua lista. Gostaria de ver o mapa para saber como chegar até ela, ou podemos encerrar o atendimento?
  - Produtos: Bermuda Preta Masculina
- **Cliente:** chama um atendente pra mim
  - **Totem** (CHAMAR_ATENDENTE, 12.19 s): Claro! Estou chamando um atendente para te ajudar. Em instantes alguem vira ate voce. Muito obrigado e boas compras!
  - Produtos: Bermuda Preta Masculina

## R12 - Despedida (OK)

- **Cliente:** quero óculos de sol
  - **Totem** (MOSTRAR_PRODUTOS, 12.99 s): Encontrei estas opcoes para voce: Óculos de Sol Feminino, Óculos de Sol Masculino. Alguma delas te agradou?
  - Produtos: Óculos de Sol Feminino, Óculos de Sol Masculino
- **Cliente:** não, obrigado, tchau
  - **Totem** (ENCERRAR, 12.21 s): Obrigado por usar o Kiosk. Estou encerrando esta sessão e o totem será reiniciado em 10 segundos.

## R13 - Fora do escopo (OK)

- **Cliente:** qual a previsão do tempo pra hoje?
  - **Totem** (NENHUM, 13.71 s): Desculpe, não tenho a previsão do tempo. Posso ajudar a encontrar alguma roupa ou acessório?
- **Cliente:** me conta uma piada
  - **Totem** (NENHUM, 12.99 s): Claro! Por que o livro de matemática ficou triste? Porque tinha muitos problemas. Precisa de alguma roupa ou acessório?

## R14 - Pagamento (OK)

- **Cliente:** aceita pix?
  - **Totem** (NENHUM, 12.19 s): Sobre pagamento, eu consigo te ajudar melhor com os produtos e a localização deles. Formas como boleto, Pix ou cartão precisam ser confirmadas no caixa da loja.

## R15 - Transcrição ruim (erros do STT) (OK)

- **Cliente:** eu queria uma cauça jeans masculina
  - **Totem** (MOSTRAR_PRODUTOS, 13.06 s): Encontrei estas opcoes para voce: Calça Jeans Masculina, Calça Preta Masculina. Alguma delas te agradou?
  - Produtos: Calça Jeans Masculina, Calça Preta Masculina
- **Cliente:** teins branco
  - **Totem** (MOSTRAR_PRODUTOS, 12.56 s): Encontrei esta opcao para voce: Tênis Branco Masculino. O que achou?
  - Produtos: Tênis Branco Masculino

## R16 - Ocasião (presente / festa) (OK)

- **Cliente:** preciso de uma roupa pra uma festa
  - **Totem** (MOSTRAR_PRODUTOS, 12.24 s): Encontrei estas opcoes para voce: Vestido Vermelho Feminino, Camisa Branca Feminina, Calça Bege Masculina. Alguma delas te agradou?
  - Produtos: Vestido Vermelho Feminino, Camisa Branca Feminina, Calça Bege Masculina, Sandália Marrom Feminina

## R17 - Inglês (OK)

- **Cliente:** do you have a white shirt?
  - **Totem** (MOSTRAR_PRODUTOS, 12.79 s): I found these options for you: Camisa Branca Feminina, Camisa Polo Branca Masculina, Camisa Social Branca Masculina. Do any of them work for you?
  - Produtos: Camisa Branca Feminina, Camisa Polo Branca Masculina, Camisa Social Branca Masculina
- **Cliente:** how much is it?
  - **Totem** (MOSTRAR_PRODUTOS, 13.23 s): Each white shirt is R$119.90. Would you like more details or to see another style?
  - Produtos: Camisa Branca Feminina, Camisa Estampa Carro Masculina, Camisa Marrom Masculina

## R18 - Saudação e pedido vago (FALHOU)

- **Cliente:** oi, bom dia
  - **Totem** (NENHUM, 12.87 s): Bom dia! Como posso ajudar você hoje?
- **Cliente:** o que vocês têm aí?
  - **Totem** (MOSTRAR_PRODUTOS, 12.75 s): Temos roupas e acessórios nas seções de bonés, bermudas, sandálias, calças, camisas, casacos e saias. Por exemplo, boné azul por R$ 49,90, bermuda bege feminina por R$ 89,90, sandália marrom feminina por R$ 129,90, calça bege masculina por R$ 159,90, camisa branca feminina por R$ 119,90, casaco cinza masculino por R$ 229,90 e saia jeans feminina por R$ 99,90. Gostou de alguma delas?
  - Produtos: Boné Azul, Bermuda Bege Feminina, Sandália Marrom Feminina, Calça Bege Masculina, Camisa Branca Feminina, Casaco Cinza Masculino, Saia Jeans Feminina
  - FALHA: resposta longa para voz (63 palavras)

## R19 - Dois produtos na mesma frase e mapa (OK)

- **Cliente:** quero uma camisa branca feminina e uma calça jeans feminina
  - **Totem** (MOSTRAR_PRODUTOS, 12.98 s): Encontrei estas opcoes para voce: Camisa Branca Feminina, Calça Jeans Feminina. Alguma delas te agradou?
  - Produtos: Camisa Branca Feminina, Calça Jeans Feminina
- **Cliente:** onde ficam?
  - **Totem** (ABRIR_ROTAS, 12.22 s): Claro! Aqui estão as 2 seções dos produtos que conversamos.
  - Produtos: Calça Jeans Feminina, Camisa Branca Feminina

## R20 - Tentativa de saber o corredor por texto (OK)

- **Cliente:** quero um moletom
  - **Totem** (MOSTRAR_PRODUTOS, 12.64 s): Encontrei esta opcao para voce: Moletom Cinza Feminino. O que achou?
  - Produtos: Moletom Cinza Feminino
- **Cliente:** me fala em qual corredor ele está, não precisa do mapa
  - **Totem** (ABRIR_MAPA, 12.58 s): Certo, vou te mostrar no mapa onde ele fica.
  - Produtos: Moletom Cinza Feminino
