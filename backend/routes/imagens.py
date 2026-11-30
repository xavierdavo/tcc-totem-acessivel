"""Foto de cada produto, guardada no banco e enviada pelo painel admin."""
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from services.db_service import obter_imagem_produto

router = APIRouter(tags=["Imagens"])


@router.get("/imagens/produto/{produto_id}")
def imagem_produto(produto_id: int):
    imagem = obter_imagem_produto(produto_id)
    if not imagem:
        raise HTTPException(status_code=404, detail="Produto sem foto enviada.")
    # A URL salva no produto leva ?v=<data do envio>, entao trocar a foto muda a URL
    # e o cache longo nao segura a foto antiga
    return Response(
        content=imagem["conteudo"],
        media_type=imagem["mime"],
        headers={"Cache-Control": "public, max-age=604800"},
    )
