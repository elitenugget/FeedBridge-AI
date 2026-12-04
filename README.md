# FeedBridge AI Agent

사료 공급망 운영 데이터를 자연어로 조회하고 재고 부족과 출하 위험을 설명하는 AI 에이전트 프로젝트입니다.

## 프로젝트 소개

FeedBridge의 상품, 농장, 로트, 주문, 출하 및 재고 데이터는 Spring Boot와 Oracle에서 관리됩니다. 기존 관리 시스템에서는 사용자가 여러 화면과 데이터를 직접 확인해야 했기 때문에, 필요한 정보를 자연어 질문으로 조회하고 운영 위험을 빠르게 파악할 수 있는 보조 도구가 필요했습니다.

이 프로젝트는 다음을 목적으로 개발했습니다.

- 사용자의 한국어 질문에서 조회 의도와 검색 조건을 추출합니다.
- Spring Boot REST API를 통해 실제 운영 데이터를 조회합니다.
- 재고 부족과 출하 위험을 정해진 업무 기준으로 계산합니다.
- Ollama의 `gemma3:4b` 모델로 조회 결과를 이해하기 쉬운 한국어 답변으로 변환합니다.
- 생성 답변이 원본 데이터와 맞지 않으면 검증된 대체 답변을 반환합니다.
- 기존 React 관리 화면에서 iframe 방식으로 AI 에이전트를 사용할 수 있습니다.

## 개발 환경

| 구분 | 환경 |
| --- | --- |
| 운영체제 | Windows |
| IDE | IntelliJ IDEA |
| Python | 3.13.18 |
| AI 에이전트 서버 | FastAPI / Uvicorn |
| 기존 백엔드 | Spring Boot / JPA |
| 데이터베이스 | Oracle |
| 기존 프런트엔드 | React |
| 로컬 LLM 실행 | Ollama |

## 기술 스택

- Python: AI 에이전트의 전체 처리 흐름 구현
- FastAPI: 챗봇 API와 테스트 화면 제공
- Pydantic: 요청 및 응답 데이터 검증
- scikit-learn: 문자 단위 TF-IDF 벡터화와 코사인 유사도 계산
- CSV: 의도별 예시 질문 관리
- requests: Spring Boot 및 Ollama REST API 호출
- Pandas: 재고 및 출하 데이터 가공
- Decimal: 수량 계산의 정확도 유지
- Ollama / `gemma3:4b`: 실제 조회·분석 결과를 한국어 답변으로 생성
- HTML / CSS / JavaScript: 독립 실행 가능한 챗봇 테스트 화면

## 사용 라이브러리

다음 버전은 2026년 12월 4일 `final-project-chatbot` Conda 환경에서 확인한 값입니다.

### 프로젝트에서 직접 사용하는 라이브러리

| 라이브러리 | 버전 | 사용 목적 |
| --- | ---: | --- |
| `fastapi` | 0.165.0 | 챗봇 REST API, 상태 확인 API 및 테스트 화면 제공 |
| `uvicorn` | 0.55.0 | FastAPI 애플리케이션 실행을 위한 ASGI 서버 |
| `pydantic` | 2.14.4 | 질문 요청과 챗봇 응답 데이터 검증 |
| `requests` | 2.34.2 | Spring Boot REST API와 Ollama API 호출 |
| `pandas` | 3.1.2 | 조회 데이터 변환 및 재고·출하 위험 분석 |
| `scikit-learn` | 1.9.1 | 문자 단위 TF-IDF 벡터화와 코사인 유사도 계산 |

### 함께 설치된 의존성 라이브러리

아래 패키지는 위 라이브러리를 설치할 때 함께 설치된 하위 의존성입니다.

| 라이브러리 | 버전 | 라이브러리 | 버전 |
| --- | ---: | --- | ---: |
| `annotated-doc` | 0.0.7 | `annotated-types` | 0.8.0 |
| `anyio` | 4.16.0 | `certifi` | 2026.11.20 |
| `charset-normalizer` | 3.5.3 | `click` | 8.5.1 |
| `cloudpickle` | 3.1.3 | `h11` | 0.16.0 |
| `idna` | 3.20 | `joblib` | 1.6.0 |
| `narwhals` | 2.30.0 | `numpy` | 2.5.5 |
| `opentelemetry-api` | 1.45.3 | `packaging` | 26.3 |
| `pydantic-core` | 2.50.5 | `python-dateutil` | 4.0.0 |
| `scipy` | 1.18.1 | `starlette` | 1.10.0 |
| `threadpoolctl` | 3.8.0 | `typing-extensions` | 4.16.0 |
| `typing-inspection` | 0.4.5 | `tzdata` | 2026.6 |
| `urllib3` | 2.8.0 |  |  |

