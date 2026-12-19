from pydantic import BaseModel, Field
from typing import List
import re
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api.formatters import TextFormatter

from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_google_genai import GoogleGenerativeAIEmbeddings, ChatGoogleGenerativeAI
import os

from langchain_qdrant import QdrantVectorStore, FastEmbedSparse, RetrievalMode
from dotenv import load_dotenv
from sentence_transformers import CrossEncoder
from langchain_core.prompts import PromptTemplate, ChatPromptTemplate, FewShotChatMessagePromptTemplate
from langchain_core.output_parsers import StrOutputParser

from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue, PayloadSchemaType

load_dotenv()

#============================================
        #GLOBAL CLIENT DEFINITION
#============================================

client = QdrantClient(
    url = os.environ["QDRANT_URI"],
    api_key=os.environ["QDRANT_API_KEY"],
)

collection_name = "yt_rag"

#============================================

#============================================
        #GLOBAL LLM DEFINITION
#============================================

llm_mq = ChatGoogleGenerativeAI(
    model="gemma-4-26b-a4b-it",
    temperature=0.7
)

llm_gen = ChatGoogleGenerativeAI(
     model="gemma-4-26b-a4b-it",
    temperature=0.2
)

#============================================
        #YOUTUBE VIDEO TRANSCRIPTION CLASS
#============================================

class YouTubeTranscriber:
    def __init__(self):
        self.api = YouTubeTranscriptApi()
        self.formatter = TextFormatter()

    def extract_video_id(self, url):
        # Handles standard (youtube.com/watch?v=...), short (youtu.be/...), and embed URLs
        match = re.search(r"(?:v=|\/)([0-9A-Za-z_-]{11}).*", url)
        if not match:
            raise ValueError("Invalid YouTube URL")
        return match.group(1)

    def get_plain_text(self, url):
        video_id = self.extract_video_id(url)
        transcript = self.api.fetch(video_id)
        return self.formatter.format_transcript(transcript)
    
#============================================
        #INDEXING CLASS
#============================================
class Indexing :
    def __init__(self, url):
        self.transcribe = YouTubeTranscriber()
        self.url = url
        self.video_id = self.transcribe.extract_video_id(url)
        #self.transcript = self.transcribe.get_plain_text(url)
    
    def check_existance(self) :

        
        #check if the collection exists
        if not client.collection_exists(collection_name) :
            return False
        else :
            if "metadata.video_id" not in client.get_collection("yt_rag").payload_schema :
                #create the index on metadata.video_id, so that searching on video_id becomes faster (Qdrant cloud does not allows searching without an index on the attribute to prevent full table scans)
                client.create_payload_index(
                    collection_name=collection_name,
                    field_name="metadata.video_id",
                    field_schema=PayloadSchemaType.KEYWORD,
                )


        # index creation has been shifted to embed_and_store function
        # if the collection exists, index has surely been made on metadata.video_id

        #check the count of all tuples having this video_id:
        result = client.count(
            collection_name=collection_name,
            count_filter=Filter(
                must=[FieldCondition(
                    key="metadata.video_id",
                    match=MatchValue(value=self.video_id)
                )]
            ),
            exact=False,
        )

        return result.count > 0

    def chunk_data(self) :
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=800,
            chunk_overlap=160,
        )

        transcript = self.transcribe.get_plain_text(self.url)

        chunks = splitter.create_documents(
            texts=[transcript],
            metadatas=[{
                "url" : self.url,
                "video_id" : self.video_id
            }]
        )
        print(f"chunked transcrip into {len(chunks)} chunks")
        return chunks

    def embed_and_store_data(self) :

        #if check_existance function returns false, means the collection Does not exists or the video has already been chunked -> embedded -> stored, not need to do it again 
        if self.check_existance() is False :

            chunks = self.chunk_data()
            embeddings = GoogleGenerativeAIEmbeddings(
                model="models/gemini-embedding-001"
            )
            sparse_embeddings = FastEmbedSparse(
                model_name="Qdrant/bm25"
            )

            vector_store = QdrantVectorStore.from_documents(
                documents=chunks,
                embedding=embeddings,
                sparse_embedding=sparse_embeddings,
                url=os.environ["QDRANT_URI"],
                api_key=os.environ["QDRANT_API_KEY"],
                collection_name="yt_rag",
                retrieval_mode=RetrievalMode.HYBRID,
                prefer_grpc=True
            )

            #check if index has been created on metadata.video_id or not, if not, then we create it once, if yes, then no need to send a request to create it again (even if we send a request for creating the index which is already created, nothing will happen as index creation is idempotent)
            if "metadata.video_id" not in client.get_collection("yt_rag").payload_schema :
                #create the index on metadata.video_id, so that searching on video_id becomes faster (Qdrant cloud does not allows searching without an index on the attribute to prevent full table scans)
                client.create_payload_index(
                    collection_name=collection_name,
                    field_name="metadata.video_id",
                    field_schema=PayloadSchemaType.KEYWORD,
                )
        else :
            print("video was already indexed :) ")
