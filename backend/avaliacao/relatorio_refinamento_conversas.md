# Refinamento da IA por avaliação de conversas (30/11/2026)

## Método
A bateria anterior (`avaliar_intencoes.py`) testava frases soltas no classificador. Esta avaliação simula **clientes completos**: 20 roteiros, 38 turnos, cada roteiro em uma sessão própria (`X-Session-Id`). Os roteiros estão em `roteiros_conversa.json` e são executados por `avaliar_conversas.py`, contra o back-end publicado (`--url`) ou contra o código local (`--local`).

Cada turno confere a ação devolvida (mostrar produtos, mapa, rotas, atendente, encerrar), os produtos exibidos e palavras esperadas na resposta. Além disso, todo turno passa por verificações gerais: não revelar corredor ou prateleira, não inventar preço (todo valor em R$ precisa existir no catálogo), não usar markdown ou emoji (a resposta é lida em voz alta) e ter no máximo 60 palavras.

Os roteiros cobrem: busca simples, busca com cor e gênero, produto e categoria inexistentes, perguntas de tamanho, preço e comparação, herança de contexto ("e em cinza?"), troca de produto no meio da frase, escolha por ordinal e por cor, caixa, atendente, despedida, assuntos fora do escopo, pagamento, erros de transcrição, ocasião, inglês, pedido vago e dois produtos na mesma frase.

## Resultados

| Rodada | Turnos sem falha | Roteiros sem falha |
|---|---|---|
| Antes (back-end no Render) | 33/38 (86,8 %) | 15/20 |
| Depois (código ajustado, local) | **38/38 (100 %)** | **20/20** |

Transcrições completas: `resultados/conversas_render_baseline_20261130_134136.md` e `resultados/conversas_local_final_20261130_140546.md`.

Ressalva: a rodada "antes" usou 2,5 s entre turnos e chegou a esbarrar no limite de tokens por minuto da Groq, e a rodada "depois" usou 12 s. Por isso a comparação não é exatamente igual. Ainda assim, cinco das seis falhas encontradas são erros de regra do pipeline e acontecem de qualquer jeito, com ou sem a IA.

## Falhas encontradas e correções

| Roteiro | Falha | Causa | Correção |
|---|---|---|---|
| R09 | "gostei da saia, **mas** vocês têm boné?" → "Não encontrei boné" | O detector de gênero lia a conjunção "mas" como masculino e filtrava só produtos masculinos | Gênero detectado por palavra inteira, sem "mas" |
| R10 | "quero pagar" depois de escolher → texto genérico sobre formas de pagamento | A frase caía na regra de dúvida sobre pagamento | Com produtos escolhidos, "quero pagar" ou "finalizar compra" abre a rota até o caixa |
| R15 | "teins branco" (erro de transcrição) → calças | "teins" não era reconhecido e o tipo anterior era herdado | Correção por semelhança só em nomes de peças, com 5+ letras e alta semelhança ("teins" → "tênis", "cauça" → "calça"), sem afetar palavras como "sair" |
| R17 | "white shirt" → camisa e boné; "I couldn't find camisa in branco" | Termos em inglês não eram traduzidos, e "branco" não batia com produtos "Branca" | Sinônimos inglês→catálogo e concordância de cor (branco/branca) |
| R18 | "o que vocês têm aí?" → **"não temos produtos cadastrados"** | A frase ia para conversa casual e a IA não tinha informação do catálogo | A pergunta aberta passa a mostrar o catálogo, e o contexto casual informa os tipos de produto da loja |
| R19 | "calça jeans feminina" → Calça Flare | A descrição da Flare cita "jeans" e o empate era desfeito pela ordem alfabética | Atributo que aparece no nome ou na cor pesa mais que atributo só na descrição |
| R08 | "e em cinza?" → resposta falada certa, mas sem o card do produto | A IA classificava a frase curta como conversa casual | Frase curta com cor, com uma peça ativa na conversa, vira busca dessa peça na cor citada |

## Limite da Groq (plano gratuito)
Os cabeçalhos da API mostram **1.000 requisições por dia e 8.000 tokens por minuto** para o `openai/gpt-oss-120b`. Um turno que usa o classificador e a geração gasta de 2 a 3 mil tokens, então perguntas seguidas em menos de um minuto podem receber erro 429, e o totem cai nas respostas por regras. Agora, quando a Groq pede uma espera curta (até 6 s, configurável por `GROQ_ESPERA_MAXIMA_429`), o back-end espera e tenta mais uma vez antes de usar o fallback.

## Testes automatizados
`tests/test_refinamento_conversas.py` cobre cada correção (8 testes). A suíte completa tem 73 testes, todos passando.
