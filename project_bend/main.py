from pydantic import BaseModel
import re
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api.formatters import TextFormatter

from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_google_genai import GoogleGenerativeAIEmbeddings, ChatGoogleGenerativeAI
import os

from langchain_qdrant import QdrantVectorStore, FastEmbedSparse, RetrievalMode
from dotenv import load_dotenv
from sentence_transformers import CrossEncoder
from langchain_core.prompts import PromptTemplate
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

