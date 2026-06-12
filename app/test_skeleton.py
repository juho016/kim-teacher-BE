import fitz
import time
from collections import Counter
import os
import json
import uuid
import google.generativeai as genai

# 프로젝트의 DB 설정 불러오기 (경로가 다를 경우 알맞게 수정해주세요)
from app import models
from app.database import SessionLocal

# ==========================================
# 1. 제미나이 API 키 설정
# ==========================================
# (주의: 실제 서비스 배포 시 API 키는 .env 파일로 숨기는 것을 권장합니다)
GEMINI_API_KEY = "AIzaSyDJ__HuBeOTnAs4AOF-Pu9Q3iX-m6oL6MQ"
genai.configure(api_key=GEMINI_API_KEY)

# ==========================================
# 2. PDF 파일 경로 설정
# ==========================================
PDF_FILE_PATH = os.path.join(os.path.dirname(__file__), "Machine-Learning-Recommendation-2023.pdf")

def extract_lecture_skeleton(pdf_path):
    print("1. 교안 구조 정밀 스캔 시작...")
    start_time = time.time()

    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        print(f"❌ PDF 파일을 열 수 없습니다: {e}")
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
    print(f"-> 감지된 본문(Body) 폰트 크기: {body_size}pt")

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

    print(f"-> 스캔 완료 (소요 시간: {time.time() - start_time:.2f}초)")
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
   - 예를 들어 "Illustration 1 (1/5)" 부터 "(5/5)"까지 있다면, 이를 하나로 묶어서 "예제: 영화 추천 시스템 (Illustration)" 이라는 하나의 하위 노드로 만들어.
   - "Step 1", "Step 2" 등도 쪼개지 말고 "계산 단계 (Calculation Steps)" 처럼 크게 묶어.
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
          "children": [
            {{
              "title": "사용자 기반 CF",
              "start_page": 18,
              "end_page": 39,
              "children": [
                {{
                  "title": "예제: 5단계 예측 과정",
                  "start_page": 26,
                  "end_page": 39,
                  "children": []
                }}
              ]
            }}
          ]
        }}
      ]
    }}
  ]
}}
"""
    return prompt


def analyze_with_gemini(prompt):
    print("\n2. 제미나이 API에 구조 분석 요청 중... (약 10~15초 소요)")
    start_time = time.time()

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
        print(f"-> 제미나이 분석 완료 (소요 시간: {time.time() - start_time:.2f}초)")
        return response.text
    except Exception as e:
        print(f"❌ API 호출 실패: {e}")
        return None


def save_concept_tree(db_session, pdf_id, node_list, parent_id=None, level=0):
    """제미나이의 트리 JSON을 DB에 저장하며 계층 라벨링을 수행하는 함수"""
    for index, node in enumerate(node_list):
        current_concept_id = uuid.uuid4()

        title = node.get("title", "제목 없음")
        start_page = int(node.get("start_page", 0))
        end_page = int(node.get("end_page", 0))

        if start_page > end_page:
            start_page, end_page = end_page, start_page

        concept = models.Concept(
            concept_id=current_concept_id,
            pdf_id=pdf_id,
            title=title,
            start_page=start_page,
            end_page=end_page,
            order_index=index + 1,
            hierarchy_level=level,
            parent_concept_id=parent_id
        )
        db_session.add(concept)

        children = node.get("children", [])
        if children and len(children) > 0:
            save_concept_tree(db_session, pdf_id, children, current_concept_id, level + 1)

# ==========================================
# 실행부 (Main)
# ==========================================
if __name__ == "__main__":
    # 1. 뼈대 추출
    skeleton_result = extract_lecture_skeleton(PDF_FILE_PATH)

    if skeleton_result:
        # 2. 프롬프트 생성
        final_prompt = generate_dynamic_tree_prompt(skeleton_result)

        # 3. 제미나이 AI 호출
        json_response = analyze_with_gemini(final_prompt)

        if json_response:
            print("\n" + "="*60)
            print(" [제미나이 최종 분석 결과 (한글 트리 JSON)] ")
            print("="*60)
            try:
                parsed_json = json.loads(json_response)
                print(json.dumps(parsed_json, indent=2, ensure_ascii=False))

                print("\n3. 데이터베이스에 트리 구조 저장 중...")
                db = SessionLocal()
                try:
                    # 테스트용 임시 PDF ID 생성 (실제 서버 적용 시 업로드된 PDF의 ID 사용)
                    test_pdf_id = uuid.uuid4()

                    # 재귀 함수 호출하여 DB 메모리에 데이터 쌓기
                    save_concept_tree(
                        db_session=db,
                        pdf_id=test_pdf_id,
                        node_list=parsed_json["toc"]
                    )

                    # DB에 영구 저장 (commit)
                    db.commit()
                    print(f"✅ DB 테이블 저장 완료! (테스트 PDF ID: {test_pdf_id})")

                except Exception as db_err:
                    db.rollback()
                    print(f"❌ DB 저장 중 에러 발생: {db_err}")
                finally:
                    db.close()

            except json.JSONDecodeError:
                print("JSON 파싱 에러! 원본 텍스트 출력:")
                print(json_response)