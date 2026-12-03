"""FastAPI 애플리케이션과 챗봇 HTTP API를 정의한다."""

import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from app import chatbot
from app import ollama_api


class ChatRequest(BaseModel):
    """React가 보내는 챗봇 질문 요청이다."""

    message: str = Field(min_length=1)
    conversation_id: Optional[str] = None


class ChatResponse(BaseModel):
    """FastAPI가 React에 반환하는 챗봇 응답이다."""

    request_id: str
    conversation_id: Optional[str]
    status: str
    intent: Dict[str, Any]
    answer: Optional[str]
    evidence: Optional[Dict[str, Any]]
    clarification: Optional[Dict[str, Any]]
    warnings: List[Dict[str, Any]]
    error: Optional[Dict[str, Any]]


class HealthResponse(BaseModel):
    """FastAPI 실행 상태 응답이다."""

    status: str


app = FastAPI(
    title="사료 공급망 운영 보조 챗봇",
    version="1.0.0",
)


SETTINGS = {}
APP_TIMEZONE = None


def read_required_env(name):
    """필수 환경 변수를 읽고 없으면 오류를 발생시킨다."""
    value = os.getenv(name)

    if value is None or not value.strip():
        raise RuntimeError(f"필수 환경 변수가 없습니다: {name}")

    return value.strip()


def read_positive_float_env(name):
    """0보다 큰 실수 환경 변수를 읽는다."""
    value = read_required_env(name)

    try:
        number = float(value)
    except ValueError as error:
        raise RuntimeError(f"{name}은 숫자여야 합니다.") from error

    if number <= 0:
        raise RuntimeError(f"{name}은 0보다 커야 합니다.")

    return number


def read_ratio_env(name, allow_zero=False):
    """0과 1 사이의 유사도 기준값을 읽는다."""
    value = read_required_env(name)

    try:
        number = float(value)
    except ValueError as error:
        raise RuntimeError(f"{name}은 숫자여야 합니다.") from error

    if allow_zero:
        valid = 0 <= number <= 1
    else:
        valid = 0 < number <= 1

    if not valid:
        raise RuntimeError(f"{name} 값의 범위가 올바르지 않습니다.")

    return number


def read_positive_int_env(name):
    """0보다 큰 정수 환경 변수를 읽는다."""
    value = read_required_env(name)

    try:
        number = int(value)
    except ValueError as error:
        raise RuntimeError(f"{name}은 정수여야 합니다.") from error

    if number <= 0:
        raise RuntimeError(f"{name}은 0보다 커야 합니다.")

    return number


def load_settings():
    """환경 변수에서 챗봇 설정을 읽는다."""
    data_source = read_required_env("DATA_SOURCE").upper()
    if data_source not in {"ACTUAL", "SIMULATED"}:
        raise RuntimeError("DATA_SOURCE는 ACTUAL 또는 SIMULATED여야 합니다.")

    timezone_name = read_required_env("APP_TIMEZONE")
    try:
        timezone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as error:
        raise RuntimeError("APP_TIMEZONE을 확인할 수 없습니다.") from error

    settings = {
        "spring_base_url": read_required_env("SPRING_BASE_URL"),
        "spring_timeout": read_positive_float_env("SPRING_TIMEOUT"),
        "ollama_timeout": read_positive_float_env("OLLAMA_TIMEOUT"),
        "minimum_similarity": read_ratio_env("MINIMUM_SIMILARITY"),
        "minimum_difference": read_ratio_env(
            "MINIMUM_DIFFERENCE",
            allow_zero=True,
        ),
        "data_source": data_source,
        "conversation_history_limit": read_positive_int_env(
            "CONVERSATION_HISTORY_LIMIT"
        ),
        "ollama_base_url": os.getenv(
            "OLLAMA_BASE_URL",
            ollama_api.DEFAULT_OLLAMA_BASE_URL,
        ).strip(),
        "ollama_model": os.getenv(
            "OLLAMA_MODEL",
            ollama_api.DEFAULT_OLLAMA_MODEL,
        ).strip(),
    }

    return settings, timezone


