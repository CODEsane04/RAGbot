from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import List
from main import Indexing, Retrieval, Query_translation
from langchain_core.prompts import PromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain_core.output_parsers import StrOutputParser

app = FastAPI()

#create an instance of the Retrieval class (present in main)
#we created it once globally, because the constructor of Retrieval class loads the sparse embedding model form disk -> main memory
# loading the model from disak to RAM time time which increases latency, making every request lasting to seconds
# with this global initialization, the models will load once, when the server starts & will stay in memory as long as the server keeps runnings
retriever = Retrieval()
query_translator = Query_translation()

#======================================
        #SCHEMAS
#======================================

class URL_request(BaseModel) :
    url : str = Field(description="The url recieved from the user")

class User_querry(BaseModel) :
    query : str = Field(description="The actual question recieved from the user")

#======================================

#
#
#
#

#======================================
        #HELPER FUNCTIONS
#======================================
def retrieve_context_hybrid(user_query : str) :
    
    top_k_docs = retriever.retireve_topk(user_query=user_query)

    re_ranked_list = retriever.rerank_topk(topk_docs=top_k_docs, user_query=user_query)

    return re_ranked_list

def retrieve_context_hybrid_multi_query(user_query) :

    re_reanked_list = query_translator.multi_query_translation(user_query)

    return re_reanked_list
#======================================

#
#
#
#

#======================================
        #PROMPTS
#======================================
system_prompt = PromptTemplate(
        template=(
            "read the user query : {query} and asnwer only from the provided context (as much as present in the context) : {context}, if the context is not present, just ploitely refuse that you can't answer this question currently, never ever give made up or unverified answers wrt the context to the consumer"
        ),
        input_variables=["query", "context"]
    )
#======================================


#
#
#
#

#======================================
        #LLM DEFINITION
#======================================
llm = ChatGoogleGenerativeAI(
    model="gemma-4-26b-a4b-it",
    temperature=0.5,
)

parser = StrOutputParser()
#======================================


@app.get("/")
def home() :
    return {
        "message" : "we are at home"
    }

@app.get("/health")
def get_health() :
    return {
        "health" : "all good"
    }

@app.post("/send_url")
def index_url(payload : URL_request) :
    yt_url = payload.url

    try :

        #make an instance of the Indexing class
        indexer = Indexing(url=yt_url)
    
        #embed & store the chunks of yt_url's transcript

        indexer.embed_and_store_data()
        return {
            "message" : "Video Indexed successfully",
            "video_id" : indexer.video_id
        }
    except Exception as e :
        raise HTTPException(
            status_code=400,
            detail=f"Failed to index this video, {e}"
        )

@app.post("/ask_ques")
def answer_user_query(payload : User_querry) :
    user_query = payload.query

    retrieved_context = retrieve_context_hybrid_multi_query(user_query=user_query)

    chain = system_prompt | llm | parser

    try :
        response = chain.invoke({
            "query" : user_query,
            "context" : retrieved_context,
        })

        return {
            "response" : response,
            "message" : "query resolved succesfully"
        }
    except Exception as e :
        raise HTTPException(
            status_code=500,
            detail=f"LLM failed to geenrate a response, {e}"
        )






