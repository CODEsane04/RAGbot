# Learning Log

## 1. Python Virtual Environments: Creating & Activating (Once and for All)

### Question
How do I create and activate a Python virtual environment, and what is actually happening under the hood?

### Mental Model (What & Why)
- **What it is:** A virtual environment is just a folder (conventionally named `.venv`) inside your project that holds an isolated Python binary and its own `site-packages/` folder for libraries.
- **Why we use it:** Prevents dependency conflicts between projects and keeps your macOS system Python clean. It also ensures `requirements.txt` reflects only what this project actually needs.
- **How activation works:** Running `activate` does **not** launch a background process. It only updates your current shell's `PATH` environment variable (and sets `VIRTUAL_ENV`) so `python` and `pip` resolve to `.venv/bin/` instead of global Python. Because it only modifies the current shell, you must activate it in each new terminal session.

### Step-by-Step (macOS / zsh)

1. **Navigate to your project root** (where you want `.venv` to live):
   ```zsh
   cd "/Users/debjitghorai/AI projects 2027/2. RAG yt chatbot"
   ```

2. **Create the virtual environment** (only needed once per project):
   ```zsh
   python3 -m venv .venv
   ```
   > Naming it `.venv` is standard practice—IDEs auto-detect it, and `.gitignore` templates ignore it by default.

3. **Activate it** (every time you open a new terminal tab):
   ```zsh
   source .venv/bin/activate
   ```

4. **Verify it's active:**
   - Your terminal prompt will show `(.venv)` at the start.
   - Run `which python` — it should point to `.../.venv/bin/python`.

5. **Install packages** (only after activating):
   ```zsh
   pip install -r project_bend/requirements.txt
   ```

6. **Deactivate** (optional, when you want to exit the environment):
   ```zsh
   deactivate
   ```

### Common Gotchas
- **Never commit `.venv/` to Git:** Always add `.venv/` to `.gitignore`.
- **Per-terminal state:** Opening a new terminal tab starts with the default shell `PATH`—run `source .venv/bin/activate` again.
- **Python version matters:** A venv inherits the Python version used to create it. If a package needs Python 3.10+, create the venv using that specific binary (e.g., `python3.11 -m venv .venv`).

---

## 2. Using Gemini Models with LangChain: Required Libraries

### Question
I want to use Gemini models with LangChain. What other libraries do I need to install?

### Mental Model (What & Why)
- **Modular architecture:** `langchain` only contains high-level orchestration and abstractions (`langchain-core`). Provider-specific integrations live in separate packages (`langchain-<provider>`) so you don't have to install every LLM vendor's SDK.
- **Two Google paths (Trade-off):**
  1. **`langchain-google-genai`** → Uses the **Gemini Developer API** (authenticate with a `GOOGLE_API_KEY` from Google AI Studio). Best for local development, prototypes, and personal projects.
  2. **`langchain-google-vertexai`** → Uses **Google Cloud Vertex AI** (authenticate via GCP project & IAM/service account). Best for enterprise GCP workloads.
- **Secrets management:** **`python-dotenv`** loads `GOOGLE_API_KEY` from a `.env` file into `os.environ` so API keys are never hardcoded or committed to Git.

