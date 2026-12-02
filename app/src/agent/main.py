from dotenv import load_dotenv         
import os
import time
from langgraph.graph import StateGraph, END,START         
from typing import Any, TypedDict, Annotated, Sequence, Optional, NotRequired
from langchain_core.messages import BaseMessage, SystemMessage, HumanMessage, ToolMessage, AIMessage      
from operator import add as add_messages
from langgraph.prebuilt import ToolNode
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings      
from langchain_community.document_loaders import PyPDFLoader           
from langchain_text_splitters import RecursiveCharacterTextSplitter     
from langchain_chroma import Chroma                     
from langchain_core.tools import tool
import cohere
from langchain_core.documents import Document
from langgraph.types import Overwrite, Send
from langgraph.checkpoint.memory import MemorySaver   
from langgraph.checkpoint.base import BaseCheckpointSaver 
from  langchain_openai import ChatOpenAI       
from pydantic import BaseModel, Field, SecretStr

from .schemas import AgentState, InitialResponse, ValidatorResponse, DecomposerResponse, RetrievedResult, RerankedResult, SynthesizerResponse, ValidationResult
from .system_prompts import initial_prompt,validator_prompt, decomposer_prompt, synthesizer_prompt
from .retriever import reranker_function, retrieve_documents, retriever
from .utils.helper_functions import (
    classify_error_cause,
    compress_reranked_results,
    compress_retrieved_results,
    format_reranked_results,
)


load_dotenv()



_groq_api_key = os.getenv("GROQ_API_KEY")
primary_llm = ChatOpenAI(
    model="openai/gpt-oss-120b",
    api_key=SecretStr(_groq_api_key) if _groq_api_key else None,
    base_url="https://api.groq.com/openai/v1",
    max_retries=0,
)
fallback_llm = ChatGoogleGenerativeAI(
    model="gemini-2.5-flash",
    temperature=0.3,
    max_retries=0,
)
llm = primary_llm


def _get_resilient_structured_llm(schema: type[BaseModel]) -> Any:
    """Return a structured-output runnable with retry and Gemini Flash fallback."""
    primary_runnable = llm.with_structured_output(schema)
    if llm is not primary_llm:
        return primary_runnable

    retrying_primary = primary_runnable.with_retry(
        stop_after_attempt=2,
        wait_exponential_jitter=True,
    )
    fallback_runnable = fallback_llm.with_structured_output(schema).with_retry(
        stop_after_attempt=2,
        wait_exponential_jitter=True,
    )
    return retrying_primary.with_fallbacks([fallback_runnable])

def initial_agent(state: AgentState) -> dict[str, Any]:
    try:
        start = time.time()
        print(">>> Initial Agent called")
        if not initial_prompt:
            print("[Config Warning] initial_prompt is missing. Falling back to default.")
            system_prompt = SystemMessage(content="You are a helpful assistant for Ethiopian higher education.")  # need impovement
        else:
            system_prompt = SystemMessage(content=initial_prompt)

        messages = [system_prompt] + list(state.get("messages", [])[-5:])    
        if not messages:
            raise ValueError("State contains no messages for initial processing.")
        try:
            structured_llm = _get_resilient_structured_llm(InitialResponse)
            result = structured_llm.invoke(messages)
            assert isinstance(result, InitialResponse)
        except Exception as e:
            print(f"[Error Boundary] Structured output or API failure: {str(e)}")
            result = InitialResponse(
                need_retrieval=True,       # Default safe fallback
                need_clarification=False,  
            )

        print(result)
        print(f"[Timing] initial_agent took {time.time() - start:.4f}s")

        msgs = state.get("messages", [])
        latest_question = msgs[-1].content if msgs else ""
        base_reset: dict[str, Any] = {
            "user_question": latest_question,
            "sub_questions": [],
            "retrieved_results": Overwrite([]),
            "reranked_results": Overwrite([]),
            "error_occurred": False,
            "error_cause": None,
            "error_detail": None,
        }

        if not result.need_retrieval:
            direct_text = result.response or ""
            return {
                **base_reset,
                "need_retrieval": False,
                "need_clarification": result.need_clarification,
                "final_answer": direct_text,
                "validation_result": {
                    "is_valid": True,
                    "confidence_score": 1.0,
                    "failure_type": "none",
                    "reason": "Direct response from initial router without retrieval.",
                },
                "messages": [AIMessage(content=direct_text)],
            }

        return {
            **base_reset,
            "need_retrieval": True,
            "need_clarification": result.need_clarification,
            "final_answer": "",
            "validation_result": None,
        }
    
    except ValueError as e:
        if "no messages" in str(e):
            print(str(e))
            fallback_msg = "Hello! How can I help you with Ethiopian higher education today?"
            return {
                "need_retrieval": False,
                "need_clarification": False,
                "user_question": "",
                "final_answer": fallback_msg,
                "sub_questions": [],
                "retrieved_results": Overwrite([]),
                "reranked_results": Overwrite([]),
                "validation_result": None,
                "messages": [AIMessage(content=fallback_msg)],
                "error_occurred": True
            }

        print(f"[ValueError in InitialAgent]: {str(e)}")
        raise

    except Exception as e:
        print(f"[Critical Error in InitialAgent]: {str(e)}")
        msgs = state.get("messages", [])
        fallback_msg = getattr(msgs[-1], "content", "Hello") if msgs else "Hello"
        return {
            "need_retrieval": True,
            "need_clarification": False,
            "user_question": fallback_msg,
            "final_answer": "",
            "sub_questions": [],
            "retrieved_results": Overwrite([]),
            "reranked_results": Overwrite([]),
            "validation_result": None,
            "error_occurred": True,
            "error_cause": classify_error_cause(e),
            "error_detail": f"InitialAgent: {e}",
        }
        