가상환경의 패키지 관리 도구는 `pip` 26.2.2, `setuptools` 84.2.1, `wheel` 0.48.0입니다.

다음 Python 표준 라이브러리도 사용합니다. 표준 라이브러리는 별도로 설치하지 않습니다.

- `csv`: `intents.csv` 읽기
- `re`: 한국어 질문 정규화와 검색 조건 추출
- `datetime`, `zoneinfo`: 날짜 조건과 애플리케이션 시간대 처리
- `decimal`: 재고 및 수량의 정확한 계산
- `json`: Ollama 프롬프트용 데이터 변환
- `uuid`: 요청 ID와 대화 ID 생성
- `pathlib`: 테스트 HTML 파일 경로 처리

Ollama는 Python 라이브러리가 아니라 별도로 실행되는 로컬 LLM 서버입니다. 이 프로젝트는 `requests`로 Ollama의 `/api/chat` API를 호출합니다.

## 주요 기능

AI 에이전트는 다음 7가지 핵심 기능을 제공합니다.

1. 상품 조회
   - 전체 또는 단건 상품 조회
   - 상품 ID, 상품 코드, 상품명, 축종, 사육 단계, 공급 상태 등 검색
2. 로트 조회
   - 전체 또는 단건 로트 조회
   - 상품, 품질 상태, 제조일 및 유통기한 조건 조회
3. 주문 조회
   - 주문과 주문 품목 조회
   - 농장, 주문 상태 및 날짜 조건 조회
4. 출하 조회
   - 출하와 출하 품목 조회
   - 출하 상태 및 최근 출하 조회
5. 재고 조회
   - 로트별 현재고 계산
   - 상품별 가용재고 계산
6. 재고 부족 분석
   - 가용재고, 안전재고 및 주문 잔량 비교
   - 부족 상태와 부족 수량 및 판단 근거 제공
7. 출하 위험 분석
   - 주문 잔량, 확정 출하 수량, 배송 예정일 및 가용재고 비교
   - 위험 주문과 주문 품목 및 판단 근거 제공

추가 처리 기능은 다음과 같습니다.

- 낮은 유사도 또는 지원하지 않는 질문 안내
- 조회 결과 없음과 외부 API 호출 실패 구분
- Ollama 연결 실패, 시간 초과 및 HTTP 오류 처리
- 답변의 식별자, 건수, 상태 및 수량 검증
- 잘못되거나 중간에 종료된 생성 답변 대신 정확한 대체 답변 반환
- 대화 기록 관리(현재 실행 중인 프로세스 메모리 사용)

## AI 처리 방식

1. 질문 정규화
   - 공백과 표현을 정리합니다.
   - 의도 분류용 문장에서는 ID 숫자를 같은 표현으로 정규화합니다.
   - 실제 검색 ID는 원본 질문에서 별도로 추출하여 유지합니다.
2. 질문 의도 분류
   - `data/intents.csv`의 예시 질문을 읽습니다.
   - `analyzer="char"`, `ngram_range=(2, 3)`인 TF-IDF 모델을 생성합니다.
   - 사용자 질문과 예시 질문의 코사인 유사도를 비교합니다.
   - 최고 점수와 두 번째 점수의 차이가 설정 기준에 미달하면 확인 질문 또는 미지원 안내를 반환합니다.
3. 검색 조건 추출
   - ID, 상품 코드, 상품명, 축종, 급여 단계, 상태와 날짜를 추출합니다.
   - 오늘, 이번 주, 이번 달과 같은 상대 날짜는 애플리케이션 시간대를 기준으로 변환합니다.
4. 실제 데이터 조회
   - 질문에 필요한 Spring Boot REST API만 호출합니다.
   - Python에서 Oracle에 직접 연결하지 않습니다.
5. 데이터 분석
   - Pandas와 Decimal을 사용해 로트 현재고, 상품 가용재고, 주문 잔량을 계산합니다.
   - 확정된 업무 기준에 따라 재고 부족과 출하 위험을 판단합니다.
6. 답변 생성 및 검증
   - 사용자 질문, 실제 조회 데이터와 분석 결과를 프롬프트로 구성합니다.
   - Ollama `gemma3:4b`에 `/api/chat` 요청을 보냅니다.
   - 생성 답변의 ID, 상태, 건수와 수량을 원본 데이터와 비교합니다.
   - 검증에 실패하면 원본 데이터를 사용한 축약 대체 답변을 반환합니다.

