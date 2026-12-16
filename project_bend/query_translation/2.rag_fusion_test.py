from pathlib import Path
import sys
import time
from dotenv import load_dotenv

# Resolve project_bend/ and repo root so imports and .env work from any working directory.
BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Load root .env before importing `main`, which initializes QdrantClient at import time.
load_dotenv(dotenv_path=ROOT_DIR / ".env")

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from main import Indexing, Query_translation


def run_rag_fusion_pipeline(
    user_query: str,
    yt_url: str | None = None,
    top_k: int = 5,
) -> None:
    """Run and trace the full RAG-Fusion pipeline step by step."""
    timings: dict[str, float] = {}
    pipeline_start = time.perf_counter()

    # ==========================================================
    # STEP 0 (OPTIONAL): INDEX YOUTUBE VIDEO
    # ==========================================================
    if yt_url:
        print("\n" + "=" * 70)
        print("STEP 0: INDEXING YOUTUBE VIDEO")
        print("=" * 70)
        t0 = time.perf_counter()
        indexer = Indexing(url=yt_url)
        indexer.embed_and_store_data()
        timings["Indexing"] = time.perf_counter() - t0
        print(f"Video ID: {indexer.video_id}")

    # ==========================================================
    # INITIALIZATION: LOAD MODELS & VECTOR STORE
    # ==========================================================
    print("\n" + "=" * 70)
    print("INITIALIZING QUERY TRANSLATION & RETRIEVAL COMPONENTS")
    print("=" * 70)
    t0 = time.perf_counter()
    qt = Query_translation()
    timings["Init"] = time.perf_counter() - t0
    print(f"Initialized in {timings['Init']:.2f}s")

    # ==========================================================
    # STEP 1: MULTI-QUERY GENERATION
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 1: MULTI-QUERY GENERATION")
    print("=" * 70)
    print(f"Original Query: {user_query}\n")
    t0 = time.perf_counter()
    multi_query_list = qt.multi_query_generator(user_query)
    timings["Multi-Query Gen"] = time.perf_counter() - t0

    print(f"Generated {len(multi_query_list)} queries:")
    for idx, q in enumerate(multi_query_list, start=1):
        print(f"  {idx}. {q}")

    # ==========================================================
    # STEP 2: BATCH HYBRID RETRIEVAL (RAW)
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 2: BATCH HYBRID RETRIEVAL (RAW)")
    print("=" * 70)
    t0 = time.perf_counter()
    docs_per_query = qt.multi_query_retriever(multi_query_list)
    timings["Batch Retrieval"] = time.perf_counter() - t0

    total_raw_chunks = 0
    for idx, (query, docs) in enumerate(zip(multi_query_list, docs_per_query), start=1):
        total_raw_chunks += len(docs)
        print(f"  Query {idx} -> retrieved {len(docs)} chunks | {query}")
    print(f"\nTotal raw chunks retrieved across all queries: {total_raw_chunks}")

    # ==========================================================
    # STEP 3: RECIPROCAL RANK FUSION (RRF)
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 3: RECIPROCAL RANK FUSION (RRF)")
    print("=" * 70)
    t0 = time.perf_counter()
    fused_docs = qt.reci_rank_fusion(docs_per_query)
    timings["RRF Fusion"] = time.perf_counter() - t0

    duplicates_collapsed = total_raw_chunks - len(fused_docs)
    print(
        f"Unique fused chunks: {len(fused_docs)} "
        f"(collapsed {duplicates_collapsed} duplicates from {total_raw_chunks} raw chunks)\n"
    )

    preview_limit = min(10, len(fused_docs))
    print(f"Top {preview_limit} fused chunks preview:")
    for idx, doc in enumerate(fused_docs[:preview_limit], start=1):
        doc_id = doc.metadata.get("_id", "N/A")
        video_id = doc.metadata.get("video_id", "N/A")
        preview = " ".join(doc.page_content.split())[:180]
        print(f"  [{idx}] _id={doc_id} | video_id={video_id}")
        print(f"      {preview}...")

    top_fused_docs = fused_docs[:top_k]
    print(f"\nTop {len(top_fused_docs)} fused chunks sent to LLM:\n")
    for idx, doc in enumerate(top_fused_docs, start=1):
        doc_id = doc.metadata.get("_id", "N/A")
        video_id = doc.metadata.get("video_id", "N/A")
        print(f"--- Fused Chunk {idx} (_id={doc_id} | video_id={video_id}) ---")
        print(doc.page_content)
        print()

    # ==========================================================
    # STEP 4: FINAL ANSWER GENERATION
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 4: FINAL ANSWER GENERATION")
    print("=" * 70)
    t0 = time.perf_counter()
    context_texts = [
        doc.page_content if hasattr(doc, "page_content") else str(doc)
        for doc in top_fused_docs
    ]
    system_prompt = PromptTemplate(
        template=(
            "read the user query : {query} and asnwer only from the provided context "
            "(as much as present in the context) : {context}, if the context is not present, "
            "just ploitely refuse that you can't answer this question currently, never ever "
            "give made up or unverified answers wrt the context to the consumer"
        ),
        input_variables=["query", "context"],
    )
    llm = ChatGoogleGenerativeAI(
        model="gemma-4-26b-a4b-it",
        temperature=0.5,
    )
    answer_chain = system_prompt | llm | StrOutputParser()
    final_answer = answer_chain.invoke(
        {
            "query": user_query,
            "context": context_texts,
        }
    )
    timings["Final LLM Answer"] = time.perf_counter() - t0
    timings["Total"] = time.perf_counter() - pipeline_start

    print("Final Answer:\n")
    print(final_answer)

    # ==========================================================
    # TIMING SUMMARY
    # ==========================================================
    print("\n" + "=" * 70)
    print("TIMING SUMMARY")
    print("=" * 70)
    for stage, elapsed in timings.items():
        print(f"  {stage:<20}: {elapsed:.2f}s")


if __name__ == "__main__":
    yt_url_input = input("YouTube URL (press Enter to skip indexing): ").strip() or None
    question_input = input("Enter your question: ").strip()

    if not question_input:
        raise ValueError("Question cannot be empty.")

    run_rag_fusion_pipeline(user_query=question_input, yt_url=yt_url_input)
