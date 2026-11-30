from __future__ import annotations

from medcore.db.workspace_store import ConversationDetail
from medcore.schemas.pubmed import PubMedArticle


def articles_to_ris(articles: list[PubMedArticle]) -> str:
    """Export PubMedArticle list to standard EndNote / Zotero RIS format."""
    records: list[str] = []
    for art in articles:
        lines = ["TY  - JOUR"]
        lines.append(f"TI  - {art.title}")
        for author in art.authors:
            lines.append(f"AU  - {author}")
        if art.journal:
            lines.append(f"JO  - {art.journal}")
        if art.journal_iso:
            lines.append(f"J2  - {art.journal_iso}")
        if art.pub_year:
            lines.append(f"PY  - {art.pub_year}")
        if art.doi:
            lines.append(f"DO  - {art.doi}")
        if art.abstract:
            lines.append(f"AB  - {' '.join(art.abstract.split())}")
        for mesh in art.mesh_terms:
            lines.append(f"KW  - {mesh}")
        lines.append(f"AN  - {art.pmid}")
        if art.raw_url:
            lines.append(f"UR  - {art.raw_url}")
        lines.append("ER  - ")
        records.append("\n".join(lines))
    return "\n\n".join(records) + ("\n" if records else "")


def conversation_to_markdown(detail: ConversationDetail) -> str:
    """Export a clinician conversation and all verified citations as a clean Markdown report."""
    lines = [
        f"# {detail.conversation.title}",
        "",
        f"- 导出时间：{detail.conversation.updated_at}",
        f"- 对话 ID：`{detail.conversation.id}`",
        "",
        "---",
        "",
    ]
    for msg in detail.messages:
        role_label = "医生提问" if msg.role == "user" else "MedCore 循证回答"
        lines.append(f"## {role_label}")
        lines.append("")
        lines.append(msg.content)
        lines.append("")
        if msg.citations:
            lines.append("### 参考文献")
            for hit in msg.citations:
                art = hit.get("article", {})
                cid = hit.get("citation_id", "-")
                lines.append(
                    f"- [{cid}] {art.get('title', '')}. *{art.get('journal_iso') or art.get('journal', '')}* "
                    f"({art.get('pub_year') or '-'}). PMID: {art.get('pmid', '')} "
                    f"({art.get('raw_url', '')})"
                )
            lines.append("")
    return "\n".join(lines)
