"""Regressoes encontradas pela avaliacao de conversas (avaliacao/avaliar_conversas.py)."""
import asyncio

import httpx

from services import llm_service, pipeline_service as ps


def test_conjuncao_mas_nao_vira_masculino():
    assert ps.detectar_genero("gostei da saia, mas vocês têm boné?".split()) is None
    assert ps.detectar_genero("bermuda masculina".split()) == "mas"
    assert ps.detectar_genero("a dress for women".split()) == "fem"


def test_erros_de_transcricao_em_nomes_de_pecas():
    assert ps.corrigir_tipo_transcrito("teins") == "tenis"
    assert ps.corrigir_tipo_transcrito("cauca") == "calca"
    # palavras comuns nao podem virar peca de roupa
    for palavra in ["sair", "tenho", "vestir", "casal"]:
        assert ps.corrigir_tipo_transcrito(palavra) == palavra


def test_busca_em_ingles_usa_termos_do_catalogo():
    assert set(ps.limpar_tokens_busca("do you have a white shirt".split())) == {"branco", "camisa"}


def test_jeans_no_nome_vem_antes_de_jeans_na_descricao():
    ps.limpar_memoria("teste-jeans")
    ps.usar_sessao("teste-jeans")
    busca = ps.buscar_produtos_por_segmentos("quero uma camisa branca feminina e uma calca jeans feminina")
    nomes = [p["nome"] for p in busca["produtos"]]
    calcas = [nome for nome in nomes if nome.startswith("Calça")]
    assert calcas[0] == "Calça Jeans Feminina"


def test_pergunta_aberta_sobre_o_catalogo():
    assert ps.is_pedido_catalogo_geral("o que vocês têm aí?")
    assert ps.is_pedido_catalogo_geral("what do you have?")
    assert not ps.is_pedido_catalogo_geral("o que tem de camisa?")


def test_quero_pagar_depois_de_escolher_leva_ao_caixa():
    async def conversa():
        ps.limpar_memoria("teste-pagar")
        await ps.pipeline_processar("quero um boné", sessao_id="teste-pagar")
        await ps.pipeline_processar("gostei do azul", sessao_id="teste-pagar")
        return await ps.pipeline_processar("quero pagar", sessao_id="teste-pagar")

    resposta = asyncio.run(conversa())
    assert resposta["acao"] == "ABRIR_ROTAS"
    assert any(r.get("id") == "caixa" for r in resposta["resultados"])


def test_limite_da_groq_espera_e_tenta_de_novo(monkeypatch):
    chamadas = []

    class ClienteFalso:
        async def post(self, url, headers=None, json=None, timeout=None):
            chamadas.append(url)
            requisicao = httpx.Request("POST", url)
            if len(chamadas) == 1:
                return httpx.Response(429, headers={"retry-after": "0.01"}, request=requisicao)
            return httpx.Response(200, json={"ok": True}, request=requisicao)

    config = {"url": "https://exemplo/chat", "headers": {}}
    resposta = asyncio.run(llm_service.postar_groq(ClienteFalso(), config, {}))
    assert resposta.status_code == 200
    assert len(chamadas) == 2


def test_cor_no_masculino_acha_peca_no_feminino():
    ps.limpar_memoria("teste-cor")
    ps.usar_sessao("teste-cor")
    busca = ps.buscar_produtos_por_segmentos("camisa branco", palavras_validas=["camisa", "branco"])
    assert not busca["faltas"]
    assert all("Branca" in p["nome"] for p in busca["produtos"])


def test_pergunta_de_tamanho_nao_traz_outros_produtos(monkeypatch):
    async def fake_classificar(pergunta, idioma="pt"):
        if "tamanho" in pergunta.lower():
            return {"intencao": "SOBRE_PRODUTO", "palavras_chave": []}
        return {"intencao": "NOVA_BUSCA", "palavras_chave": ["camisa", "carro"]}

    async def fake_llm(pergunta, contexto_produtos=None, idioma="pt", historico=None, todos_produtos=None):
        return "Ela tem os tamanhos P, M, G e GG."

    monkeypatch.setattr(ps, "classificar_intencao", fake_classificar)
    monkeypatch.setattr(ps, "perguntar_llm", fake_llm)

    async def conversa():
        ps.limpar_memoria("teste-tamanho")
        await ps.pipeline_processar("eu quero uma camisa estampa carro", sessao_id="teste-tamanho")
        return await ps.pipeline_processar("Gostei. Quais tamanhos tem disponíveis?", sessao_id="teste-tamanho")

    resposta = asyncio.run(conversa())
    assert [p["nome"] for p in resposta["resultados"]] == ["Camisa Estampa Carro Masculina"]


def _conversa(sessao, falas):
    async def rodar():
        ps.limpar_memoria(sessao)
        resposta = None
        for fala in falas:
            resposta = await ps.pipeline_processar(fala, sessao_id=sessao)
        return resposta
    return asyncio.run(rodar())


def test_onde_pagar_com_um_produto_mostra_trajeto_produto_e_caixa():
    resposta = _conversa("teste-trajeto-caixa", ["quero o vestido vermelho", "e onde eu posso efetuar a compra?"])
    assert resposta["acao"] == "ABRIR_ROTAS"
    ids = [r.get("id") for r in resposta["resultados"]]
    assert ids[0] == 41 and ids[-1] == "caixa"
    assert "Vestido Vermelho Feminino" in resposta["resposta"]


def test_onde_pagar_sem_produto_definido_mostra_so_o_caixa():
    resposta = _conversa("teste-trajeto-so-caixa", ["onde fica o caixa?"])
    assert resposta["acao"] == "ABRIR_MAPA"
    assert [r.get("id") for r in resposta["resultados"]] == ["caixa"]


def test_provador_entra_entre_o_produto_e_o_caixa():
    resposta = _conversa("teste-trajeto-provador", ["quero o vestido vermelho", "quero experimentar no provador"])
    assert resposta["acao"] == "ABRIR_ROTAS"
    ids = [r.get("id") for r in resposta["resultados"]]
    assert ids == [41, "provador", "caixa"]
