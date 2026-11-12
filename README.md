# Totem de Autoatendimento Acessível com IA Conversacional

**Projeto de Conclusão de Curso — Engenharia da Computação | Universidade Santa Cecília (UNISANTA) | 2026**

Protótipo acadêmico de autoatendimento com interação por voz, interpretação de linguagem natural e orientação por mapa 2D.

**Apresentado no 18º Congresso Brasileiro de Iniciação Científica (COBRIC), em 2026.**

## Visão geral

O projeto desenvolve uma solução de autoatendimento para ambientes comerciais, com atenção especial a pessoas com deficiência visual.

A proposta é permitir que usuários consultem produtos e recebam orientações sobre sua localização por meio de uma experiência acessível, combinando respostas visuais e sonoras.

O protótipo integra uma aplicação web, uma API em Python, um catálogo de produtos e serviços de inteligência artificial para transformar solicitações em respostas úteis.

## Funcionalidades do protótipo

- **Consultas por voz e texto:** interação para pesquisa e localização de produtos.
- **Reconhecimento de fala:** transcrição de áudio para processamento das consultas.
- **Interpretação de intenções:** combinação de regras e modelos de linguagem.
- **Consulta ao catálogo:** acesso às informações dos produtos por banco de dados.
- **Orientação espacial:** localização e representação de rotas em uma planta 2D.
- **Resposta acessível:** informações visuais e síntese de voz.
- **Recursos de idioma:** seleção de idioma na interface.

## Tecnologias utilizadas

| Camada | Tecnologias |
|---|---|
| Interface | HTML, CSS e JavaScript |
| Backend | Python e FastAPI |
| Banco de dados | SQLite |
| Reconhecimento de fala | Whisper via Groq |
| Síntese de voz | Edge TTS |
| Processamento de linguagem natural | Regras de interpretação e LLMs |
| Versionamento | Git e GitHub |

## Arquitetura e funcionamento

1. O usuário realiza uma consulta por texto ou voz.
2. Quando necessário, o áudio é convertido em texto.
3. A aplicação interpreta a solicitação por regras ou por um modelo de linguagem.
4. O backend consulta os dados relevantes.
5. A interface apresenta a resposta, incluindo a localização do produto em uma planta 2D quando aplicável.
6. O sistema pode reproduzir a orientação por síntese de voz.

### API do protótipo

As rotas da versão acadêmica incluem:

| Rota | Finalidade |
|---|---|
| `/query-audio` | Processamento de consultas por áudio |
| `/produto` | Consulta de produtos |
| `/mapa` | Informações para orientação espacial |
| `/idiomas` | Recursos de seleção de idioma |

Os contratos exatos das rotas dependem da versão do backend utilizada.

## Testes e validação

O desenvolvimento incluiu testes de interpretação de consultas, integração entre componentes e análise de tempo de resposta.

Em uma bateria documentada de 60 interpretações, foram registradas 41 passagens pelo fluxo de IA e 19 pelo fluxo de regras, sem fallback nessa amostra.

Esses resultados se referem aos testes acadêmicos realizados e não representam garantia de desempenho em todos os contextos.

O projeto também foi apresentado no 18º COBRIC (2026), como parte da divulgação acadêmica do Trabalho de Conclusão de Curso.

## Estado atual

**Protótipo acadêmico funcional, apresentado e em evolução.**

O sistema foi desenvolvido como prova de conceito de uma experiência acessível de autoatendimento. Não se trata de um serviço comercial implantado em produção.

A documentação, as decisões técnicas e os materiais acadêmicos fazem parte da evolução do projeto.

Entre os possíveis aprimoramentos estão a ampliação do catálogo, o refinamento dos recursos de acessibilidade e novos cenários de teste.

## Estrutura e documentação

Os materiais são organizados em áreas de código, documentação e recursos acadêmicos. Consulte as pastas `src/` e `docs/` disponíveis no repositório.

As instruções de execução e configuração devem ser conferidas na versão de código utilizada.

## Integrantes

- Davi Xavier de Lima
- Kauã Santos Silva
- Rafael Luiz Forssell Ferrara Fomin

**Orientador:** Prof. Sérgio Schina de Andrade.

O desenvolvimento foi realizado em equipe. As funcionalidades descritas representam o trabalho coletivo dos integrantes.

## Finalidade acadêmica

Este repositório documenta um Trabalho de Conclusão de Curso que combina engenharia de software, inteligência artificial conversacional e acessibilidade.
