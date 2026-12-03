"""Ollama의 gemma3:4b 모델에 답변 생성을 요청한다."""

import requests


DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "gemma3:4b"


def make_result(success, answer=None, model=None, details=None, error=None):
    """Ollama 호출 결과를 공통 딕셔너리 형식으로 만든다."""
    return {
        "success": success,
        "answer": answer,
        "model": model,
        "details": details or {},
        "error": error,
    }


def validate_messages(messages):
    """prompts.py에서 만든 messages가 기본 형식에 맞는지 확인한다."""
    if not isinstance(messages, list) or not messages:
        return False

    for message in messages:
        if not isinstance(message, dict):
            return False

        role = message.get("role")
        content = message.get("content")

        if role not in {"system", "user", "assistant"}:
            return False

        if not isinstance(content, str) or not content.strip():
            return False

    return True


def get_http_error(response):
    """Ollama가 반환한 HTTP 오류의 상세 내용을 안전하게 꺼낸다."""
    error_message = response.text.strip()
    error_data = None

    try:
        error_data = response.json()
    except ValueError:
        pass

    if isinstance(error_data, dict) and error_data.get("error"):
        error_message = str(error_data["error"])

    if not error_message:
        error_message = "Ollama가 상세 오류 메시지를 반환하지 않았습니다."

    return error_message, error_data


def ask_ollama(
    messages,
    timeout,
    base_url=DEFAULT_OLLAMA_BASE_URL,
    model=DEFAULT_OLLAMA_MODEL,
):
    """Ollama /api/chat에 messages를 보내고 생성된 답변을 반환한다."""
    if not validate_messages(messages):
        return make_result(False, error="Ollama에 전달할 messages 형식이 올바르지 않습니다.")

    if not base_url:
        return make_result(False, error="Ollama 기본 URL이 없습니다.")

    if not model:
        return make_result(False, error="Ollama 모델명이 없습니다.")

    if timeout is None or timeout <= 0:
        return make_result(False, error="응답 대기 시간은 0보다 커야 합니다.")

    url = base_url.rstrip("/") + "/api/chat"
    request_data = {
        "model": model,
        "messages": messages,
        "stream": False,
    }

    try:
        response = requests.post(
            url,
            json=request_data,
            headers={"Content-Type": "application/json"},
            timeout=timeout,
        )
    except requests.exceptions.Timeout:
        return make_result(False, model=model, error="Ollama 응답 시간이 초과되었습니다.")
    except requests.exceptions.ConnectionError:
        return make_result(False, model=model, error="Ollama에 연결할 수 없습니다.")
    except requests.exceptions.RequestException as error:
        return make_result(False, model=model, error=f"Ollama 요청에 실패했습니다: {error}")

    if not response.ok:
        error_message, error_data = get_http_error(response)
        return make_result(
            False,
            model=model,
            details={
                "status_code": response.status_code,
                "response": error_data or response.text,
                "request_model": model,
                "message_count": len(messages),
            },
            error=f"Ollama API 오류 {response.status_code}: {error_message}",
        )

    try:
        response_data = response.json()
    except ValueError:
        return make_result(
            False,
            model=model,
            details={"status_code": response.status_code},
            error="Ollama 응답이 JSON 형식이 아닙니다.",
        )

    message = response_data.get("message")
    if not isinstance(message, dict):
        return make_result(False, model=model, error="Ollama 응답에 message가 없습니다.")

    answer = message.get("content")
    if not isinstance(answer, str) or not answer.strip():
        return make_result(False, model=model, error="Ollama가 빈 답변을 반환했습니다.")

    if response_data.get("done") is False:
        return make_result(False, model=model, error="Ollama 답변 생성이 완료되지 않았습니다.")

    details = {
        "done": response_data.get("done"),
        "done_reason": response_data.get("done_reason"),
        "created_at": response_data.get("created_at"),
        "total_duration": response_data.get("total_duration"),
        "load_duration": response_data.get("load_duration"),
        "prompt_eval_count": response_data.get("prompt_eval_count"),
        "eval_count": response_data.get("eval_count"),
    }

    return make_result(
        True,
        answer=answer.strip(),
        model=response_data.get("model", model),
        details=details,
    )
