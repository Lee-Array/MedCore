from __future__ import annotations

import re

from medcore.schemas.pubmed import PubMedArticle
from medcore.tools.exporters import articles_to_ris

CITATION_STYLES = ("vancouver", "ama", "gbt7714", "apa", "bibtex", "ris")


def _clean_title(title: str) -> str:
    return title.strip().rstrip(".")


def _format_authors(authors: list[str], max_authors: int = 6, et_al: str = "et al.") -> str:
    if not authors:
        return "Anonymous"
    if len(authors) <= max_authors:
        return ", ".join(authors)
    return f"{', '.join(authors[:max_authors])}, {et_al}"


def format_single_citation(article: PubMedArticle, style: str = "vancouver", index: int | None = None) -> str:
    """Format a verified biomedical article into standard academic citation styles."""
    st = style.strip().lower()
    title = _clean_title(article.title)
    journal = article.journal_iso or article.journal or "Unknown Journal"
    year = str(article.pub_year or "n.d.")
    doi_part = f" doi:{article.doi}." if article.doi else ""
    prefix = f"[{index}] " if index is not None else ""

    if st == "vancouver":
        au = _format_authors(article.authors, max_authors=6, et_al="et al.")
        pmid_part = f" PMID: {article.pmid}." if article.pmid.isdigit() else ""
        return f"{prefix}{au}. {title}. {journal}. {year}.{doi_part}{pmid_part}".strip()

    if st == "ama":
        au = _format_authors(article.authors, max_authors=3, et_al="et al")
        return f"{prefix}{au}. {title}. *{journal}*. {year}.{doi_part}".strip()

    if st == "gbt7714":
        au = _format_authors(article.authors, max_authors=3, et_al="et al")
        doi_gb = f" DOI:{article.doi}." if article.doi else ""
        return f"{prefix}{au}. {title}[J]. {journal}, {year}.{doi_gb}".strip()

    if st == "apa":
        au = _format_authors(article.authors, max_authors=6, et_al="et al.")
        doi_url = f" https://doi.org/{article.doi}" if article.doi else ""
        return f"{prefix}{au} ({year}). {title}. *{journal}*.{doi_url}".strip()

    if st == "bibtex":
        first_author = re.sub(r"[^A-Za-z0-9]", "", (article.authors[0].split()[0] if article.authors else "medcore")).lower()
        key = f"{first_author}{year}_{re.sub(r'[^A-Za-z0-9]', '', article.pmid)}"
        au_bib = " and ".join(article.authors) if article.authors else "Anonymous"
        lines = [
            f"@article{{{key},",
            f"  title = {{{title}}},",
            f"  author = {{{au_bib}}},",
            f"  journal = {{{journal}}},",
            f"  year = {{{year}}},",
        ]
        if article.doi:
            lines.append(f"  doi = {{{article.doi}}},")
        if article.pmid.isdigit():
            lines.append(f"  pmid = {{{article.pmid}}},")
        lines.append("}")
        return "\n".join(lines)

    if st == "ris":
        return articles_to_ris([article]).strip()

    raise ValueError(f"Unsupported citation style: {style}. Supported: {', '.join(CITATION_STYLES)}")


def format_bibliography(articles: list[PubMedArticle], style: str = "vancouver") -> list[dict[str, str]]:
    """Format a list of articles into numbered, copy-ready citations."""
    st = style.strip().lower()
    use_index = st in {"vancouver", "ama", "gbt7714"}
    return [
        {
            "pmid": art.pmid,
            "doi": art.doi or "",
            "title": art.title,
            "source": art.source,
            "formatted": format_single_citation(art, style=st, index=idx if use_index else None),
        }
        for idx, art in enumerate(articles, start=1)
    ]