#============================================


#============================================
        #RETRIEVAL CLASS
#============================================

class Retrieval :
    def __init__(self):
        #self.user_query = user_query
        self.embeddings = GoogleGenerativeAIEmbeddings(
            model="models/gemini-embedding-001"
        )
        self.sparse_embeddings = FastEmbedSparse(
            model_name="Qdrant/bm25"
        )
        self.vector_store = QdrantVectorStore.from_existing_collection(
            embedding=self.embeddings,
            sparse_embedding=self.sparse_embeddings,
            url=os.environ["QDRANT_URI"],
            api_key=os.environ["QDRANT_API_KEY"],
            collection_name="yt_rag",
            retrieval_mode=RetrievalMode.HYBRID,
            prefer_grpc=True
        )

        self.reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
        
        

    def retireve_topk(self, user_query) :

        docs = self.vector_store.similarity_search(query=user_query, k=15)
        return docs

    def rerank_topk(self, topk_docs, user_query) :

        bi_enc_retrieval = topk_docs
        
        score_list = []
    
        for items in bi_enc_retrieval :
            score = self.reranker.predict([(user_query, items.page_content)])
            score_list.append([score, items])
    
        score_list.sort(key=lambda x : x[0], reverse=True)
        re_ranked_list = []
        for i in range(5) :
            re_ranked_list.append(score_list[i][1].page_content)

        return re_ranked_list

#============================================
        #SCHEMA DEFINITIONS
#============================================

class mq_response_schema(BaseModel) :
    mq_list : List[str] = Field(description="Upon receieving a query and converting them into multiple queries, respond them in the form of a python list of strings")
    
class decomp_schema(BaseModel) :
    ques_list : list[str] = Field(description="list of strings, where each string is a decomposed question")

class decomp_context_schema(BaseModel) :
    ans : str = Field(description="answer generated using the question and the list of context")

class step_back_resp_schema(BaseModel) :
    resp : str = Field(description="The generated step back prompt as per the instructions")

#============================================
        #QUERY TRANSLATION CLASS
#============================================