def decomposer_agent(state: AgentState) -> dict[str, Any]:
    try:
        start = time.time()
        print(">>> Decomposer Agent called")
        if not decomposer_prompt:
            system_prompt = SystemMessage(content="You are a query decomposer agent.")              # need improvement
        else:
            system_prompt = SystemMessage(content=decomposer_prompt)

        messages = [system_prompt] + list(state.get("messages", [])[-5:])
        try:
            structured_llm = _get_resilient_structured_llm(DecomposerResponse)
            result = structured_llm.invoke(messages)
            assert isinstance(result, DecomposerResponse)
        
        except Exception as e:
            print(f"[Error Boundary] Structured output or API failure: {str(e)}")
            raise         

        print(f"[Timing] decomposer_agent took {time.time() - start:.4f}s")
        return{
            "sub_questions": result.sub_questions
        }

    except Exception as e:
        print(f"[Error Boundary] Decomposer failed: {str(e)}. Falling back to direct query.")
        # Fallback: Use the user's original query as the sole sub-question
        fallback_q = state.get("user_question")
        return {
            "sub_questions": [fallback_q] if fallback_q else [],
            "error_occurred": True,
            "error_cause": classify_error_cause(e),
            "error_detail": f"DecomposerAgent: {e}",
        }

def retriever_agent(state: AgentState) -> dict[str, Any]:
    start = time.time()
    print(">>> Retriever Agent called")
    question = state.get("question")
    if not question:
        print("[Retriever Warning] Missing question in state.")
        return {
            "retrieved_results": []
        }
    try:
        category = state.get("category")
        if category:
            docs = retrieve_documents(question, category=category)
        else:
            docs = retriever.invoke(question)
        retrieved_result = RetrievedResult(
            question=question,
            documents=docs
        )
    except Exception as e:
        print(f"[Error Boundary] Retriever failed for query '{question}': {str(e)}")
        # Fallback: return empty documents so downstream synthesis doesn't crash
        docs = []
        cause = classify_error_cause(e, default_cause="retrieval_error")
        retrieved_result = RetrievedResult(
            question=question,
            documents=[],
            error=f"RetrieverAgent ({cause}): {e}",
        )
        
    print(f"[Timing] retriever_agent took {time.time() - start:.4f}s")
    return {
        "retrieved_results": [retrieved_result]
    }


def reranker_agent(state: AgentState) -> dict:
    start = time.time()
    print(">>> Reranker Agent called")

    all_reranked_results = []
    for res in state.get("retrieved_results", []):
        question = res.get("question") 
        docs = res.get("documents", []) 
        try:
            reranked_docs = reranker_function(question, docs) if (docs and question) else docs
        except Exception as e:
            print(f"[Error Boundary] Reranker failed for '{question}': {e}")
            reranked_docs = docs
        all_reranked_results.append(
            RerankedResult(question=question, documents=reranked_docs)
        )

    print(f"[Timing] reranker_agent took {time.time() - start:.4f}s")
    return {"reranked_results": all_reranked_results}