### Minimal Packages to Add
- `langchain-google-genai` (brings in Google's GenAI SDK and provides `ChatGoogleGenerativeAI` + `GoogleGenerativeAIEmbeddings`)
- `python-dotenv` (loads `.env` secrets safely)

---

## 3. Debugging "Credentials Missing" with `langchain-google-genai` & `.env`

### Question
I have my Gemini API key in `.env`, why does `test.py` still say credentials are missing?

### Root Causes
1. **Environment variable name mismatch:** `langchain-google-genai` (`ChatGoogleGenerativeAI`) looks for **`GOOGLE_API_KEY`** by default, whereas `.env` had **`GEMINI_API_KEY`**.
2. **`load_dotenv()` working directory trap:** Calling `load_dotenv()` with no arguments searches from the **current working directory (CWD)** upward—not relative to the Python file. If you run `python project_bend/test.py` from the repo root, it won't see `project_bend/.env`.

### How to Fix
- Rename `GEMINI_API_KEY` → `GOOGLE_API_KEY` in `.env` (or pass `google_api_key=os.getenv("GEMINI_API_KEY")` explicitly).
- Either run the script from inside `project_bend/`, or load `.env` relative to `__file__` using `pathlib.Path(__file__).resolve().parent / ".env"`.

---

## 4. Changing / Upgrading a Virtual Environment's Python Version

### Question
How can I update my `.venv`'s Python version to 3.11 or higher?

### Mental Model (Why)
- You **cannot** upgrade a `.venv`'s Python version in place. A virtual environment's symlinks and compiled `site-packages/` C-extensions are tied to a specific Python minor version (e.g., `3.9` vs `3.12`).
- Virtual environments are meant to be **disposable**—your `requirements.txt` is what makes them reproducible. To change Python versions, you **delete `.venv` and recreate it** with the target Python binary.

### Steps (Using `python3.12` or `uv`)
1. Deactivate if active: `deactivate`
2. Delete the old environment: `rm -rf .venv`
3. Recreate with Python 3.12:
   - Standard `venv`: `python3.12 -m venv .venv`
   - Or with `uv` (can also fetch any Python version): `uv venv --python 3.12`
4. Activate and reinstall:
   ```zsh
   source .venv/bin/activate
   pip install -r project_bend/requirements.txt
   ```
5. Verify: `python --version`

---

## 5. Recursive Text Chunking in LangChain: Required Library & Mental Model

### Question
What libraries do we need to use a recursive text chunker for chunking data?

### Library
- **`langchain-text-splitters`** — provides `RecursiveCharacterTextSplitter` (`from langchain_text_splitters import RecursiveCharacterTextSplitter`).
  - *(Note: Even if `langchain` installs it transitively, adding `langchain-text-splitters` explicitly to `requirements.txt` is best practice.)*
  - *(Optional)*: `tiktoken` or `transformers` is only needed if you want **token-based** length measurement instead of character count.

### Mental Model (What & Why)
- **How it works:** `RecursiveCharacterTextSplitter` tries a list of separators in priority order — by default `["\n\n", "\n", " ", ""]` (paragraphs → lines → words → characters). It only moves to the next separator if a resulting piece still exceeds `chunk_size`.
- **Why use it:** Keeps semantically related text together (unlike naive fixed-character slicing), while `chunk_overlap` carries a sliding window of context across boundaries.
- **RAG design trade-off:** `chunk_size` shouldn't just fit your LLM—it must also fit your **bi-encoder** and **cross-encoder** (many cross-encoders cap at ~512 tokens ≈ 1,500–2,000 characters).

---

## 6. Memory in a RAG Chatbot & Choosing a Vector Database

### Question
1. What is different when building a memory-based RAG chatbot vs. a stateless one, and how should I maintain memory?
2. Which vector database should I use to store my embeddings?

### Mental Model: Memory in RAG
Unlike a normal chatbot, you cannot just stuff `chat_history` into the final prompt and call it a day.
- **The Retrieval Problem:** Follow-up questions like *"Explain that second point"* or *"Why did he say that?"* have pronouns/references that a retriever (BM25 / Bi-encoder) cannot resolve on its own.
- **Two-part solution:**
  1. **History-Aware Query Rewriting:** When `chat_history` is non-empty, use an LLM call to rewrite `(chat_history, question)` into a self-contained **standalone query** *before* hitting the retriever.
  2. **Conversational Generation:** Pass `chat_history` + retrieved chunks + user question to the final LLM.
- **Ways to store memory:**
  - **Sliding window (`last k turns`)** in Python / LangGraph state → simple, prevents token bloat, great for practice.
  - **Persistent store (SQLite / LangGraph checkpointer)** → survives restarts and supports multiple conversation threads.

### Vector Database Options (Trade-offs)
- **Chroma (`langchain-chroma`):** Local-first, persists to disk easily, supports metadata filtering (e.g., `video_id`). Great default for multi-video local RAG.
- **FAISS (`faiss-cpu`):** Ultra-fast vector index library (not a full DB); manual save/load, weaker metadata filtering.
- **Qdrant (`langchain-qdrant`):** Runs locally on disk without Docker, supports strong filtering and native hybrid (dense + sparse) vectors.

---

## 7. Using `RecursiveCharacterTextSplitter` in LangChain

### Question
How do I use `RecursiveCharacterTextSplitter` in LangChain?

### Key Parameters
- `chunk_size`: Max size per chunk (default `4000` characters). Must fit your embedding/reranker limits.
- `chunk_overlap`: Overlapping characters shared between adjacent chunks (default `200`, usually ~10–20% of `chunk_size`) to preserve context across splits.
- `separators`: Priority list of split characters (default `["\n\n", "\n", " ", ""]`).
- `length_function`: How size is measured (default `len` for characters).

### 3 Methods (Input → Output)
1. `split_text(text)` → `str` in, `list[str]` out (no metadata).
2. `create_documents([text], metadatas=[{...}])` → `str` in, `list[Document]` out (attaches metadata like `video_id`).
3. `split_documents(docs)` → `list[Document]` in, `list[Document]` out (preserves existing metadata).

---

## 8. Connecting & Storing Embeddings in Qdrant (Local & Cloud) with LangChain

### Question
How can I connect to Qdrant and store embeddings in it? Is Qdrant Cloud compatible with LangChain?

### Compatibility & Library
- **Yes, Qdrant Cloud is 100% compatible** with LangChain via **`langchain-qdrant`** (`QdrantVectorStore`), which wraps `qdrant-client`.
- The exact same `QdrantVectorStore` API works across **Qdrant Cloud** (`url` + `api_key`), **local disk** (`path="./qdrant_db"`), **in-memory** (`location=":memory:"`), and **Docker** (`url="http://localhost:6333"`).

### Two Ways to Store Embeddings
1. **`QdrantVectorStore.from_documents(docs, embedding, url=..., api_key=..., collection_name=...)`**
   - One-liner that creates the collection (if missing), embeds `docs`, and uploads vectors + metadata.
   - *Trade-off:* Re-running on the same video inserts duplicate chunks unless you pass `ids` or deduplicate.
2. **Explicit `QdrantClient` + `QdrantVectorStore(...)` + `.add_documents(docs, ids=...)`**
   - Better for production/multi-video RAG: lets you create the collection once, filter/delete by `video_id`, or pass deterministic `ids` (e.g. `f"{video_id}_{i}"`) so re-indexing **upserts** instead of duplicating.

---

## 9. Preventing Duplicate Embeddings in Qdrant (Idempotent Indexing)

### Question
If I run `QdrantVectorStore.from_documents(...)` multiple times on the same file/video, will the texts get embedded and stored multiple times?

### Answer
**Yes.** By default, `from_documents(...)` generates random UUIDs for each chunk on every run—meaning you pay for embedding API calls again and store duplicate chunks (which degrades retrieval and evaluation).

### Two-Layer Fix
1. **Check before embedding (saves API calls + time):** Query `QdrantClient.count(...)` with a `Filter` on `metadata.video_id == video_id`. If `count > 0`, skip chunking/embedding and reuse the existing collection.
2. **Deterministic UUIDs (prevents duplicates on re-index):** Generate `uuid.uuid5(uuid.NAMESPACE_URL, f"{video_id}_{i}")` for each chunk and pass `ids=...` so Qdrant **upserts** instead of inserting duplicates.

---

## 10. Why `similarity_search()` Still Performs Hybrid Retrieval in Qdrant

### Question
Won't `vector_store.similarity_search()` only return dense-similarity results instead of hybrid retrieval?

### Answer
**No—it still performs hybrid retrieval** as long as `retrieval_mode=RetrievalMode.HYBRID` is set on `QdrantVectorStore`.
- `similarity_search` is just **LangChain's standard `VectorStore` interface method name** (and `as_retriever()` calls it under the hood).
- Internally, `QdrantVectorStore.similarity_search()` checks `retrieval_mode`:
  - `RetrievalMode.DENSE` → dense vector search only
  - `RetrievalMode.SPARSE` → sparse BM25 search only
  - **`RetrievalMode.HYBRID`** → embeds the query with **both** `embedding` and `sparse_embedding`, runs both searches in Qdrant, and fuses them with **Reciprocal Rank Fusion (RRF)** into one hybrid-ranked list.

---

## 11. Cross-Encoder Reranking (Top-15 Hybrid → Top-5/7)

### Question
How do I use a Cross-Encoder to rerank and pick the top 5 or 7 chunks from the 15 retrieved chunks?

### Mental Model (Bi-Encoder vs. Cross-Encoder)
- **Bi-Encoder (Stage 1):** Encodes `query` and `chunk` separately into vectors and compares them. Fast, high recall, but misses fine-grained token interactions.
- **Cross-Encoder (Stage 2):** Feeds `[CLS] query [SEP] chunk [SEP]` **jointly** into a Transformer so every query token attends to every chunk token, outputting a single relevance score. Too slow for the whole DB, so we run it only on the top ~15 hybrid candidates and keep the top 5–7.

### Library & Models
- **Library:** `sentence-transformers` (`from sentence_transformers import CrossEncoder`)
- **Models:**
  - `cross-encoder/ms-marco-MiniLM-L-6-v2` (fast, lightweight, great for CPU)
  - `BAAI/bge-reranker-base` (higher accuracy, heavier)

### 4-Step Pattern
1. Initialize `CrossEncoder(model_name)` **once** (in `__init__`, not per query).
2. Create pairs: `[(query, doc.page_content) for doc in docs]`.
3. Score: `scores = reranker.predict(pairs)`.
4. Sort `(doc, score)` descending and slice `[:5]` (or `[:7]`).

---

## 12. Checking If a Video Is Already Indexed in Qdrant

### Question
How do I check Qdrant before indexing so I skip fetching/chunking/embedding if `video_id` already exists in the collection? Should this check go in `Indexing.__init__`?

### Architecture & Design
- **Where to put the check:** **Not** in `__init__` (Python constructors must return `None` and shouldn't do heavy network I/O). Store `self.url` and `self.video_id` in `__init__`, then run `is_already_indexed()` at the start of `embed_and_store_data()` so you skip **both** YouTube transcript fetching and embedding when already indexed.

### How to Check in Qdrant (`qdrant_client`)
1. **Check collection existence first:** `client.collection_exists(collection_name)` — avoids a 404 error on the very first run before `"yt_rag"` is created.
2. **Payload index requirement (Qdrant Cloud):** LangChain stores metadata keys under `"metadata.<field>"` (so `"metadata.video_id"`). Qdrant Cloud requires a `KEYWORD` payload index on `"metadata.video_id"` before filtering on it (`client.create_payload_index(..., field_name="metadata.video_id", field_schema=PayloadSchemaType.KEYWORD)`).
3. **Count matching points:** Use `client.count(...)` with `Filter(must=[FieldCondition(key="metadata.video_id", match=MatchValue(value=video_id))])`. If `result.count > 0`, the video is already indexed.

---

## 13. How Chunk Metadata Gets Stored in Qdrant During Ingestion

### Question
We set metadata during chunking, not explicitly during ingestion (`from_documents`). How did the metadata get registered with the embeddings in Qdrant?

### How It Works
1. **Chunking (`splitter.create_documents`)** returns a `list[Document]`, not plain strings. Every `Document` carries two attributes:
   - `doc.page_content` (the chunk text)
   - `doc.metadata` (a copy of `{"url": ..., "video_id": ...}` attached to each chunk)
2. **Ingestion (`QdrantVectorStore.from_documents`)** unpacks each `Document`:
   - **Vectors:** Only `doc.page_content` is sent to the dense & sparse embedding models (metadata is *not* embedded).
   - **Payload:** `langchain-qdrant` writes `doc.page_content` and `doc.metadata` into the Qdrant point's JSON **payload** alongside the vectors:
     `{"page_content": "...", "metadata": {"url": "...", "video_id": "..."}}`
   - Because vectors and payload live on the same Qdrant point ID, you can filter by `"metadata.video_id"` at query/check time.

---

## 14. Qdrant Payload Indexes: What They Are & How Often to Create Them

### Questions
1. What does `create_payload_index(..., field_name="metadata.video_id", field_schema=PayloadSchemaType.KEYWORD)` mean?
2. If I run `create_payload_index` inside my existence check on every request, will Qdrant rebuild the index every time?

### Answers
1. **What a payload index is:**
   - Every Qdrant point stores **vectors** + a **payload** (JSON metadata).
   - A payload index works like a **SQL column index**—it maps each `video_id` value directly to its matching point IDs so Qdrant doesn't have to scan every point's JSON payload.
   - **Qdrant Cloud** rejects filtered `count()` or `similarity_search(..., filter=...)` calls on unindexed payload fields (`400 Index required`).
   - `PayloadSchemaType.KEYWORD` indexes the field for **exact-match** string filters (`MatchValue`). The index applies to the whole field across the collection, so future videos are indexed automatically.
2. **Does it rebuild every time?**
   - **On the DB side: No**—`create_payload_index` is **idempotent**; if the index already exists, Qdrant does not recompute it.
   - **On the network side:** Calling it on every check still makes an extra API round-trip. Better practice is to call `create_payload_index` **once** when creating/indexing the collection (or check `client.get_collection(collection_name).payload_schema` first).
3. **Would `similarity_search(..., filter=...)` be blocked without the index?**
   - **Yes on Qdrant Cloud:** Strict payload indexing is enforced, so any filtered `similarity_search` or `count` on an unindexed field is rejected (`400 Index required`).
   - **Local/Docker Qdrant:** Allows unindexed filters by falling back to a slower full scan (which is why this error often surprises people when moving to Qdrant Cloud).
4. **Where should `create_payload_index` live, and what if the collection doesn't exist yet?**
   - Calling `create_payload_index` before the collection exists raises a **`404 Not Found`** error (`Collection doesn't exist`).
   - Place it **right after `QdrantVectorStore.from_documents(...)` inside `embed_and_store_data()`**: `from_documents` guarantees the collection exists, and `check_existance()` stays clean (only `collection_exists` + `count`). Optionally guard it with `if "metadata.video_id" not in client.get_collection(collection_name).payload_schema:` so it only runs once in the collection's lifetime.

---

## 15. Avoiding Per-Request Model Reloading in FastAPI (Latency & Lifecycle Design)

### The Problem
If heavy objects (`CrossEncoder`, `FastEmbedSparse`, `QdrantVectorStore`, `GoogleGenerativeAIEmbeddings`, `ChatGoogleGenerativeAI`) are instantiated **inside** a request handler (or inside a class instantiated per request), every API call reloads model weights from disk into RAM and re-establishes DB connections—adding seconds of avoidable latency to every request.

### The Core Mental Model
For every object in a backend, ask:
> **"Is this shared infrastructure (request-independent), or per-request data (request-dependent)?"**

- **Shared infrastructure (initialize ONCE at server startup):**
  - Embedding models (`GoogleGenerativeAIEmbeddings`, `FastEmbedSparse`)
  - Vector store / DB client (`QdrantClient`, `QdrantVectorStore`)
  - Reranker (`CrossEncoder`)
  - LLM & prompt templates (`ChatGoogleGenerativeAI`, `PromptTemplate`)
- **Per-request data (pass as method arguments, NOT `__init__`):**
  - `user_query`, `yt_url`, `video_id`, retrieved `docs`

### The Clean Pattern
1. **Service class (`Retrieval`)**: Take **no** `user_query` in `__init__(self)`. Load all heavy models and DB connections in `__init__`, and accept `user_query` / `docs` in methods (`retrieve_topk(user_query)`, `rerank_topk(topk_docs, user_query)`).
2. **Server (`fast_server_ytrag.py`)**: Instantiate `retriever = Retrieval()` **once** at module/startup level (next to `llm`). Request handlers simply call methods on that already-warm `retriever` instance.

### Trade-off
- **Startup time vs. Request latency:** The server takes a few extra seconds once at boot to load models into RAM (and holds that RAM while running), in exchange for **dramatically lower per-request latency** and no repeated disk/network overhead.

---

## 16. Do LLMs See `Field(description=...)` in Structured Output Schemas?

### Question
When writing a structured output schema (Pydantic `BaseModel`), does the LLM actually receive `Field(description=...)`, or is it just for developer reference?

### Answer
**Yes — the model receives it.** `Field(description=...)` is **not** just a comment for humans; it is part of the instructions sent to the LLM.

### How It Works Under the Hood
When you pass a Pydantic `BaseModel` to `llm.with_structured_output(Schema)` in LangChain:
1. Pydantic converts your Python class into a **JSON Schema** via `Schema.model_json_schema()`.
2. Everything in that schema gets serialized:
   - **Class name & docstring** → top-level `"title"` and `"description"`
   - **Field names** → keys under `"properties"`
   - **Type annotations** (`list[str]`, `int`, `Literal[...]`) → `"type"`, `"items"`, `"enum"`
   - **`Field(description="...")`** → `"description"` on each property
3. LangChain sends that JSON Schema to the model provider via either:
   - **Native structured output / constrained decoding** (e.g., Gemini `response_schema`, OpenAI strict JSON Schema), or
   - **Tool / function calling** (schema registered as a tool's `parameters`).
   In both cases, the model reads the schema's field names and descriptions as input tokens when generating values.

### Best Practices & Trade-offs
- **Treat `description` as prompt engineering:** Write clear, specific instructions about what the field should contain (format, count, tone, or constraints).
- **Use clear field names:** Semantic names like `rewritten_queries` communicate intent better to the LLM than cryptic abbreviations like `mq_list`.
- **Be explicit with inner types:** Prefer `list[str]` over bare `List`. Bare `List` omits `"items": {"type": "string"}` from the JSON Schema, which can cause validation errors or strict schema rejections (especially on Gemini).
- **Mind token cost & duplication:** Descriptions count toward **input tokens** on every request. Keep them concise, and avoid pasting long duplicate instructions in both your system prompt and every field description.

---

## 17. Implicit Query Embedding in Hybrid RAG & Batch Retrieval for Multi-Query

### Questions
1. In our previous hybrid RAG code (`vector_store.similarity_search(query=user_query, k=15)`), did we embed the query separately or did `QdrantVectorStore` do it implicitly?
2. How do we batch-embed multiple generated queries and retrieve multiple result lists at once?

### 1. Implicit Query Embedding in `QdrantVectorStore`
- **It happened implicitly.** We only passed the raw string `user_query` to `self.vector_store.similarity_search(query=user_query, k=15)`.
- Under the hood (when `retrieval_mode=RetrievalMode.HYBRID`), `QdrantVectorStore.similarity_search_with_score()` automatically:
  1. Calls `self.embeddings.embed_query(query)` (Gemini dense embedding with `task_type="RETRIEVAL_QUERY"`).
  2. Calls `self.sparse_embeddings.embed_query(query)` (FastEmbed BM25 query embedding).
  3. Sends both vectors in one `client.query_points(prefetch=[dense_prefetch, sparse_prefetch], query=FusionQuery(fusion=Fusion.RRF), ...)` call to Qdrant.
- **Limitation for Multi-Query:** `similarity_search()` only takes a single `query: str`, so looping over 5 queries makes 5 sequential embedding calls and 5 sequential Qdrant requests.

### 2. Two Ways to Retrieve Multiple Query Lists at Once

#### Option A: LangChain Concurrent Batch (`retriever.batch(queries)`)
- **How it works:** Wrap `self.vector_store.as_retriever(search_kwargs={"k": 15})` and call `.batch(queries)` → returns `list[list[Document]]`.
- **Under the hood:** Runs `similarity_search()` in parallel via a **thread pool** (concurrent calls, *not* a single batched API request).
- **Trade-off:** Very little code and reuses `QdrantVectorStore` directly, but still sends 5 separate dense-embedding requests and 5 separate Qdrant requests (in parallel).

#### Option B: True Native Batching (Batch Embed + Qdrant `query_batch_points`)
1. **Batch dense embeddings (1 Gemini API call):**
   - Call `self.embeddings.embed_documents(queries, task_type="RETRIEVAL_QUERY")`.
   - **Critical Gotcha:** `embed_documents()` defaults to `task_type="RETRIEVAL_DOCUMENT"`, whereas queries need `task_type="RETRIEVAL_QUERY"` because Gemini embeddings are asymmetric.
2. **Sparse BM25 query embeddings (local CPU, <1ms):**
   - Use `[self.sparse_embeddings.embed_query(q) for q in queries]` (not `embed_documents()`).
   - **Critical Gotcha:** In `FastEmbedSparse`, `embed_documents()` runs document-mode BM25 (`_model.embed`), while `embed_query()` runs query-mode BM25 (`_model.query_embed`).
3. **Single batched Qdrant RPC (`query_batch_points`):**
   - Build one `models.QueryRequest` per query (each with the two `Prefetch` objects using `vector_store.vector_name` (`""`) and `vector_store.sparse_vector_name` (`"langchain-sparse"`), fused with `FusionQuery(fusion=Fusion.RRF)`, `with_payload=True`).
   - Send all requests in **1 network call** via `self.vector_store.client.query_batch_points(collection_name=..., requests=...)`.
- **Trade-off:** Lowest network latency and API quota usage (1 embedding call + 1 Qdrant RPC), at the cost of manually building `QueryRequest` objects and unpacking payloads.

### Key Pitfall with `with_structured_output()`
- Passing `schema=MyModel.model_json_schema()` (a dict) makes LangChain return a plain `dict` (so `response.field` raises `AttributeError`).
- Pass the **Pydantic class itself** (`schema=MyModel`) so LangChain both generates the JSON Schema *and* parses/validates the response back into a `MyModel` instance.

---

## 18. LangChain `retriever.map()` vs. `retriever.batch()` vs. True Batching

### Question
What is `retriever.map()` used for in LangChain, and does it do true batching?

### What It Is & How It Works Under the Hood
- `.map()` is a method on any LangChain `Runnable` (including `vector_store.as_retriever()`) that wraps it in a `RunnableEach`.
- It turns a `Runnable[str, list[Document]]` into a `Runnable[list[str], list[list[Document]]]`.
- Internally, calling `retriever.map().invoke(queries)` **literally calls `retriever.batch(queries)`** (verified in `langchain_core/runnables/base.py`, `RunnableEach._invoke`).

### Is It True Batching?
- **No — it is thread-pool concurrency, identical to `retriever.batch()`.**
- For 5 queries, it runs 5 `similarity_search()` calls in parallel across threads (cutting wall-clock latency), **not** 1 batched Gemini embedding API call + 1 batched Qdrant RPC.

### Why `.map()` Exists (When to Use Each)
- **`retriever.map()`:** Use inside an **LCEL pipe chain (`|`)** when the previous step outputs a `list[str]` (e.g. `query_gen_chain | retriever.map() | fuse_docs`). Because `|` always calls `.invoke()` on the next step, `| retriever` would fail on a `list[str]`, whereas `| retriever.map()` maps each query and outputs `list[list[Document]]`.
- **`retriever.batch(queries)`:** Use in regular Python methods when you already hold `queries: list[str]` imperatively.
- **True native batching (`embed_documents(..., task_type="RETRIEVAL_QUERY")` + `client.query_batch_points()`):** Use when you want **1 embedding API call + 1 Qdrant RPC** instead of N parallel requests.

---

## 19. Simple Deduplication After Multi-Query Retrieval (`doc.metadata["_id"]`)

### Question
How do we build a simple hash-map deduplication layer for multi-query retrieval when we didn't manually store a unique chunk ID in metadata? Does each retrieved chunk already have a unique attribute?

### Answer
**Yes — Qdrant + `langchain-qdrant` already give every retrieved chunk a unique ID automatically in `doc.metadata["_id"]`.**
- During `from_documents()`, `langchain-qdrant` generates a UUID for every Qdrant point automatically if no `ids` are passed.
- During retrieval (`QdrantVectorStore._document_from_point()`), `langchain-qdrant` injects that point's UUID into `doc.metadata["_id"]` (and the collection name into `doc.metadata["_collection_name"]`).

### Deduplication Key Trade-offs (Hash Map / `dict`)
A plain Python `dict` (`unique_docs[key] = doc`, then `list(unique_docs.values())`) gives O(1) lookup, O(N) total time, and preserves insertion order (Python 3.7+).
- **Key = `doc.metadata["_id"]` (Qdrant point ID):**
  - *Pros:* Short UUID string, guaranteed unique per Qdrant point, fast and idiomatic for Qdrant.
  - *Edge case:* Won't collapse identical text if the same transcript was ever indexed twice under different point IDs.
- **Key = `doc.page_content`:**
  - *Pros:* Collapses identical text even across duplicate DB points and is vector-DB agnostic.
  - *Cons:* Hashes full chunk strings (negligible for ~50–100 chunks).
- **Safe default:** `doc.metadata.get("_id") or doc.page_content` uses Qdrant's point ID with a safe text fallback.

---

## 20. Context Isolation via Metadata Pre-Filtering (`video_id` Scoping in Hybrid RAG)

### Problem
When a user indexes multiple videos on the same topic into one Qdrant collection (`yt_rag`), querying about Video B without a filter lets semantically similar chunks from Video A enter the top-k results and pollute the LLM's context window.

### Solution: Metadata Pre-Filtering on `"metadata.video_id"`
- Pass a Qdrant `Filter` matching `"metadata.video_id"` to every retrieval call:
  - Single video: `FieldCondition(key="metadata.video_id", match=MatchValue(value=video_id))`
  - Multiple selected videos (future): `MatchAny(any=video_ids)`
  - Global / all-videos search: `filter=None`

### Why Pre-Filtering Matters (Pre-Filtering vs. Post-Filtering)
- **Post-filtering (bad):** Retrieve global top-15 across all videos, then discard chunks from other videos. Video A can crowd out Video B, leaving fewer than `k` chunks (or zero).
- **Pre-filtering in Qdrant Hybrid Search (what `QdrantVectorStore` does):** `langchain-qdrant` passes `filter` into **both** the dense `Prefetch` and sparse BM25 `Prefetch` stages. Using the existing `KEYWORD` payload index on `"metadata.video_id"`, Qdrant restricts both searches to Video B *before* scoring, guaranteeing a full top-`k` strictly from Video B.

### How to Pass Per-Request Filters in LangChain + Qdrant
- `self.vector_store.similarity_search(query=user_query, k=15, filter=qdrant_filter)`
- `self.retriever.batch(queries, config={"max_concurrency": 5}, filter=qdrant_filter)` (forwards `filter` to `similarity_search` per call — no model reloading)
- Or `self.vector_store.as_retriever(search_kwargs={"k": 15, "filter": qdrant_filter}).batch(queries)` (lightweight wrapper, does not reload embeddings or reranker).

### End-to-End Wiring Checklist
1. **Indexing:** Already stores `"video_id"` in chunk metadata and creates the `KEYWORD` payload index on `"metadata.video_id"`, and `/send_url` already returns `video_id`.
2. **API Request (`/ask_ques`):** Accept `video_id` alongside `query` (required for single-video chat, or `Optional[str] = None` to keep global search possible).
3. **Retrieval & Reranking:** Thread `video_id` into retrieval methods, and guard `rerank_topk` against fewer than 5 (or 0) returned chunks (`min(5, len(score_list))`).

---

## 21. Batching LLM Calls in LangChain (`chain.batch()` & `abatch()`)

### Question
Just like we batched a retriever on multiple queries (`retriever.batch(...)`), how can we batch LLM calls?

### Mental Model (How It Works)
- Every LangChain LLM (`ChatGoogleGenerativeAI`) and LCEL chain (`prompt | llm | parser`) implements the same **`Runnable`** interface as a retriever.
- Calling `chain.batch(inputs, config={"max_concurrency": 5})` (or `await chain.abatch(...)` in async code):
  - Takes a **`list` of inputs** in the exact same shape `.invoke()` expects (e.g., `[{"question": q1, "context": ctx1}, {"question": q2, "context": ctx2}, ...]`).
  - Runs the LLM API calls **concurrently** via a thread pool (or `asyncio` for `abatch`) and returns `list[Output]` in the **exact input order**.
- **Important distinction:** `chain.batch()` reduces **wall-clock latency** via concurrent real-time API calls (not fewer tokens or fewer billed requests, and distinct from provider offline Batch APIs meant for async bulk jobs).

### Production Gotchas & Controls
- **Cap concurrency (`config={"max_concurrency": 5}`):** Prevents hitting provider RPM (requests-per-minute) `429` rate limits.
- **Partial failure handling (`return_exceptions=True`):** Prevents one failed sub-call from discarding all other completed responses in the batch.

### Architectural Trade-off in Query Decomposition
- **Independent / Parallel Decomposition (uses `chain.batch()`):** Answer all sub-questions in parallel, then synthesize one final answer. Fast (~1 parallel LLM round + 1 synthesis call); best for multi-aspect questions where sub-questions don't depend on each other.
- **Sequential / Recursive Decomposition (cannot batch):** Feed `(q1, a1)` into `q2`, then `(q1, a1, q2, a2)` into `q3`. Higher latency (serial calls), but required for multi-hop questions where later sub-questions depend on earlier answers.

---

## 22. Few-Shot Prompting for Step-Back RAG: `PromptTemplate` vs. `ChatPromptTemplate` + `FewShotChatMessagePromptTemplate`

### Question
For Step-Back prompting (which relies on few-shot examples), should I stick with `PromptTemplate` or is there a better way in LangChain?

### Mental Model (Why Chat Templates Beat `PromptTemplate` for Few-Shot)
- `PromptTemplate` flattens instructions, examples, and the user's query into **one single `HumanMessage` string**.
- Modern chat models (`ChatGoogleGenerativeAI` / Gemma / Gemini) are instruction-tuned on **role-separated conversation turns**: `system` → `human` → `ai` → `human` → `ai` → `human`.
- Showing few-shot demonstrations as real `human`/`ai` message turns (with task rules in `system`) matches the model's post-training format, so the model follows the step-back abstraction pattern much more reliably.

### Three Options & Trade-offs
1. **Flat `PromptTemplate`:** Familiar, no new classes — *but* no role separation and messy multiline strings that are harder to maintain.
2. **`ChatPromptTemplate` + `FewShotChatMessagePromptTemplate` (Recommended):**
   - Keeps examples as clean structured data (`[{"input": ..., "output": ...}]`), formats each pair as `("human", "{input}")` + `("ai", "{output}")`, and composes them inside `ChatPromptTemplate.from_messages([("system", ...), few_shot_prompt, ("human", "{question}")])`.
   - Clean separation of data vs. template; easy to scale or swap in dynamic example selectors later.
3. **Inline `ChatPromptTemplate.from_messages([...])`:** Same `system`/`human`/`ai` turn benefits with fewer lines when you only have 2–3 static examples, though examples are hardcoded inside the message list.

### Subtle Gotcha with `with_structured_output`
- If few-shot `ai` turns show plain text while `with_structured_output(..., method="json_schema")` demands JSON (e.g. `{"resp": "..."}`), smaller/open-weights models can occasionally experience format tension. Either keep `ai` examples aligned with your schema or—since Step-Back only needs a single string—use `StrOutputParser()` if structured JSON isn't needed.


