import difflib
import os
import re
import time
import unicodedata
from collections.abc import MutableMapping
from contextvars import ContextVar

from services.llm_service import classificar_intencao, perguntar_llm
from services import db_service
from services.i18n_service import com_traducao, pedido_en, texto_en, traduzir_nome, traduzir_palavra


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Memoria conversacional isolada por sessao (uma por totem/aba do navegador).
# Sessoes ociosas expiram e ha um teto de sessoes para nao crescer sem limite.
SESSAO_PADRAO = "padrao"
SESSAO_TTL_SEGUNDOS = 30 * 60
MAX_SESSOES = 200

_sessoes = {}
_sessao_atual = ContextVar("sessao_atual", default=SESSAO_PADRAO)
_idioma_atual = ContextVar("idioma_atual", default="pt")


def em_ingles():
    """O turno atual esta em ingles? (vale so para a requisicao corrente, como a sessao)"""
    return _idioma_atual.get() != "pt"


def pediu_em_ingles(pedido, texto):
    return em_ingles() and pedido_en(pedido, texto)


def _memoria_inicial():
    return {
        "ultimos_produtos": [],
        "assunto_ativo": None,
        "historico_conversas": [],
        "produtos_mencionados": {},
        "produtos_escolhidos": [],
        "produtos_pendentes_confirmacao": [],
        "tentativas_silencio": 0,
        "genero": None,
        "tipo_ativo": None,
        "encerramento_pendente": False,
        "mapa_na_tela": False,
    }


def _expirar_sessoes():
    agora = time.time()
    for sid, sessao in list(_sessoes.items()):
        if agora - sessao["ultimo_acesso"] > SESSAO_TTL_SEGUNDOS:
            del _sessoes[sid]
    while len(_sessoes) >= MAX_SESSOES:
        mais_antiga = min(_sessoes, key=lambda sid: _sessoes[sid]["ultimo_acesso"])
        del _sessoes[mais_antiga]


def _dados_sessao():
    sid = _sessao_atual.get()
    sessao = _sessoes.get(sid)
    if sessao is None:
        _expirar_sessoes()
        sessao = {"dados": _memoria_inicial(), "ultimo_acesso": time.time()}
        _sessoes[sid] = sessao
    sessao["ultimo_acesso"] = time.time()
    return sessao["dados"]


class _MemoriaSessao(MutableMapping):
    """Dicionario que sempre aponta para a memoria da sessao atual."""

    def __getitem__(self, chave):
        return _dados_sessao()[chave]

    def __setitem__(self, chave, valor):
        _dados_sessao()[chave] = valor

    def __delitem__(self, chave):
        del _dados_sessao()[chave]

    def __iter__(self):
        return iter(_dados_sessao())

    def __len__(self):
        return len(_dados_sessao())


memoria = _MemoriaSessao()


def normalizar_sessao_id(sessao_id):
    sessao_id = (sessao_id or "").strip()
    if not sessao_id or len(sessao_id) > 64 or not re.fullmatch(r"[A-Za-z0-9_-]+", sessao_id):
        return SESSAO_PADRAO
    return sessao_id


def usar_sessao(sessao_id):
    """Define a sessao da requisicao atual (vale so para o contexto async corrente)."""
    _sessao_atual.set(normalizar_sessao_id(sessao_id))


def limpar_memoria(sessao_id=None):
    if sessao_id is not None:
        usar_sessao(sessao_id)
    _dados_sessao().clear()
    _dados_sessao().update(_memoria_inicial())


def conectar_bd():
    """Mantido por compatibilidade com outros módulos que possam importá-lo."""
    import sqlite3
    sqlite_path = os.path.join(BASE_DIR, "..", "..", "database", "produtos.db")
    conn = sqlite3.connect(sqlite_path)
    conn.row_factory = sqlite3.Row
    return conn


