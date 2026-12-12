from pathlib import Path
import time
from dotenv import load_dotenv

# Load root .env before importing `main`, which initializes QdrantClient at import time.
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=ROOT_DIR / ".env")

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from main import Indexing, Query_translation


def run_mq_pipeline(user_query: str, yt_url: str | None = None) -> None:
    """Run and trace the full Multi-Query RAG pipeline step by step."""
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
    mq_chain = qt.prompt_mq | qt.structured_llm_mq
    response = mq_chain.invoke({"question": user_query})
    mq_list_final = response["mq_list"]
    timings["Multi-Query Gen"] = time.perf_counter() - t0

    print(f"Generated {len(mq_list_final)} queries:")
    for idx, q in enumerate(mq_list_final, start=1):
        print(f"  {idx}. {q}")

    # ==========================================================
    # STEP 2: BATCH HYBRID RETRIEVAL (RAW)
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 2: BATCH HYBRID RETRIEVAL (RAW)")
    print("=" * 70)
    t0 = time.perf_counter()
    results_per_query = qt.retriever.batch(
        mq_list_final,
        config={"max_concurrency": 5},
    )
    timings["Batch Retrieval"] = time.perf_counter() - t0

    total_raw_chunks = 0
    for idx, (query, docs) in enumerate(zip(mq_list_final, results_per_query), start=1):
        total_raw_chunks += len(docs)
        print(f"  Query {idx} -> retrieved {len(docs)} chunks | {query}")
    print(f"\nTotal raw chunks retrieved across all queries: {total_raw_chunks}")

    # ==========================================================
    # STEP 3: DEDUPLICATION (PRE-RERANK CHUNKS)
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 3: DEDUPLICATION (PRE-RERANK CHUNKS)")
    print("=" * 70)
    t0 = time.perf_counter()
    dedup_list = qt.deduplication(results_per_query)
    timings["Deduplication"] = time.perf_counter() - t0

    duplicates_removed = total_raw_chunks - len(dedup_list)
    print(
        f"Unique chunks: {len(dedup_list)} "
        f"(removed {duplicates_removed} duplicates from {total_raw_chunks} raw chunks)\n"
    )
    for idx, doc in enumerate(dedup_list, start=1):
        doc_id = doc.metadata.get("_id", "N/A")
        video_id = doc.metadata.get("video_id", "N/A")
        preview = " ".join(doc.page_content.split())[:200]
        print(f"  [{idx}] _id={doc_id} | video_id={video_id}")
        print(f"      {preview}...")

    # ==========================================================
    # STEP 4: CROSS-ENCODER RERANKING (POST-RERANK CHUNKS)
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 4: CROSS-ENCODER RERANKING (POST-RERANK CHUNKS)")
    print("=" * 70)
    t0 = time.perf_counter()
    re_ranked_list = qt.rerank_topk(dedup_list, user_query)
    timings["Reranking"] = time.perf_counter() - t0

    print(f"Top {len(re_ranked_list)} chunks after Cross-Encoder reranking:\n")
    for idx, chunk_text in enumerate(re_ranked_list, start=1):
        print(f"--- Post-Rerank Chunk {idx} ---")
        print(chunk_text)
        print()

    # ==========================================================
    # STEP 5: FINAL ANSWER GENERATION
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 5: FINAL ANSWER GENERATION")
    print("=" * 70)
    t0 = time.perf_counter()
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
            "context": re_ranked_list,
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

    run_mq_pipeline(user_query=question_input, yt_url=yt_url_input)