class Query_translation :
    def __init__(self):

        #---------- structured LLM's----------------
        self.structured_llm_mq = llm_mq.with_structured_output(schema=mq_response_schema.model_json_schema(), method="json_schema")
        self.structured_llm_decomp = llm_mq.with_structured_output(schema=decomp_schema.model_json_schema(), method="json_schema")
        self.structured_llm_decomp_context = llm_mq.with_structured_output(schema=decomp_context_schema.model_json_schema(), method="json_schema")
        self.structured_llm_step_back = llm_gen.with_structured_output(schema=step_back_resp_schema.model_json_schema(), method="json_schema")

        #---------- prompts----------------
        self.prompt_mq = PromptTemplate(
            template="You are an AI language model assistant. Generate at most five different versions of the given user question to retrieve relevant documents from a vector database. Provide these by strictly following the output schema. Original question: {question}",
            input_variables=["question"]
        )

        self.prompt_decomp = PromptTemplate(
            template="You are an intermediate agent, whose job is to take a complex user's query & decompose it into into simpler sub questions which focus on different parts of the complex question & which when aswered individually & combined into one will help form a better & clear answer for the overall complex question. Here is the user query : {user_query}",
            input_variables=["user_query"]
        )

        self.prompt_decomp_context = PromptTemplate(
            template="Given a question : {ques} & the list of context : {context_list}, using the context as the only source of knowledge, generate the answer for the asked question, if the context does not matches or is not enough to answer the query simply respond with 'NaN'",
            input_variables=["ques", "context_list"]
        )

        few_shot_examples = [
            {
                "input": "Why does FastAPI use Pydantic instead of raw dicts for request validation?",
                "output": "How does request data validation work in FastAPI?",
            },
            {
                "input": "Could the members of The Police perform lawful arrests?",
                "output": "What can the members of The Police do?",
            },
            {
                "input": "Why did my Qdrant Cloud filtered count() fail with a 400 Index required error?",
                "output": "How do payload indexes and filtering work in Qdrant Cloud?",
            },
        ]

        #format each example as human -> ai conversation turn
        example_prompt = ChatPromptTemplate.from_messages(
            [
                ("human", "{input}"),
                ("ai", "{output}"),
            ]
        )

        # building the few shot message block
        few_shot_prompt = FewShotChatMessagePromptTemplate(
            example_prompt=example_prompt,
            examples=few_shot_examples
        )

        self.step_back_prompt = ChatPromptTemplate.from_messages(
            [
                ("system", "You are an expert at stepping back to higher-level concepts. Given a specific user question, paraphrase it into a broader, more general step-back question that retrieves the underlying background principles. Follow the output schema strictly. Here are a few examples: "),
                few_shot_prompt, # <-- expands into 4 messages here (2 human + 2 ai)
                ("human", "{question}") # <-- the actual user query at runtime
            ]
        )

        #-------------------------------------
        self.embeddings = GoogleGenerativeAIEmbeddings(
            model="models/gemini-embedding-001"
        )
        self.sparse_embeddings = FastEmbedSparse(
            model_name="Qdrant/bm25"
        )
        self.vector_store = QdrantVectorStore.from_existing_collection(
            embedding=self.embeddings,
            sparse_embedding=self.sparse_embeddings,
            url=os.environ["QDRANT_URI"],
            api_key=os.environ["QDRANT_API_KEY"],
            collection_name="yt_rag",
            retrieval_mode=RetrievalMode.HYBRID,
            prefer_grpc=True
        )

        self.reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
        self.retriever = self.vector_store.as_retriever(
            search_type="similarity",
            search_kwargs={"k": 15},
        )

        #---------- CHAINS ----------------
        self.mq_chain = self.prompt_mq | self.structured_llm_mq
        self.decomp_chain = self.prompt_decomp | self.structured_llm_decomp
        self.decomp_context_chain = self.prompt_decomp_context | self.structured_llm_decomp_context
        self.sb_query_generator_chain = self.step_back_prompt | self.structured_llm_step_back
        

    def deduplication(self, final_list) :
        unique_docs = {}

        for lists in final_list :
            for docs in lists :
                doc_id = docs.metadata["_id"]

                if doc_id not in unique_docs :
                    unique_docs[doc_id] = docs 

        dedup_list = list(unique_docs.values())

        return dedup_list

    def rerank_topk(self, topk_docs, user_query) :
    
            bi_enc_retrieval = topk_docs
            
            score_list = []
        
            for items in bi_enc_retrieval :
                score = self.reranker.predict([(user_query, items.page_content)])
                score_list.append([score, items])
        
            score_list.sort(key=lambda x : x[0], reverse=True)
            re_ranked_list = []
            for i in range(5) :
                re_ranked_list.append(score_list[i][1].page_content)
    
            return re_ranked_list
    
    def reci_rank_fusion(self, ranked_lists) :

        doc_scores = {}

        for each_list in ranked_lists :
            rank = 1
            for docs in each_list :
                doc_id = docs.metadata["_id"]
                rrf_score = 1/(60 + rank)

                if doc_id not in doc_scores : 
                    doc_scores[doc_id] = [docs, rrf_score]
                else :
                    doc_scores[doc_id][1] += rrf_score

                rank += 1
        # now doc_scores have all the unique docs, with their cumulative rrf scores
        # we now need to sort these, highest score -> lowest (higher rank to lower)

        doc_with_score_list = []
        for doc_id,value in doc_scores.items() :
            doc_with_score_list.append([value[0],value[1]])

        final_ranked_list = sorted(doc_with_score_list, key=lambda item : item[1], reverse=True)
        final_ranked_docs = []

        for lists in final_ranked_list :
            final_ranked_docs.append(lists[0])

        return final_ranked_docs

    def multi_query_generator(self, user_query) -> list :
        user_query = user_query

        user_query = user_query
                
        
        response = self.mq_chain.invoke({
            "question" : user_query
        })

        mq_list_final = response["mq_list"]

        return mq_list_final

    def multi_query_retriever(self, multiple_query_list : list[str]) :


        results_per_query = self.retriever.batch(
            multiple_query_list,
            config={
                "max_concurrency" : 5
            }
        )

        return results_per_query

    def multi_query_translation(self, user_query)  -> list :

        user_query = user_query
        
        mq_list_final = self.multi_query_generator(user_query)

        results_per_query = self.multi_query_retriever(mq_list_final)#list of list of documents

        dedup_list = self.deduplication(results_per_query)

        #now we need to rerank
        re_ranked_list = self.rerank_topk(dedup_list, user_query)

        return re_ranked_list

    def rag_fusion(self, user_query) :
        # rag fusion, eliminates the use of a deduplication layer, by intoducing a rrf layer, which handles both ranking, and deduplication

        #formula : for a document in a ranked list it's score = 1 / k + rank
        # we will maintain a hash map

        # this layer comes after the multi query translation retrieval

        multi_query_list = self.multi_query_generator(user_query)
        docs_per_query = self.multi_query_retriever(multi_query_list)

        #now we have to run rrf on this 'docs_per_query'
        final_ranked_list_of_docs = self.reci_rank_fusion(docs_per_query)

        if (len(final_ranked_list_of_docs) > 5) :
            final_ranked_list_of_docs = final_ranked_list_of_docs[:5]

        final_context = []
        for docs in final_ranked_list_of_docs :
            final_context.append(docs.page_content)

        #return the final context
        return final_context

    def multi_query_decomposition(self, user_query) :

        response = self.decomp_chain.invoke({
            "user_query" : user_query
        })

        decomp_query_list = response["ques_list"]
        return decomp_query_list

    def decomp_context_generator(self, user_query) :

        decomp_ques_list = self.multi_query_decomposition(user_query)

        per_decomp_ques_context = self.multi_query_retriever(decomp_ques_list)
        # in per_decomp_ques_context, each query has a context of 15 docs, need to get only the top 5 or 7 for each
        

        final_per_decomp_ques_context = []
        index = 0

        # only kept top5 of each context list
        for doc_lists in per_decomp_ques_context :
            inter_list = self.rerank_topk(doc_lists, decomp_ques_list[index])
            final_per_decomp_ques_context.append(inter_list)
            index += 1

        batch_inputs = []

        for sub_ques, doc_list in zip(decomp_ques_list, final_per_decomp_ques_context) :
            batch_inputs.append({
                "ques" : sub_ques,
                "context_list" : doc_list 
            })

        sub_answers_list = self.decomp_context_chain.batch(
            batch_inputs,
            config={
                "max_concurrency" : 5
            },
        )

        final_decomp_context = []
        for ques, ans in zip(decomp_ques_list, sub_answers_list) :
            final_decomp_context.append([ques,ans["ans"]])
        

        return final_decomp_context
       
    def step_back_query_generator(self, user_query) :

        response = self.sb_query_generator_chain.invoke({
            "question" : user_query,
        })

        step_back_query = response["resp"]
        return step_back_query
        

    def step_back_context_generator(self, user_query) :

        step_back_query = self.step_back_query_generator(user_query)

        sb_retrieval_docs, raw_retrieval_docs = self.retriever.batch([step_back_query, user_query])

        rereanked_sb_docs = self.rerank_topk(sb_retrieval_docs, step_back_query)
        reranked_raw_docs = self.rerank_topk(raw_retrieval_docs, user_query)

        final_context = {
            "user_query" : user_query,
            "step_back_docs" : rereanked_sb_docs,
            "raw_docs" : reranked_raw_docs
        }

        return final_context


        
