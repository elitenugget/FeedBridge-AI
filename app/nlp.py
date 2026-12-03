"""질문 의도 분류와 조회 조건 추출 기능을 제공한다."""

import csv
import re
from datetime import datetime, timedelta

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


# intents.csv에서 사용할 수 있는 의도 목록이다.
SUPPORTED_INTENTS = {
    "product_inquiry",
    "lot_inquiry",
    "order_inquiry",
    "shipment_inquiry",
    "inventory_inquiry",
    "inventory_shortage_analysis",
    "shipment_risk_analysis",
}


# 의도 구분에 영향이 적은 공통 요청 표현이다.
CLASSIFICATION_STOP_PHRASES = [
    "정보를",
    "내용을",
    "정보",
    "내용",
    "알려줘",
    "보여줘",
    "조회해줘",
    "확인해줘",
    "찾아줘",
    "알려 주세요",
    "보여 주세요",
]


def load_intent_data(csv_path):
    """CSV 파일을 읽고 질문과 의도 목록을 반환한다."""
    intent_data = []
    seen_questions = set()

    with open(csv_path, "r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)

        if reader.fieldnames is None:
            raise ValueError("의도 분류 CSV에 헤더가 없습니다.")

        required_columns = {"question", "intent"}
        if not required_columns.issubset(set(reader.fieldnames)):
            raise ValueError("의도 분류 CSV에는 question과 intent 컬럼이 필요합니다.")

        for row_number, row in enumerate(reader, start=2):
            question = row["question"].strip()
            intent = row["intent"].strip()

            if not question:
                raise ValueError(f"{row_number}행의 질문이 비어 있습니다.")

            if not intent:
                raise ValueError(f"{row_number}행의 의도가 비어 있습니다.")

            if intent not in SUPPORTED_INTENTS:
                raise ValueError(f"{row_number}행에 지원하지 않는 의도가 있습니다: {intent}")

            normalized_question = normalize_text_for_classification(question)

            if not normalized_question:
                raise ValueError(f"{row_number}행의 질문을 정규화할 수 없습니다.")

            if normalized_question in seen_questions:
                raise ValueError(f"{row_number}행에 중복 질문이 있습니다: {question}")

            seen_questions.add(normalized_question)
            intent_data.append(
                {
                    "question": question,
                    "normalized_question": normalized_question,
                    "intent": intent,
                }
            )

    if not intent_data:
        raise ValueError("의도 분류 CSV에 질문 데이터가 없습니다.")

    return intent_data


def normalize_text(text):
    """한국어 질문을 TF-IDF 비교에 사용할 수 있도록 단순하게 정리한다."""
    if not isinstance(text, str):
        return ""

    normalized_text = text.strip().lower()

    # 한글, 영문, 숫자, 공백, 하이픈을 제외한 문자는 공백으로 바꾼다.
    # 하이픈은 상품 코드, 로트 번호, 날짜를 보존하기 위해 남긴다.
    normalized_text = re.sub(r"[^가-힣a-z0-9\s-]", " ", normalized_text)
    normalized_text = re.sub(r"\s+", " ", normalized_text)

    return normalized_text.strip()


def normalize_text_for_classification(text):
    """의도 분류에서 ID 숫자가 점수에 영향을 주지 않도록 정규화한다."""
    normalized_text = normalize_text(text)

    # 상품 1번과 상품 2번처럼 ID만 다른 질문을 같은 표현으로 비교한다.
    # 실제 ID 추출은 이 함수가 아니라 원본 질문을 사용하는 extract_conditions에서 한다.
    normalized_text = re.sub(r"\d+", " 숫자 ", normalized_text)

    # 여러 의도에서 반복되는 요청 표현보다 상품, 로트, 주문, 출하 같은
    # 핵심 업무 단어가 유사도에 더 크게 반영되도록 공통 표현을 제거한다.
    for phrase in CLASSIFICATION_STOP_PHRASES:
        normalized_text = normalized_text.replace(phrase, " ")

    normalized_text = re.sub(r"\s+", " ", normalized_text)

    return normalized_text.strip()


def create_intent_model(intent_data):
    """CSV 질문으로 TF-IDF 모델과 예시 질문 벡터를 만든다."""
    questions = []
    intents = []

    for item in intent_data:
        questions.append(item["normalized_question"])
        intents.append(item["intent"])

    # 한국어의 띄어쓰기, 조사, 어미 차이에 덜 민감하도록
    # 두 글자와 세 글자 단위의 문자 조각을 비교한다.
    vectorizer = TfidfVectorizer(
        analyzer="char",
        ngram_range=(2, 3),
    )
    question_vectors = vectorizer.fit_transform(questions)

    return {
        "vectorizer": vectorizer,
        "question_vectors": question_vectors,
        "questions": questions,
        "intents": intents,
    }


def classify_intent(question, model_data, minimum_similarity, minimum_difference):
    """질문과 CSV 예시의 유사도를 비교하여 질문 의도를 분류한다.

    minimum_similarity와 minimum_difference는 검증 후 확정할 값이므로
    이 함수에 임의의 기본값을 두지 않는다.
    """
    if not 0 < minimum_similarity <= 1:
        raise ValueError("minimum_similarity는 0보다 크고 1 이하여야 합니다.")

    if not 0 <= minimum_difference <= 1:
        raise ValueError("minimum_difference는 0 이상 1 이하여야 합니다.")

    normalized_question = normalize_text_for_classification(question)

    if not normalized_question:
        return {
            "status": "unsupported",
            "intent": None,
            "confidence": 0.0,
            "second_intent": None,
            "second_confidence": 0.0,
            "message": "질문 내용을 확인할 수 없습니다.",
        }

    vectorizer = model_data["vectorizer"]
    question_vectors = model_data["question_vectors"]
    intents = model_data["intents"]

    user_vector = vectorizer.transform([normalized_question])
    similarity_values = cosine_similarity(user_vector, question_vectors)[0]

    # 같은 의도의 예시가 여러 개이므로 의도별 최고 점수를 사용한다.
    intent_scores = {}

    for index, similarity in enumerate(similarity_values):
        intent = intents[index]
        score = float(similarity)

        if intent not in intent_scores or score > intent_scores[intent]:
            intent_scores[intent] = score

    sorted_scores = sorted(
        intent_scores.items(),
        key=lambda item: item[1],
        reverse=True,
    )

    best_intent, best_score = sorted_scores[0]
    second_intent = None
    second_score = 0.0

    if len(sorted_scores) > 1:
        second_intent, second_score = sorted_scores[1]

    score_difference = best_score - second_score

    if best_score < minimum_similarity:
        return {
            "status": "unsupported",
            "intent": None,
            "confidence": best_score,
            "second_intent": second_intent,
            "second_confidence": second_score,
            "message": "지원하는 질문 의도를 확인할 수 없습니다.",
        }

    if score_difference < minimum_difference:
        return {
            "status": "clarification_required",
            "intent": best_intent,
            "confidence": best_score,
            "second_intent": second_intent,
            "second_confidence": second_score,
            "message": "질문의 의미가 여러 의도와 유사하여 확인이 필요합니다.",
        }

    return {
        "status": "classified",
        "intent": best_intent,
        "confidence": best_score,
        "second_intent": second_intent,
        "second_confidence": second_score,
        "message": "질문 의도를 분류했습니다.",
    }


def find_number(text, patterns):
    """여러 정규식 중 먼저 발견한 숫자를 정수로 반환한다."""
    for pattern in patterns:
        match = re.search(pattern, text)

        if match:
            return int(match.group(1))

    return None


def find_text(text, patterns):
    """라벨 뒤에 명시된 한글·영문 검색어를 반환한다."""
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            value = match.group(1).strip(" -")
            if value:
                return value

    return None


def resolve_date_range(relative_period, reference_date):
    """상대 날짜 표현을 시작일과 종료일로 변환한다."""
    if not relative_period or not reference_date:
        return None, None

    try:
        base_date = datetime.strptime(reference_date, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None, None

    if relative_period == "today":
        start_date = base_date
        end_date = base_date
    elif relative_period == "this_week":
        start_date = base_date - timedelta(days=base_date.weekday())
        end_date = start_date + timedelta(days=6)
    elif relative_period == "this_month":
        start_date = base_date.replace(day=1)
        next_month = (start_date.replace(day=28) + timedelta(days=4)).replace(day=1)
        end_date = next_month - timedelta(days=1)
    else:
        return None, None

    return start_date.isoformat(), end_date.isoformat()


def extract_conditions(question, intent=None, reference_date=None):
    """사용자 질문에서 기본적인 조회 조건을 추출한다."""
    normalized_question = normalize_text(question)

    conditions = {
        "product_id": None,
        "product_code": None,
        "product_name": None,
        "livestock_type": None,
        "feeding_stage": None,
        "lot_id": None,
        "lot_number": None,
        "order_id": None,
        "order_item_id": None,
        "shipment_id": None,
        "farm_id": None,
        "start_date": None,
        "end_date": None,
        "relative_period": None,
        "status": None,
        "latest": False,
    }

    conditions["product_id"] = find_number(
        normalized_question,
        [r"상품\s*(\d+)\s*번", r"상품\s*id\s*(\d+)"],
    )
    conditions["lot_id"] = find_number(
        normalized_question,
        [r"로트\s*(\d+)\s*번", r"로트\s*id\s*(\d+)"],
    )
    conditions["order_id"] = find_number(
        normalized_question,
        [r"주문\s*(\d+)\s*번", r"(\d+)\s*번\s*주문", r"주문\s*id\s*(\d+)"],
    )
    conditions["order_item_id"] = find_number(
        normalized_question,
        [r"주문\s*품목\s*(\d+)\s*번", r"주문\s*품목\s*id\s*(\d+)"],
    )
    conditions["shipment_id"] = find_number(
        normalized_question,
        [r"출하\s*(\d+)\s*번", r"(\d+)\s*번\s*출하", r"출하\s*id\s*(\d+)"],
    )
    conditions["farm_id"] = find_number(
        normalized_question,
        [r"농장\s*(\d+)\s*번", r"농장\s*id\s*(\d+)"],
    )

    lot_number_match = re.search(r"\blot-[a-z0-9-]+\b", normalized_question)
    if lot_number_match:
        conditions["lot_number"] = lot_number_match.group(0).upper()

    labeled_product_code = re.search(
        r"상품\s*코드\s*[은는이가:]?\s*([a-z0-9-]+)",
        normalized_question,
    )
    if labeled_product_code:
        conditions["product_code"] = labeled_product_code.group(1).upper()

    # LOT으로 시작하지 않는 영문-숫자 형식을 상품 코드 후보로 사용한다.
    code_matches = re.findall(r"\b[a-z]{2,}-[a-z0-9-]*\d[a-z0-9-]*\b", normalized_question)
    for code in code_matches:
        if conditions["product_code"] is None and not code.startswith("lot-"):
            conditions["product_code"] = code.upper()
            break

    # 자유 문장 전체를 상품명으로 오인하지 않도록 라벨이 있는 표현만 추출한다.
    conditions["product_name"] = find_text(
        normalized_question,
        [
            r"상품명\s*[은는이가:]?\s*([가-힣a-z0-9][가-힣a-z0-9\s-]*?)\s*(?:상품|조회|정보|알려|보여|찾아|$)",
            r"([가-힣a-z0-9-]+)\s*상품\s*(?:조회|정보|알려|보여|찾아)",
        ],
    )
    quoted_product = re.search(
        r"['\"]([^'\"]+)['\"]\s*상품",
        question.strip().lower(),
    )
    if quoted_product:
        conditions["product_name"] = quoted_product.group(1).strip()

    generic_product_words = {"전체", "모든", "활성", "비활성", "차단된"}
    if conditions["product_name"] in generic_product_words:
        conditions["product_name"] = None
    conditions["livestock_type"] = find_text(
        normalized_question,
        [r"축종\s*[은는이가:]?\s*([가-힣a-z0-9-]+)"],
    )
    conditions["feeding_stage"] = find_text(
        normalized_question,
        [r"급여\s*단계\s*[은는이가:]?\s*([가-힣a-z0-9-]+)"],
    )

    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", normalized_question)
    if dates:
        conditions["start_date"] = dates[0]
    if len(dates) > 1:
        conditions["end_date"] = dates[1]
    elif len(dates) == 1:
        conditions["end_date"] = dates[0]

    if "오늘" in normalized_question:
        conditions["relative_period"] = "today"
    elif "이번 주" in normalized_question or "이번주" in normalized_question:
        conditions["relative_period"] = "this_week"
    elif "이번 달" in normalized_question or "이번달" in normalized_question:
        conditions["relative_period"] = "this_month"

    if conditions["relative_period"]:
        start_date, end_date = resolve_date_range(
            conditions["relative_period"],
            reference_date,
        )
        conditions["start_date"] = start_date
        conditions["end_date"] = end_date

    if intent == "shipment_inquiry":
        latest_words = ["최근 출하", "최신 출하", "가장 최근 출하"]
        conditions["latest"] = any(
            word in normalized_question for word in latest_words
        )

    conditions["status"] = extract_status(normalized_question, intent)

    return conditions


def extract_status(normalized_question, intent):
    """질문의 의도에 맞는 상태 조건을 추출한다."""
    if intent == "product_inquiry":
        if "공급 차단" in normalized_question or "차단된 상품" in normalized_question:
            return "BLOCKED"
        if "공급 가능" in normalized_question:
            return "AVAILABLE"
        if "비활성" in normalized_question:
            return "N"
        if "활성" in normalized_question:
            return "Y"

    if intent == "lot_inquiry":
        if "품질 차단" in normalized_question or "차단된 로트" in normalized_question:
            return "BLOCKED"
        if "사용 가능한 로트" in normalized_question or "품질 정상" in normalized_question:
            return "AVAILABLE"

    if intent == "order_inquiry":
        if "확정" in normalized_question:
            return "CONFIRMED"
        if "취소" in normalized_question:
            return "CANCELLED"
        if "초안" in normalized_question or "작성 중" in normalized_question:
            return "DRAFT"

    if intent == "shipment_inquiry":
        if "확정" in normalized_question:
            return "CONFIRMED"
        if "취소" in normalized_question:
            return "CANCELLED"
        if "대기" in normalized_question or "초안" in normalized_question:
            return "DRAFT"

    return None


def analyze_question(
    question,
    model_data,
    minimum_similarity,
    minimum_difference,
    reference_date=None,
):
    """의도 분류와 조회 조건 추출 결과를 하나의 딕셔너리로 반환한다."""
    classification = classify_intent(
        question,
        model_data,
        minimum_similarity,
        minimum_difference,
    )

    conditions = {}
    if classification["status"] != "unsupported":
        conditions = extract_conditions(
            question,
            classification["intent"],
            reference_date,
        )

    return {
        "question": question,
        "normalized_question": normalize_text_for_classification(question),
        "classification": classification,
        "conditions": conditions,
    }
