"""
Ingles do totem: traduz para a tela e para a voz os produtos (cadastrados em portugues) e
reconhece os pedidos mais comuns em ingles. O banco continua so em portugues.
"""
import re
import unicodedata


def _normalizar(texto):
    sem_acento = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(ch for ch in sem_acento if not unicodedata.combining(ch)).lower()


def texto_en(texto):
    """"I'll take it, please!" -> "ill take it please" (o STT varia aspas e pontuacao)."""
    sem_aspas = re.sub(r"['’`]", "", _normalizar(texto))
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", sem_aspas).split())


# ---------- Produtos ----------

TIPOS_EN = {
    "bone": "Cap", "vestido": "Dress", "casaco": "Coat", "camisa": "Shirt", "camiseta": "T-Shirt",
    "calca": "Pants", "bermuda": "Shorts", "tenis": "Sneakers", "sandalia": "Sandals", "saia": "Skirt",
    "oculos": "Glasses", "garrafa": "Bottle", "cinto": "Belt", "moletom": "Sweatshirt", "touca": "Beanie",
    "polo": "Polo", "bota": "Boots", "sapato": "Shoes", "calcado": "Shoes",
}

CORES_EN = {
    "preto": "Black", "preta": "Black", "branco": "White", "branca": "White", "vermelho": "Red",
    "vermelha": "Red", "azul": "Blue", "verde": "Green", "marrom": "Brown", "cinza": "Gray",
    "bege": "Beige", "jeans": "Denim", "xadrez": "Plaid", "amarelo": "Yellow", "amarela": "Yellow",
    "rosa": "Pink", "roxo": "Purple", "roxa": "Purple", "laranja": "Orange",
}

DETALHES_EN = {
    "social": "Dress", "termica": "Thermal", "couro": "Leather", "carro": "Car", "estampa": "Print",
    "estampada": "Printed", "estampado": "Printed", "sol": "Sun", "lisa": "Plain", "liso": "Plain",
    "longa": "Long", "longo": "Long", "curta": "Short", "curto": "Short", "beanie": "", "polo": "Polo",
}

GENEROS_EN = {
    "feminino": "Women's", "feminina": "Women's", "masculino": "Men's", "masculina": "Men's",
    "infantil": "Kids'", "unissex": "Unisex",
}

SECOES_EN = {
    "acessorios": "Accessories", "bermudas": "Shorts", "calcados": "Footwear", "calcas": "Pants",
    "camisas": "Shirts", "casacos": "Coats", "saias e vestidos": "Skirts and Dresses",
    "provadores": "Fitting Rooms", "caixas": "Checkouts",
}

NOMES_FIXOS_EN = {"provadores": "Fitting Rooms", "caixas": "Checkouts"}

TAMANHOS_EN = {"pp": "XS", "p": "S", "m": "M", "g": "L", "gg": "XL", "xg": "XXL", "unico": "One size"}


def traduzir_palavra(palavra):
    norm = _normalizar(palavra)
    for tabela in (TIPOS_EN, CORES_EN, DETALHES_EN, GENEROS_EN):
        if norm in tabela:
            return tabela[norm]
    if norm in TAMANHOS_EN:
        return TAMANHOS_EN[norm]
    return palavra


def traduzir_nome(nome):
    """"Camisa Social Branca Masculina" -> "Men's White Dress Shirt". Palavra desconhecida fica como esta."""
    norm = _normalizar(nome)
    if norm in NOMES_FIXOS_EN:
        return NOMES_FIXOS_EN[norm]

    tipo, genero, cores, detalhes = "", "", [], []
    for palavra in str(nome or "").split():
        p = _normalizar(palavra)
        if p in {"de", "da", "do", "com", "e"}:
            continue
        if not tipo and p in TIPOS_EN:
            tipo = TIPOS_EN[p]
        elif p in GENEROS_EN:
            genero = GENEROS_EN[p]
        elif p in CORES_EN:
            cores.append(CORES_EN[p])
        elif p in DETALHES_EN:
            # "Estampa Carro" -> "Car Print": a ordem em ingles e a inversa
            detalhes.insert(0, DETALHES_EN[p])
        else:
            detalhes.insert(0, palavra)
    if not tipo:
        return nome
    if "Sun" in detalhes and tipo == "Glasses":
        detalhes.remove("Sun")
        tipo = "Sunglasses"
    return " ".join(parte for parte in [genero, *cores, *detalhes, tipo] if parte)


def traduzir_secao(secao):
    return SECOES_EN.get(_normalizar(secao).strip(), secao)


