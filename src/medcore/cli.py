from __future__ import annotations

import asyncio

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from medcore.retrieval.service import create_retrieval_service
from medcore.schemas.pubmed import EvidenceLevel, SearchFilters

app = typer.Typer(help="MedCore CLI — High-precision PubMed ingestion & EBM retrieval")
console = Console()


@app.command()
def ingest(
    term: str = typer.Argument(..., help="PubMed query term (e.g. 'septic shock norepinephrine')"),
    retmax: int = typer.Option(30, "--retmax", "-n", help="Max articles to fetch from NCBI"),
    mindate: str | None = typer.Option(None, "--mindate", help="Start date YYYY/MM/DD"),
) -> None:
    """Fetch live articles from NCBI PubMed and index into local MedCore store."""
    svc = create_retrieval_service()
    console.print(f"[cyan]Fetching up to {retmax} PubMed articles for:[/cyan] {term}")
    articles = asyncio.run(svc.ingest_by_query(term=term, retmax=retmax, mindate=mindate))
    console.print(
        f"[green]Ingested {len(articles)} articles.[/green] "
        f"Total corpus size: [bold]{svc.store.count_articles()}[/bold]"
    )


@app.command()
def search(
    query: str = typer.Argument(..., help="Clinician query in Chinese or English"),
    top_k: int = typer.Option(8, "--top-k", "-k", help="Number of ranked hits to show"),
    year_gte: int | None = typer.Option(None, "--year-gte", help="Minimum publication year"),
    evidence: list[EvidenceLevel] | None = typer.Option(
        None, "--evidence", "-e", help="Filter by evidence level (guideline, meta_analysis, rct...)"
    ),
    live_backfill: bool = typer.Option(
        False, "--live", help="Automatically backfill from live PubMed if local recall is sparse"
    ),
    include_animals: bool = typer.Option(
        False, "--include-animals", help="Include preclinical animal / veterinary studies"
    ),
) -> None:
    """Run 5-stage precision medical search with EBM reranking."""
    svc = create_retrieval_service()
    filters = SearchFilters(
        year_gte=year_gte,
        evidence_levels=evidence or [],
        humans_only=not include_animals,
    )
    res = asyncio.run(
        svc.search(
            query=query,
            top_k=top_k,
            filters=filters,
            live_backfill=live_backfill,
        )
    )

    console.print(
        f"[bold]Query Plan ({res.plan.planner_mode}):[/bold] EN='{res.plan.english_query}' | "
        f"MeSH={res.plan.mesh_terms} | Filters={res.plan.filters.model_dump(exclude_none=True)}"
    )
    console.print(
        f"Candidates: {res.total_candidates} | Backfilled: {res.live_backfill_count} | "
        f"Corpus: {res.metadata.get('corpus_size')}"
    )

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("#", width=3)
    table.add_column("PMID", width=10)
    table.add_column("Year", width=6)
    table.add_column("Evidence", width=14)
    table.add_column("Journal", width=22)
    table.add_column("Score", width=8)
    table.add_column("Title")

    for hit in res.hits:
        art = hit.article
        table.add_row(
            str(hit.citation_id),
            art.pmid,
            str(art.pub_year or "-"),
            art.evidence_level.value,
            (art.journal_iso or art.journal)[:22],
            f"{hit.score.final_score:.3f}",
            art.title[:100],
        )
    console.print(table)


@app.command()
def stats() -> None:
    """Show local MedCore corpus status."""
    svc = create_retrieval_service()
    console.print(
        {
            "storage_backend": svc.settings.storage_backend,
            "sqlite_path": str(svc.settings.sqlite_path),
            "corpus_size": svc.store.count_articles(),
            "llm_planner_enabled": svc.settings.has_llm,
            "vector_enabled": svc.settings.has_embedding,
            "rerank_enabled": svc.settings.has_rerank,
        }
    )


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8000, "--port"),
) -> None:
    """Start the FastAPI retrieval server."""
    uvicorn.run("medcore.api.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    app()
