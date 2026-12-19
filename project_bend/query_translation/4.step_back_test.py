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


def run_step_back_pipeline(user_query: str, yt_url: str | None = None) -> None:
    """Run and trace the full Step-Back RAG pipeline step by step."""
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
    # STEP 1: STEP-BACK QUERY GENERATION
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 1: STEP-BACK QUERY GENERATION")
    print("=" * 70)
    t0 = time.perf_counter()
    step_back_query = qt.step_back_query_generator(user_query)
    timings["Step-Back Query Gen"] = time.perf_counter() - t0

    print(f"Original Query : {user_query}")
    print(f"Step-Back Query: {step_back_query}")

    # ==========================================================
    # STEP 2: PARALLEL HYBRID RETRIEVAL (RAW)
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 2: PARALLEL HYBRID RETRIEVAL (RAW)")
    print("=" * 70)
    t0 = time.perf_counter()
    sb_retrieval_docs, raw_retrieval_docs = qt.retriever.batch(
        [step_back_query, user_query]
    )
    timings["Batch Retrieval"] = time.perf_counter() - t0

    print(f"Raw Query retrieved      : {len(raw_retrieval_docs)} chunks")
    print(f"Step-Back Query retrieved: {len(sb_retrieval_docs)} chunks")

    print("\nTop 5 Raw Query retrieval preview:")
    for idx, doc in enumerate(raw_retrieval_docs[:5], start=1):
        doc_id = doc.metadata.get("_id", "N/A")
        video_id = doc.metadata.get("video_id", "N/A")
        preview = " ".join(doc.page_content.split())[:140]
        print(f"  [{idx}] _id={doc_id} | video_id={video_id}")
        print(f"      {preview}...")

    print("\nTop 5 Step-Back Query retrieval preview:")
    for idx, doc in enumerate(sb_retrieval_docs[:5], start=1):
        doc_id = doc.metadata.get("_id", "N/A")
        video_id = doc.metadata.get("video_id", "N/A")
        preview = " ".join(doc.page_content.split())[:140]
        print(f"  [{idx}] _id={doc_id} | video_id={video_id}")
        print(f"      {preview}...")

    # ==========================================================
    # STEP 3: CROSS-ENCODER RERANKING (POST-RERANK TOP-5 EACH)
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 3: CROSS-ENCODER RERANKING (POST-RERANK TOP-5 EACH)")
    print("=" * 70)
    t0 = time.perf_counter()
    reranked_sb_docs = qt.rerank_topk(sb_retrieval_docs, step_back_query)
    reranked_raw_docs = qt.rerank_topk(raw_retrieval_docs, user_query)
    timings["Reranking"] = time.perf_counter() - t0

    overlap_count = len(set(reranked_sb_docs) & set(reranked_raw_docs))
    print(
        f"Overlap between top-{len(reranked_raw_docs)} Raw chunks and "
        f"top-{len(reranked_sb_docs)} Step-Back chunks: {overlap_count}\n"
    )

    print(f"Raw Query Chunks (top {len(reranked_raw_docs)}):\n")
    for idx, chunk_text in enumerate(reranked_raw_docs, start=1):
        print(f"--- Raw Chunk {idx} ---")
        print(chunk_text)
        print()

    print(f"Step-Back Background Chunks (top {len(reranked_sb_docs)}):\n")
    for idx, chunk_text in enumerate(reranked_sb_docs, start=1):
        print(f"--- Step-Back Chunk {idx} ---")
        print(chunk_text)
        print()

    # ==========================================================
    # STEP 4: FINAL ANSWER GENERATION (DUAL CONTEXT)
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 4: FINAL ANSWER GENERATION")
    print("=" * 70)
    t0 = time.perf_counter()
    system_prompt = PromptTemplate(
        template=(
            "You are answering a user's question strictly using only the two provided "
            "context sections below.\n"
            "If the context is not sufficient to answer the question, politely refuse "
            "and state that you cannot answer it currently. Never make up or include "
            "unverified facts outside the context.\n\n"
            "Original Question: {query}\n"
            "Step-Back Question (broader concept): {step_back_query}\n\n"
            "Specific Context (retrieved for the original question):\n"
            "{raw_context}\n\n"
            "Background Context (retrieved for the step-back question):\n"
            "{step_back_context}\n\n"
            "Using the background context for broader principles and the specific "
            "context for exact details, provide a clear and accurate answer."
        ),
        input_variables=[
            "query",
            "step_back_query",
            "raw_context",
            "step_back_context",
        ],
    )
    llm = ChatGoogleGenerativeAI(
        model="gemma-4-26b-a4b-it",
        temperature=0.5,
    )
    answer_chain = system_prompt | llm | StrOutputParser()
    final_answer = answer_chain.invoke(
        {
            "query": user_query,
            "step_back_query": step_back_query,
            "raw_context": "\n\n".join(reranked_raw_docs),
            "step_back_context": "\n\n".join(reranked_sb_docs),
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

    run_step_back_pipeline(user_query=question_input, yt_url=yt_url_input)
