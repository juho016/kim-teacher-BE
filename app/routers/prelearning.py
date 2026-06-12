from fastapi import APIRouter, HTTPException, UploadFile, File
import io
from pypdf import PdfReader

from .. import schemas
from ..ai import structure # AI 구조 분석 모듈 임포트

# 라우터 설정
router = APIRouter(
    prefix="/prelearning",
    tags=["Pre-learning"],
    responses={404: {"description": "Not found"}},
)

@router.post("/briefing-from-pdf", response_model=schemas.PrelearningBriefingResponse)
async def generate_prelearning_briefing_from_pdf(file: UploadFile = File(...)):
    """
    업로드된 PDF 파일을 실시간으로 분석하여 AI 예습 브리핑 정보를 생성합니다.
    (DB 저장 X, 실시간 처리)
    """
    if not file.filename.endswith('.pdf'):
        raise HTTPException(status_code=400, detail="PDF 파일만 업로드할 수 있습니다.")

    try:
        # 1. PDF 파일 메모리에서 읽기 및 텍스트 추출
        content = await file.read()
        pdf_reader = PdfReader(io.BytesIO(content))
        
        full_text = ""
        for page in pdf_reader.pages:
            page_text = page.extract_text()
            if page_text:
                full_text += page_text + "\n"

        if not full_text.strip():
            raise HTTPException(status_code=400, detail="PDF에서 텍스트를 추출할 수 없습니다.")

        # 2. AI를 통해 실시간으로 문서 구조 분석
        structure_response = structure.analyze_document_structure(full_text[:3000])
        
        concepts = structure_response.concepts
        if not concepts:
            raise HTTPException(status_code=404, detail="AI가 문서에서 핵심 개념을 추출하지 못했습니다.")

        # 3. 분석된 개념 데이터를 예습 브리핑 형식으로 가공
        lesson_title = "핵심 주제"
        background_knowledge = []
        key_concepts = []

        # 가장 상위 레벨(hierarchy_level=0)의 첫번째 개념을 대주제로 간주
        top_level_concept = next((c for c in concepts if c.hierarchy_level == 0), None)
        if top_level_concept:
            lesson_title = top_level_concept.title
        elif concepts:
            lesson_title = concepts[0].title

        # 1. AI 응답 타입에 의존하지 않고, 무조건 첫 번째 개념을 '기반 지식'으로 강제 할당
        if concepts:
            first_concept = concepts[0]
            if first_concept.title and first_concept.description:
                background_knowledge.append(f"{first_concept.title}: {first_concept.description}")

        # 2. 두 번째 개념부터는 모두 '핵심 개념'으로 할당
        for concept in concepts[1:]:
            if concept.title and concept.description:
                key_concepts.append(f"{concept.title}: {concept.description}")
                
        # 4. 최종 응답 데이터 구성
        return schemas.PrelearningBriefingResponse(
            courseTitle=file.filename.replace('.pdf', ''),
            lessonTitle=lesson_title,
            backgroundKnowledge=background_knowledge,
            keyConcepts=key_concepts
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"브리핑 생성 중 오류가 발생했습니다: {str(e)}")
