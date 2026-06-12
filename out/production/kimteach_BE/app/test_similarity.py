import pdfplumber
import psycopg2
import time
import numpy as np
from sentence_transformers import SentenceTransformer, util

# --- DB 연결 정보 및 설정 ---
DB_HOST = "aws-1-ap-northeast-2.pooler.supabase.com"
DB_USER = "postgres.ybbpbjirxnwtkonoggme"
DB_NAME = "postgres"
DB_PASS = "123kimteach123"
DB_PORT = "6543"

PDF_FILE_PATH = "sample_book.pdf" # DB가 아닌 원본 PDF 파일 경로를 입력하세요.
TEST_THRESHOLD = 0.5

def extract_layout_from_pdf(pdf_path):
    """
    원본 PDF에서 줄(Line) 단위로 텍스트와 폰트 크기를 추출합니다.
    이 과정이 있어야 '제목'과 '본문'을 구분할 수 있습니다.
    """
    print("\n1. 원본 PDF에서 레이아웃 및 텍스트 추출 중...")
    lines = []

    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages, 1):
            words = page.extract_words(extra_attrs=["size"])
            if not words: continue

            # y축 좌표(top) 기준으로 정렬하여 줄(Line) 단위로 묶기
            words.sort(key=lambda w: w['top'])

            current_line = []
            current_top = words[0]['top']

            for word in words:
                # 오차범위 3px 이내면 같은 줄로 취급
                if abs(word['top'] - current_top) < 3:
                    current_line.append(word)
                else:
                    text = " ".join([w['text'] for w in current_line])
                    max_size = max([w['size'] for w in current_line])
                    lines.append({"page": page_num, "text": text, "size": max_size})

                    current_line = [word]
                    current_top = word['top']

            if current_line: # 마지막 줄 처리
                text = " ".join([w['text'] for w in current_line])
                max_size = max([w['size'] for w in current_line])
                lines.append({"page": page_num, "text": text, "size": max_size})

    return lines

def hybrid_semantic_chunking(lines, similarity_threshold):
    """
    1차: 폰트 크기(Header) 기준으로 대분류 분리
    2차: 텍스트 의미(Similarity) 기준으로 소분류 분리
    """
    print("\n2. 모델 로드 중 (paraphrase-multilingual-MiniLM-L12-v2)...")
    model = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')

    # 폰트 크기 분포를 분석하여 상위 15% 크기를 '제목(Header)'으로 간주
    valid_sizes = [line['size'] for line in lines if len(line['text'].strip()) > 5]
    if not valid_sizes: return []
    header_threshold = np.percentile(valid_sizes, 85)

    print(f"-> 자동 감지된 제목(Header) 폰트 크기 기준: {header_threshold:.2f}pt 이상")
    print("-" * 60)

    chunks = []
    current_chunk_text = ""
    current_chunk_pages = set()
    chunk_group_id = 1

    # 초기 임베딩 설정
    prev_embedding = None

    for line in lines:
        text = line['text'].strip()
        if len(text) < 5: continue # 너무 짧은 노이즈 텍스트 무시

        is_header = line['size'] >= header_threshold
        curr_embedding = model.encode(text, convert_to_tensor=True)

        # 새 덩어리를 시작해야 하는 2가지 조건
        # 1. 시각적 단절: 폰트 크기가 커서 새로운 제목(상위 개념)이 시작될 때
        # 2. 의미적 단절: 이전 내용과 유사도가 임계값 미만일 때

        start_new_chunk = False
        status_msg = ""

        if prev_embedding is not None:
            cosine_score = util.cos_sim(prev_embedding, curr_embedding).item()

            if is_header:
                start_new_chunk = True
                status_msg = f"새 제목 감지 ({line['size']:.1f}pt)"
            elif cosine_score < similarity_threshold:
                start_new_chunk = True
                status_msg = f"의미 단절 (유사도 {cosine_score:.3f})"
        else:
            status_msg = "문서 시작"

        if start_new_chunk:
            # 기존 덩어리 저장
            chunks.append({
                "chunk_group_id": chunk_group_id,
                "pages": list(current_chunk_pages),
                "text": current_chunk_text.strip()
            })
            print(f"[Chunk {chunk_group_id} 마감] 사유: {status_msg}")

            # 새 덩어리 초기화
            chunk_group_id += 1
            current_chunk_text = text + " "
            current_chunk_pages = {line['page']}
        else:
            # 텍스트 이어 붙이기
            current_chunk_text += text + " "
            current_chunk_pages.add(line['page'])

        prev_embedding = curr_embedding

    # 마지막 덩어리 저장
    if current_chunk_text:
        chunks.append({
            "chunk_group_id": chunk_group_id,
            "pages": list(current_chunk_pages),
            "text": current_chunk_text.strip()
        })

    return chunks

def main():
    print("=" * 60)
    print(" 계층형 하이브리드 청킹 (Layout + Semantic) 시작 ")
    print("=" * 60)

    start_time = time.time()

    # 1. 레이아웃 기반 텍스트 추출
    lines_data = extract_layout_from_pdf(PDF_FILE_PATH)
    if not lines_data:
        print("❌ PDF 텍스트 추출 실패")
        return

    # 2. 시각적/의미론적 분석 기반 청킹
    final_chunks = hybrid_semantic_chunking(lines_data, TEST_THRESHOLD)

    print("-" * 60)
    print("\n[요약 보고서]")
    print(f"- 총 처리 소요 시간: {time.time() - start_time:.2f}초")
    print(f"- 생성된 총 논리적 그룹(chunk_group_id) 개수: {len(final_chunks)}개")
    print("=" * 60)

    # 여기서 생성된 final_chunks 데이터를 기반으로 LLM에 넘겨 Concept을 추출하거나 DB에 Insert 합니다.
    # 예시 출력:
    # print(final_chunks[0])

if __name__ == "__main__":
    main()