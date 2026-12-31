"""The search_documents tool: finds the parts of Sample Store's policies that answer a question."""
import json

from pydantic import BaseModel, Field

from app.agent.agent import AgentState, Tool
from app.rag.documents import search
from app.rag.embeddings import Embedder


class SearchParams(BaseModel):
    query: str = Field(description="What to look for, in a few words")


def make_search_tool(embedder: Embedder) -> Tool:
    def run(params: SearchParams, state: AgentState) -> str:
        hits = search(params.query, embedder)
        for h in hits:
            source = {"document": h["document"], "section": h["section"], "quote": h["text"][:400]}
            if source not in state.sources:
                state.sources.append(source)
        if not hits:
            return "No matching documents were found."
        return json.dumps(hits)

    return Tool(
        name="search_documents",
        description="Search Sample Store's policy documents (returns, shipping, warranty, VIP, discounts, "
                    "payments, privacy, support hours) and get the best matching paragraphs.",
        params=SearchParams,
        run=run,
        rule="- For ANY question about store policies or rules (returns, refunds, shipping, delivery, warranty, "
             "VIP, discounts, payments, gift cards, privacy, support hours), ALWAYS call search_documents first, "
             "even if you think you know the answer: Sample Store's rules differ from other stores. Answer ONLY from "
             "the paragraphs it returns, quote the key number or rule exactly as written, and name the document. If "
             "they don't contain the answer, say you couldn't find it in the store's documents. Questions can need "
             "both tools.",
    )