def synthesizer_agent(state: AgentState) -> dict:
    try:
        start = time.time()
        print(">>> Synthesizer Agent called")
        prompt = synthesizer_prompt or "You are a helpful educational assistant for Ethiopian higher education."        #need improvement
        system_prompt = SystemMessage(content=prompt)

        evidence = format_reranked_results(state.get("reranked_results", []))
        user_question = state.get("user_question", "General query")   

        recent_messages = state.get("messages", [])[:-1][-5:] if len(state.get("messages", [])) > 1 else []
        context_transcript = "\n".join([
            f"{msg.type.capitalize()}: {msg.content}" 
            for msg in recent_messages
        ]) if recent_messages else "No prior conversation context."

        message = HumanMessage(content=f"""
    Conversation History:
    {context_transcript}

    Current user query:
    {user_question}

    Retrieved evidence:
    {evidence}

    Using the conversation context and retrieved evidence, answer the
    current user query.

    Use the retrieved evidence as the factual source of truth.
    Use conversation context only to understand references, intent,
    and missing context.
        """)

        try:

            structured_llm = _get_resilient_structured_llm(SynthesizerResponse)
            result = structured_llm.invoke([system_prompt, message])
            assert isinstance(result, SynthesizerResponse)
            final_answer = result.final_answer
            synth_error_cause: str | None = state.get("error_cause")
            synth_error_detail: str | None = state.get("error_detail")
            synth_error_occurred = bool(state.get("error_occurred", False))
        except Exception as e:
            print(f"[Error Boundary] Synthesizer LLM invocation failed: {str(e)}")
            final_answer = "I apologize, but I encountered an error generating the final response based on the retrieved documents."
            synth_error_cause = classify_error_cause(e)
            synth_error_detail = f"SynthesizerAgent: {e}"
            synth_error_occurred = True

        print(f"[Timing] synthesizer_agent took {time.time() - start:.4f}s")
        return{
            "final_answer": final_answer,
            "try_no": state.get("try_no", 0) + 1,
            "error_occurred": synth_error_occurred,
            "error_cause": synth_error_cause,
            "error_detail": synth_error_detail,
        }
    
    except Exception as e:
        print(f"[Critical Error in SynthesizerAgent]: {str(e)}")
        return {
            "final_answer": "An unexpected error occurred while synthesizing your answer.",
            "try_no": state.get("try_no", 0) + 1,
            "error_occurred": True,
            "error_cause": classify_error_cause(e),
            "error_detail": f"SynthesizerAgent: {e}",
        }
    

def validator_agent(state: AgentState) -> dict:
    try:
        start = time.time()
        print(">>> Validator Agent called")
        prompt = validator_prompt or "You are a strict validator agent checking response accuracy against evidence."        #need improvement
        system_prompt = SystemMessage(content=prompt)
        user_question = state.get("user_question", "Unknown query")
        final_answer = state.get("final_answer", "No answer generated")
        compressed_retrieved_results = compress_retrieved_results(state.get("retrieved_results", []))
        compressed_reranked_results = compress_reranked_results(state.get("reranked_results", []))
        recent_messages = state.get("messages", [])[:-1][-5:]
        context_transcript = "\n".join([
            f"{msg.type.capitalize()}: {msg.content}" 
            for msg in recent_messages
        ]) if recent_messages else "No prior conversation context."

        message = HumanMessage(content=f"""
    Conversation History:
    {context_transcript}

    Orginal user query:                 
    {user_question}

    Retrieved Evidence:
    {compressed_retrieved_results}

    Reranked Evidence:
    {compressed_reranked_results}

    synthesized final answer:
    {final_answer}
        """)

        try:
            structured_llm = _get_resilient_structured_llm(ValidatorResponse)    
            result = structured_llm.invoke([system_prompt, message])
            assert isinstance(result, ValidatorResponse)
            validation_result = ValidationResult(
                is_valid=result.is_valid,
                confidence_score=result.confidence_score,
                failure_type=result.failure_type,
                reason=result.reason
            )
            error_occurred = bool(state.get("error_occurred", False))
            err_cause: str | None = state.get("error_cause")
            err_detail: str | None = state.get("error_detail")
        except Exception as e:
            print(f"[Error Boundary] Validator LLM invocation failed: {str(e)}")
            validation_result = ValidationResult(
                is_valid=True,
                confidence_score=0.0,  # Zero confidence since validation couldn't run
                failure_type="llm_invocation_error_fallback",
                reason=f"Validator failed due to error: {str(e)}",
            )
            error_occurred = True
            err_cause = state.get("error_cause") or classify_error_cause(e)
            err_detail = state.get("error_detail") or f"ValidatorAgent: {e}"
        
        print(f"[Timing] validator_agent took {time.time() - start:.4f}s")
        return {
            "validation_result": validation_result,
            "error_occurred": error_occurred,
            "error_cause": err_cause,
            "error_detail": err_detail,
        }
    
    except Exception as e:
        print(f"[Critical Error in ValidatorAgent]: {str(e)}")
        # Safe emergency fallback state return
        return {
            "validation_result": ValidationResult(
                is_valid=True,
                confidence_score=0.0,  # Zero confidence since validation couldn't run
                failure_type="critical_error_fallback",
                reason=str(e)
            ),
            "error_occurred": True,
            "error_cause": state.get("error_cause") or classify_error_cause(e),
            "error_detail": state.get("error_detail") or f"ValidatorAgent: {e}",
        }