def configure_cors():
    """CORS_ORIGINS가 설정된 경우에만 해당 출처를 허용한다."""
    origins_text = os.getenv("CORS_ORIGINS", "").strip()

    if not origins_text:
        return

    origins = []
    for origin in origins_text.split(","):
        origin = origin.strip()
        if origin:
            origins.append(origin)

    if "*" in origins:
        raise RuntimeError("CORS_ORIGINS에는 * 대신 허용할 React 주소를 지정해야 합니다.")

    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["POST", "GET"],
            allow_headers=["Content-Type"],
        )


configure_cors()


@app.on_event("startup")
def startup_event():
    """서버 시작 시 설정과 TF-IDF 모델을 준비한다."""
    global SETTINGS
    global APP_TIMEZONE

    SETTINGS, APP_TIMEZONE = load_settings()

    project_root = Path(__file__).resolve().parent.parent
    csv_path = project_root / "data" / "intents.csv"

    if not csv_path.is_file():
        raise RuntimeError("의도 분류 CSV 파일을 찾을 수 없습니다.")

    chatbot.initialize_chatbot(str(csv_path))


def get_error_status_code(result):
    """챗봇 오류 코드에 맞는 HTTP 상태 코드를 결정한다."""
    error = result.get("error") or {}
    error_code = error.get("code")

    if error_code == "EMPTY_MESSAGE":
        return 400

    if error_code == "SPRING_API_ERROR":
        return 502

    return 500


@app.get("/chat-api/v1/health", response_model=HealthResponse)
def health():
    """FastAPI 프로세스가 요청을 받을 수 있는지 확인한다."""
    return {"status": "up"}


@app.get("/chat-test", response_class=HTMLResponse)
def chat_test_page():
    """기본 챗봇 기능을 확인할 테스트용 HTML 화면을 반환한다."""
    project_root = Path(__file__).resolve().parent.parent
    html_path = project_root / "templates" / "index.html"

    return HTMLResponse(
        content=html_path.read_text(encoding="utf-8"),
        status_code=200,
    )


@app.post("/chat-api/v1/chat", response_model=ChatResponse)
def chat(request: ChatRequest):
    """사용자 질문을 처리하고 챗봇 답변을 반환한다."""
    message = request.message.strip()

    if not message:
        result = chatbot.make_response(
            status="error",
            conversation_id=request.conversation_id,
            answer="질문을 입력해 주세요.",
            error={
                "code": "EMPTY_MESSAGE",
                "message": "질문이 비어 있습니다.",
            },
        )
        return JSONResponse(status_code=400, content=result)

    if not SETTINGS or APP_TIMEZONE is None:
        result = chatbot.make_response(
            status="error",
            conversation_id=request.conversation_id,
            answer="챗봇이 아직 초기화되지 않았습니다.",
            error={
                "code": "CHATBOT_NOT_INITIALIZED",
                "message": "서버 초기화 상태를 확인해 주세요.",
            },
        )
        return JSONResponse(status_code=503, content=result)

    now = datetime.now(APP_TIMEZONE)

    try:
        result = chatbot.process_question(
            question=message,
            settings=SETTINGS,
            analysis_date=now.date().isoformat(),
            analysis_time=now.isoformat(),
            conversation_id=request.conversation_id,
        )
    except Exception:
        result = chatbot.make_response(
            status="error",
            conversation_id=request.conversation_id,
            answer="챗봇 처리 중 오류가 발생했습니다.",
            error={
                "code": "INTERNAL_ERROR",
                "message": "서버 로그에서 오류 내용을 확인해 주세요.",
                "request_reference": str(uuid4()),
            },
        )
        return JSONResponse(status_code=500, content=result)

    if result.get("status") == "error":
        status_code = get_error_status_code(result)
        return JSONResponse(status_code=status_code, content=result)

    return result
