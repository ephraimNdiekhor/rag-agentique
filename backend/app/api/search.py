from fastapi import APIRouter, HTTPException, status

from app.api.deps import RetrieverDep, build_filter
from app.ports.embeddings import EmbeddingError
from app.schemas.search import PassageOut, SearchRequest, SearchResponse

router = APIRouter(prefix="/search", tags=["search"])


@router.post("", response_model=SearchResponse)
def search(body: SearchRequest, retriever: RetrieverDep) -> SearchResponse:
    try:
        passages = retriever.retrieve(
            body.query,
            filters=build_filter(body.workspace_id, body.document_ids),
            top_k=body.top_k,
        )
    except EmbeddingError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": exc.code, "message": "Service d'embeddings indisponible"},
        ) from exc
    return SearchResponse(
        query=body.query,
        results=[
            PassageOut(
                chunk_id=p.chunk_id,
                document_id=p.document_id,
                filename=p.filename,
                page_start=p.page_start,
                page_end=p.page_end,
                score=p.score,
                content=p.content,
            )
            for p in passages
        ],
    )