## 시스템 아키텍처

```text
사용자
  │
  ▼
React FeedBridge 관리 화면
  │ iframe: /chat-test
  ▼
FastAPI AI 에이전트 (:8000)
  ├─ CSV + TF-IDF + 코사인 유사도: 질문 의도 분류
  ├─ Spring Boot REST API 호출
  │      │
  │      ▼
  │   FeedBridge Spring Boot (:8088)
  │      │ JPA
  │      ▼
  │   Oracle Database (:1521)
  ├─ Pandas + Decimal: 재고 부족·출하 위험 분석
  └─ Ollama API (:11434)
         │
         ▼
      gemma3:4b
  │
  ▼
검증된 한국어 답변 반환
```

각 프로젝트는 독립적으로 실행됩니다. React와 Spring Boot는 기존 FeedBridge 프로젝트에 있고, 이 저장소는 Python AI 에이전트만 포함합니다.

## 프로젝트 구조

```text
final_project_chatbot/
├─ app/
│  ├─ __init__.py       # app을 Python 패키지로 인식
│  ├─ main.py           # FastAPI 객체, 환경 설정, API 매핑, CORS
│  ├─ chatbot.py        # 전체 챗봇 처리 흐름과 대화 기록 관리
│  ├─ nlp.py            # CSV 읽기, 텍스트 정규화, 의도 분류, 조건 추출
│  ├─ spring_api.py     # Spring Boot REST API 호출과 오류 처리
│  ├─ analysis.py       # 재고 계산, 재고 부족 및 출하 위험 분석
│  ├─ prompts.py        # 시스템 프롬프트와 답변 생성·검증 규칙
│  └─ ollama_api.py     # Ollama /api/chat 호출과 응답 처리
├─ data/
│  └─ intents.csv       # 7가지 의도의 한국어 예시 질문
├─ templates/
│  └─ index.html        # HTML/CSS/JavaScript 기반 테스트 채팅 화면
├─ .gitignore           # 가상환경, 비밀 설정, 캐시 및 대용량 파일 제외
└─ README.md             # 프로젝트 설명과 실행 방법
```

## 실행 방법

### 1. Conda 가상환경 생성 및 활성화

이미 가상환경이 있다면 생성 명령은 생략합니다.

```cmd
conda create -n final-project-chatbot python=3.13
conda activate final-project-chatbot
cd /d C:\PythonStudy\final_project_chatbot
```

PowerShell에서는 `/d`를 사용하지 않고 다음과 같이 이동합니다.

```powershell
Set-Location C:\PythonStudy\final_project_chatbot
conda activate final-project-chatbot
```

### 2. 필수 패키지 설치

```cmd
pip install fastapi uvicorn pydantic requests pandas scikit-learn
```

### 3. Ollama 모델 준비 및 실행

```cmd
ollama pull gemma3:4b
ollama serve
```

`11434` 포트를 이미 사용 중이라는 메시지가 나오면 Ollama가 실행 중이므로 `ollama serve`를 다시 실행하지 않습니다.

### 4. 환경 변수 설정

다음은 Windows CMD 예시입니다. 비밀번호나 Oracle 접속정보는 Python 프로젝트에서 사용하지 않습니다.

```cmd
set DATA_SOURCE=ACTUAL
set APP_TIMEZONE=Asia/Seoul
set SPRING_BASE_URL=http://localhost:8088
set SPRING_TIMEOUT=10
set OLLAMA_TIMEOUT=180
set MINIMUM_SIMILARITY=0.30
set MINIMUM_DIFFERENCE=0.05
set CONVERSATION_HISTORY_LIMIT=10
set OLLAMA_BASE_URL=http://localhost:11434
set OLLAMA_MODEL=gemma3:4b
set CORS_ORIGINS=http://localhost:8088
```

유사도 기준값과 시간 제한은 테스트가 완료된 프로젝트 설정값을 사용해야 합니다. 위 값이 실제 실행 환경과 다르면 기존 환경 값을 우선합니다.

PowerShell에서는 `set` 대신 다음과 같이 `$env:`를 사용합니다.

```powershell
$env:DATA_SOURCE = "ACTUAL"
$env:APP_TIMEZONE = "Asia/Seoul"
$env:SPRING_BASE_URL = "http://localhost:8088"
$env:SPRING_TIMEOUT = "10"
$env:OLLAMA_TIMEOUT = "180"
$env:MINIMUM_SIMILARITY = "0.30"
$env:MINIMUM_DIFFERENCE = "0.05"
$env:CONVERSATION_HISTORY_LIMIT = "10"
$env:OLLAMA_BASE_URL = "http://localhost:11434"
$env:OLLAMA_MODEL = "gemma3:4b"
$env:CORS_ORIGINS = "http://localhost:8088"
```