#Reset nodes for retry
def reset_decomposer_node(state: AgentState) -> dict:
    print(">>> Resetting decomposition + retrieval state for retry...")
    return {
        "retrieved_results": Overwrite([]),
        "reranked_results": Overwrite([]),
        "sub_questions": Overwrite([]),
    }




def reset_retriever_node(state:AgentState) -> dict:
    start = time.time()
    print(">>> Resetting stale retrieval state for retry...")
    print(f"[Timing] reset_retriever_node took {time.time() - start:.4f}s")
    return{
        "retrieved_results": Overwrite([]),
        "reranked_results": Overwrite([])
    }

def reset_rerank_node(state: AgentState) -> dict:
    start = time.time()
    print(">>> Resetting stale rerank state for retry...")
    print(f"[Timing] reset_rerank_node took {time.time() - start:.4f}s")
    return {
        "reranked_results": Overwrite([])
    }


#fanout function
def retrieve_fan_out(state: AgentState):
    sub_questions = state.get("sub_questions", [])
    
    # Emergency fallback if sub_questions is empty or missing
    if not sub_questions:
        print("[Fan-Out Warning] No sub_questions found. Falling back to single user query.")
        fallback_q = state.get("user_question", "General query")
        sub_questions = [fallback_q]
        
    category = state.get("category")
    return [
        Send(
            "retriever",
            {"question": question, "category": category},
        )
        for question in sub_questions
    ]


#conditional routers
def initial_router(state: AgentState) -> str:
    if state.get("error_occurred", False):
        return "quit"
    if state.get("need_clarification", False):
        return "clarify"
    elif state.get("need_retrieval", False):
        return "need_retrieval"         #goes to decomposer
    else:
        return "quit"



def retry_router(state: AgentState) -> str:
    validation = state.get("validation_result")
    if not validation:
        return "END"

    if validation.get("is_valid", False):
        return "END"

    try_no = state.get("try_no", 1)
    max_try = state.get("max_try", 1)
    if try_no >= max_try:
        return "END"

    failure_type = validation.get("failure_type", "none")
    if failure_type in ("none", "llm_invocation_error_fallback", "critical_error_fallback"):
        return "END"
    return failure_type



def build_agent_graph(checkpointer: BaseCheckpointSaver | None = None):
    builder = StateGraph(AgentState)

    builder.add_node("initial", initial_agent)
    builder.add_node("decomposer", decomposer_agent)
    builder.add_node("retriever", retriever_agent)
    builder.add_node("reranker", reranker_agent)
    builder.add_node("synthesizer", synthesizer_agent)
    builder.add_node("validator", validator_agent)
    builder.add_node("reset_decomposer", reset_decomposer_node)
    builder.add_node("reset_retriever", reset_retriever_node)
    builder.add_node("reset_reranker", reset_rerank_node)

    builder.add_edge(START, "initial")
    builder.add_conditional_edges(
        "initial",
        initial_router,
        {
            "clarify": END,
            "need_retrieval": "decomposer",
            "quit": END,
        },
    )
    builder.add_conditional_edges("decomposer", retrieve_fan_out, ["retriever"])
    builder.add_edge("retriever", "reranker")
    builder.add_edge("reranker", "synthesizer")
    builder.add_edge("synthesizer", "validator")
    builder.add_conditional_edges(
        "validator",
        retry_router,
        {
            "END": END,
            "decomposition": "reset_decomposer",
            "retrieval": "reset_retriever",
            "reranking": "reset_reranker",
            "synthesis": "synthesizer",
        },
    )
    builder.add_conditional_edges("reset_retriever", retrieve_fan_out, ["retriever"])
    builder.add_edge("reset_reranker", "reranker")
    builder.add_edge("reset_decomposer", "decomposer")

    resolved_checkpointer = checkpointer if checkpointer is not None else MemorySaver()
    return builder.compile(checkpointer=resolved_checkpointer)


# Backward-compatible module-level graph for scripts/imports
main = build_agent_graph()

