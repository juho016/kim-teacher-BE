import fitz
import time
from collections import Counter
import json
import uuid
import google.generativeai as genai
from app import models

# ==========================================
# 1. 제미나이 API 키 설정 (환경변수 권장)
# ==========================================
GEMINI_API_KEY = "AIzaSyDJ__HuBeOTnAs4AOF-Pu9Q3iX-m6oL6MQ"
genai.configure(api_key=GEMINI_API_KEY)

def extract_lecture_skeleton_from_stream(pdf_bytes: bytes):
    """
    [수정됨] 파일 경로가 아닌 바이너리(bytes) 데이터를 직접 받아 메모리에서 처리합니다.
    """
    print("1. 교안 뼈대 추출 시작 (메모리 스트림)...")

    try:
        # 파일 대신 메모리 바이트 스트림을 직접 엽니다
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as e:
        print(f"❌ PDF 스트림을 열 수 없습니다: {e}")
        return []

    all_sizes = []
    raw_spans = []

    for page_num in range(len(doc)):
        page = doc[page_num]
        blocks = page.get_text("dict")["blocks"]

        for b in blocks:
            if b.get('type') == 0:
                for l in b.get("lines", []):
                    for s in l.get("spans", []):
                        text = s["text"].strip()
                        if len(text) > 1 and not text.isdigit():
                            size = round(s["size"], 1)
                            all_sizes.append(size)
                            raw_spans.append({
                                "page": page_num + 1,
                                "text": text,
                                "size": size
                            })

    if not all_sizes:
        print("텍스트를 추출할 수 없습니다.")
        return []

    size_counts = Counter(all_sizes)
    body_size = size_counts.most_common(1)[0][0]

    skeleton_data = []
    current_text = ""
    current_page = 0
    current_size = 0

    for span in raw_spans:
        if span["size"] > body_size + 0.5:
            if current_page != span["page"] or current_size != span["size"]:
                if current_text:
                    skeleton_data.append(f"[Page {current_page}] [{current_size}pt] {current_text.strip()}")
                current_text = span["text"] + " "
                current_page = span["page"]
                current_size = span["size"]
            else:
                current_text += span["text"] + " "

    if current_text:
        skeleton_data.append(f"[Page {current_page}] [{current_size}pt] {current_text.strip()}")

    return skeleton_data

def generate_dynamic_tree_prompt(skeleton_list):
    skeleton_text = "\n".join(skeleton_list)
    prompt = f"""너는 대학 전공 교안을 분석하여 학생들이 한눈에 학습 흐름을 파악할 수 있도록 '학습 목차 트리(Concept Tree)'를 구성하는 일타 강사야.
아래 데이터는 PDF 슬라이드의 제목들을 추출한 날것의 데이터야.
학생들이 학습하기 좋은 '직관적인 구조'로 데이터를 그룹화해서 JSON으로 만들어줘.

*** [핵심 구조화 및 그룹화 규칙] ***
*** 중요: 모든 title(제목) 값은 반드시 자연스러운 한국어로 번역 및 요약해서 출력해. ***
1. **적절한 뎁스 유지 (Depth 2~3):** 너무 뭉뚱그리지 말고, 대주제(Level 1) 아래에 중주제(Level 2), 그리고 의미 있는 구체적 학습 단계(Level 3)까지는 살려둬.
2. **연속된 과정 묶기 (Illustration, Steps):** 개별 페이지마다 쪼개지 마. 
3. **핵심 내용 요약 제목 부여:** 단순히 원본 슬라이드 제목만 쓰지 말고, 해당 섹션이 무엇을 설명하는지 한국어로 괄호와 함께 요약해줘도 좋아.
4. **노이즈 완전 삭제:** Roadmap, Homework, Acknowledgments, End of Class 등 안내용 슬라이드는 JSON에서 완전히 빼.

--- 추출된 뼈대 데이터 ---
{skeleton_text}
--- 데이터 끝 ---

[출력 JSON 형식 예시]
{{
  "document_title": "기계학습 추천 시스템",
  "toc": [
    {{
      "title": "추천 시스템 소개",
      "start_page": 4,
      "end_page": 10,
      "children": []
    }},
    {{
      "title": "협업 필터링 (Collaborative Filtering)",
      "start_page": 12,
      "end_page": 117,
      "children": [
        {{
          "title": "메모리 기반 기법",
          "start_page": 15,
          "end_page": 61,
          "children": []
        }}
      ]
    }}
  ]
}}
"""
    return prompt

def analyze_with_gemini(prompt):
    try:
        model = genai.GenerativeModel(
            'gemini-2.5-flash',
            generation_config={
                "response_mime_type": "application/json",
                "max_output_tokens": 8192,
                "temperature": 0.2
            }
        )
        response = model.generate_content(prompt)
        return response.text
    except Exception as e:
        print(f"❌ API 호출 실패: {e}")
        return None

def save_concept_tree(db_session, pdf_id, node_list, parent_id=None, level=0):
    """
    [수정됨] 기존 Concept이 아닌, 신규 테이블인 models.LectureTree에 저장합니다.
    """
    for index, node in enumerate(node_list):
        current_node_id = uuid.uuid4()

        title = node.get("title", "제목 없음")
        start_page = int(node.get("start_page", 0))
        end_page = int(node.get("end_page", 0))

        if start_page > end_page:
            start_page, end_page = end_page, start_page

        # 📌 models.Concept 가 아닌 models.LectureTree 사용!
        tree_node = models.LectureTree(
            tree_node_id=current_node_id,
            pdf_id=pdf_id,
            title=title,
            start_page=start_page,
            end_page=end_page,
            order_index=index + 1,
            hierarchy_level=level,
            parent_node_id=parent_id
        )
        db_session.add(tree_node)

        # 자식이 있다면 재귀 호출
        children = node.get("children", [])
        if children and len(children) > 0:
            save_concept_tree(db_session, pdf_id, children, current_node_id, level + 1)