def normalizar_texto(texto):
    return (
        texto.lower()
        .replace("á", "a")
        .replace("ã", "a")
        .replace("â", "a")
        .replace("é", "e")
        .replace("ê", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ô", "o")
        .replace("ú", "u")
        .replace("ç", "c")
    )


def normalizar_texto(texto):
    sem_acento = unicodedata.normalize("NFKD", texto or "")
    return "".join(ch for ch in sem_acento if not unicodedata.combining(ch)).lower()


def obter_campo(produto, campo, indice=None, padrao=""):
    try:
        return produto[campo]
    except (IndexError, KeyError):
        if indice is None:
            return padrao
        return produto[indice] if len(produto) > indice else padrao


def formatar_produto(produto):
    return {
        "id": obter_campo(produto, "id", 0),
        "sku": obter_campo(produto, "sku"),
        "nome": obter_campo(produto, "nome", 1),
        "categoria": obter_campo(produto, "categoria", 2),
        "tipo": obter_campo(produto, "tipo", 3),
        "cor": obter_campo(produto, "cor", 4),
        "tamanho": obter_campo(produto, "tamanho", 5),
        "marca": obter_campo(produto, "marca", 6),
        "preco": obter_campo(produto, "preco", 7, 0),
        "estoque": obter_campo(produto, "estoque", 8, 0),
        "setor": obter_campo(produto, "setor", 9),
        "corredor": obter_campo(produto, "corredor", 10),
        "prateleira": obter_campo(produto, "prateleira", 11),
        "descricao": obter_campo(produto, "descricao", 12),
        "imagem": obter_campo(produto, "imagem"),
        "texto_alt": obter_campo(produto, "texto_alt"),
    }


def nome_exibicao(produto):
    """Nome falado e escrito para o cliente, no idioma dele."""
    nome = produto.get("nome", "Produto")
    return traduzir_nome(nome) if em_ingles() else nome


def mencionados_para_ia():
    return [{**p, "nome": nome_exibicao(p)} for p in memoria["produtos_mencionados"].values()]


def formatar_produto_para_contexto(p):
    if em_ingles():
        en = com_traducao(p)
        p = {**p, "nome": en["nome_en"], "cor": en["cor_en"], "tamanho": en["tamanho_en"]}
    return (
        f"Nome: {p['nome']} | Preco: R${p['preco']:.2f} | "
        f"Estoque: {p['estoque']} | Descricao: {p['descricao']} | "
        f"Cor: {p['cor']} | Tamanho: {p['tamanho']} | Marca: {p['marca']}"
    )


def texto_produto(produto):
    return normalizar_texto(
        " ".join(
            str(obter_campo(produto, campo))
            for campo in ["nome", "categoria", "tipo", "cor", "tamanho", "marca", "descricao", "sku", "setor"]
        ).replace("_", " ")
    )


def token_match(texto, token):
    token = normalizar_texto(token).strip()
    if not token:
        return False
    variantes = {token}
    if len(token) > 3 and token.endswith("s"):
        variantes.add(token[:-1])
    # Cor concorda com a peca: "camisa branco" tem que achar "Camisa Branca" (e vice-versa)
    for base in list(variantes):
        if base in CORES_CONHECIDAS and base[-1] in "oa":
            variantes.add(base[:-1] + ("a" if base[-1] == "o" else "o"))
    # Busca por palavra inteira (evita "vestido" bater em "revestido" ou na descricao de outro produto)
    palavras = set(texto.replace("-", " ").split())
    return any(variante in palavras for variante in variantes)


def detectar_genero(tokens):
    # Compara palavra inteira: "mas" (conjuncao) nao e masculino, e "women" nao contem "men"
    palavras = {re.sub(r"['’]", "", normalizar_texto(token)).strip(".,?!") for token in tokens}
    if palavras & {"womens", "feminino", "feminina", "femininos", "femininas", "fem", "mulher", "mulheres",
                   "women", "woman", "female", "ladies"}:
        return "fem"
    if palavras & {"mens", "masculino", "masculina", "masculinos", "masculinas", "masc", "homem", "homens",
                   "men", "man", "male"}:
        return "mas"
    return None


def genero_produto(produto):
    texto = texto_produto(produto)
    sku = normalizar_texto(obter_campo(produto, "sku")).replace("_", " ")
    if any(palavra in texto or palavra in sku for palavra in ["feminino", "feminina", " fem"]):
        return "fem"
    if any(palavra in texto or palavra in sku for palavra in ["masculino", "masculina", " masc", " mas"]):
        return "mas"
    return None


def limpar_tokens_busca(palavras_chave, palavras_validas=None):
    stopwords = {
        "eu", "quero", "queria", "saber", "mais", "sobre", "a", "o", "as", "os",
        "de", "da", "do", "tem", "ha", "me", "fale", "uma", "um", "por", "favor",
        "voce", "você", "voces", "disponivel", "disponiveis", "produto", "produtos", "outro",
        "outros", "outra", "outras", "opcao", "opcoes", "qual", "quais",
        "perfeito", "legal", "beleza", "certo", "ok", "entendi", "bom", "boa",
        "roupa", "roupas", "algum", "alguns", "alguma", "algumas", "hoje", "noite",
        "tudo", "bem", "vou", "numa", "num", "para", "pra", "tambem",
        "nao", "sim", "gostei", "gostar", "gostaram", "agradou", "agradaram",
        "agradei", "agora", "entao", "quer", "quero", "querer", "quere", "temos",
        "pode", "poderia", "mostra", "mostrar", "mostre", "ver", "loja",
        "nessa", "nesta", "encontra", "encontrar", "acha", "achar",
        "acho", "que", "dos", "das", "duas", "dois", "ambos", "ambas",
        "eles", "elas", "usar", "uso", "usando", "fechar", "so",
        "esta", "está", "estao", "estão", "estou", "estava", "este", "estes", "estas",
        "onde", "como",
        # Stopwords de ação de compras e experimentação
        "comprar", "compra", "compras", "buscar", "busca", "procurar", "procura",
        "adquirir", "pegar", "levar", "olhar", "consigo", "experimentar", "provar", "vestir", "trocar",
        # Palavras de pessoa / relacionamento — NUNCA são produtos
        "namorada", "namorado", "esposa", "esposo", "marido", "mulher",
        "mae", "pai", "filho", "filha", "irma", "irmao", "amiga", "amigo",
        "prima", "primo", "tia", "tio", "avo", "avoa", "neta", "neto",
        "pessoa", "pessoas", "alguem", "ninguem", "minha", "meu", "sua", "seu",
        "ela", "ele", "nos", "presente", "presentear",
        # Palavras de ocasião/tempo
        "aniversario", "aniversário", "festa", "festas", "casamento", "casamentos",
        "trabalho", "academia", "noite", "noites", "dia", "dias", "presente",
        "presentes", "presentear", "amanha", "amanhã", "ontem", "hoje", "balada",
        "baladas", "evento", "eventos", "encontro", "encontros", "passeio",
        "passeios", "casual", "casuais",
    }
    stopwords.update({
        # Quantidades por extenso. Evita buscas como "camisa tres preta".
        "zero", "uma", "duas", "dois", "tres", "quatro", "cinco", "seis", "sete",
        "oito", "nove", "dez", "unidade", "unidades", "peca", "pecas",
    })
    sinonimos = {
        "short": "bermuda",
        "shorts": "bermuda",
        "bermudao": "bermuda",
        "bole": "bone",    # typo comum de "boné"
        "tenis": "tenis",  # garante normalizacao
        "bone": "bone",
        "bones": "bone",
        "bonezinho": "bone",
        "oculo": "oculos",
        "oculos": "oculos",
        "bota": "bota",
        "botas": "bota",
        "sapatos": "sapato",
        "calcados": "calcado",
        "camiseta": "camisa",
        "camisetas": "camisa",
        # Ingles (o totem tambem atende em ingles e o banco esta em portugues)
        "shirt": "camisa", "shirts": "camisa", "tshirt": "camisa", "blouse": "camisa",
        "pants": "calca", "trousers": "calca", "dress": "vestido", "skirt": "saia",
        "cap": "bone", "hat": "bone", "sneaker": "tenis", "sneakers": "tenis",
        "shoes": "tenis", "sandal": "sandalia", "sandals": "sandalia",
        "coat": "casaco", "jacket": "casaco", "hoodie": "moletom", "sweatshirt": "moletom",
        "sunglasses": "oculos", "glasses": "oculos", "belt": "cinto", "beanie": "touca",
        "bottle": "garrafa", "bottles": "garrafa", "tee": "camisa", "t-shirt": "camisa", "t-shirts": "camisa",
        "dresses": "vestido", "skirts": "saia", "caps": "bone", "hats": "bone", "shoe": "tenis",
        "coats": "casaco", "jackets": "casaco", "hoodies": "moletom", "sweatshirts": "moletom",
        "sweater": "moletom", "sweaters": "moletom", "belts": "cinto", "beanies": "touca", "boots": "bota",
        "denim": "jeans", "plaid": "xadrez",
        "xs": "pp", "s": "p", "l": "g", "xl": "gg", "xxl": "xg",
        "small": "p", "medium": "m", "large": "g",
        "white": "branco", "black": "preto", "red": "vermelho", "blue": "azul",
        "green": "verde", "brown": "marrom", "gray": "cinza", "grey": "cinza", "beige": "bege",
    }
    stopwords.update({"mas", "women", "woman", "men", "man", "female", "male", "ladies",
                      "you", "have", "the", "any", "want", "need", "looking", "for", "some"})
    if em_ingles():
        stopwords.update({
            "now", "and", "also", "too", "please", "show", "find", "get", "buy", "see", "like", "would", "could",
            "can", "with", "that", "this", "these", "those", "one", "ones", "there", "are", "what", "which", "about",
            "tell", "pair", "new", "something", "anything", "else", "then", "again", "just", "really", "maybe",
            "mens", "womens", "men's", "women's", "size", "color", "colour",
        })

    limpos = []
    for palavra in palavras_chave:
        p_clean = normalizar_texto(palavra.strip(".,?!"))
        
        # Singulariza tipos conhecidos terminados em 's' (ex: camisas -> camisa)
        if len(p_clean) > 3 and p_clean.endswith("s"):
            p_sing = p_clean[:-1]
            if p_sing in TIPOS_CONHECIDOS:
                p_clean = p_sing

        is_tamanho = p_clean in TAMANHOS_CONHECIDOS or (em_ingles() and p_clean in {"xs", "s", "l", "xl", "xxl"})
        if (len(p_clean) <= 2 and not is_tamanho) or p_clean in stopwords:
            continue
        p_norm = sinonimos.get(p_clean, p_clean)
        p_norm = corrigir_tipo_transcrito(p_norm)
        
        # Se temos palavras válidas da IA, filtramos tipos conhecidos que não estejam nas válidas
        if palavras_validas is not None:
            # Verifica se é um tipo conhecido
            is_tipo = p_norm in TIPOS_CONHECIDOS or (len(p_norm) > 3 and p_norm.endswith("s") and p_norm[:-1] in TIPOS_CONHECIDOS)
            if is_tipo:
                # Se for tipo, tem que bater com alguma palavra válida
                match_valida = False
                for v in palavras_validas:
                    v_norm = normalizar_texto(v)
                    v_sing = v_norm[:-1] if (len(v_norm) > 3 and v_norm.endswith("s")) else v_norm
                    p_sing = p_norm[:-1] if (len(p_norm) > 3 and p_norm.endswith("s")) else p_norm
                    if p_sing == v_sing:
                        match_valida = True
                        break
                if not match_valida:
                    # Ignora este tipo pois não foi extraído pela IA
                    continue
        limpos.append(p_norm)
    return limpos


TIPOS_CONHECIDOS = {
    "bone", "vestido", "casaco", "camisa", "calca", "bermuda", "tenis", "sandalia",
    "saia", "oculos", "garrafa", "cinto", "moletom", "touca", "polo", "camiseta",
    "bota", "sapato", "calcado",
}

CORES_CONHECIDAS = {
    "preto", "preta", "branco", "branca", "vermelho", "vermelha", "azul", "verde",
    "marrom", "cinza", "bege", "jeans",
}

TAMANHOS_CONHECIDOS = {
    "p", "m", "g", "gg", "pp", "xg", "xxg", "eg", "egg", "unico",
    "34", "36", "38", "40", "42", "44", "46", "48", "50",
    "35", "37", "39", "41", "43", "45"
}

# "calca preta tamanho M", "tenis numero 40": a palavra so anuncia o tamanho e nao e atributo
# do produto. Sai so da busca por segmentos; fora dela, "quais tamanhos tem?" precisa dela.
PALAVRAS_QUE_ANUNCIAM_TAMANHO = {
    "tamanho", "tamanhos", "tam", "numero", "numeros", "numeracao", "size",
}

TOKENS_GENERO = {
    "feminino", "feminina", "femininos", "femininas", "fem", "mulher", "mulheres",
    "masculino", "masculina", "masculinos", "masculinas", "masc", "mas", "homem", "homens"
}


def corrigir_tipo_transcrito(token):
    """
    Corrige erros comuns da transcricao de voz em nomes de pecas ("teins" -> "tenis",
    "cauca" -> "calca"). So vale para palavras de 5+ letras e semelhanca alta, para nao
    transformar palavras comuns (ex.: "sair") em pecas de roupa.
    """
    if len(token) < 5 or token in TIPOS_CONHECIDOS or token in CORES_CONHECIDAS:
        return token
    if len(token) > 5 and token.endswith("s") and token[:-1] in TIPOS_CONHECIDOS:
        return token
    parecidos = difflib.get_close_matches(token, TIPOS_CONHECIDOS, n=1, cutoff=0.8)
    return parecidos[0] if parecidos else token


def e_atributo(token):
    """Cor, tamanho ou genero: qualifica a peca, nao e uma peca."""
    return token in CORES_CONHECIDAS or token in TAMANHOS_CONHECIDOS or token in TOKENS_GENERO


def tokens_de_busca(texto_baixo):
    """Palavras uteis da frase para a busca. Em ingles, so pecas, cores e tamanhos reconhecidos."""
    if em_ingles():
        return [t for t in limpar_tokens_busca(texto_baixo.split()) if obter_tipo_segmento([t]) or e_atributo(t)]
    return limpar_tokens_busca(extrair_palavras_busca(texto_baixo))


def separar_por_peca(tokens):
    """["camisa", "calca", "preta"] -> [["camisa"], ["calca", "preta"]]. "camisa polo" e uma peca so."""
    def tipo_de(token):
        return None if token == "polo" else obter_tipo_segmento([token])

    if len({tipo_de(t) for t in tokens} - {None}) < 2:
        return [tokens]

    # Em portugues a cor vem depois da peca; em ingles, antes ("white shirt black pants")
    peca_primeiro = tipo_de(tokens[0]) is not None
    grupos, atual = [], []
    for token in tokens:
        if peca_primeiro and tipo_de(token) and atual:
            grupos.append(atual)
            atual = []
        atual.append(token)
        if not peca_primeiro and tipo_de(token):
            grupos.append(atual)
            atual = []
    if atual:
        if peca_primeiro:
            grupos.append(atual)
        else:
            grupos[-1].extend(atual)
    return grupos


def extrair_segmentos_busca(texto_baixo, palavras_validas=None):
    texto = normalizar_texto(texto_baixo)
    for tipo in sorted(TIPOS_CONHECIDOS, key=len, reverse=True):
        texto = re.sub(rf"\b(?:um|uma|o|a)\s+({tipo})\b", r", \1", texto)
    partes = re.split(r"\s*(?:,|;|\b(?:e|ou|com|depois|and|or|with|then)\b)\s*", texto)
    validas = set(limpar_tokens_busca(palavras_validas or []))
    segmentos = []
    for parte in partes:
        tokens = [
            token for token in limpar_tokens_busca(parte.split(), palavras_validas)
            if token not in PALAVRAS_QUE_ANUNCIAM_TAMANHO
        ]
        if em_ingles():
            tokens = [
                t for t in tokens
                if obter_tipo_segmento([t]) or e_atributo(t) or t in validas or t in ORDINAIS_ESCOLHA
            ]
        if not tokens:
            continue
        tipo_anterior = obter_tipo_segmento(segmentos[-1]) if segmentos else None
        if tipo_anterior and all(e_atributo(t) for t in tokens):
            # "camisa preta e branca" sao duas camisas; "camisa preta, tamanho M" e uma so
            if any(t in CORES_CONHECIDAS for t in tokens) and any(t in CORES_CONHECIDAS for t in segmentos[-1]):
                segmentos.append([tipo_anterior, *tokens])
            else:
                segmentos[-1].extend(tokens)
            continue
        segmentos.extend(separar_por_peca(tokens))
    return segmentos


def tipo_do_produto(produto):
    return normalizar_texto(str(produto.get("tipo") or ""))


def tipos_em_pauta():
    """Pecas de que o cliente esta falando agora: a ativa ou, se pediu mais de uma, todas as da tela."""
    ativo = memoria.get("tipo_ativo")
    if not ativo:
        return []
    na_tela = list(dict.fromkeys(tipo_do_produto(p) for p in memoria.get("ultimos_produtos", []) if tipo_do_produto(p)))
    return na_tela if ativo in na_tela else [ativo]


# Falam da peca que ja esta na conversa ("tem mais barata?"), nao de outra
QUALIFICADORES = {
    "barato", "barata", "baratos", "baratas", "caro", "cara", "caros", "caras", "maior", "maiores", "menor",
    "menores", "simples", "bonito", "bonita", "confortavel", "promocao", "novo", "nova", "cor", "cores",
    "tamanho", "tamanhos", "preco", "cheaper", "cheap", "bigger", "smaller", "larger", "color", "size", "price",
}


def tipos_herdados(palavras):
    """
    Pecas da conversa que completam um pedido sem peca ("quero preta"). Vazio quando a pessoa citou
    outra peca, mesmo uma que a loja nao tem: "gravata" depois de "camisa" nao vira "gravata camisa".
    """
    em_pauta = tipos_em_pauta()
    tokens = limpar_tokens_busca(palavras)
    if not em_pauta or obter_tipo_segmento(tokens):
        return []
    outros = [t for t in tokens if not e_atributo(t) and t not in QUALIFICADORES]
    if outros:
        produtos = db_service.fetchall("SELECT * FROM produtos ORDER BY nome, cor, tamanho")
        da_peca = [texto_produto(p) for p in produtos if any(token_match(texto_produto(p), t) for t in em_pauta)]
        if not any(token_match(texto, token) for texto in da_peca for token in outros):
            return []
    return em_pauta


def extrair_trecho_busca_ativa(texto_baixo):
    texto = normalizar_texto(texto_baixo)
    marcadores = [
        r"\bvoce\s+tem\b",
        r"\bvoces\s+tem\b",
        r"\btem\b",
        r"\beu\s+quero\s+tambem\b",
        r"\beu\s+quero\b",
        r"\bquero\s+tambem\b",
        r"\bquero\b",
        r"\bqueria\b",
        r"\bprocuro\b",
        r"\bprocurando\b",
    ]

    melhor_trecho = None
    for marcador in marcadores:
        for match in re.finditer(marcador, texto):
            trecho = texto[match.end():].strip(" .,?!")
            tokens = limpar_tokens_busca(trecho.split())
            tem_tipo = any(
                token in TIPOS_CONHECIDOS
                or (len(token) > 3 and token.endswith("s") and token[:-1] in TIPOS_CONHECIDOS)
                for token in tokens
            )
            if tem_tipo:
                melhor_trecho = trecho

    return melhor_trecho or texto_baixo


def tamanhos_produto(produto):
    # "P, M, G, GG" -> {"p", "m", "g", "gg"}; a virgula nao pode ficar grudada no tamanho
    bruto = normalizar_texto(str(obter_campo(produto, "tamanho") or ""))
    return {tamanho for tamanho in re.split(r"[\s,;/|]+", bruto) if tamanho}


def produto_tem_atributo(produto, token):
    """Tamanho e comparado so com a lista de tamanhos do produto; o resto, com o texto todo."""
    token_norm = normalizar_texto(token).strip()
    if token_norm in TAMANHOS_CONHECIDOS:
        return token_norm in tamanhos_produto(produto)
    return token_match(texto_produto(produto), token)


def descrever_atributos_faltantes(atributos, idioma="pt"):
    # ["preta", "50"] -> "preta no tamanho 50"
    tamanhos = [a.upper() for a in atributos if normalizar_texto(a) in TAMANHOS_CONHECIDOS]
    outros = [a for a in atributos if normalizar_texto(a) not in TAMANHOS_CONHECIDOS]
    if idioma != "pt":
        tamanhos = [traduzir_palavra(t).upper() for t in tamanhos]
        outros = [traduzir_palavra(a).lower() for a in outros]
    partes = list(outros)
    if tamanhos:
        prefixo = "no tamanho" if idioma == "pt" else "in size"
        partes.append(f"{prefixo} {' / '.join(tamanhos)}")
    return " ".join(partes)


def obter_tipo_segmento(tokens):
    for token in tokens:
        if token in TIPOS_CONHECIDOS:
            return token
        if len(token) > 3 and token.endswith("s") and token[:-1] in TIPOS_CONHECIDOS:
            return token[:-1]
    return None


def ordenar_por_aderencia(produtos, tipo_base=None, atributos=None):
    atributos = atributos or []

    def texto_principal(p):
        # Nome e cor pesam mais que a descricao ("calca jeans" nao deve perder para uma
        # "Calca Flare" so porque a descricao dela cita jeans)
        return normalizar_texto(f"{obter_campo(p, 'nome')} {obter_campo(p, 'cor')}")

    ordenados = sorted(
        produtos,
        key=lambda p: (
            -sum(1 for atributo in atributos if token_match(texto_principal(p), atributo)),
            -sum(1 for atributo in atributos if produto_tem_atributo(p, atributo)),
            0 if tipo_base and token_match(texto_produto(p), tipo_base) else 1,
            normalizar_texto(obter_campo(p, "nome")),
        )
    )
    return ordenados


def buscar_produtos_por_segmentos(texto_baixo, palavras_validas=None):
    """Com uma peca, ate 3 opcoes; com duas ou mais, opcoes de cada uma, na ordem do pedido."""
    segmentos = extrair_segmentos_busca(texto_baixo, palavras_validas)
    if not segmentos:
        return None

    todos_produtos_raw = db_service.fetchall("SELECT * FROM produtos ORDER BY nome, cor, tamanho")
    com_estoque = [p for p in todos_produtos_raw if (p.get("estoque") or 0) > 0]

    genero = memoria.get("genero")

    resultados = []
    faltas = []
    ids_escolhidos = set()
    limite = max(2, min(3, 6 // len(segmentos)))
    genero_memoria = genero

    def adicionar(escolhidos):
        adicionados = 0
        for produto in escolhidos:
            produto_id = obter_campo(produto, "id", 0)
            if produto_id in ids_escolhidos:
                continue
            resultados.append(formatar_produto(produto))
            ids_escolhidos.add(produto_id)
            adicionados += 1
            if adicionados >= limite:
                break

    for tokens in segmentos:
        # "camisa masculina e calca feminina": o genero dito junto da peca vale para ela
        genero = detectar_genero(tokens) or genero_memoria
        tokens_sem_genero = [t for t in tokens if t not in TOKENS_GENERO]
        if not tokens_sem_genero:
            continue
        tipo = obter_tipo_segmento(tokens_sem_genero)
        atributos = [token for token in tokens_sem_genero if token != tipo]

        candidatos_exatos = []
        for produto in com_estoque:
            if genero and genero_produto(produto) != genero:
                continue
            if all(produto_tem_atributo(produto, token) for token in tokens_sem_genero):
                candidatos_exatos.append(produto)

        if candidatos_exatos:
            adicionar(ordenar_por_aderencia(candidatos_exatos, tipo, atributos))
            continue

        if not tipo:
            continue

        candidatos_tipo = []
        for produto in com_estoque:
            if genero and genero_produto(produto) != genero:
                continue
            texto = texto_produto(produto)
            if token_match(texto, tipo):
                candidatos_tipo.append(produto)

        if not candidatos_tipo:
            faltas.append({"tipo": tipo, "atributos": atributos})
            continue

        escolhidos = ordenar_por_aderencia(candidatos_tipo, tipo, atributos)
        adicionar(escolhidos)

        # O que falta e medido no produto mais parecido (o 1o da ordenacao), e nao no ultimo
        # sugerido: senao "calca preta" vira "nao encontrei calca preta" por causa da calca bege.
        produto_referencia_falta = escolhidos[0] if escolhidos else None
        faltando = [
            token for token in atributos
            if (token in CORES_CONHECIDAS or token not in {"fem", "mas"})
            and not (produto_referencia_falta and produto_tem_atributo(produto_referencia_falta, token))
        ]
        if faltando:
            faltas.append({"tipo": tipo, "atributos": faltando})

    if not resultados and not faltas:
        return None

    return {
        "produtos": resultados,
        "faltas": faltas,
    }


def montar_resposta_busca_natural(produtos, faltas=None, idioma="pt"):
    faltas = faltas or []
    nomes = [nome_exibicao(p) for p in produtos]

    if idioma != "pt":
        if faltas:
            avisos = []
            for falta in faltas:
                # Em ingles a cor vem antes da peca: "black pants in size L"
                tamanhos = [a for a in falta["atributos"] if normalizar_texto(a) in TAMANHOS_CONHECIDOS]
                outros = [a for a in falta["atributos"] if a not in tamanhos]
                partes = [
                    descrever_atributos_faltantes(outros, idioma),
                    traduzir_palavra(falta["tipo"]).lower(),
                    descrever_atributos_faltantes(tamanhos, idioma),
                ]
                avisos.append("I couldn't find " + " ".join(parte for parte in partes if parte))
            if not nomes:
                return f"{'. '.join(avisos)}. If you want, I can look for something similar."
            return f"{'. '.join(avisos)}. I found these similar options: {', '.join(nomes)}. Do any of them work for you?"
        if len(nomes) == 1:
            return f"I found this option for you: {nomes[0]}. What do you think?"
        return f"I found these options for you: {', '.join(nomes)}. Do any of them work for you?"

    if faltas:
        avisos = []
        for falta in faltas:
            atributos = descrever_atributos_faltantes(falta["atributos"], idioma)
            avisos.append(f"Nao encontrei {falta['tipo']} {atributos}".strip())
        if not nomes:
            return f"{'. '.join(avisos)}. Se quiser, eu posso procurar algo parecido para voce."
        return f"{'. '.join(avisos)}. Separei estas opcoes parecidas para voce: {', '.join(nomes)}. Alguma delas te agradou?"

    if len(nomes) == 1:
        return f"Encontrei esta opcao para voce: {nomes[0]}. O que achou?"
    return f"Encontrei estas opcoes para voce: {', '.join(nomes)}. Alguma delas te agradou?"


def is_confirmacao_lista(texto_baixo):
    texto = normalizar_texto(texto_baixo).replace(",", "").replace(".", "").replace("?", "").strip()
    confirmacoes = {
        "sim por favor", "sim quero", "quero sim", "claro", "claro que sim", "pode sim", "amei",
        "sim", "sim gostei", "gostei", "gostei sim", "adorei", "perfeito", "pode ser",
        "esse", "essa", "esses", "essas", "quero esse", "quero essa", "levei", "vou querer",
        "pode colocar", "coloca", "coloque", "quero", "quero por favor", "quero esses", "quero essas",
        "gostei das duas", "gostei dos dois", "gostei de ambas", "gostei de ambos",
        "quero as duas", "quero os dois", "as duas", "os dois",
    }
    return texto in confirmacoes or pediu_em_ingles("gostei", texto_baixo)


def montar_resposta_mapa(produtos, idioma="pt"):
    total = len(produtos or [])
    if idioma != "pt":
        if total > 1:
            return f"Sure, I'll show the route for the {total} products on the map."
        return "Sure, I'll show the route on the map."
    if total > 1:
        return f"Certo, vou te mostrar no mapa onde estao os {total} produtos."
    return "Certo, vou te mostrar no mapa onde ele fica."


def is_negacao_curta(texto_baixo):
    texto = normalizar_texto(texto_baixo).replace(",", "").replace(".", "").replace("?", "").strip()
    return texto in {"nao", "nao gostei", "nao quero", "nenhum", "nenhuma", "outra opcao", "outras opcoes"} \
        or pediu_em_ingles("nao", texto_baixo)


def montar_resposta_multiplos_produtos(produtos, idioma="pt"):
    nomes = [nome_exibicao(p) for p in produtos[:3]]
    if idioma != "pt":
        return f"I found these options for you: {', '.join(nomes)}. Do any of them work for you?"
    return f"Encontrei estas opcoes para voce: {', '.join(nomes)}. Alguma delas te agradou?"


def buscar_produtos_sql(palavras_chave):
    if not palavras_chave:
        return []

    # Sem peca no pedido ("quero preta"), vale a peca de que ja se falava
    palavras_chave = list(palavras_chave) + tipos_herdados(palavras_chave)

    todos_produtos_raw = db_service.fetchall(
        "SELECT * FROM produtos ORDER BY nome, cor, tamanho"
    )

    tokens = limpar_tokens_busca(palavras_chave)
    genero = detectar_genero(tokens) or memoria.get("genero")
    tokens_sem_genero = [
        token for token in tokens
        if token not in {"feminino", "feminina", "femininos", "femininas", "fem", "masculino", "masculina", "masculinos", "masculinas", "masc", "mas"}
    ]
    if not tokens_sem_genero and not genero:
        return []

    def produto_valido(produto, exigir_todos=True):
        texto = texto_produto(produto)
        if genero and genero_produto(produto) != genero:
            return False
        if not tokens_sem_genero:
            return True
        if exigir_todos:
            return all(token_match(texto, token) for token in tokens_sem_genero)
        return any(token_match(texto, token) for token in tokens_sem_genero)

    def selecionar_por_token(produtos_base):
        escolhidos = []
        ids_escolhidos = set()
        secoes_usadas = set()

        for token in tokens_sem_genero:
            candidatos = [p for p in produtos_base if token_match(texto_produto(p), token)]
            if not candidatos:
                continue

            candidatos.sort(
                key=lambda p: (
                    p.get("corredor") in secoes_usadas,
                    normalizar_texto(obter_campo(p, "nome")),
                )
            )
            escolhido = candidatos[0]
            produto_id = obter_campo(escolhido, "id", 0)
            if produto_id in ids_escolhidos:
                continue

            escolhidos.append(escolhido)
            ids_escolhidos.add(produto_id)
            secoes_usadas.add(obter_campo(escolhido, "corredor", 10))

        return escolhidos

    # Separa produtos com e sem estoque
    com_estoque = [p for p in todos_produtos_raw if (p.get("estoque") or 0) > 0]
    sem_estoque = [p for p in todos_produtos_raw if (p.get("estoque") or 0) <= 0]

    # 1. Busca exata (todos os tokens batem) com estoque primeiro
    produtos = [p for p in com_estoque if produto_valido(p, exigir_todos=True)]
    if produtos:
        return [formatar_produto(p) for p in produtos]

    # 2. Se nao achou exata, mas tem multiplos tokens, tenta selecionar um de cada (busca multi-produto)
    if len(tokens_sem_genero) > 1:
        multi_resultados = selecionar_por_token(com_estoque)
        if len(multi_resultados) >= 2:
            return [formatar_produto(p) for p in multi_resultados]

    # 3. Busca parcial (qualquer token bate) com estoque
    produtos = [p for p in com_estoque if produto_valido(p, exigir_todos=False)]

    # 4. Se nao achou com estoque, verifica se existe esgotado para dar mensagem adequada
    if not produtos:
        esgotados = [p for p in sem_estoque if produto_valido(p, exigir_todos=True)]
        if not esgotados:
            esgotados = [p for p in sem_estoque if produto_valido(p, exigir_todos=False)]
        if esgotados:
            # Retorna marcado como esgotado para a IA dar a mensagem certa
            return [{**formatar_produto(p), "_esgotado": True} for p in esgotados[:3]]

    return [formatar_produto(p) for p in produtos]


def tipos_do_catalogo():
    """Tipos de peca com estoque, lidos do banco: produtos cadastrados pelo admin entram sozinhos."""
    linhas = db_service.fetchall("SELECT DISTINCT tipo FROM produtos WHERE estoque > 0 ORDER BY tipo")
    return [str(l["tipo"]).strip().lower() for l in linhas if l.get("tipo") and str(l["tipo"]).strip()]


def listar_amostra_catalogo(limite=6):
    genero = memoria.get("genero")
    produtos = db_service.fetchall(
        "SELECT * FROM produtos WHERE estoque > 0 ORDER BY corredor, nome"
    )
    if genero:
        produtos = [p for p in produtos if genero_produto(p) == genero]
    return produtos_por_secao([formatar_produto(p) for p in produtos])[:limite]


def listar_todos_produtos_formatados():
    genero = memoria.get("genero")
    produtos = db_service.fetchall(
        "SELECT * FROM produtos WHERE estoque > 0 ORDER BY corredor, nome"
    )
    if genero:
        produtos = [p for p in produtos if genero_produto(p) == genero]
    return [formatar_produto(p) for p in produtos]


def buscar_produtos_por_genero(genero, limite=4):
    produtos = [
        produto for produto in listar_todos_produtos_formatados()
        if genero_produto(produto) == genero
    ]
    return produtos_por_secao(produtos)[:limite]


def is_pedido_catalogo_por_genero(texto_baixo):
    texto = normalizar_texto(texto_baixo)
    genero = detectar_genero(texto.split())
    if not genero or is_pedido_mapa(texto):
        return False

    tokens = set(limpar_tokens_busca(texto.split()))
    tem_tipo_especifico = any(
        token in TIPOS_CONHECIDOS or (len(token) > 3 and token.endswith("s") and token[:-1] in TIPOS_CONHECIDOS)
        for token in tokens
    )
    if tem_tipo_especifico:
        return False

    termos_consulta = [
        "tem", "voces tem", "o que tem", "quais", "opcao", "opcoes",
        "produto", "produtos", "loja", "nessa loja", "nesta loja",
    ]
    if em_ingles():
        termos_consulta += ["have", "show", "anything", "something", "options", "products"]
    return any(termo in texto for termo in termos_consulta)


async def responder_catalogo_por_genero(pergunta, idioma):
    genero = detectar_genero(normalizar_texto(pergunta).split())
    produtos = buscar_produtos_por_genero(genero)

    memoria["ultimos_produtos"] = produtos[:3]
    memoria["assunto_ativo"] = "produto" if produtos else None
    memoria["produtos_pendentes_confirmacao"] = produtos[:3]
    for produto in produtos[:3]:
        memoria["produtos_mencionados"][produto["id"]] = produto

    if produtos:
        nomes = ", ".join(nome_exibicao(produto) for produto in produtos[:3])
        if idioma == "pt":
            publico = "homem" if genero == "mas" else "mulher"
            resposta = f"Para {publico}, encontrei estas opcoes: {nomes}. Alguma delas te agradou?"
        else:
            publico = "men" if genero == "mas" else "women"
            resposta = f"For {publico}, I found these options: {nomes}. Do any of them work for you?"
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
        return {"resposta": resposta, "resultados": produtos[:3], "acao": "MOSTRAR_PRODUTOS"}

    resposta = (
        "Nao encontrei produtos dessa secao com estoque agora. Posso procurar outro tipo de produto para voce."
        if idioma == "pt"
        else "I couldn't find in-stock products in that section right now. I can look for another type of product."
    )
    memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
    return {"resposta": resposta, "resultados": [], "acao": "NENHUM"}


OCASIOES_EN = {
    r"\b(clothes|clothing|outfits?|wear)\b": "roupa",
    r"\b(party|parties|wedding)\b": "festa", r"\bnight out\b": "noite", r"\bdate\b": "encontro",
    r"\b(cold|winter)\b": "frio", r"\b(hot|summer|beach)\b": "calor",
    r"\b(work|office)\b": "trabalho", r"\b(gift|present)\b": "presente",
}


def texto_de_ocasiao(texto_baixo):
    if not em_ingles():
        return normalizar_texto(texto_baixo)
    texto = texto_en(texto_baixo)
    return " ".join(termo for padrao, termo in OCASIOES_EN.items() if re.search(padrao, texto))


def is_pedido_por_occasiao(texto_baixo):
    texto = texto_de_ocasiao(texto_baixo)
    termos_ocasiao = [
        "festa", "sair", "saida", "noite", "balada", "evento", "encontro", "passeio",
        "frio", "calor", "trabalho", "casual", "presente",
    ]
    tem_contexto_roupa = any(termo in texto for termo in ["roupa", "roupas", "look", "opcao", "opcoes", "usar", "vestir"])
    return tem_contexto_roupa and any(termo in texto for termo in termos_ocasiao)


def buscar_produtos_por_occasiao(texto_baixo, limite=4):
    texto = texto_de_ocasiao(texto_baixo)
    todos = listar_todos_produtos_formatados()

    if any(termo in texto for termo in ["festa", "sair", "saida", "noite", "balada", "evento", "encontro"]):
        prioridades = ["vestido", "camisa", "calca", "sandalia", "tenis", "saia", "polo"]
    elif "frio" in texto:
        prioridades = ["casaco", "moletom", "touca", "calca"]
    elif "calor" in texto or "passeio" in texto:
        prioridades = ["bermuda", "camisa", "saia", "sandalia", "bone", "oculos"]
    elif "trabalho" in texto:
        prioridades = ["camisa", "polo", "calca", "cinto", "sapato"]
    else:
        prioridades = ["camisa", "calca", "vestido", "tenis"]

    def combina_prioridade(produto, prioridade):
        texto_principal = normalizar_texto(
            " ".join(
                str(produto.get(campo, ""))
                for campo in ["nome", "tipo", "sku", "descricao"]
            ).replace("_", " ")
        )
        return prioridade in texto_principal

    escolhidos = []
    secoes_usadas = set()
    for prioridade in prioridades:
        for produto in todos:
            if produto["id"] in {p["id"] for p in escolhidos}:
                continue
            if not combina_prioridade(produto, prioridade):
                continue
            if produto.get("corredor") in secoes_usadas and len(escolhidos) < 3:
                continue
            escolhidos.append(produto)
            secoes_usadas.add(produto.get("corredor"))
            break
        if len(escolhidos) >= limite:
            break

    return escolhidos or listar_amostra_catalogo(limite)


def is_pedido_catalogo(texto_baixo):
    texto = normalizar_texto(texto_baixo)
    termos_catalogo = ["produto", "produtos", "opcao", "opcoes", "mais", "outro", "outros", "quais"]
    if em_ingles():
        termos_catalogo = ["product", "option", "what else"]
    return any(termo in texto for termo in termos_catalogo) and not is_pedido_mapa(texto_baixo)


def is_pergunta_o_que_tem(texto_baixo):
    """Perguntas abertas sobre o que a loja vende ("o que vocês têm aí?", "what do you have?")."""
    texto = normalizar_texto(texto_baixo).strip(" .,?!")
    padroes = [
        r"^(e\s+)?o\s+que\s+(voces|voce|vcs|vc)?\s*(tem|tens|vendem|vende)\b",
        r"^(e\s+)?o\s+que\s+(tem|vende|vendem)\s+(ai|aqui|na loja|de bom)\b",
        r"^(e\s+)?o\s+que\s+(tem|vende|vendem)$",
        r"\bwhat\s+(else\s+)?do\s+you\s+(have|sell)\b",
    ]
    return any(re.search(padrao, texto) for padrao in padroes)


def is_pedido_catalogo_geral(texto_baixo):
    if is_pergunta_o_que_tem(texto_baixo) and not is_pedido_mapa(texto_baixo):
        tokens = [t for t in tokens_de_busca(texto_baixo) if t in TIPOS_CONHECIDOS]
        if not tokens:
            return True
    if not is_pedido_catalogo(texto_baixo):
        return False
    return not tokens_de_busca(texto_baixo)


def is_pedido_provador(texto_baixo):
    texto = normalizar_texto(texto_baixo)
    termos = ["provador", "provadores", "vestiario", "experimentar", "provar", "vestir", "trocar", "cabine"]
    return any(t in texto for t in termos) or pediu_em_ingles("provador", texto_baixo)


def is_pedido_caixa(texto_baixo):
    texto = normalizar_texto(texto_baixo)
    # Detecta se pergunta onde pagar, onde é o caixa, ou onde finalizar/efetuar a compra
    termos_onde = ["onde", "aonde", "como chego", "como ir", "caminho", "localizacao", "onde fica", "onde e"]
    if "caixa" in texto or pediu_em_ingles("caixa", texto_baixo):
        return True
    if any(o in texto for o in termos_onde) and any(c in texto for c in ["pagar", "pagamento", "comprar", "compra", "finalizar", "efetuar"]):
        return True
    return False


def is_confirmacao_compra(texto_baixo):
    texto = normalizar_texto(texto_baixo)
    termos_compra = [
        "vou levar", "quero levar", "levar essas", "levar estes", "levar esses",
        "vou comprar esses", "vou comprar estas", "vou comprar esses produtos",
        "quero comprar esses", "quero comprar estas", "quero comprar esses produtos",
        "vou querer", "vou quere", "quero querer",
        "vou pegar", "quero pegar",
        "vou ficar com", "fico com", "fechado vou levar", "perfeito vou levar",
        # Depois de escolher, "quero pagar" e pedido para ir ao caixa, nao duvida sobre pagamento
        "quero pagar", "vou pagar", "posso pagar", "quero finalizar", "finalizar a compra",
        "finalizar compra", "fechar a compra", "fechar compra",
    ]
    return any(termo in texto for termo in termos_compra) or pediu_em_ingles("compra", texto_baixo)


def texto_encerramento(idioma="pt"):
    # O tempo exato fica com a tela (e maior quando ha um mapa aberto)
    return (
        "Obrigado por usar o Kiosk. A tela fica aberta por mais alguns segundos e depois o totem será reiniciado."
        if idioma == "pt"
        else "Thank you for using Kiosk. The screen will stay open for a few more seconds and then the kiosk will restart."
    )


def perguntar_antes_de_encerrar(idioma="pt", despedida=True):
    """Pergunta se falta algo; a proxima resposta (ou o silencio) decide se a sessao termina."""
    if idioma == "pt":
        resposta = "Antes de encerrar, deseja mais alguma coisa?" if despedida else "Posso ajudar com mais alguma coisa?"
    else:
        resposta = "Before we finish, do you need anything else?" if despedida else "Can I help you with anything else?"
    memoria["encerramento_pendente"] = True
    memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
    return {"resposta": resposta, "resultados": [], "acao": "NENHUM"}


def encerrar(idioma="pt"):
    limpar_memoria()
    return {"resposta": texto_encerramento(idioma), "resultados": [], "acao": "ENCERRAR"}


def recusa_mais_ajuda(texto_baixo):
    """Resposta a "deseja mais alguma coisa?" que encerra a sessao."""
    if tokens_de_busca(texto_baixo) and obter_tipo_segmento(tokens_de_busca(texto_baixo)):
        return False  # "nao, obrigado... ah, e uma calca?"
    if pediu_em_ingles("nada_mais", texto_baixo) or is_encerramento(texto_baixo):
        return True
    texto = " ".join(re.sub(r"[^a-z0-9 ]", " ", normalizar_texto(texto_baixo)).split())
    return bool(re.search(
        r"^(nao|nada|nao nao|nao precisa)$|\b(so|era so) isso\b|\bmais nada\b|\bnada mais\b|\bobrigad[oa]\b|"
        r"\bpode (encerrar|fechar|finalizar)\b|\bja terminei\b|\btchau\b",
        texto,
    ))


def destino_caixa():
    return {
        "id": "caixa",
        "nome": "Caixas",
        "corredor": "9",
        "setor": "Caixas"
    }


def is_pergunta_pagamento(texto_baixo):
    texto = normalizar_texto(texto_baixo)
    termos_pagamento = ["boleto", "pix", "cartao", "credito", "debito", "parcelar", "pagamento", "pagar"]
    return any(termo in texto for termo in termos_pagamento) or pediu_em_ingles("pagamento", texto_baixo)


def is_encerramento(texto_baixo):
    texto = normalizar_texto(texto_baixo).replace(",", " ").replace(".", " ").replace("?", " ")
    palavras = texto.split()
    despedidas = {
        "tchau", "thcau", "tcau", "tchao", "tchauu",
        "obrigado", "obrigada", "valeu", "encerrar", "bye", "goodbye", "thanks", "falou",
    }
    despediu = any(w in palavras for w in despedidas) or "ate logo" in texto or (em_ingles() and "thank you" in texto)
    return despediu and len(palavras) <= 4


def is_pedido_atendente(texto_baixo):
    """Detecta quando o usuário pede ajuda humana/atendente."""
    texto = normalizar_texto(texto_baixo)
    termos = [
        "atendente", "atendimento", "funcionario", "vendedor", "vendedora",
        "chame", "chamar", "preciso de ajuda", "me ajuda", "ajuda humana",
        "falar com alguem", "falar com uma pessoa", "pessoa real",
        "nao consigo", "nao entendeu", "nao entendo", "chama alguem",
        "chama um atendente", "quero um atendente", "quero ajuda",
    ]
    return any(termo in texto for termo in termos) or pediu_em_ingles("atendente", texto_baixo)


def is_pedido_mapa(texto_baixo):
    texto = normalizar_texto(texto_baixo).replace(",", "").replace(".", "").replace("?", "").strip()
    pedidos_explicitos = {
        "abrir mapa",
        "abre o mapa",
        "abrir o mapa",
        "pode abrir o mapa",
        "mostra o mapa",
        "mostre o mapa",
        "mostrar mapa",
        "me mostra o mapa",
        "me mostre o mapa",
        "quero ver o mapa",
        "quero ver no mapa",
        "ver mapa",
        "ver no mapa",
    }
    return (
        texto in pedidos_explicitos
        or "mapa" in texto
        or "onde" in texto
        or "caminho" in texto
        or "corredor" in texto
        or "localizacao" in texto
        or "fica" in texto
        or "encontra" in texto
        or "chegar" in texto
        or "me leva" in texto
        or pediu_em_ingles("mapa", texto_baixo)
    )


def is_confirmacao_positiva(texto_baixo):
    """Detecta respostas afirmativas curtas que, combinadas com produtos na memória, indicam que o usuário quer ver o mapa."""
    texto = normalizar_texto(texto_baixo).replace(",", "").replace(".", "").replace("?", "").strip()
    afirmacoes = {
        "sim", "sim por favor", "por favor", "pode", "pode sim", "quero", "quero sim",
        "claro", "ok", "ta", "vai", "vamos", "bora", "perfeito", "otimo", "gostei",
        "gostei sim", "adorei", "legal", "beleza", "show", "certo", "entendido",
        "quero ver", "me mostra", "me mostre", "mostra", "mostre", "ver",
        "abrir", "abre", "pode abrir", "abre o mapa", "abrir o mapa",
    }
    return texto in afirmacoes or pediu_em_ingles("sim", texto_baixo)


def ia_ofereceu_mapa_no_historico():
    msgs_assistente = [
        m for m in memoria.get("historico_conversas", [])[:-1]
        if m.get("role") == "assistant"
    ]
    if not msgs_assistente:
        return False

    ultima_resposta_ia = normalizar_texto(msgs_assistente[-1].get("content", ""))
    tem_mapa = any(termo in ultima_resposta_ia for termo in [
        "mapa", "localizacao", "caminho", "corredor", "mostrar", "onde", "rota", "the map",
    ])
    tem_convite = any(termo in ultima_resposta_ia for termo in [
        "quer", "gostaria", "deseja", "posso", "posso te", "quer que eu", "voce quer", "would you like",
    ])
    return tem_mapa and tem_convite and "?" in ultima_resposta_ia


def is_pedido_resumo_rotas(texto_baixo):
    texto = normalizar_texto(texto_baixo)
    # Detecta pedidos explícitos de rotas/resumo com múltiplos produtos
    tem_rota = any(palavra in texto for palavra in [
        "rota", "rotas", "mapa", "lugares", "secoes", "sessao", "resumo",
        "ver tudo", "ver todos", "todos os lugares", "todas as secoes",
    ])
    tem_total = any(palavra in texto for palavra in [
        "todos", "todas", "tudo", "geral", "resumo", "final",
        "falamos", "vimos", "conversamos", "mencionados", "vistos",
        "eles", "elas", "esses", "essas", "estes", "estas",
    ])
    # Detecta frases naturais como "onde ficam todos", "me mostra tudo no mapa"
    frases_naturais = [
        "onde ficam", "onde estao", "onde sao", "onde fica tudo",
        "me mostra tudo", "mostrar tudo", "ver tudo no mapa",
        "todos no mapa", "tudo no mapa", "mapa de tudo",
        "quero ver todos", "quero ver tudo", "onde tem tudo",
        "como chegar em todos", "caminho de todos",
        "mostrar eles", "mostra eles", "mostrar elas", "mostra elas",
        "mostrar esses", "mostra esses", "mostrar essas", "mostra essas",
    ]
    if em_ingles() and pedido_en("mapa", texto_baixo) and pedido_en("tudo", texto_baixo):
        return True
    return (tem_rota and tem_total) or any(frase in texto for frase in frases_naturais)


def menciona_todos_os_produtos(texto_baixo):
    texto = normalizar_texto(texto_baixo)
    expressoes = [
        "os dois", "as duas", "ambos", "ambas",
        "os dois produtos", "as duas opcoes", "as duas opções",
        "os dois no mapa", "as duas no mapa",
        "todos eles", "todas elas",
    ]
    if any(expressao in texto for expressao in expressoes) or pediu_em_ingles("tudo", texto_baixo):
        return True
    
    palavras_plurais = {"eles", "elas", "esses", "essas", "estes", "estas"}
    if palavras_plurais.intersection(set(texto.split())):
        return True
        
    return False


def juntar_nomes(produtos, conjuncao="e"):
    """"Camisa A", "Camisa A e Calça B", "Camisa A, Calça B e Boné C" (para falar o trajeto em voz)."""
    nomes = []
    for produto in produtos or []:
        nome = nome_exibicao(produto) if produto.get("nome") else None
        if nome and nome not in nomes:
            nomes.append(nome)
    if len(nomes) <= 1:
        return nomes[0] if nomes else ""
    return f"{', '.join(nomes[:-1])} {conjuncao} {nomes[-1]}"


def produtos_por_secao(produtos):
    secoes = {}
    for produto in produtos:
        corredor = produto.get("corredor")
        if not corredor or corredor in secoes:
            continue
        secoes[corredor] = produto
    return [secoes[chave] for chave in sorted(secoes, key=lambda valor: int(valor) if str(valor).isdigit() else 99)]


def selecionar_produtos_para_mapa(texto_baixo, produtos_memoria):
    pool = list(memoria.get("produtos_mencionados", {}).values()) or list(produtos_memoria)
    if not pool:
        return []

    stopwords_mapa = {
        "eu", "quero", "queria", "mostra", "mostrar", "mostre", "caminho", "mapa", "pra",
        "para", "mim", "por", "favor", "do", "da", "de", "o", "a", "os", "as", "no", "na",
        "elas", "eles", "ele", "ela", "gostei", "sim", "tudo", "todos", "todas", "falamos",
        "vimos", "conversamos", "duas", "dois", "ambos", "ambas", "queria", "ver",
        "encontra", "encontrar", "loja", "poderia",
    }
    tokens = [
        token for token in normalizar_texto(texto_baixo).replace(",", " ").replace("?", " ").split()
        if len(token) > 2 and token not in stopwords_mapa
    ]
    if em_ingles():
        tokens = tokens_de_busca(texto_baixo)
    if not tokens:
        return list(produtos_memoria[:1] if produtos_memoria else pool[:1])

    pontuados = []
    for produto in pool:
        texto = texto_produto(produto)
        score = sum(1 for token in tokens if token_match(texto, token))
        if score:
            pontuados.append((score, produto))

    if not pontuados:
        return list(produtos_memoria[:1] if produtos_memoria else pool[:1])

    maior_score = max(score for score, _ in pontuados)
    return [produto for score, produto in pontuados if score == maior_score]


def palavras_da_frase(texto_baixo):
    """Palavras para comparar com o nome dos produtos (em ingles, ja traduzidas)."""
    if em_ingles():
        return tokens_de_busca(texto_baixo)
    return [normalizar_texto(w.strip(".,?!")) for w in texto_baixo.split()]


def extrair_palavras_busca(texto_baixo):
    stopwords = {
        "eu", "quero", "queria", "saber", "mais", "sobre", "a", "o", "as", "os",
        "de", "da", "do", "tem", "ha", "me", "fale", "uma", "um", "por", "favor",
        "perfeito", "legal", "beleza", "certo", "ok", "entendi", "bom", "boa",
        "roupa", "roupas", "algum", "alguns", "alguma", "algumas", "hoje", "noite",
        "tudo", "bem", "vou", "numa", "num", "para", "pra",
        "esta", "está", "estao", "estão", "estou", "estava", "este", "estes", "estas",
        "onde", "como", "voce", "você", "voces", "pode", "poderia", "gostei",
        # Stopwords de ação de compras e experimentação
        "comprar", "compra", "compras", "buscar", "busca", "procurar", "procura",
        "adquirir", "pegar", "levar", "olhar", "consigo", "experimentar", "provar", "vestir", "trocar",
    }
    return [
        normalizar_texto(w.strip(".,?!"))
        for w in texto_baixo.split()
        if (len(w.strip(".,?!")) > 2 or normalizar_texto(w.strip(".,?!")) in TAMANHOS_CONHECIDOS)
        and normalizar_texto(w.strip(".,?!")) not in stopwords
    ]


async def responder_sobre_produtos(pergunta, produtos, idioma):
    contexto = "Mantenha o assunto nestes produtos ja apresentados:\n" + "\n---\n".join(
        [formatar_produto_para_contexto(p) for p in produtos]
    )
    todos_prods = mencionados_para_ia()
    resposta = await perguntar_llm(
        pergunta,
        contexto_produtos=contexto,
        idioma=idioma,
        historico=memoria["historico_conversas"][:-1],
        todos_produtos=todos_prods
    )
    memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
    return {"resposta": resposta, "resultados": produtos, "acao": "MOSTRAR_PRODUTOS"}


async def responder_catalogo_geral(pergunta, idioma):
    produtos = listar_amostra_catalogo(3)
    for produto in produtos:
        memoria["produtos_mencionados"][produto["id"]] = produto
    memoria["ultimos_produtos"] = produtos[:3]
    memoria["assunto_ativo"] = "produto"
    memoria["produtos_pendentes_confirmacao"] = produtos[:3]

    contexto = (
        "O usuario fez uma pergunta geral ou mal formulada sobre quais produtos existem na loja. "
        "Responda em no maximo 2 frases curtas, pois o texto sera lido em voz alta: diga os tipos de "
        "produto que a loja tem e cite os 3 exemplos abaixo pelo nome, sem listar precos. "
        "Nao diga que nenhum produto foi encontrado.\n"
        f"Tipos de produto da loja: {', '.join(tipos_do_catalogo())}.\n"
        "Exemplos:\n"
        + "\n---\n".join([formatar_produto_para_contexto(p) for p in produtos])
    )
    todos_prods = mencionados_para_ia()
    resposta = await perguntar_llm(
        pergunta,
        contexto_produtos=contexto,
        idioma=idioma,
        historico=memoria["historico_conversas"][:-1],
        todos_produtos=todos_prods,
    )
    memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
    return {"resposta": resposta, "resultados": produtos, "acao": "MOSTRAR_PRODUTOS"}


async def responder_por_occasiao(pergunta, idioma):
    produtos = buscar_produtos_por_occasiao(pergunta)
    memoria["ultimos_produtos"] = produtos[:3]
    memoria["assunto_ativo"] = "produto"
    memoria["produtos_pendentes_confirmacao"] = produtos[:3]
    for produto in produtos:
        memoria["produtos_mencionados"][produto["id"]] = produto

    contexto = (
        "O usuario descreveu uma ocasiao ou uso da roupa, nao um produto exato. "
        "Interprete a intencao e sugira produtos reais do banco que combinem com a situacao. "
        "Fale de forma natural e objetiva, sem dizer que nenhum produto foi encontrado.\n"
        + "\n---\n".join([formatar_produto_para_contexto(p) for p in produtos])
    )
    if len(produtos) > 1:
        resposta = montar_resposta_multiplos_produtos(produtos, idioma)
    else:
        resposta = await perguntar_llm(
            pergunta,
            contexto_produtos=contexto,
            idioma=idioma,
            historico=memoria["historico_conversas"][:-1],
            todos_produtos=mencionados_para_ia(),
        )
    memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
    return {"resposta": resposta, "resultados": produtos, "acao": "MOSTRAR_PRODUTOS"}



def is_pedido_mais_opcoes(texto_baixo):
    texto = normalizar_texto(texto_baixo)
    termos_mais = ["mais opcao", "mais opcoes", "outra opcao", "outras opcoes", "outros", "outras", "tem mais", "mostra mais", "mostre mais", "ver mais"]
    return any(t in texto for t in termos_mais) or pediu_em_ingles("mais_opcoes", texto_baixo)


GENEROS_FEMININOS = {"feminino", "feminina", "femininos", "femininas", "fem", "mulher", "mulheres"}
GENEROS_MASCULINOS = {"masculino", "masculina", "masculinos", "masculinas", "masc", "homem", "homens"}
ORDINAIS_ESCOLHA = {
    "primeira": 0, "primeiro": 0, "segunda": 1, "segundo": 1, "terceira": 2, "terceiro": 2,
    "ultima": -1, "ultimo": -1,
    "first": 0, "second": 1, "third": 2, "last": -1,
}


def expressa_preferencia(texto_baixo):
    """Frases em que o cliente demonstra ter escolhido algo ("gostei da masculina", "vou levar a preta")."""
    texto = normalizar_texto(texto_baixo)
    termos = [
        "gostei", "adorei", "amei", "curti", "prefiro",
        "vou levar", "quero levar", "vou querer", "vou pegar", "fico com", "vou ficar com",
    ]
    return any(termo in texto for termo in termos) or pediu_em_ingles("preferencia", texto_baixo)


def agrupar_por_tipo(produtos):
    grupos = {}
    for produto in produtos:
        grupos.setdefault(tipo_do_produto(produto), []).append(produto)
    return grupos


def precisa_escolher_por_peca(produtos):
    """Ha mais de uma peca na tela e mais de uma opcao de alguma delas: "gostei" sozinho nao decide."""
    grupos = agrupar_por_tipo(produtos)
    return len(grupos) > 1 and len(produtos) > len(grupos)


def escolher_por_peca(texto_baixo, candidatos):
    """"Gostei da camisa preta e da segunda calca": cada trecho escolhe dentro da propria peca."""
    grupos = agrupar_por_tipo(candidatos)
    escolhidos = []
    for tokens in extrair_segmentos_busca(texto_baixo):
        tipo = obter_tipo_segmento(tokens)
        opcoes = grupos.get(tipo, []) if tipo else candidatos
        posicao = next((ORDINAIS_ESCOLHA[t] for t in tokens if t in ORDINAIS_ESCOLHA), None)
        if posicao is not None:
            restantes = [opcoes[posicao]] if posicao < len(opcoes) and opcoes else []
        else:
            genero = detectar_genero(tokens)
            restantes = [p for p in opcoes if not genero or genero_produto(p) == genero]
            atributos = [t for t in tokens if t != tipo and t not in TOKENS_GENERO]
            if atributos and restantes:
                pontos = [sum(produto_tem_atributo(p, t) for t in atributos) for p in restantes]
                restantes = [p for p, ponto in zip(restantes, pontos) if ponto and ponto == max(pontos)]
        # So vale se o trecho decidiu mesmo por uma opcao
        if len(restantes) == 1 and restantes[0] not in escolhidos:
            escolhidos.append(restantes[0])
    return escolhidos


def perguntar_qual_opcao(produtos, idioma="pt"):
    pecas = [normalizar_texto(grupo[0]["tipo"]) if not grupo[0].get("tipo") else str(grupo[0]["tipo"]).lower()
             for grupo in agrupar_por_tipo(produtos).values()]
    if idioma == "pt":
        lista = " e ".join(f"qual {peca}" for peca in pecas)
        resposta = f"Que bom! Me diga {lista} você prefere, por exemplo pela cor."
    else:
        lista = " and ".join(f"which {traduzir_palavra(peca).lower()}" for peca in pecas)
        resposta = f"Great! Tell me {lista} you prefer, for example by color."
    memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
    return {"resposta": resposta, "resultados": [], "acao": "NENHUM"}


def detectar_produtos_escolhidos(texto_baixo, candidatos):
    """
    Descobre qual dos produtos recém-exibidos o cliente escolheu, por gênero, cor/tipo, posição
    ("a segunda", "a última") ou palavras do nome. Só devolve algo quando a frase realmente
    reduz as opções; se ainda ficar ambíguo, devolve [] e o fluxo normal segue.
    """
    if len(candidatos) < 2 or not expressa_preferencia(texto_baixo):
        return []

    if precisa_escolher_por_peca(candidatos):
        return escolher_por_peca(texto_baixo, candidatos)

    texto = normalizar_texto(texto_baixo)
    for sinal in (",", ".", "?", "!"):
        texto = texto.replace(sinal, " ")
    palavras = texto.split()

    for palavra, indice in ORDINAIS_ESCOLHA.items():
        if palavra in palavras and indice < len(candidatos):
            return [candidatos[indice]]

    restantes = list(candidatos)
    genero = (
        "fem" if GENEROS_FEMININOS.intersection(palavras)
        else "mas" if GENEROS_MASCULINOS.intersection(palavras)
        else None
    )
    if genero:
        do_genero = [p for p in restantes if genero_produto(p) == genero]
        if do_genero:
            restantes = do_genero

    tokens = tokens_de_busca(texto_baixo) if em_ingles() else limpar_tokens_busca(palavras)
    tokens = [t for t in tokens if t not in TOKENS_GENERO]
    if tokens:
        pontuados = [(sum(1 for t in tokens if token_match(texto_produto(p), t)), p) for p in restantes]
        melhor = max(pontuacao for pontuacao, _ in pontuados)
        if melhor > 0:
            restantes = [p for pontuacao, p in pontuados if pontuacao == melhor]

    return restantes if len(restantes) < len(candidatos) else []


def registrar_produtos_escolhidos(produtos):
    ids_registrados = {p.get("id") for p in memoria["produtos_escolhidos"]}
    for produto in produtos:
        if produto.get("id") not in ids_registrados:
            memoria["produtos_escolhidos"].append(produto)
            ids_registrados.add(produto.get("id"))


def produtos_de_interesse(fallback=None):
    """O que o cliente escolheu; se ainda não escolheu nada, tudo o que foi citado na conversa."""
    escolhidos = memoria.get("produtos_escolhidos") or []
    if escolhidos:
        return list(escolhidos)
    mencionados = list(memoria.get("produtos_mencionados", {}).values())
    return mencionados or list(fallback or [])


async def pipeline_processar(pergunta, idioma="pt", sessao_id=None):
    if sessao_id is not None:
        usar_sessao(sessao_id)
    _idioma_atual.set(idioma)

    resposta = await _processar_turno(pergunta, idioma)

    memoria["mapa_na_tela"] = resposta["acao"] in ("ABRIR_MAPA", "ABRIR_ROTAS")
    if em_ingles():
        resposta["resultados"] = [com_traducao(p) for p in resposta["resultados"]]
    return resposta


async def _processar_turno(pergunta, idioma):
    print(f"\n--- Nova Requisicao: {pergunta} --- Idioma: {idioma}")
    
    # Garante a inicialização do histórico e variáveis
    if "historico_conversas" not in memoria:
        memoria["historico_conversas"] = []
    if "produtos_mencionados" not in memoria:
        memoria["produtos_mencionados"] = {}
    if "produtos_escolhidos" not in memoria:
        memoria["produtos_escolhidos"] = []
    if "tentativas_silencio" not in memoria:
        memoria["tentativas_silencio"] = 0

    if not pergunta or not pergunta.strip():
        memoria["tentativas_silencio"] += 1
        if memoria["tentativas_silencio"] > 1 or memoria.get("encerramento_pendente"):
            return encerrar(idioma)
        if memoria.get("mapa_na_tela"):
            # Estava calado porque olhava o mapa: pergunta se falta algo em vez de "tem alguem ai?"
            return perguntar_antes_de_encerrar(idioma, despedida=False)
        resposta_texto = "Olá, tem alguém aí?" if idioma == "pt" else "Hello, is anyone there?"
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
        return {"resposta": resposta_texto, "resultados": [], "acao": "NENHUM"}

    # Se o usuário falou algo, reseta as tentativas de silêncio
    memoria["tentativas_silencio"] = 0

    texto_baixo = pergunta.lower()

    # Detecta gênero na pergunta atual e armazena na memória
    tokens_pergunta = normalizar_texto(texto_baixo).split()
    genero_detectado = detectar_genero(tokens_pergunta)
    if "genero" not in memoria:
        memoria["genero"] = None
    if genero_detectado:
        if memoria.get("genero") and memoria["genero"] != genero_detectado:
            memoria["ultimos_produtos"] = []
            memoria["produtos_mencionados"] = {}
            memoria["produtos_escolhidos"] = []
            memoria["produtos_pendentes_confirmacao"] = []
            memoria["tipo_ativo"] = None
        memoria["genero"] = genero_detectado
        print(f"[Memoria] Genero atualizado para: {genero_detectado}")
    
    memoria["historico_conversas"].append({"role": "user", "content": pergunta})
    
    produtos_memoria = memoria.get("ultimos_produtos", [])
    # Se a memoria de ultimos produtos estiver vazia mas temos produtos mencionados na sessao,
    # usamos os produtos mencionados como fallback para o contexto da conversa.
    if not produtos_memoria and memoria.get("produtos_mencionados"):
        produtos_memoria = list(memoria["produtos_mencionados"].values())
        
    produtos_pendentes = memoria.get("produtos_pendentes_confirmacao", [])
    ia_ofereceu_mapa = ia_ofereceu_mapa_no_historico()
    confirmacao_mapa_pendente = (
        bool(produtos_memoria)
        and ia_ofereceu_mapa
        and is_confirmacao_positiva(texto_baixo)
    )

    # A pergunta "deseja mais alguma coisa?" vale so para a resposta seguinte
    perguntou_se_quer_mais = memoria.get("encerramento_pendente", False)
    memoria["encerramento_pendente"] = False
    if perguntou_se_quer_mais:
        if recusa_mais_ajuda(texto_baixo):
            return encerrar(idioma)
        if is_confirmacao_positiva(texto_baixo):
            resposta_texto = "Claro! O que mais você procura?" if idioma == "pt" else "Sure! What else are you looking for?"
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
            return {"resposta": resposta_texto, "resultados": [], "acao": "NENHUM"}

    if is_encerramento(texto_baixo):
        return perguntar_antes_de_encerrar(idioma)

    # Verifica se o usuário está pedindo mais opções / variação do tipo ativo
    if is_pedido_mais_opcoes(texto_baixo) and memoria.get("tipo_ativo"):
        tipos = tipos_em_pauta()
        
        # Busca produtos do mesmo tipo
        todos = listar_todos_produtos_formatados()
        
        # Exclui os que já foram mostrados recentemente
        ids_mostrados = {p["id"] for p in memoria.get("ultimos_produtos", [])}
        novos_candidatos = []
        for tipo in tipos:
            novos_candidatos += [
                p for p in todos
                if token_match(texto_produto(p), tipo) and p["id"] not in ids_mostrados and p not in novos_candidatos
            ][:3]
        
        if novos_candidatos:
            disponiveis = novos_candidatos
            memoria["ultimos_produtos"] = disponiveis
            memoria["assunto_ativo"] = "produto"
            memoria["produtos_pendentes_confirmacao"] = disponiveis
            for p in disponiveis:
                memoria["produtos_mencionados"][p["id"]] = p
                
            resposta = montar_resposta_busca_natural(disponiveis, idioma=idioma)
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
            return {"resposta": resposta, "resultados": disponiveis, "acao": "MOSTRAR_PRODUTOS"}
        else:
            tipo_ativo = (" e " if idioma == "pt" else " and ").join(
                tipo if idioma == "pt" else traduzir_palavra(tipo).lower() for tipo in tipos
            )
            if idioma == "pt":
                resposta = f"Ja te mostrei todas as opcoes de {tipo_ativo} disponiveis no momento. Gostaria de ver outros tipos de roupas?"
            else:
                resposta = f"I have already shown you all available options for {tipo_ativo}. Would you like to see other types of clothing?"
            
            sugestoes = listar_amostra_catalogo(3)
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
            return {"resposta": resposta, "resultados": sugestoes, "acao": "MOSTRAR_PRODUTOS"}

    # O cliente escolheu um dos produtos exibidos ("gostei da masculina", "a segunda")?
    # Registra a escolha antes de qualquer outra coisa, para que mapa, caixa e atendente usem só o que ele quer.
    escolhidos_citados = detectar_produtos_escolhidos(texto_baixo, memoria.get("ultimos_produtos", []))
    if escolhidos_citados:
        registrar_produtos_escolhidos(escolhidos_citados)
        memoria["ultimos_produtos"] = escolhidos_citados
        memoria["produtos_pendentes_confirmacao"] = []
        print(f"[Escolha] {[p['nome'] for p in escolhidos_citados]}")

        segue_fluxo_proprio = (
            is_pedido_provador(texto_baixo) or is_confirmacao_compra(texto_baixo)
            or is_pedido_caixa(texto_baixo) or is_pedido_atendente(texto_baixo)
            or is_pergunta_pagamento(texto_baixo)
        )
        if not segue_fluxo_proprio:
            if is_pedido_mapa(texto_baixo):
                produtos_rota = produtos_por_secao(escolhidos_citados)
                resposta_texto = montar_resposta_mapa(escolhidos_citados, idioma)
                memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
                acao_mapa = "ABRIR_ROTAS" if len(produtos_rota) > 1 else "ABRIR_MAPA"
                return {"resposta": resposta_texto, "resultados": produtos_rota, "acao": acao_mapa}

            if idioma == "pt":
                resposta_texto = (
                    "Perfeito, já adicionei essa opção à sua lista. Gostaria de ver o mapa para saber como chegar até ela, ou podemos encerrar o atendimento?"
                    if len(escolhidos_citados) == 1
                    else "Perfeito, já adicionei essas opções à sua lista. Gostaria de ver o mapa para saber como chegar até elas, ou podemos encerrar o atendimento?"
                )
            else:
                resposta_texto = (
                    "Perfect! I have added this option to your list. Would you like to see the map to locate it, or can we end the session?"
                    if len(escolhidos_citados) == 1
                    else "Perfect! I have added these options to your list. Would you like to see the map to locate them, or can we end the session?"
                )
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
            return {
                "resposta": resposta_texto,
                "resultados": escolhidos_citados,
                "acao": "MOSTRAR_PRODUTOS",
                "auto_add_lista": True,
            }

    # Verifica se o usuário está pedindo para ir ao provador
    if is_pedido_provador(texto_baixo):
        base_produtos = produtos_de_interesse(produtos_memoria)

        # Cria lista de destinos: produtos + provador + caixa
        destinos = [p for p in base_produtos]
        destinos.append({
            "id": "provador",
            "nome": "Provadores",
            "corredor": "8",
            "setor": "Provadores"
        })
        destinos.append({
            "id": "caixa",
            "nome": "Caixas",
            "corredor": "9",
            "setor": "Caixas"
        })
        
        nomes = juntar_nomes(base_produtos)
        resposta_texto = (
            (f"Montei o seu trajeto no mapa: primeiro {nomes}, depois o provador e, se gostar, o caixa."
             if nomes else "Montei o seu trajeto no mapa: primeiro o provador e, se gostar, o caixa.")
            if idioma == "pt"
            else (f"Here is your route on the map: first {juntar_nomes(base_produtos, 'and')}, then the fitting room and, if you like it, the checkout."
                  if nomes else "Here is your route on the map: first the fitting room and, if you like it, the checkout.")
        )
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
        return {
            "resposta": resposta_texto,
            "resultados": destinos,
            "acao": "ABRIR_ROTAS"
        }

    # Verifica se o usuário está pedindo para efetuar a compra / ir ao caixa
    if is_confirmacao_compra(texto_baixo) and (produtos_memoria or memoria.get("produtos_mencionados")):
        # "Vou levar" logo depois de ver outra peca: ela entra junto com o que ja tinha sido escolhido
        if memoria["produtos_escolhidos"] and len(produtos_pendentes) == 1 and not is_pergunta_pagamento(texto_baixo):
            registrar_produtos_escolhidos(produtos_pendentes)
        base_produtos = produtos_de_interesse(produtos_memoria)
        produtos_rota = produtos_por_secao(base_produtos)
        memoria["produtos_escolhidos"] = list(base_produtos)
        destinos = produtos_rota + [destino_caixa()]
        resposta_texto = (
            "Perfeito. Vou mostrar a rota dos produtos que voce gostou e, no final, o caminho ate o caixa."
            if idioma == "pt"
            else "Perfect. I will show the route for the items you liked and then the way to checkout."
        )
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
        return {
            "resposta": resposta_texto,
            "resultados": destinos,
            "acao": "ABRIR_ROTAS"
        }

    if is_pedido_caixa(texto_baixo):
        # Com um produto definido (escolhido, ou o único na tela), o mapa mostra o trajeto inteiro:
        # etapa 1 no produto e a última no caixa. Sem produto, só o caminho até o caixa.
        ultimos = memoria.get("ultimos_produtos") or []
        base_produtos = memoria.get("produtos_escolhidos") or (ultimos if len(ultimos) == 1 else [])
        if base_produtos:
            destinos = produtos_por_secao(base_produtos) + [destino_caixa()]
            resposta_texto = (
                f"Montei o seu trajeto no mapa: primeiro {juntar_nomes(base_produtos)}, depois o caixa, onde você efetua a compra."
                if idioma == "pt"
                else f"Here is your route on the map: first {juntar_nomes(base_produtos, 'and')}, then the checkout to pay."
            )
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
            return {"resposta": resposta_texto, "resultados": destinos, "acao": "ABRIR_ROTAS"}

        destino_caixa_rota = [destino_caixa()]
        resposta_texto = (
            "Você pode efetuar a compra nos caixas. Mostrando o caminho no mapa."
            if idioma == "pt"
            else "You can complete your purchase at the registers. Showing the route on the map."
        )
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
        return {
            "resposta": resposta_texto,
            "resultados": destino_caixa_rota,
            "acao": "ABRIR_MAPA"
        }

    # Verifica se o usuário está pedindo um atendente humano
    if is_pedido_atendente(texto_baixo):
        produtos_alerta = (
            memoria.get("produtos_escolhidos")
            or memoria.get("ultimos_produtos")
            or list(memoria["produtos_mencionados"].values())[:1]
        )
        resposta_texto = (
            "Claro! Estou chamando um atendente para te ajudar. Em instantes alguém virá até você."
            if idioma == "pt"
            else "Of course! I'm calling an attendant to help you. Someone will be with you shortly."
        )
        resposta_texto = (
            "Claro! Estou chamando um atendente para te ajudar. Em instantes alguem vira ate voce. Muito obrigado e boas compras!"
            if idioma == "pt"
            else "Of course! I'm calling an attendant to help you. Someone will be with you shortly. Thank you, and enjoy your shopping!"
        )
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
        return {"resposta": resposta_texto, "resultados": produtos_alerta, "acao": "CHAMAR_ATENDENTE"}

    if is_pergunta_pagamento(texto_baixo):
        resposta_texto = (
            "Sobre pagamento, eu consigo te ajudar melhor com os produtos e a localização deles. "
            "Formas como boleto, Pix ou cartão precisam ser confirmadas no caixa da loja."
            if idioma == "pt"
            else "For payment, I can best help with products and their location. Methods like bank slip, Pix, or card should be confirmed at checkout."
        )
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
        return {"resposta": resposta_texto, "resultados": [], "acao": "NENHUM"}

    if confirmacao_mapa_pendente:
        memoria["produtos_pendentes_confirmacao"] = []
        pool_mapa = produtos_de_interesse(produtos_memoria)
        produtos_rota = produtos_por_secao(pool_mapa)
        if len(produtos_rota) > 1:
            resposta_texto = (
                f"Otimo! Mostrando {len(produtos_rota)} rotas no mapa."
                if idioma == "pt"
                else f"Great! Showing {len(produtos_rota)} routes on the map."
            )
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
            return {"resposta": resposta_texto, "resultados": produtos_rota, "acao": "ABRIR_ROTAS"}

        produto_mapa = produtos_rota[0] if produtos_rota else produtos_memoria[0]
        resposta_texto = (
            "Otimo! Mostrando o caminho no mapa."
            if idioma == "pt"
            else "Great! Showing the route on the map."
        )
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
        return {"resposta": resposta_texto, "resultados": [produto_mapa], "acao": "ABRIR_MAPA"}

    if precisa_escolher_por_peca(produtos_pendentes) and (
        is_confirmacao_lista(texto_baixo)
        or (expressa_preferencia(texto_baixo) and "?" not in texto_baixo and not is_pedido_mapa(texto_baixo)
            and all(obter_tipo_segmento([t]) for t in tokens_de_busca(texto_baixo)))
    ):
        return perguntar_qual_opcao(produtos_pendentes, idioma)

    if produtos_pendentes and is_confirmacao_lista(texto_baixo):
        registrar_produtos_escolhidos(produtos_pendentes)
        if is_pedido_mapa(texto_baixo):
            memoria["produtos_pendentes_confirmacao"] = []
        else:
            memoria["produtos_pendentes_confirmacao"] = []
            if idioma == "pt":
                resposta_texto = (
                    "Perfeito, já adicionei essa opção à sua lista. Gostaria de ver o mapa para saber como chegar até ela, ou podemos encerrar o atendimento?"
                    if len(produtos_pendentes) == 1
                    else "Perfeito, já adicionei essas opções à sua lista. Gostaria de ver o mapa para saber como chegar até elas, ou podemos encerrar o atendimento?"
                )
            else:
                resposta_texto = (
                    "Perfect! I have added this option to your list. Would you like to see the map to locate it, or can we end the session?"
                    if len(produtos_pendentes) == 1
                    else "Perfect! I have added these options to your list. Would you like to see the map to locate them, or can we end the session?"
                )
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
            return {
                "resposta": resposta_texto,
                "resultados": produtos_pendentes,
                "acao": "MOSTRAR_PRODUTOS",
                "auto_add_lista": True,
            }

    if produtos_pendentes and is_negacao_curta(texto_baixo):
        memoria["produtos_pendentes_confirmacao"] = []
        resposta_texto = (
            "Tudo bem. Se quiser, eu procuro outras opcoes para voce."
            if idioma == "pt"
            else "No problem. I can show you other similar options if you want."
        )
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
        return {"resposta": resposta_texto, "resultados": [], "acao": "NENHUM"}

    if is_pedido_resumo_rotas(texto_baixo) and memoria["produtos_mencionados"]:
        produtos_rota = produtos_por_secao(memoria["produtos_mencionados"].values())
        if produtos_rota:
            memoria["produtos_pendentes_confirmacao"] = []
            if idioma == "pt":
                if len(produtos_rota) == 1:
                    resposta_texto = "Claro! Aqui está a seção do produto que conversamos."
                else:
                    resposta_texto = f"Claro! Aqui estão as {len(produtos_rota)} seções dos produtos que conversamos."
            else:
                if len(produtos_rota) == 1:
                    resposta_texto = "Sure! Here is the section for the product we discussed."
                else:
                    resposta_texto = f"Sure! Here are the {len(produtos_rota)} sections for the products we discussed."
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
            return {"resposta": resposta_texto, "resultados": produtos_rota, "acao": "ABRIR_ROTAS"}

    # Se o usuário pediu explicitamente um mapa e citou um produto na mesma frase
    if is_pedido_mapa(texto_baixo):
        # 1. Primeiro tenta ver se os produtos já estão na memória de mencionados na conversa
        produtos_do_mapa = []
        mencionados = list(memoria.get("produtos_mencionados", {}).values())
        if mencionados:
            # Filtra os mencionados que combinam com os termos citados na pergunta
            tokens_busca = [
                t for t in normalizar_texto(texto_baixo).replace(",", " ").replace("?", " ").split()
                if len(t) > 2 and t not in {"mapa", "caminho", "onde", "fica", "como", "chegar", "mostrar", "mostra", "ver", "rotas", "rota"}
            ]
            if em_ingles():
                tokens_busca = tokens_de_busca(texto_baixo)
            # Usa selecionar_produtos_para_mapa para extrair do pool de mencionados
            produtos_do_mapa = selecionar_produtos_para_mapa(texto_baixo, mencionados)
            # Confirma se realmente houve algum match de token na busca de mapa
            has_match = False
            for p in produtos_do_mapa:
                texto_p = texto_produto(p)
                if any(token_match(texto_p, token) for token in tokens_busca):
                    has_match = True
                    break
            if not has_match:
                produtos_do_mapa = []

        # 2. Se não encontrou correspondência na memória, faz a busca segmentada no banco de dados
        if not produtos_do_mapa:
            palavras_busca = tokens_de_busca(texto_baixo) if em_ingles() else extrair_palavras_busca(texto_baixo)
            termos_excluir = {"mapa", "localizacao", "caminho", "onde", "fica", "ficar", "como", "chegar", "ir", "para", "sessao", "corredor", "ver", "mostra", "mostrar", "me", "rotas", "rota"}
            palavras_filtradas = [p for p in palavras_busca if p not in termos_excluir]
            
            # Usar buscar_produtos_por_segmentos para respeitar os múltiplos produtos (ex: "camisa e calça")
            busca_seg = buscar_produtos_por_segmentos(texto_baixo, palavras_validas=palavras_filtradas) if palavras_filtradas else None
            resultados = busca_seg["produtos"] if (busca_seg and busca_seg.get("produtos")) else []
            if resultados:
                disponiveis = [p for p in resultados if not p.get("_esgotado")]
                # Uma parada por secao, para o trajeto passar por todas as pecas pedidas
                produtos_do_mapa = produtos_por_secao(disponiveis)

        if produtos_do_mapa:
            memoria["ultimos_produtos"] = produtos_do_mapa
            memoria["assunto_ativo"] = "produto"
            memoria["produtos_pendentes_confirmacao"] = []
            for p in produtos_do_mapa:
                memoria["produtos_mencionados"][p["id"]] = p
            
            produtos_rota = produtos_por_secao(produtos_do_mapa)
            resposta = montar_resposta_mapa(produtos_do_mapa, idioma) # Mostra a contagem real de produtos no texto
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
            
            acao_mapa = "ABRIR_ROTAS" if len(produtos_rota) > 1 else "ABRIR_MAPA"
            return {"resposta": resposta, "resultados": produtos_rota, "acao": acao_mapa}

    if is_pedido_catalogo_por_genero(texto_baixo):
        return await responder_catalogo_por_genero(pergunta, idioma)

    if is_pedido_catalogo_geral(texto_baixo):
        return await responder_catalogo_geral(pergunta, idioma)

    if is_pedido_por_occasiao(texto_baixo):
        return await responder_por_occasiao(pergunta, idioma)

    tokens_citados = tokens_de_busca(texto_baixo)
    if (
        precisa_escolher_por_peca(produtos_pendentes) and expressa_preferencia(texto_baixo) and "?" not in texto_baixo
        and obter_tipo_segmento(tokens_citados) and any(e_atributo(t) for t in tokens_citados)
    ):
        # "Gostei da camisa preta" sem camisa preta na tela: procura a peca citada
        analise = {"intencao": "NOVA_BUSCA", "palavras_chave": tokens_citados}
    else:
        analise = await classificar_intencao(pergunta, idioma)
    intencao = analise.get("intencao", "OUTROS")
    palavras = analise.get("palavras_chave", [])

    if intencao == "ENCERRAR":
        return encerrar(idioma) if perguntou_se_quer_mais else perguntar_antes_de_encerrar(idioma)

    pedido_mapa_explicito = is_pedido_mapa(texto_baixo)
    intencao_mapa_valida = (
        intencao == "IR_PARA_MAPA"
        and (pedido_mapa_explicito or not is_confirmacao_positiva(texto_baixo))
    )
    if intencao == "IR_PARA_MAPA" and not intencao_mapa_valida:
        intencao = "OUTROS"

    if produtos_memoria and (intencao_mapa_valida or pedido_mapa_explicito):
        memoria["produtos_pendentes_confirmacao"] = []
        # Usa todos os produtos já mencionados na sessão, não só os últimos
        todos_mencionados = list(memoria["produtos_mencionados"].values())
        pool_mapa = todos_mencionados if (is_pedido_resumo_rotas(texto_baixo) or menciona_todos_os_produtos(texto_baixo)) else produtos_memoria
        produtos_mapa = selecionar_produtos_para_mapa(texto_baixo, produtos_memoria)
        
        # Verifica se o usuário citou algum dos produtos especificamente
        citou_produto_especifico = False
        if len(produtos_memoria) > 1:
            palavras_req = palavras_da_frase(texto_baixo)
            for prod in produtos_memoria:
                nome_partes = [normalizar_texto(p) for p in prod["nome"].lower().split()]
                if any(p in palavras_req for p in nome_partes):
                    citou_produto_especifico = True
                    break

        # Se a frase é genérica/afirmativa, mostra todas as seções da sessão
        if (
            is_confirmacao_positiva(texto_baixo)
            or is_pedido_resumo_rotas(texto_baixo)
            or menciona_todos_os_produtos(texto_baixo)
            or (len(produtos_memoria) > 1 and not citou_produto_especifico)
        ):
            produtos_mapa = pool_mapa
        produtos_rota = produtos_por_secao(produtos_mapa)
        if len(produtos_rota) > 1:
            resposta_texto = montar_resposta_mapa(produtos_rota, idioma)
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
            return {"resposta": resposta_texto, "resultados": produtos_rota, "acao": "ABRIR_ROTAS"}

        produto_mapa = produtos_rota[0] if produtos_rota else produtos_memoria[0]
        resposta_texto = montar_resposta_mapa([produto_mapa], idioma)
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
        return {"resposta": resposta_texto, "resultados": [produto_mapa], "acao": "ABRIR_MAPA"}

    if intencao == "SOBRE_PRODUTO" and not produtos_memoria:
        intencao = "NOVA_BUSCA"
        palavras = tokens_de_busca(texto_baixo) if em_ingles() else extrair_palavras_busca(texto_baixo)

    # "e em cinza?" logo depois de ver casacos: e a mesma peca em outra cor, nao conversa casual
    if intencao in ("OUTROS", "SOBRE_PRODUTO") and memoria.get("tipo_ativo"):
        tokens_frase = tokens_de_busca(texto_baixo)
        cores_citadas = [t for t in tokens_frase if t in CORES_CONHECIDAS]
        frase_curta = len(texto_baixo.split()) <= 5
        # Em SOBRE_PRODUTO so redireciona se a cor nao esta entre as pecas ja mostradas,
        # para nao atrapalhar perguntas como "quanto custa a preta?"
        cor_fora_da_tela = all(
            not any(token_match(texto_produto(p), cor) for p in produtos_memoria) for cor in cores_citadas
        )
        if (
            cores_citadas and frase_curta
            and (intencao == "OUTROS" or cor_fora_da_tela)
            and not any(obter_tipo_segmento([t]) for t in tokens_frase)
        ):
            intencao = "NOVA_BUSCA"
            palavras = cores_citadas

    print(f"Intencao: {intencao} | Palavras: {palavras}")

    if intencao == "NOVA_BUSCA":
        texto_busca_ativa = extrair_trecho_busca_ativa(texto_baixo)
        palavras_ativas = limpar_tokens_busca(extrair_palavras_busca(texto_busca_ativa))
        if texto_busca_ativa != texto_baixo and any(
            p in TIPOS_CONHECIDOS or (len(p) > 3 and p.endswith("s") and p[:-1] in TIPOS_CONHECIDOS)
            for p in palavras_ativas
        ):
            texto_baixo = texto_busca_ativa
            palavras = palavras_ativas

        # A IA pode devolver "calça", "Calças" ou "pants": normaliza antes de comparar com os tipos
        palavras = limpar_tokens_busca(" ".join(str(p) for p in palavras).split()) or palavras

        # "quero preta" depois de ver camisas continua falando de camisas
        herdados = tipos_herdados(palavras)
        if herdados:
            texto_baixo = " e ".join(f"{tipo} {texto_baixo}" for tipo in herdados)
            pergunta = f"{pergunta} {' '.join(herdados)}"
            palavras = palavras + herdados
            print(f"[Contexto] Herdando tipo ativo: {herdados}. Nova pergunta: {pergunta}")

        busca_segmentada = buscar_produtos_por_segmentos(texto_baixo, palavras_validas=palavras)
        if busca_segmentada and busca_segmentada.get("produtos"):
            disponiveis = busca_segmentada["produtos"]
            memoria["ultimos_produtos"] = disponiveis
            memoria["assunto_ativo"] = "produto"
            memoria["produtos_pendentes_confirmacao"] = disponiveis
            for p in disponiveis:
                memoria["produtos_mencionados"][p["id"]] = p
            if disponiveis:
                tipo_val = disponiveis[0].get("tipo")
                memoria["tipo_ativo"] = normalizar_texto(tipo_val) if tipo_val else None

            resposta = montar_resposta_busca_natural(disponiveis, busca_segmentada.get("faltas", []), idioma)
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
            return {"resposta": resposta, "resultados": disponiveis, "acao": "MOSTRAR_PRODUTOS"}
        if busca_segmentada and busca_segmentada.get("faltas"):
            memoria["ultimos_produtos"] = []
            memoria["assunto_ativo"] = None
            memoria["produtos_pendentes_confirmacao"] = []
            resposta = montar_resposta_busca_natural([], busca_segmentada.get("faltas", []), idioma)
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
            return {"resposta": resposta, "resultados": [], "acao": "NENHUM"}

        resultados = buscar_produtos_sql(palavras)
        if resultados:
            # Verifica se são produtos esgotados
            esgotados = [p for p in resultados if p.get("_esgotado")]
            disponiveis = [p for p in resultados if not p.get("_esgotado")]

            if esgotados and not disponiveis:
                # Produto existe mas está esgotado
                nomes = ", ".join(p["nome"] for p in esgotados[:2])
                contexto = (
                    f"ATENÇÃO: O(s) produto(s) '{nomes}' exist(e/m) no catálogo MAS ESTÁ(ÃO) ESGOTADO(S) (estoque = 0). "
                    f"Informe ao usuário de forma gentil que o produto está esgotado no momento e ofereça ajuda para encontrar outra opção."
                )
                todos_prods = mencionados_para_ia()
                resposta = await perguntar_llm(
                    pergunta,
                    contexto_produtos=contexto,
                    idioma=idioma,
                    historico=memoria["historico_conversas"][:-1],
                    todos_produtos=todos_prods,
                )
                memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
                return {"resposta": resposta, "resultados": [], "acao": "NENHUM"}

            # Produtos com estoque disponível — fluxo normal
            memoria["ultimos_produtos"] = disponiveis[:3]
            memoria["assunto_ativo"] = "produto"
            memoria["produtos_pendentes_confirmacao"] = disponiveis[:3]
            for p in disponiveis[:3]:
                memoria["produtos_mencionados"][p["id"]] = p
            if disponiveis:
                tipo_val = disponiveis[0].get("tipo")
                memoria["tipo_ativo"] = normalizar_texto(tipo_val) if tipo_val else None

            contexto = "Produtos encontrados no banco de dados:\n" + "\n---\n".join(
                [formatar_produto_para_contexto(p) for p in disponiveis[:3]]
            )
            todos_prods = mencionados_para_ia()
            if len(disponiveis[:3]) > 1:
                resposta = montar_resposta_busca_natural(disponiveis[:3], idioma=idioma)
            else:
                resposta = await perguntar_llm(
                    pergunta,
                    contexto_produtos=contexto,
                    idioma=idioma,
                    historico=memoria["historico_conversas"][:-1],
                    todos_produtos=todos_prods
                )
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
            return {"resposta": resposta, "resultados": disponiveis[:3], "acao": "MOSTRAR_PRODUTOS"}


        memoria["ultimos_produtos"] = []
        memoria["assunto_ativo"] = None
        memoria["produtos_pendentes_confirmacao"] = []
        if is_pedido_por_occasiao(texto_baixo) or is_pedido_catalogo(texto_baixo):
            return await responder_por_occasiao(pergunta, idioma)

        resposta_base = "Nenhum produto encontrado no banco de dados com esses termos. Informe ao usuario."
        todos_prods = mencionados_para_ia()
        resposta = await perguntar_llm(
            pergunta,
            contexto_produtos=resposta_base,
            idioma=idioma,
            historico=memoria["historico_conversas"][:-1],
            todos_produtos=todos_prods
        )
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
        return {"resposta": resposta, "resultados": [], "acao": "NENHUM"}

    if intencao == "SOBRE_PRODUTO":
        produtos_relevantes = []
        palavras_pergunta_norm = palavras_da_frase(texto_baixo)
        
        # 1. Busca primeiro nos produtos já mencionados na sessão
        for produto in memoria.get("produtos_mencionados", {}).values():
            nome_partes = [normalizar_texto(p) for p in produto["nome"].lower().split()]
            if any(parte in palavras_pergunta_norm for parte in nome_partes):
                if produto["id"] not in [p["id"] for p in produtos_relevantes]:
                    produtos_relevantes.append(produto)

        # 2. Pergunta sobre o que já está na tela ("Gostei. Quais tamanhos tem?"): responde só sobre
        #    esses produtos. Buscar no banco com as palavras da frase trazia outras peças para a tela.
        tipos_citados = {
            obter_tipo_segmento([t]) for t in tokens_de_busca(texto_baixo)
        } - {None}
        cita_outra_peca = any(
            not any(token_match(texto_produto(p), tipo) for p in produtos_memoria) for tipo in tipos_citados
        )
        if not produtos_relevantes and produtos_memoria and not cita_outra_peca:
            produtos_relevantes = list(produtos_memoria)

        # 3. Se não achou nos mencionados, busca no banco pelas palavras-chave da intenção
        if not produtos_relevantes:
            palavras_busca = palavras if palavras else extrair_palavras_busca(texto_baixo)
            resultados_db = buscar_produtos_sql(palavras_busca) if palavras_busca else []
            if resultados_db:
                disponiveis = [p for p in resultados_db if not p.get("_esgotado")]
                if disponiveis:
                    memoria["ultimos_produtos"] = disponiveis[:3]
                    memoria["assunto_ativo"] = "produto"
                    memoria["produtos_pendentes_confirmacao"] = disponiveis[:3]
                    for p in disponiveis[:3]:
                        memoria["produtos_mencionados"][p["id"]] = p
                    produtos_relevantes = disponiveis[:3]
        else:
            # Atualiza os últimos produtos e pendentes com a seleção relevante filtrada da pergunta
            memoria["ultimos_produtos"] = produtos_relevantes
            memoria["produtos_pendentes_confirmacao"] = produtos_relevantes

        final_context = produtos_relevantes if produtos_relevantes else produtos_memoria
        return await responder_sobre_produtos(pergunta, final_context, idioma)

    if intencao_mapa_valida:
        if produtos_memoria:
            todos_mencionados = list(memoria["produtos_mencionados"].values())
            pool_mapa = todos_mencionados if (is_pedido_resumo_rotas(texto_baixo) or menciona_todos_os_produtos(texto_baixo)) else produtos_memoria
            produtos_mapa = selecionar_produtos_para_mapa(texto_baixo, produtos_memoria)
            
            # Verifica se o usuário citou algum dos produtos especificamente
            citou_produto_especifico = False
            if len(produtos_memoria) > 1:
                palavras_req = palavras_da_frase(texto_baixo)
                for prod in produtos_memoria:
                    nome_partes = [normalizar_texto(p) for p in prod["nome"].lower().split()]
                    if any(p in palavras_req for p in nome_partes):
                        citou_produto_especifico = True
                        break

            if (
                is_confirmacao_positiva(texto_baixo)
                or is_pedido_resumo_rotas(texto_baixo)
                or menciona_todos_os_produtos(texto_baixo)
                or (len(produtos_memoria) > 1 and not citou_produto_especifico)
            ):
                produtos_mapa = pool_mapa
            produtos_rota = produtos_por_secao(produtos_mapa)
            if len(produtos_rota) > 1:
                resposta_texto = f"Mostrando {len(produtos_rota)} rotas no mapa." if idioma == "pt" else f"Showing {len(produtos_rota)} routes on the map."
                memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
                return {"resposta": resposta_texto, "resultados": produtos_rota, "acao": "ABRIR_ROTAS"}

            produto_mapa = produtos_rota[0] if produtos_rota else produtos_memoria[0]
            resposta_texto = "Mostrando o caminho no mapa." if idioma == "pt" else "Showing the route on the map."
            memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
            return {"resposta": resposta_texto, "resultados": [produto_mapa], "acao": "ABRIR_MAPA"}

        resposta_texto = "Qual produto voce gostaria de ver no mapa?" if idioma == "pt" else "Which product would you like to see on the map?"
        memoria["historico_conversas"].append({"role": "assistant", "content": resposta_texto})
        return {"resposta": resposta_texto, "resultados": [], "acao": "NENHUM"}

    if intencao != "OUTROS" and produtos_memoria:
        return await responder_sobre_produtos(pergunta, produtos_memoria, idioma)

    contexto = (
        "Conversa casual ou duvida geral. Responda naturalmente como assistente de uma loja de roupas. "
        f"A loja tem produtos cadastrados destes tipos: {', '.join(tipos_do_catalogo())}. "
        "Nunca diga que a loja nao tem produtos; se fizer sentido, ofereca ajuda para encontrar um deles."
    )
    todos_prods = mencionados_para_ia()
    resposta = await perguntar_llm(
        pergunta,
        contexto_produtos=contexto,
        idioma=idioma,
        historico=memoria["historico_conversas"][:-1],
        todos_produtos=todos_prods
    )
    memoria["historico_conversas"].append({"role": "assistant", "content": resposta})
    return {"resposta": resposta, "resultados": [], "acao": "NENHUM"}