### 5. 서버 실행

Spring Boot, Oracle과 Ollama를 먼저 실행한 후 FastAPI를 실행합니다.

```cmd
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 6. 접속 및 상태 확인

- FastAPI 상태 확인: `http://localhost:8000/chat-api/v1/health`
- 독립 테스트 화면: `http://localhost:8000/chat-test`
- FeedBridge React 화면: `http://localhost:8088`
- FastAPI 문서: `http://localhost:8000/docs`

## API 사용 예시

### 요청

```http
POST /chat-api/v1/chat
Content-Type: application/json
```

```json
{
  "message": "로트 ID 1번의 현재 재고를 알려줘",
  "conversation_id": "demo-conversation"
}
```

### 응답 예시

```json
{
  "request_id": "요청마다 생성되는 UUID",
  "conversation_id": "demo-conversation",
  "status": "success",
  "intent": {
    "code": "inventory_inquiry",
    "confidence": 0.8694703439511793
  },
  "answer": "로트 ID 1번, 로트 번호 LOT-01-01: 현재고 5425.0kg입니다.",
  "evidence": {},
  "clarification": null,
  "warnings": [],
  "error": null
}
```

## 시연용 질문

다음 질문으로 7가지 핵심 기능을 순서대로 확인할 수 있습니다. 질문에 사용한 ID는 현재 데이터베이스에 존재하는 실제 숫자로 변경합니다.

1. 상품 조회: `상품 ID 1번의 상세 정보를 알려줘.`
2. 로트 조회: `로트 ID 1번의 제조일, 유통기한, 품질 상태를 알려줘.`
3. 주문 조회: `주문 ID 3번의 주문 정보와 주문 품목을 알려줘.`
4. 출하 조회: `최근 출하 내역을 알려줘.`
5. 재고 조회: `로트 ID 1번의 현재 재고를 알려줘.`
6. 재고 부족 분석: `안전재고보다 가용재고가 부족한 상품을 분석해줘.`
7. 출하 위험 분석: `주문 잔량과 가용재고를 기준으로 출하 위험이 있는 주문을 알려줘.`

한 질문의 답변이 완전히 출력된 다음 다음 질문을 입력합니다. Ollama 생성 답변이 검증을 통과하지 못해도 실제 조회 데이터로 만든 정확한 대체 답변이 반환되면 정상 처리입니다.

## 실행 화면 및 검증 결과

### 테스트 채팅 화면

`http://localhost:8000/chat-test`에서 질문 입력창, 전송 버튼과 대화 출력 영역을 사용할 수 있습니다. FeedBridge React 화면에서는 우측 하단의 AI 에이전트 버튼을 누르면 동일한 화면이 iframe으로 열립니다.

### 실제 통합 검증 결과

2026년 12월 3일 실제 실행 환경에서 다음 결과를 확인했습니다.

| 검증 항목 | 결과 |
| --- | --- |
| Spring Boot–Oracle 연결 | 정상 |
| FastAPI–Spring Boot 연결 | 정상 |
| FastAPI–Ollama 연결 | 정상 |
| 상품·농장·로트·주문·주문품목·출하·출하품목·재고이동 CRUD | 정상 |
| 7가지 AI 에이전트 핵심 기능 | 정상 |
| 로트 ID 1 현재고 | 5,425kg |
| 재고 부족 분석 | 61개 |
| 출하 위험 분석 | 주문 420건, 주문 품목 840건 |
| 생성 답변 검증 및 대체 답변 | 정상 |

대량 분석은 데이터 건수와 PC의 Ollama 처리 성능에 따라 응답 시간이 길어질 수 있습니다. 생성 답변이 검증을 통과하지 못하더라도 실제 조회 데이터로 만든 대체 답변이 반환되면 정상 처리입니다.

## 주의 사항

- `.env`, 데이터베이스 비밀번호, API 키와 실제 개인정보를 GitHub에 올리지 않습니다.
- Python AI 에이전트는 Oracle에 직접 연결하지 않고 Spring Boot REST API만 사용합니다.
- 대화 기록은 현재 FastAPI 프로세스 메모리에 저장되므로 서버를 재시작하면 초기화됩니다.
- 운영 배포용 HTTPS, 인증, 접근 제어와 영구 대화 저장소는 현재 개발 범위에 포함되지 않습니다.
