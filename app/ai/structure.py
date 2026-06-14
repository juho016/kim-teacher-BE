from . import guard
from .. import schemas

def analyze_document_structure(full_text: str) -> schemas.DocumentStructureResponse:
    """
    PDF 전체 텍스트를 받아 Gemini를 이용해 개념 구조를 분석하고,
    Pydantic 모델로 검증된 JSON을 반환합니다.
    """
    system_prompt = """
    You are an expert in academic knowledge engineering. Your task is to extract the key concepts from the provided text in a specific format.

    **VERY IMPORTANT RULE:**
    - The VERY FIRST concept in the output list **MUST** have its `concept_type` set to `intro`. This first concept represents the foundational knowledge or overview of the document.
    - All subsequent concepts should have a `concept_type` of `concept` or `section`.

    **Output Rules:**
    1.  For each concept, provide: `title`, `description`, `start_page`, `end_page`, `concept_type`, and `hierarchy_level`.
    2.  `concept_type` for the first item in the list **MUST BE `intro`**.
    3.  `concept_type` for all other items **MUST BE `concept` or `section`**.
    4.  `hierarchy_level` should be 0 for main topics and 1 for sub-topics.
    5.  The `description` must be a concise, single sentence.
    6.  Do not include page numbers in the `title` or `description`.
    7.  Focus on meaningful learning concepts and exclude administrative content.

    **Example of a valid start of the response:**
    ```json 
    {
      "concepts": [
        {
          "title": "Introduction to Machine Learning",
          "description": "Provides a basic definition of machine learning and its applications.",
          "start_page": 1,
          "end_page": 2,
          "concept_type": "intro",
          "hierarchy_level": 0
        },
        {
          "title": "Supervised Learning",
          "description": "Explains the concept of supervised learning where models are trained on labeled data.",
          "start_page": 3,
          "end_page": 5,
          "concept_type": "concept",
          "hierarchy_level": 0
        }
      ]
    }
    ```

    The output must be a single JSON object. Return only JSON.
    """

    user_prompt = f"""
    Analyze the following document text and provide the structure as a JSON object, strictly following the system instructions.
    The text is formatted as '--- Page X ---\n[content]'.
    
    Text:
    {full_text}
    """

    # guard.py의 call_gpt 함수를 그대로 사용
    validated_response = guard.call_gpt(
        system_role=system_prompt,
        user_prompt=user_prompt,
        output_model=schemas.DocumentStructureResponse,
        model_name="gemini-2.5-flash-lite"
    )

    return validated_response
