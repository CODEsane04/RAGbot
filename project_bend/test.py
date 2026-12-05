from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.output_parsers import StrOutputParser
from dotenv import load_dotenv

load_dotenv()

model = ChatGoogleGenerativeAI(
    model="gemma-4-26b-a4b-it",
    temperature=1.0
)

parser = StrOutputParser()

chain = model | parser

reponse = chain.invoke("what is the capital of india")
print(reponse)