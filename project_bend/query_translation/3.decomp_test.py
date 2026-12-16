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


def run_decomp_pipeline(user_query: str, yt_url: str | None = None) -> None:
    """Run and trace the full Query Decomposition RAG pipeline step by step."""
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
    # STEP 1: QUERY DECOMPOSITION
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 1: QUERY DECOMPOSITION")
    print("=" * 70)
    print(f"Original Query: {user_query}\n")
    t0 = time.perf_counter()
    decomp_ques_list = qt.multi_query_decomposition(user_query)
    timings["Decomposition"] = time.perf_counter() - t0

    print(f"Generated {len(decomp_ques_list)} sub-questions:")
    for idx, sub_q in enumerate(decomp_ques_list, start=1):
        print(f"  {idx}. {sub_q}")

    # ==========================================================
    # STEP 2: BATCH HYBRID RETRIEVAL (RAW)
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 2: BATCH HYBRID RETRIEVAL (RAW)")
    print("=" * 70)
    t0 = time.perf_counter()
    per_decomp_ques_context = qt.multi_query_retriever(decomp_ques_list)
    timings["Batch Retrieval"] = time.perf_counter() - t0

    total_raw_chunks = 0
    for idx, (sub_q, docs) in enumerate(
        zip(decomp_ques_list, per_decomp_ques_context), start=1
    ):
        total_raw_chunks += len(docs)
        print(f"  Sub-Q {idx} -> retrieved {len(docs)} chunks | {sub_q}")
    print(f"\nTotal raw chunks retrieved across sub-questions: {total_raw_chunks}")

    # ==========================================================
    # STEP 3: PER-SUB-QUESTION CROSS-ENCODER RERANKING
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 3: PER-SUB-QUESTION CROSS-ENCODER RERANKING")
    print("=" * 70)
    t0 = time.perf_counter()
    final_per_decomp_ques_context: list[list[str]] = []
    for idx, (sub_q, doc_list) in enumerate(
        zip(decomp_ques_list, per_decomp_ques_context), start=1
    ):
        reranked_chunks = qt.rerank_topk(doc_list, sub_q)
        final_per_decomp_ques_context.append(reranked_chunks)
        print(f"\nSub-Q {idx}: {sub_q}")
        print(f"  Top {len(reranked_chunks)} reranked chunks:")
        for c_idx, chunk_text in enumerate(reranked_chunks, start=1):
            preview = " ".join(chunk_text.split())[:160]
            print(f"    [{c_idx}] {preview}...")
    timings["Per-Q Reranking"] = time.perf_counter() - t0

    # ==========================================================
    # STEP 4: BATCHED SUB-QUESTION ANSWERING
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 4: BATCHED SUB-QUESTION ANSWERING")
    print("=" * 70)
    t0 = time.perf_counter()
    batch_inputs = [
        {"ques": sub_q, "context_list": chunks}
        for sub_q, chunks in zip(decomp_ques_list, final_per_decomp_ques_context)
    ]
    sub_answers_list = qt.decomp_context_chain.batch(
        batch_inputs,
        config={"max_concurrency": 5},
    )
    final_decomp_context = [
        [q, ans["ans"]] for q, ans in zip(decomp_ques_list, sub_answers_list)
    ]
    timings["Batch Sub-Answers"] = time.perf_counter() - t0

    for idx, (sub_q, sub_ans) in enumerate(final_decomp_context, start=1):
        print(f"\n--- Sub-Q {idx} ---")
        print(f"Q: {sub_q}")
        print(f"A: {sub_ans}")

    # ==========================================================
    # STEP 5: FINAL ANSWER SYNTHESIS
    # ==========================================================
    print("\n" + "=" * 70)
    print("STEP 5: FINAL ANSWER SYNTHESIS")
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
            "context": final_decomp_context,
        }
    )
    timings["Final Synthesis"] = time.perf_counter() - t0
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

    run_decomp_pipeline(user_query=question_input, yt_url=yt_url_input)