def traduzir_tamanhos(tamanhos):
    return ", ".join(
        TAMANHOS_EN.get(_normalizar(t), t) for t in re.split(r"\s*[,;/|]\s*", str(tamanhos or "")) if t
    )


def com_traducao(produto):
    """Copia do produto com os campos *_en. Os originais ficam para o atendente e para a busca."""
    nome_en = traduzir_nome(produto.get("nome"))
    cor_en = traduzir_palavra(produto.get("cor") or "")
    tamanho_en = traduzir_tamanhos(produto.get("tamanho"))
    descricao_en = f"{nome_en}."
    if tamanho_en:
        descricao_en += f" Available in: {tamanho_en}."
    return {
        **produto,
        "nome_en": nome_en,
        "cor_en": cor_en,
        "tamanho_en": tamanho_en,
        "setor_en": traduzir_secao(produto.get("setor") or produto.get("categoria") or ""),
        "tipo_en": traduzir_palavra(produto.get("tipo") or ""),
        "descricao_en": descricao_en,
    }


# ---------- Pedidos em ingles ----------

_PEDIDOS_EN = {
    "sim": r"^(yes|yeah|yep|yup|sure|ok|okay|of course|please|yes please|sure please|yes i do|yes i would|"
           r"i would|id like that|show me|go ahead|lets go|great|perfect|sounds good)$",
    "gostei": r"^(yes|yeah|yes please|sure|perfect|great|both|i like (it|them|this|that|this one|that one|both|both of them)|"
              r"i love (it|them)|yes i like (it|them)|i want (it|them|this|that|this one|that one|both)|"
              r"(this|that) one|add (it|them)( to my list)?|sounds good)$",
    "nao": r"^(no|nope|nah|no thanks|no thank you|i dont like (it|them|any)|none|none of them|not really)$",
    "nada_mais": r"^(no|nope|nah|nothing|not really)$|\bno,? (thanks|thank you)\b|\bthats (all|it)\b|"
                 r"\bnothing else\b|\bim (good|done|fine|all set)\b|\ball (good|set|done)\b|"
                 r"\b(end|close|finish) (the |this )?session\b|\byou can (end|close|finish)\b",
    "mapa": r"\bmap\b|\bwhere\b|\bhow (do|can) i (get|go)\b|\blocation\b|\bdirections?\b|\bthe (way|route)\b|"
            r"\baisle\b|\btake me\b",
    "provador": r"\bfitting rooms?\b|\bchanging rooms?\b|\bdressing rooms?\b|\btry (it|them|this|that|these|those)? ?on\b",
    "caixa": r"\bcheckouts?\b|\bcashiers?\b|\bcash registers?\b|\bregisters?\b|\bwhere\b.*\bpay\b",
    # "I want to buy pants" e busca nova; so e compra quando fala do que ja esta na tela
    "compra": r"\b(ill|i will|i want to|id like to|i would like to) (buy|take|get|purchase) "
              r"(it|them|this|that|these|those|both)\b|"
              r"\b(i want to|id like to|i would like to|ready to|can i) (pay|check ?out)\b",
    "pagamento": r"\b(credit|debit) cards?\b|\bcards?\b|\bpay(ment|ments|ing)?\b|\binstallments?\b|\bcash\b",
    "atendente": r"\battendants?\b|\bassistants?\b|\bemployees?\b|\bstaff\b|\bsales ?(person|man|woman|clerk)\b|"
                 r"\b(talk|speak) (to|with) (someone|somebody|a person|a human)\b|\breal person\b|"
                 r"\bi need (some )?help$|\bcan (someone|somebody) help\b|\bcall (someone|somebody)\b",
    "mais_opcoes": r"\b(more|other|different) (options?|ones?|models?|styles?)\b|\bshow me more\b|\bsee more\b|"
                   r"\banything else like\b|\bany others?\b",
    "tudo": r"\b(all|both) (of )?(them|these|those)\b|\bboth\b|\beverything\b|\bshow them\b|\ball (the )?products\b",
    "preferencia": r"\bi (really )?(like|liked|love|loved|prefer|choose|want) the\b|\bill (take|have|go with) the\b|"
                   r"\bi (will|would) (take|like|prefer) the\b",
}


def pedido_en(pedido, texto):
    """O texto (em ingles) faz este pedido? Os nomes dos pedidos estao em _PEDIDOS_EN."""
    return bool(re.search(_PEDIDOS_EN[pedido], texto_en(texto)))
