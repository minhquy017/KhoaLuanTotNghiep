# -*- coding: utf-8 -*-
"""
LANGGRAPH AGENTIC RAG (ĐIỀU PHỐI ĐA NGUỒN TRI THỨC VỚI LANGGRAPH & QWEN2.5-VL)
Khóa luận Tốt nghiệp ngành Khoa học Dữ liệu và Trí tuệ Nhân tạo (DS&AI K3 - HUET)
Khoa Kỹ thuật và Công nghệ - Đại học Huế
Đề tài: Hệ thống Hỏi đáp và Gợi ý Lịch trình Du lịch Thông minh dựa trên Đồ thị Tri thức Không gian và LLM
-----------------------------------------------------------------------------------------------------
Kiến trúc State Graph:
  [START]
     │
     ▼
  1. [extract_and_retrieve_kg]  --> Truy xuất Đồ thị Không gian (NetworkX: SERVES, NEAR_BY, LOCATED_IN)
     │
     ▼
  2. [retrieve_vector_reviews]  --> Truy xuất 1.69M reviews (ChromaDB) + Đánh giá Confidence Score
     │
     ▼
  <grade_confidence> (Conditional Edge: Router)
     ├── (Score >= 0.40 & có dữ liệu nội bộ) ────────┐
     │                                                │
     └── (Score < 0.40 hoặc thiếu thông tin) ──┐      │
                                               ▼      │
                                   3. [web_search_fallback] (DuckDuckGo / Wiki)
                                               │      │
                                               ▼      ▼
                                      4. [generate_response] (Ollama Qwen2.5-VL:7b GPU)
                                               │
                                               ▼
                                             [END]
"""

import os
import sys
import re
import math
import unicodedata
from typing import TypedDict, List, Dict, Any, Optional, Literal, Tuple

# Bắt buộc UTF-8 stdout trên Windows
try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(BASE_DIR, "..", ".."))
sys.path.append(PROJECT_ROOT)

from langgraph.graph import StateGraph, END, START
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_ollama import ChatOllama

from src.graph.graph_retriever import get_graph_retriever, strip_accents, OFFICIAL_HUE_LANDMARKS_META
from src.graph.spatial_indexer import haversine_distance
from src.rag.vector_retriever import get_vector_retriever
from src.rag.visual_retriever import get_visual_retriever
from src.rag.web_search_tool import get_web_search_tool
from src.rag.weather_rules import (
    classify_weather,
    is_weather_question,
    is_travel_recommendation_query,
    is_explicit_weather_seed_query,
    is_flight_or_future_weather,
    is_warm_dish,
    get_weather_kg_seeds,
    build_weather_prompt_section,
    build_weather_answer,
)
from src.rag.session_memory import (
    resolve_anaphora,
    sanitize_session_context,
    build_session_context,
    format_history_for_prompt,
    infer_context_from_history,
)


# =============================================================================
# 0. CHUẨN HÓA VÀ LỌC BỎ KÝ TỰ / TIẾNG TRUNG TRONG PHẢN HỒI (CJK SANITIZER)
# =============================================================================
CJK_PUNCTUATION_MAP = {
    '，': ', ', '。': '. ', '、': ', ', '；': '; ', '：': ': ',
    '？': '? ', '！': '! ', '（': ' (', '）': ') ', '【': ' [',
    '】': '] ', '《': ' "', '》': '" ', '“': '"', '”': '"',
    '‘': "'", '’': "'", '—': ' - ', '…': '...', '·': ' · ',
    '「': '"', '」': '"', '『': '"', '』': '"', '〈': '<', '〉': '>',
}

# Regex nhận diện ký tự chữ Hán / CJK ideographs & radicals
CJK_CHAR_REGEX = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff\u2e80-\u2eff]+')


def sanitize_vietnamese_response(text: str) -> str:
    """
    Chuẩn hóa văn bản đầu ra từ LLM:
    - Loại bỏ triệt để chữ Hán / tiếng Trung sót lại từ pre-training data của model
    - Thay thế dấu câu tiếng Trung (full-width) sang dấu câu chuẩn tiếng Việt
    - Dọn dẹp dấu ngoặc rỗng (), [] và khoảng trắng thừa sau khi xóa chữ Hán
    """
    if not text:
        return ""

    # 1. Chuyển đổi dấu câu tiếng Trung sang dấu chuẩn
    for cjk_char, std_punct in CJK_PUNCTUATION_MAP.items():
        text = text.replace(cjk_char, std_punct)

    # 2. Xóa bỏ ký tự chữ Hán
    text = CJK_CHAR_REGEX.sub('', text)

    # 3. Dọn dẹp các ngoặc rỗng còn sót lại (ví dụ sau khi xóa '(顺化)' còn lại '()')
    text = re.sub(r'\(\s*\)', '', text)
    text = re.sub(r'\[\s*\]', '', text)
    text = re.sub(r'\"\"\s*', '', text)

    # 4. Chuẩn hóa khoảng trắng và dấu câu
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\s+([,.:;!?])', r'\1', text)
    text = re.sub(r'([,;:])\1+', r'\1', text)
    # Rút gọn các dấu chấm lặp vô lý (trừ dấu 3 chấm ...)
    text = re.sub(r'\.{4,}', '...', text)

    # Chuẩn hóa khoảng trắng đầu dòng sau xuống dòng
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(lines).strip()


_LODGING_TOKENS = (
    "khach san", "luu tru", "homestay", "resort", "nha nghi", "villa", "bungalow",
    "hostel", "motel", "guesthouse", "guest house",
    "phong nghi", "dat phong", "thue phong", "tim phong", "cho nghi", "cho o", "cho tro",
    "ngu qua dem", "qua dem", "o qua dem", "nghi qua dem", "nghi dem", "ngu dem",
    "de ngu", "cho ngu", "noi ngu", "ngu lai", "nghi lai", "o lai",
    "hotel", "lodging", "accommodation", "where to stay", "places to stay", "overnight", "stay overnight",
)
_LODGING_RE = re.compile(r"\b(?:" + "|".join(_LODGING_TOKENS) + r")\b")
_LODGING_SUBTYPE_TOKENS = ("homestay", "resort", "villa", "boutique", "hostel")


def _extract_lodging_keyword(norm_q: str) -> Optional[str]:
    for kw in _LODGING_SUBTYPE_TOKENS:
        if re.search(rf"\b{kw}\b", norm_q):
            return kw
    return None


def _is_lodging_intent(norm_q: str) -> bool:
    return bool(_LODGING_RE.search(norm_q or ""))


def _parse_radius_km(norm_q: str, default: float = 2.0) -> float:
    km_match = re.search(r'(\d+(?:\.\d+)?)\s*(?:km|cay|kilomet)', norm_q or "")
    if km_match:
        try:
            return min(10.0, max(0.5, float(km_match.group(1))))
        except Exception:
            pass
    return default


_INTENT_CATEGORY_MAP = {
    "lodging": "hotel",
    "hotel": "hotel",
    "food": "restaurant",
    "restaurant": "restaurant",
    "cafe": "cafe",
    "attraction": "attraction",
}

_OFF_TOPIC_KEYWORDS = (
    "ronaldo", "messi", "bong da", "football", "soccer", "world cup", "champions league",
    "chung khoan", "bitcoin", "crypto", "forex", "python", "javascript", "lap trinh",
    "viet code", "phuong trinh", "dao ham", "tich phan", "toan hoc", "vat ly", "hoa hoc",
    "tu vi", "xo so", "valorant", "lien minh", "chatgpt",
)
_OFF_TOPIC_RE = re.compile(r"\b(?:" + "|".join(_OFF_TOPIC_KEYWORDS) + r")\b")
_OUT_OF_SCOPE_MSG_VI = (
    "Dạ xin lỗi bạn, em là Trợ lý Du lịch Cố đô Huế nên chỉ hỗ trợ các câu hỏi liên quan đến "
    "du lịch, tham quan di tích, ẩm thực, lưu trú, di chuyển và thời tiết tại Huế. "
    "Bạn hãy đặt câu hỏi về trải nghiệm tại Cố đô Huế để em hỗ trợ tốt nhất nhé!"
)
_OUT_OF_SCOPE_MSG_EN = (
    "Sorry, I am the Huế Smart Tourism Assistant and can only help with questions about "
    "sightseeing, local food, accommodation, getting around, and weather in Huế. "
    "Please ask me anything about visiting Huế!"
)


def _classify_intent_with_llm(query: str) -> Tuple[Optional[str], Optional[bool]]:
    """Fallback phân loại ý định & phạm vi Huế bằng LLM. Trả về (category_or_None, is_in_scope_or_None)."""
    if not query or len(query.strip()) < 4:
        return None, None
    prompt = (
        "Phân loại câu hỏi sau xem có thuộc phạm vi DU LỊCH, ĐI LẠI, ĂN UỐNG, LƯU TRÚ tại HUẾ hay không, chọn ĐÚNG 1 nhãn:\n"
        "- lodging: hỏi chỗ ngủ, khách sạn, homestay tại Huế\n"
        "- food: hỏi ăn uống, quán ăn, đặc sản tại Huế\n"
        "- cafe: hỏi quán cà phê, trà, thư giãn tại Huế\n"
        "- attraction: hỏi tham quan, di tích, lịch sử, văn hóa, cảnh đẹp Huế\n"
        "- transport: hỏi đi lại, phương tiện, vé máy bay/tàu xe, thời tiết cho chuyến đi Huế\n"
        "- other: mọi chủ đề ngoài lề (bóng đá, Ronaldo/Messi, lập trình, toán học, chính trị, chứng khoán, du lịch tỉnh khác không liên quan Huế)\n"
        f"Câu hỏi: {query.strip()}\n"
        "Chỉ trả về đúng 1 từ nhãn:"
    )
    try:
        runner = llm.bind(num_predict=16, temperature=0.0) if hasattr(llm, "bind") else llm
        raw = getattr(runner.invoke([HumanMessage(content=prompt)]), "content", "") or ""
        m = re.search(
            r"\b(lodging|hotel|food|restaurant|cafe|attraction|transport|other)\b",
            strip_accents(raw),
        )
        label = m.group(1) if m else ""
        if label in _INTENT_CATEGORY_MAP:
            return _INTENT_CATEGORY_MAP[label], True
        if label == "transport":
            return None, True
        if label == "other":
            return None, False
        return None, None
    except Exception:
        return None, None


# =============================================================================
# 1. ĐỊNH NGHĨA TRẠNG THÁI HỆ THỐNG (STATE DEFINITION)
# =============================================================================
class TourismAgentState(TypedDict):
    query: str
    locality: str
    preferences: Optional[Dict[str, Any]]
    image_base64: Optional[str]           # Chuỗi base64 của ảnh du khách gửi
    image_detected: Optional[Dict[str, Any]] # Kết quả nhận diện thị giác từ Qwen2.5-VL
    visual_matches: Optional[List[Dict[str, Any]]] # Danh sách top địa danh từ Visual Image RAG (ChromaDB + CLIP)
    visual_confidence: Optional[float]    # Điểm tương đồng Cosine cao nhất [0.0, 1.0]
    target_dish: Optional[str]
    target_place: Optional[str]
    matched_places: List[Dict[str, Any]]
    nearby_map: Dict[str, List[Dict[str, Any]]]
    dishes_map: Dict[str, List[Dict[str, Any]]]
    reviews: List[Dict[str, Any]]
    web_results: List[Dict[str, Any]]
    confidence_score: float
    route_taken: str                      # "local_knowledge" | "web_fallback"
    formatted_context: str
    final_answer: str
    graph_trace: List[Dict[str, Any]]     # XAI: chuỗi suy luận minh bạch của đồ thị
    nav_route_info: Optional[Dict[str, Any]]
    user_lat: Optional[float]             # Vị trí GPS du khách (điểm xuất phát mặc định khi chỉ đường)
    user_lng: Optional[float]
    # --- Trí nhớ phiên chat đa lượt (Session Memory) ---
    session_id: Optional[str]
    history: Optional[List[Dict[str, Any]]]          # Tối đa 2 lượt hỏi-đáp gần nhất (chỉ văn bản)
    session_context: Optional[Dict[str, Any]]        # Mốc ngữ cảnh: anchor_place_id / anchor_dish / topic
    resolved_query: Optional[str]                    # Câu hỏi sau khi giải đồng tham chiếu (trước khi ghép ngữ cảnh ảnh)
    anaphora: Optional[Dict[str, Any]]               # Kết quả giải nghĩa đại từ (nếu có)
    is_greeting: Optional[bool]                      # Cờ nhận diện câu chào xã giao / chitchat mở đầu
    is_ticket_query: Optional[bool]                  # Cờ truy vấn giá vé di tích Cố đô (ưu tiên tri thức HMDC)
    is_out_of_scope: Optional[bool]                  # Cờ câu hỏi ngoài phạm vi du lịch/đi lại/ăn uống/lưu trú tại Huế
    language: Optional[str]                          # Ngôn ngữ phản hồi: 'vi', 'en', hoặc 'auto'
    weather_context: Optional[Dict[str, Any]]        # Thời tiết Huế thời gian thực (Open-Meteo): temp, humidity, precipitation, weather_code


# =============================================================================
# 2. KHỞI TẠO CÁC ENGINES (SINGLETONS)
# =============================================================================
graph_retriever = get_graph_retriever()
vector_retriever = get_vector_retriever()
visual_retriever = get_visual_retriever()
web_search_tool = get_web_search_tool()

# LLM cục bộ chạy trên GPU (Mặc định: Qwen2.5-VL:7B - tag Ollama là qwen2.5vl:7b)
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5vl:7b")
llm = ChatOllama(
    model=OLLAMA_MODEL,
    temperature=0.3,
    num_ctx=4096,
    num_predict=1024,
    timeout=90,
    keep_alive="24h"
)


# =============================================================================
# 2.1 HÀM NHẬN DIỆN THỊ GIÁC ĐA PHƯƠNG THỨC (QWEN2.5-VL)
# =============================================================================
def recognize_image_entity(image_base64: str, user_query: str = "") -> Dict[str, Any]:
    """
    Sử dụng Vision Model (Qwen2.5-VL) nhận diện địa danh, di tích lịch sử hoặc món ăn đặc sản Huế trong ảnh.
    Trả về dict: {"name": str, "category": str, "description": str}
    """
    if not image_base64:
        return {}
    
    clean_b64 = image_base64.split(",")[-1] if "," in image_base64 else image_base64
    
    prompt = (
        "Bạn là Chuyên gia Thị giác AI và Cố vấn Di sản Du lịch Cố đô Huế.\n"
        "Hãy quan sát kỹ bức ảnh này và cho biết đây là địa danh, di tích lịch sử, cảnh quan hay món ăn đặc sản nào tại Huế (hoặc Việt Nam).\n"
        "Đặc biệt chú ý nhận diện các điểm du lịch nổi tiếng: Đại Nội Huế, Ngọ Môn, Kỳ Đài, Chùa Thiên Mụ, Lăng Khải Định, Lăng Tự Đức, Lăng Minh Mạng, Cầu Trường Tiền, Chợ Đông Ba, Đồi Vọng Cảnh, Trường Quốc Học, Nhà thờ Phủ Cam, Chùa Từ Hiếu...\n"
        "hoặc các món đặc sản: Bún bò Huế, Cơm hến, Bún hến, Bánh bèo, Bánh nậm, Bánh bột lọc, Chè heo quay, Bánh khoái, Bánh ép, Nem lụi...\n\n"
        "YÊU CẦU BẮT BUỘC: Trả lời 100% bằng tiếng Việt thuần túy, tuyệt đối KHÔNG dùng chữ Hán hoặc tiếng Trung.\n"
        "Trả lời đúng theo định dạng 3 dòng sau (không thêm lời dẫn khác):\n"
        "TEN_DOI_TUONG: [Tên chính xác của địa danh hoặc món ăn, ví dụ: Chùa Thiên Mụ hoặc Bún bò Huế]\n"
        "LOAI: [DI_TICH / THANG_CANH / AM_THUC / KHAC]\n"
        "MO_TA: [1 câu ngắn mô tả nét đặc trưng nhận diện trong ảnh]"
    )
    if user_query and len(user_query.strip()) > 3:
        prompt += f"\nNgữ cảnh kèm theo của du khách: {user_query}"
        
    try:
        res = llm.invoke([
            SystemMessage(content="Bạn là chuyên gia thị giác AI phân tích hình ảnh du lịch và ẩm thực Huế."),
            HumanMessage(content=[
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": f"data:image/jpeg;base64,{clean_b64}"}
            ])
        ])
        raw_text = res.content.strip()
        result = {"name": "", "category": "KHAC", "description": ""}
        for line in raw_text.splitlines():
            line = line.strip()
            if line.startswith("TEN_DOI_TUONG:"):
                result["name"] = line.replace("TEN_DOI_TUONG:", "").strip()
            elif line.startswith("LOAI:"):
                result["category"] = line.replace("LOAI:", "").strip()
            elif line.startswith("MO_TA:"):
                result["description"] = line.replace("MO_TA:", "").strip()
        
        # Nếu model không trả đúng định dạng key-value, trích xuất tên chính
        if not result["name"] and len(raw_text) > 0:
            first_line = raw_text.splitlines()[0]
            result["name"] = first_line.replace("**", "").replace("*", "").strip()[:50]
        
        result["name"] = sanitize_vietnamese_response(result["name"])
        result["description"] = sanitize_vietnamese_response(result["description"])
        return result
    except Exception as e:
        print(f"[Vision Recognition Error]: {e}")
        return {}


# =============================================================================
# 2.2 TỪ ĐIỂN BÍ DANH ĐỊA DANH & MÓN ĂN (dùng chung cho Node 1, Session Memory, Chat Route)
# =============================================================================
# Bí danh / tên gọi phổ biến (không dấu) -> node_id trong KG, gồm cả cụm di tích phụ thuộc
PLACE_ALIAS_DICT = {
    "dai noi": "place_8875",
    "dai noi hue": "place_8875",
    "kinh thanh": "place_8875",
    "kinh thanh hue": "place_8875",
    "hoang thanh": "place_8875",
    "hoang thanh hue": "place_8875",
    "ngo mon": "place_8875",
    "cong ngo mon": "place_8875",
    "ngo mon hue": "place_8875",
    "meridian gate": "place_8875",
    "ky dai": "place_8875",
    "cot co": "place_8875",
    "dien thai hoa": "place_8875",
    "thai hoa": "place_8875",
    "the mieu": "place_8875",
    "hien lam cac": "place_8875",
    "cuu dinh": "place_8875",
    "tu cam thanh": "place_8875",
    "chua thien mu": "place_8876",
    "thien mu": "place_8876",
    "thap phuoc duyen": "place_8876",
    "phuoc duyen": "place_8876",
    "linh mu": "place_8876",
    "chua linh mu": "place_8876",
    "song huong": "place_8882",
    "ben thuyen toa kham": "place_8882",
    "toa kham": "place_8882",
    "cau trang tien": "place_8919",
    "cau truong tien": "place_8919",
    "truong tien": "place_8919",
    "trang tien": "place_8919",
    "cho dong ba": "place_8920",
    "dong ba": "place_8920",
    "lang khai dinh": "place_8879",
    "khai dinh": "place_8879",
    "ung lang": "place_8879",
    "lang tu duc": "place_8880",
    "tu duc": "place_8880",
    "khiem lang": "place_8880",
    "lang minh mang": "place_8878",
    "minh mang": "place_8878",
    "hieu lang": "place_8878",
    "lang dong khanh": "place_8881",
    "dong khanh": "place_8881",
    "tu lang": "place_8881",
    "bach ma": "place_8877",
    "cau ngoi thanh toan": "place_8885",
    "thanh toan": "place_8885",
    # Các bãi biển danh tiếng của Thừa Thiên Huế
    "thuan an": "beach_thuan_an",
    "bien thuan an": "beach_thuan_an",
    "bai bien thuan an": "beach_thuan_an",
    "canh duong": "beach_canh_duong",
    "bien canh duong": "beach_canh_duong",
    "bai bien canh duong": "beach_canh_duong",
    "hai duong": "beach_hai_duong",
    "bien hai duong": "beach_hai_duong",
    "bai bien hai duong": "beach_hai_duong",
    "lang co": "beach_lang_co",
    "bien lang co": "beach_lang_co",
    "vinh lang co": "beach_lang_co",
    "dam lap an": "beach_lang_co",
    "deo hai van": "place_8895",
    "hai van": "place_8895",
    # Các danh thắng nổi tiếng ở bờ Nam và ngoại ô Huế
    "doi vong canh": "custom_attr_02",
    "vong canh": "custom_attr_02",
    "lang gia long": "custom_attr_01",
    "gia long": "custom_attr_01",
    "lang huong thuy xuan": "custom_attr_03",
    "lang huong": "custom_attr_03",
    "thuy xuan": "custom_attr_03",
    "dien hon chen": "custom_attr_04",
    "hon chen": "custom_attr_04",
    "chua huyen khong son thuong": "custom_attr_05",
    "huyen khong son thuong": "custom_attr_05",
    "chua huyen khong": "custom_attr_05",
    "doi thien an": "custom_attr_thienan",
    "thien an": "custom_attr_thienan",
    "dan vien thien an": "custom_attr_thienan",
    "cung an dinh": "custom_local_31",
    "an dinh": "custom_local_31",
    "ho thuy tien": "custom_local_21",
    "cong vien ho thuy tien": "custom_local_21",
    "chua tu dam": "custom_local_30",
    "tu dam": "custom_local_30",
    "con hen": "custom_attr_con_hen",
    "dao con hen": "custom_attr_con_hen",
    "vi da": "custom_attr_con_hen",
    "banh beo ba do": "custom_rest_04",
    "ba do": "custom_rest_04",
    "com hen hoa dong": "custom_rest_02",
    "hoa dong": "custom_rest_02",
    # Các địa điểm bản địa tinh tuyển mới bổ sung
    "banh ep gia di": "custom_local_17",
    "gia di": "custom_local_17",
    "banh mi o tho": "custom_local_13",
    "o tho": "custom_local_13",
    "com am phu": "custom_local_18",
    "banh canh di huong": "custom_local_25",
    "di huong": "custom_local_25",
    "bun bo mu keo": "custom_local_26",
    "mu keo": "custom_local_26",
    "nem lui ba ty": "custom_local_27",
    "ba ty": "custom_local_27",
    "che mo ton dich": "custom_local_29",
    "mo ton dich": "custom_local_29",
    "lang thieu tri": "custom_local_33",
    "thieu tri": "custom_local_33",
    "ca phe mat biec": "custom_local_15",
    "mat biec": "custom_local_15",
    "banh uot huyen anh": "custom_local_08",
    "huyen anh": "custom_local_08",
    "chua dieu de": "custom_local_07",
    "dieu de": "custom_local_07",
    "gac trinh": "custom_local_16",
    "ca phe gac trinh": "custom_local_16",
    "com hen thuy": "custom_local_01",
    "banh beo o le": "custom_local_02",
    # --- English tourist aliases (Bilingual Gazetteer) ---
    "imperial citadel": "place_8875",
    "hue citadel": "place_8875",
    "citadel": "place_8875",
    "imperial city": "place_8875",
    "forbidden city": "place_8875",
    "purple forbidden city": "place_8875",
    "thai hoa palace": "place_8875",
    "flag tower": "place_8875",
    "nine dynastic urns": "place_8875",
    "thien mu pagoda": "place_8876",
    "pagoda of the celestial lady": "place_8876",
    "pagoda of celestial lady": "place_8876",
    "perfume river": "place_8882",
    "huong river": "place_8882",
    "toa kham boat station": "place_8882",
    "truong tien bridge": "place_8919",
    "trang tien bridge": "place_8919",
    "dong ba market": "place_8920",
    "khai dinh tomb": "place_8879",
    "tomb of khai dinh": "place_8879",
    "tu duc tomb": "place_8880",
    "tomb of tu duc": "place_8880",
    "minh mang tomb": "place_8878",
    "tomb of minh mang": "place_8878",
    "dong khanh tomb": "place_8881",
    "tomb of dong khanh": "place_8881",
    "gia long tomb": "custom_attr_01",
    "tomb of gia long": "custom_attr_01",
    "thieu tri tomb": "custom_local_33",
    "tomb of thieu tri": "custom_local_33",
    "an dinh palace": "custom_local_31",
    "hon chen temple": "custom_attr_04",
    "huyen khong son thuong": "custom_attr_05",
    "huyen khong pagoda": "custom_attr_05",
    "tu dam pagoda": "custom_local_30",
    "vong canh hill": "custom_attr_02",
    "thien an hill": "custom_attr_thienan",
    "thuy xuan incense village": "custom_attr_03",
    "incense village": "custom_attr_03",
    "thanh toan tile-roofed bridge": "place_8885",
    "thanh toan bridge": "place_8885",
    "bach ma national park": "place_8877",
    "hai van pass": "place_8895",
    "thuan an beach": "beach_thuan_an",
    "lang co beach": "beach_lang_co",
    "lang co bay": "beach_lang_co",
    "lap an lagoon": "beach_lang_co",
    "canh duong beach": "beach_canh_duong",
    "hai duong beach": "beach_hai_duong",
    "thuy tien lake": "custom_local_21",
    "abandoned water park": "custom_local_21",
    "con hen": "custom_attr_con_hen",
    "hen island": "custom_attr_con_hen"
}

# Bí danh món đặc sản (không dấu) -> tên món chuẩn
DISH_ALIASES = {
    "bun bo": "Bún bò Huế",
    "banh beo": "Bánh bèo",
    "banh nam": "Bánh nậm",
    "banh loc": "Bánh bột lọc",
    "banh bot loc": "Bánh bột lọc",
    "com hen": "Cơm hến",
    "bun hen": "Bún hến",
    "che heo quay": "Chè bột lọc bọc heo quay",
    "che bot loc": "Chè bột lọc bọc heo quay",
    "banh khoai": "Bánh khoái",
    "nem lui": "Nem lụi",
    "banh canh": "Bánh canh Nam Phổ",
    "che bap": "Chè bắp",
    "me xung": "Mè xửng",
    "banh ep": "Bánh ép",
    "banh mi bot loc": "Bánh mì bột lọc",
    "banh uot thit nuong": "Bánh ướt thịt nướng",
    "com am phu": "Cơm âm phủ",
    "com bay mau": "Cơm âm phủ",
    # --- English dish aliases (Bilingual Gazetteer) ---
    "beef noodle soup": "Bún bò Huế",
    "spicy beef noodle": "Bún bò Huế",
    "hue beef noodle": "Bún bò Huế",
    "clam rice": "Cơm hến",
    "mussel rice": "Cơm hến",
    "clam noodle": "Bún hến",
    "mussel noodle": "Bún hến",
    "water fern cake": "Bánh bèo",
    "steamed rice cake": "Bánh bèo",
    "flat steamed rice cake": "Bánh nậm",
    "tapioca dumpling": "Bánh bột lọc",
    "tapioca cake": "Bánh bột lọc",
    "hue pancake": "Bánh khoái",
    "crispy pancake": "Bánh khoái",
    "grilled pork skewer": "Nem lụi",
    "lemongrass pork skewer": "Nem lụi",
    "sweet soup": "Chè bắp",
    "corn sweet soup": "Chè bắp",
    "roast pork sweet soup": "Chè bột lọc bọc heo quay",
    "sesame candy": "Mè xửng",
    "pressed rice cake": "Bánh ép",
    "hue crepe": "Bánh ép",
    "nam pho noodle": "Bánh canh Nam Phổ",
    "thick noodle soup": "Bánh canh Nam Phổ",
    "am phu rice": "Cơm âm phủ",
    "hell rice": "Cơm âm phủ"
}


# =============================================================================
# 2.3 BỘ NHẬN DIỆN NGÔN NGỮ CÂU HỎI (DYNAMIC LANGUAGE DETECTOR)
# =============================================================================
def detect_query_language(query: str, client_lang: Optional[str] = "auto") -> str:
    """
    Tự động nhận diện ngôn ngữ của câu hỏi du khách: 'vi' (Tiếng Việt) hoặc 'en' (Tiếng Anh).
    - Có chứa ký tự tiếng Việt có dấu -> 'vi'.
    - Chứa từ khóa/mẫu câu hỏi tiếng Anh phổ biến -> 'en'.
    - Nếu câu hỏi ngắn/mơ hồ -> tôn trọng client_lang (nếu là 'vi' hoặc 'en').
    - Mặc định an toàn -> 'vi'.
    """
    if not query:
        return client_lang if client_lang in ("vi", "en") else "vi"

    # 1. Phát hiện ký tự tiếng Việt có dấu
    viet_pattern = re.compile(r'[àáảãạăắằẳẵặâấầẩẫậèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵđ]', re.IGNORECASE)
    if viet_pattern.search(query):
        return "vi"

    # 2. Phát hiện từ vựng & cấu trúc tiếng Anh
    en_keywords = {
        "where", "what", "how", "which", "when", "who", "why", "can", "could", "would",
        "is", "are", "was", "were", "do", "does", "did", "near", "around", "from", "to",
        "between", "recommend", "suggest", "best", "top", "price", "ticket", "cost",
        "far", "close", "food", "eat", "visit", "see", "temple", "pagoda", "tomb",
        "palace", "citadel", "bridge", "river", "beach", "market", "hotel", "restaurant",
        "hello", "hi", "hey", "good", "morning", "afternoon", "evening", "please",
        "thank", "thanks", "trip", "tour", "guide", "vegetarian", "specialty", "street",
        "walking", "map", "direction", "distance", "open", "close", "time", "hours",
        "travel", "city", "local", "traditional", "famous", "show", "me", "find",
        "about", "history", "architecture", "weather", "forecast", "entrance", "fee"
    }
    words = set(re.findall(r'[a-z]+', query.lower()))
    en_matches = len(words & en_keywords)
    if en_matches >= 2:
        return "en"
    if en_matches >= 1 and len(words) <= 4:
        return "en"

    # 3. Nếu client gửi chỉ định rõ ràng và không có dấu hiệu mâu thuẫn mạnh
    if client_lang in ("vi", "en"):
        return client_lang

    return "vi"


# =============================================================================
# 3. NODE 1: TRUY XUẤT ĐỒ THỊ TRI THỨC KHÔNG GIAN (KG RETRIEVAL)
# =============================================================================
def lookup_place_by_id(place_id: str) -> Optional[Dict[str, Any]]:
    """Tra cứu node địa điểm theo ID CHÍNH XÁC (không fuzzy) — dùng để kiểm tra anchor client gửi lên."""
    if not place_id or place_id not in graph_retriever.G:
        return None
    data = graph_retriever.G.nodes[place_id]
    if data.get("node_type") in ("Dish", "Province"):
        return None
    return graph_retriever.get_place(place_id)


_FORMAL_DISH_NAMES = {strip_accents(v): v for v in DISH_ALIASES.values()}


def validate_dish_name(name: str) -> Optional[str]:
    """Chỉ chấp nhận tên món có trong từ điển đặc sản hoặc trong KG."""
    norm = strip_accents(name or "")
    if norm in _FORMAL_DISH_NAMES:
        return _FORMAL_DISH_NAMES[norm]
    node_id = graph_retriever._dish_name_index.get(norm)
    if node_id:
        return graph_retriever.G.nodes[node_id].get("name")
    return None


def _build_safe_kg_aliases() -> Dict[str, str]:
    """Gộp PLACE_ALIAS_DICT với tên chính thức (không lấy tag mô tả) của địa danh/khách sạn Huế trong KG."""
    generic = {"khach san", "nha hang", "quan an", "thanh pho", "co do hue", "hue city"}
    merged: Dict[str, str] = {}
    for pid, data in graph_retriever._all_place_nodes:
        loc = strip_accents(data.get("locality", ""))
        if loc and "hue" not in loc:
            continue
        for raw_name in (data.get("name"), data.get("name_en")):
            if not raw_name:
                continue
            full_norm = strip_accents(raw_name)
            short_norm = strip_accents(re.sub(r"\s*\([^)]*\)", "", str(raw_name)))
            for alias in (full_norm, short_norm):
                if len(alias) >= 8 and " " in alias and alias not in generic and alias not in merged:
                    merged[alias] = pid
    merged.update(PLACE_ALIAS_DICT)
    return merged


ALL_HUE_ALIASES = _build_safe_kg_aliases()


def lookup_place_by_name(name: str) -> Optional[Dict[str, Any]]:
    """Tra cứu địa điểm theo tên hoặc alias nếu client chỉ gửi label (ví dụ session phục hồi từ cache cũ)."""
    if not name:
        return None
    norm = strip_accents(name)
    node_id = ALL_HUE_ALIASES.get(norm)
    if node_id:
        return lookup_place_by_id(node_id)
    try:
        found = graph_retriever.search_places(name, locality="Thành phố Huế", limit=1)
        if found:
            return found[0]
    except Exception:
        pass
    return None


def resolve_session_query(
    query: str,
    raw_session_context: Optional[Dict[str, Any]],
    has_image: bool = False,
    history: Optional[List[Dict[str, str]]] = None,
):
    """Chuẩn hóa session_context + giải đồng tham chiếu cho câu hỏi hiện tại. Trả về (ctx, resolution)."""
    ctx = sanitize_session_context(raw_session_context, lookup_place_by_id, validate_dish_name, lookup_place_by_name)
    if not ctx and history:
        ctx = infer_context_from_history(history, ALL_HUE_ALIASES, lookup_place_by_id, DISH_ALIASES)
    resolution = resolve_anaphora(
        query,
        ctx,
        has_image=has_image,
        place_aliases=ALL_HUE_ALIASES.keys(),
        dish_keywords=DISH_ALIASES.keys(),
    )
    return ctx, resolution


def next_session_context(
    result_state: Dict[str, Any],
    session_id: Optional[str] = None,
    nav_destination_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Cập nhật mốc ngữ cảnh sau một lượt hỏi đáp. Ưu tiên mốc địa danh:
    1. Điểm ĐẾN của lộ trình chỉ đường (sau "A → B", "ở đó" ở lượt sau là B)
    2. Địa danh nhận diện từ ảnh
    3. Địa danh đầu tiên được bóc tách từ câu hỏi (đã gồm cả mốc kế thừa từ đại từ)
    4. Câu hỏi về món ăn: quán đầu tiên được gợi ý (để "quán đó" ở lượt sau có nghĩa)
    """
    prev = result_state.get("session_context")
    matched = result_state.get("matched_places") or []
    nav_info = result_state.get("nav_route_info") or {}
    target_dish = result_state.get("target_dish")

    candidates = [
        nav_destination_id or (nav_info.get("destination") or {}).get("node_id"),
        matched[0].get("node_id") if matched and (result_state.get("image_detected") or result_state.get("visual_matches")) else None,
        result_state.get("target_place"),
    ]
    if target_dish and matched:
        candidates.append(matched[0].get("node_id"))

    anchor_id, anchor_place = None, None
    for cid in candidates:
        place = lookup_place_by_id(str(cid)) if cid else None
        if place:
            anchor_id, anchor_place = str(cid), place
            break

    return build_session_context(
        prev,
        session_id=session_id,
        anchor_place_id=anchor_id,
        anchor_place=anchor_place,
        dish=target_dish,
        reset_place=bool(target_dish and not anchor_id),
        is_navigation=bool(nav_destination_id or nav_info.get("destination")),
    )


def node_extract_and_retrieve_kg(state: TourismAgentState) -> Dict[str, Any]:
    query = state.get("query", "")
    trace_steps = state.get("graph_trace", [])
    raw_lang = state.get("language") or "auto"
    detected_lang = detect_query_language(query, raw_lang)
    image_base64 = state.get("image_base64")
    image_detected_info = None
    visual_matches = None
    visual_confidence = 0.0
    vis_matched_place_id = None

    # 0. Từ điển bí danh / tên gọi phổ biến + tên cơ sở Huế đầy đủ trong KG
    alias_dict = ALL_HUE_ALIASES

    # 0.1 Trí nhớ phiên chat: giải đồng tham chiếu "ở đó / từ đó / quán này / món đó" bằng mốc ngữ cảnh
    #     -> viết lại câu hỏi để các bước bóc tách alias & chỉ đường A -> B phía sau hoạt động bình thường
    session_ctx, resolution = resolve_session_query(
        query,
        state.get("session_context"),
        has_image=bool(image_base64),
        history=state.get("history")
    )
    if resolution.changed:
        query = resolution.query
        trace_steps.append(resolution.trace_step())
    resolved_query = query

    # A. Xử lý nhận diện ảnh đa phương thức (Multimodal Image RAG)
    if image_base64:
        trace_steps.append({
            "step": "image_upload_received",
            "icon": "🖼️",
            "label": "Tiếp nhận Ảnh từ Du khách",
            "detail": "Kích hoạt phân hệ Visual Image RAG (ChromaDB + CLIP) & Thị giác Qwen2.5-VL",
            "status": "processing"
        })

        # 1. VISUAL IMAGE RAG: So khớp Cosine đặc trưng thị giác 512D với kho ảnh mẫu địa danh Huế trong ChromaDB
        try:
            vis_matches, vis_conf = visual_retriever.query_by_image(
                image_base64, n_results=3, allow_local_path=False
            )
            if vis_matches and vis_conf >= 0.60:
                top_vis = vis_matches[0]
                vis_matched_place_id = top_vis.get("place_id")
                vis_place_name = top_vis.get("place_name")
                vis_sim_pct = top_vis.get("confidence_pct", round(vis_conf * 100, 1))
                visual_confidence = vis_conf
                visual_matches = vis_matches
                
                trace_steps.append({
                    "step": "visual_rag_match",
                    "icon": "🎯",
                    "label": "Visual Image RAG (ChromaDB + CLIP)",
                    "detail": f"Khớp vector ảnh mẫu di sản: **{vis_place_name}** | Cosine Similarity: **{vis_sim_pct}%**",
                    "edge": "VISUAL_SIMILARITY",
                    "status": "found"
                })
        except Exception as e:
            print(f"⚠️ [AgentGraph] Lỗi Visual Retriever: {e}")

        # 2. VISION LLM (Qwen2.5-VL): Luôn phân tích ngữ nghĩa khung hình để bổ sung mô tả chi tiết
        # và kiểm chứng song song với CLIP; khi CLIP < 0.60 sẽ tự động làm nhánh dự phòng chốt place_id.
        img_info = recognize_image_entity(image_base64, query)
        if img_info and img_info.get("name"):
            image_detected_info = img_info
            det_name = img_info["name"]
            det_cat = img_info.get("category", "KHAC")
            det_desc = img_info.get("description", "")
            trace_steps.append({
                "step": "vision_recognition",
                "icon": "📷",
                "label": "Nhận diện Thị giác & Thực thể Ảnh",
                "detail": f"Xác định: **{det_name}** ({det_cat}) — {det_desc}",
                "status": "found"
            })

            # Đối sánh định danh thực thể ảnh trực tiếp với Knowledge Graph
            if not vis_matched_place_id:
                norm_det = strip_accents(det_name)
                for a_k, a_pid in alias_dict.items():
                    if a_k == norm_det or a_k in norm_det or norm_det in a_k:
                        vis_matched_place_id = a_pid
                        break
                if not vis_matched_place_id:
                    found_p = graph_retriever.get_place(det_name)
                    if found_p:
                        vis_matched_place_id = found_p.get("node_id")

        # Xác định đối tượng trọng tâm để sinh câu hỏi ngữ cảnh
        focus_name = None
        focus_cat = "DI_TICH"
        if vis_matched_place_id:
            matched_node = graph_retriever.get_place(vis_matched_place_id)
            if matched_node:
                focus_name = matched_node.get("name")
        if not focus_name:
            if img_info and img_info.get("name"):
                focus_name = img_info["name"]
                focus_cat = img_info.get("category", "KHAC")
            elif visual_matches:
                focus_name = visual_matches[0]["place_name"]

        if focus_name:
            norm_orig = strip_accents(query)
            has_extra_intent = any(k in norm_orig for k in [
                "gan ", "quanh", "mon ", "an gi", "an uong", "quan ", "nha hang",
                "gia ve", "mo cua", "chi duong", "duong di", "khach san", "luu tru", "cafe", "food", "eat", "near"
            ])
            if not query or len(query.strip()) < 8 or (
                not has_extra_intent
                and any(q in norm_orig for q in ["day la dau", "day la gi", "cho toi biet", "anh nay", "day o dau", "chup o dau"])
            ):
                if "AM_THUC" in focus_cat:
                    query = f"Giới thiệu món {focus_name} trong ảnh và gợi ý những quán ăn ngon nổi tiếng nhất tại Huế để thưởng thức món này"
                else:
                    query = f"Giới thiệu di tích {focus_name} trong ảnh, nguồn gốc lịch sử, nét đặc sắc kiến trúc và gợi ý các địa điểm lân cận"
            else:
                query = f"Về {focus_name} trong ảnh: {query}"

    norm_q = strip_accents(query)

    # 0.2 Nhận diện câu chào hỏi xã giao (Greeting / Chitchat mở đầu)
    clean_norm_q = norm_q.strip(" ?!,.:;~-_")
    GREETING_WORDS = {
        "xin chao", "chao ban", "chao em", "chao tro ly", "chao", "chao nhe", "chao ban nhe",
        "hello", "hi", "hi ban", "hi em", "hey", "alo", "halo",
        "hello ban", "hello em", "good morning", "good afternoon", "good evening",
        "ban la ai", "em la ai", "ban ten gi", "em ten gi", "gioi thieu", "gioi thieu ban than",
        "tro ly la ai", "giup gi duoc", "giup duoc gi", "ban giup duoc gi", "em giup duoc gi",
        "who are you", "what can you do", "how can you help", "introduce yourself", "help me"
    }
    is_greeting = clean_norm_q in GREETING_WORDS or (len(clean_norm_q) <= 14 and any(clean_norm_q.startswith(g) for g in ["xin chao", "chao ban", "hello", "hi ", "hey "]))

    # 1. Nhận diện địa phương
    has_hue_mention = any(h in norm_q for h in ["hue", "thua thien", "co do", "phu bai", "song huong", "lang co", "thuan an", "bach ma"])
    explicit_other_city = ""
    if "ha noi" in norm_q or "hanoi" in norm_q:
        explicit_other_city = "Thủ Đô Hà Nội"
    elif "sai gon" in norm_q or "ho chi minh" in norm_q:
        explicit_other_city = "Thành phố Hồ Chí Minh"
    elif "da nang" in norm_q:
        explicit_other_city = "Thành phố Đà Nẵng"

    locality = "Thành phố Huế" if has_hue_mention else (explicit_other_city or "")
    is_out_of_scope = False

    if not image_base64 and not resolution.changed and not is_greeting:
        if explicit_other_city and not has_hue_mention:
            is_out_of_scope = True
        elif _OFF_TOPIC_RE.search(norm_q) and not has_hue_mention:
            is_out_of_scope = True

    if is_out_of_scope:
        trace_steps.append({
            "step": "scope_guard",
            "icon": "🛡️",
            "label": "Kiểm tra Phạm vi Cố đô Huế",
            "detail": "Câu hỏi ngoài phạm vi du lịch, di chuyển, ăn uống hoặc lưu trú tại Huế → từ chối lịch sự",
            "status": "blocked"
        })
        return {
            "query": query,
            "resolved_query": resolved_query,
            "session_context": session_ctx,
            "anaphora": resolution.to_state(),
            "locality": locality,
            "target_dish": None,
            "target_place": None,
            "matched_places": [],
            "nearby_map": {},
            "dishes_map": {},
            "is_greeting": False,
            "is_ticket_query": False,
            "is_out_of_scope": True,
            "language": detected_lang,
            "graph_trace": trace_steps,
        }

    trace_steps.append({
        "step": "locality_detection",
        "icon": "📍",
        "label": "Nhận diện địa phương",
        "detail": locality if locality else "Không xác định rõ → mặc định Huế",
        "status": "found" if locality else "default"
    })

    # 2. Nhận diện món ăn đặc sản trong câu hỏi (hỗ trợ alias phổ biến)
    dish_aliases = DISH_ALIASES
    target_dish = None
    for alias, formal_name in dish_aliases.items():
        if alias in norm_q:
            target_dish = formal_name
            trace_steps.append({
                "step": "dish_recognition",
                "icon": "🍲",
                "label": "Nhận diện món đặc sản",
                "detail": f"'{alias}' → {formal_name}",
                "edge": "ALIAS_MATCH",
                "status": "found"
            })
            break

    if not target_dish:
        for d_norm, d_node_id in graph_retriever._dish_name_index.items():
            if d_norm in norm_q and len(d_norm) >= 3:
                target_dish = graph_retriever.G.nodes[d_node_id].get("name")
                break

    # 3. Bóc tách TẤT CẢ các địa danh xuất hiện trong câu hỏi (theo thứ tự xuất hiện qua alias_dict)

    matched_places = []
    nearby_map = {}
    dishes_map = {}

    # Bóc tách TẤT CẢ các địa danh xuất hiện trong câu hỏi (theo thứ tự xuất hiện)
    sorted_aliases = sorted(alias_dict.items(), key=lambda x: len(x[0]), reverse=True)
    matched_spans = []
    ordered_place_ids = []

    norm_q_lower = unicodedata.normalize("NFC", query).lower()
    for alias, pid in sorted_aliases:
        # Tránh nhầm giới từ "từ Lăng ..." thành "Tư Lăng" (Lăng Đồng Khánh) khi câu có dấu tiếng Việt
        if alias == "tu lang" and "từ lăng" in norm_q_lower and "tư lăng" not in norm_q_lower:
            continue
        start_search = 0
        first_valid_pos = None
        while True:
            pos = norm_q.find(alias, start_search)
            if pos == -1:
                break
            end_pos = pos + len(alias)
            start_search = pos + 1
            prev_ok = (pos == 0) or (not norm_q[pos - 1].isalnum())
            next_ok = (end_pos >= len(norm_q)) or (not norm_q[end_pos].isalnum())
            if not (prev_ok and next_ok):
                continue
            # Kiểm tra tránh trùng lặp span cho MỌI lần xuất hiện (VD: "Lăng Minh Mạng" lần 2 vẫn chặn "tu lang")
            overlaps = any(pos < end and end_pos > start for start, end in matched_spans)
            if not overlaps:
                matched_spans.append((pos, end_pos))
                if first_valid_pos is None:
                    first_valid_pos = pos
        if first_valid_pos is not None and pid not in [x[1] for x in ordered_place_ids]:
            ordered_place_ids.append((first_valid_pos, pid))

    ordered_place_ids.sort(key=lambda x: x[0])
    extracted_place_ids = [pid for _, pid in ordered_place_ids]
    pid_to_pos = {pid: pos for pos, pid in ordered_place_ids}

    # Nếu có địa danh khớp từ Visual Image RAG, ưu tiên đưa lên đầu extracted_place_ids
    if vis_matched_place_id and vis_matched_place_id not in extracted_place_ids:
        extracted_place_ids.insert(0, vis_matched_place_id)
        pid_to_pos[vis_matched_place_id] = 0

    # Nhận diện câu hỏi tổng quát về bãi biển / tắm biển / hải sản biển
    is_beach_query = ((any(b in norm_q for b in ["bai bien", "bien", "tam bien", "ngam bien"]) and not any(k in norm_q for k in ["bien hoa", "bien gioi"]))
                      or any(b in norm_q for b in ["beach", "beaches", "seaside", "coast"]))
    if is_beach_query and not any(pid in extracted_place_ids for pid in ["beach_thuan_an", "beach_lang_co", "beach_canh_duong", "beach_hai_duong"]):
        for b_id in ["beach_thuan_an", "beach_lang_co", "beach_canh_duong", "beach_hai_duong"]:
            extracted_place_ids.append(b_id)

    # Nhận diện câu hỏi tìm địa điểm lân cận ('quanh X', 'gần X', 'trong bán kính Y km')
    is_nearby_query = any(k in norm_q for k in ["quanh", "xung quanh", "lan can", "ban kinh", "gan day", "gan do", "gan ", "near", "nearby", "around", "close to", "next to"])
    is_nearby_food = any(k in norm_q for k in ("an gi", "an uong", "quan an", "nha hang", "mon gi", "dac san", "cafe", "ca phe", "food", "eat", "restaurant"))
    is_lodging_query = _is_lodging_intent(norm_q)
    lodging_kw = _extract_lodging_keyword(norm_q) if is_lodging_query else None
    # Nếu hỏi quanh một địa danh mà có 'song huong' xuất hiện như cảnh quan, loại bỏ 'song huong' khỏi danh sách đích
    if is_nearby_query and "place_8882" in extracted_place_ids and len(extracted_place_ids) >= 2:
        extracted_place_ids = [pid for pid in extracted_place_ids if pid != "place_8882"]

    # XAI trace: ghi lại các thực thể địa danh đã bóc tách
    for pid in extracted_place_ids:
        p_info = graph_retriever.G.nodes.get(pid, {})
        trace_steps.append({
            "step": "entity_extraction",
            "icon": "🏯",
            "label": "Bóc tách thực thể KG",
            "detail": f"{p_info.get('name', pid)} (node: {pid})",
            "node_id": pid,
            "edge": "ALIAS_DICT",
            "status": "found"
        })
    target_place_id = extracted_place_ids[0] if extracted_place_ids else None

    # A. ƯU TIÊN TUYỆT ĐỐI 1: Người dùng đề cập TỪ 2 ĐỊA DANH TRỞ LÊN và có ý định di chuyển (Từ A đi/sang/đến B):
    has_route_intent = any(w in norm_q for w in [
        "từ ", "tu ", "sang ", "đến ", "den ", "tới ", "toi ", "qua ", "đi ", "di ",
        "sau khi ", "xong ", "khoang cach", "bao xa", "may cay", "may km", "duong nao",
        "from ", "to ", "how to get", "how far", "distance", "route to", "way to", "directions"
    ])
    if len(extracted_place_ids) >= 2 and has_route_intent:
        for pid in extracted_place_ids:
            p_data = graph_retriever.get_place(pid)
            if p_data:
                p_copy = dict(p_data)
                p_copy["query_pos"] = pid_to_pos.get(pid, 999)
                if not any(p.get("node_id") == pid for p in matched_places):
                    matched_places.append(p_copy)
        
        trace_steps.append({
            "step": "edge_traversal",
            "icon": "🛣️",
            "label": "Tuyến hành lang di chuyển A → B",
            "detail": f"Khớp lộ trình: {' → '.join(p.get('name', '') for p in matched_places[:3])}",
            "edge": "MULTI_POINT_ROUTE",
            "count": len(matched_places),
            "status": "found"
        })
    # B. ƯU TIÊN 2: Có CẢ địa danh mốc VÀ món ăn đặc sản (ví dụ: 'ngắm hoàng hôn ở Đồi Vọng Cảnh, trên đường về ghé quán bánh bèo', 'ăn bún bò gần Cầu Tràng Tiền'):
    elif target_place_id and target_dish:
        origin_place = graph_retriever.get_place(target_place_id)
        if origin_place:
            origin_copy = dict(origin_place)
            origin_copy["query_pos"] = pid_to_pos.get(target_place_id, 0)
            lat0, lng0 = origin_copy.get("latitude"), origin_copy.get("longitude")
            serving_places = graph_retriever.find_places_by_dish(target_dish, locality=locality or "Thành phố Huế", limit=30)
            dish_norm = strip_accents(target_dish).strip()
            dish_core = re.sub(r"\s+hue$", "", dish_norm).strip() or dish_norm
            if lat0 and lng0:
                for sp in serving_places:
                    if sp.get("latitude") and sp.get("longitude"):
                        sp["dist_to_origin"] = haversine_distance(lat0, lng0, sp["latitude"], sp["longitude"])
                def _dish_spatial_rank(sp: Dict[str, Any]):
                    d_km = float(sp.get("dist_to_origin", 999.0))
                    name_n = strip_accents(sp.get("name", ""))
                    is_specialist = (dish_norm in name_n) or (len(dish_core) >= 4 and dish_core in name_n)
                    mentions = int(sp.get("mention_count", 0) or 0)
                    rating = float(sp.get("rating_value") or sp.get("dish_avg_rating") or 4.0)
                    reviews = int(sp.get("review_count", 0) or 0)
                    pop_score = rating * math.log1p(reviews + mentions * 2) - 1.2 * d_km
                    if is_specialist and d_km <= 2.5:
                        tier = 0
                    elif is_specialist and d_km <= 5.0:
                        tier = 1
                    elif mentions >= 3 and d_km <= 2.0:
                        tier = 2
                    else:
                        tier = 3
                    return (tier, -round(pop_score, 3), round(d_km, 2))
                serving_places.sort(key=_dish_spatial_rank)

            # Đưa origin_place (mốc khởi hành ví dụ Đồi Vọng Cảnh) vào đầu danh sách làm mốc xuất phát
            if not any(p.get("node_id") == target_place_id for p in matched_places):
                matched_places.append(origin_copy)

            # Đưa các quán phục vụ món gần nhất vào matched_places (loại bỏ chính điểm mốc)
            for sp in serving_places[:5]:
                if sp.get("node_id") != target_place_id and not any(p.get("node_id") == sp.get("node_id") for p in matched_places):
                    sp_copy = dict(sp)
                    sp_copy["query_pos"] = 999
                    matched_places.append(sp_copy)

            # XAI trace: ghi lại quan hệ SERVES
            trace_steps.append({
                "step": "edge_traversal",
                "icon": "🍽️",
                "label": "Duyệt cạnh SERVES",
                "detail": f"Tìm thấy {len(matched_places)} quán phục vụ '{target_dish}' gần '{origin_place.get('name', '')}'",
                "edge": "SERVES",
                "count": len(matched_places),
                "status": "found" if matched_places else "empty"
            })
    # B.2 ƯU TIÊN LƯU TRÚ LÂN CẬN: Hỏi khách sạn / homestay / resort gần địa danh X (không áp dụng khi mốc chính đã là khách sạn & khách đang hỏi ăn uống quanh đó)
    elif (
        is_lodging_query
        and not is_nearby_food
        and target_place_id
        and not target_dish
        and len(extracted_place_ids) == 1
        and (graph_retriever.G.nodes.get(target_place_id, {}).get("category") or "").lower() != "hotel"
    ):
        origin_place = graph_retriever.get_place(target_place_id)
        if origin_place:
            radius_km = _parse_radius_km(norm_q, default=2.5)

            nearby_hotels = graph_retriever.find_nearby_places(
                target_place_id, category="hotel", max_distance_km=radius_km, limit=6
            )
            if lodging_kw:
                nearby_hotels.sort(
                    key=lambda h: (0 if lodging_kw in strip_accents(h.get("name", "")) else 1, h.get("distance_km", 999.0))
                )
            nearby_map[target_place_id] = nearby_hotels
            matched_places.append(origin_place)
            for nb in nearby_hotels[:5]:
                if nb.get("node_id") != target_place_id and nb not in matched_places:
                    matched_places.append(nb)

            trace_steps.append({
                "step": "edge_traversal",
                "icon": "🏨",
                "label": "Tìm cơ sở Lưu trú lân cận (Hotel)",
                "detail": f"{len(nearby_hotels)} khách sạn/homestay quanh '{origin_place.get('name', '')}' trong {radius_km}km",
                "edge": "NEAR_BY",
                "count": len(nearby_hotels),
                "status": "found" if nearby_hotels else "empty"
            })
    # C. ƯU TIÊN 3: Nếu là câu hỏi tìm kiếm địa điểm LÂN CẬN chung quanh X (không chỉ định món ăn cụ thể):
    elif is_nearby_query and target_place_id:
        origin_place = graph_retriever.get_place(target_place_id)
        if origin_place:
            # Bóc tách bán kính km nếu người dùng ghi rõ (ví dụ: 'trong bán kính 2km')
            radius_km = _parse_radius_km(norm_q, default=2.0)

            if is_nearby_food:
                nearby = graph_retriever.find_nearby_places(target_place_id, category="restaurant", max_distance_km=radius_km, limit=25)
                if nearby:
                    nearby.sort(
                        key=lambda p: (
                            float(p.get("rating_value") or 4.0) * math.log1p(int(p.get("review_count") or 0))
                            - 1.5 * float(p.get("distance_km") or 0.0)
                        ),
                        reverse=True,
                    )
                    nearby = nearby[:6]
                if not nearby:
                    nearby = graph_retriever.find_nearby_places(target_place_id, max_distance_km=radius_km, limit=6)
            else:
                nearby = graph_retriever.find_diverse_nearby_places(target_place_id, max_distance_km=radius_km, per_category=2)
            nearby_map[target_place_id] = nearby
            
            # QUAN TRỌNG: Đưa origin_place lên ĐẦU matched_places để làm mốc trung tâm trên bản đồ
            matched_places.append(origin_place)

            for nb in nearby:
                nb_id = nb.get("node_id")
                if nb_id != target_place_id and nb_id != "place_8882" and nb not in matched_places:
                    matched_places.append(nb)

            trace_steps.append({
                "step": "edge_traversal",
                "icon": "📐",
                "label": "Duyệt cạnh NEAR_BY",
                "detail": f"{len(matched_places)} điểm lân cận '{origin_place.get('name', '')}' trong bán kính {radius_km}km",
                "edge": "NEAR_BY",
                "count": len(matched_places),
                "status": "found"
            })
    # C. Nếu người dùng đề cập TỪ 2 ĐỊA DANH TRỞ LÊN (ví dụ: 'Từ Đại Nội đi Chợ Đông Ba' hoặc hỏi về các bãi biển):
    elif len(extracted_place_ids) >= 2:
        for pid in extracted_place_ids:
            p_data = graph_retriever.get_place(pid)
            if p_data and p_data not in matched_places:
                matched_places.append(p_data)
    elif target_dish:
        # Chỉ có món đặc sản: Tìm các quán uy tín phục vụ món, ưu tiên quán chuyên món lên đầu
        serving_places = graph_retriever.find_places_by_dish(target_dish, locality=locality, limit=15)
        dish_norm = strip_accents(target_dish).strip()
        dish_core = re.sub(r"\s+hue$", "", dish_norm).strip() or dish_norm
        serving_places.sort(
            key=lambda sp: (
                0 if ((dish_norm in strip_accents(sp.get("name", ""))) or (len(dish_core) >= 4 and dish_core in strip_accents(sp.get("name", "")))) else 1,
                -(sp.get("mention_count", 0) * 2 + sp.get("dish_avg_rating", 0.0) * 5),
            )
        )
        serving_places = serving_places[:5]
        matched_places.extend(serving_places)
        if serving_places:
            trace_steps.append({
                "step": "edge_traversal",
                "icon": "🍽️",
                "label": f"Tìm quán phục vụ '{target_dish}' (SERVES)",
                "detail": f"Định vị được {len(serving_places)} quán đặc sản tại {locality or 'Huế'}",
                "edge": "SERVES",
                "count": len(serving_places),
                "status": "found"
            })
    elif target_place_id:
        # Chỉ có địa danh di tích: Lấy điểm gốc và các điểm lân cận
        origin_place = graph_retriever.get_place(target_place_id)
        if origin_place:
            matched_places.append(origin_place)
            nearby = graph_retriever.find_nearby_places(target_place_id, max_distance_km=1.5, limit=4)
            nearby_map[target_place_id] = nearby
            for nb in nearby:
                if nb not in matched_places:
                    matched_places.append(nb)
            if nearby:
                trace_steps.append({
                    "step": "edge_traversal",
                    "icon": "📐",
                    "label": "Duyệt cạnh NEAR_BY",
                    "detail": f"{len(nearby)} điểm lân cận '{origin_place.get('name', '')}'",
                    "edge": "NEAR_BY",
                    "count": len(nearby),
                    "status": "found"
                })

    # 3.1 Nhận diện câu hỏi về giá vé di tích Cố đô Huế
    ticket_triggers = [
        "gia ve", "ve vao", "ve vao cong", "ve tham quan", "bang gia ve",
        "bao nhieu tien ve", "cap nhat gia ve", "cap nhat lai gia ve", "tien ve", "mua ve",
        "ticket", "tickets", "admission", "entrance fee", "ticket price", "ticket cost", "how much is the ticket", "fare"
    ]
    is_ticket_query = any(k in norm_q for k in ticket_triggers)

    # Nếu hỏi giá vé nhưng chưa có địa danh nào được bóc tách:
    # Tự động nạp các di tích trọng điểm có thu phí và miễn phí vé tham quan tại Cố đô Huế
    if is_ticket_query and not matched_places:
        core_heritage_ids = [
            "place_8875",  # Đại Nội Huế
            "place_8879",  # Lăng Khải Định
            "place_8880",  # Lăng Tự Đức
            "place_8878",  # Lăng Minh Mạng
            "custom_local_31", # Cung An Định
            "custom_attr_01",  # Lăng Gia Long
            "place_8881",  # Lăng Đồng Khánh
            "place_8876",  # Chùa Thiên Mụ (Miễn phí)
        ]
        for hid in core_heritage_ids:
            hp = graph_retriever.get_place(hid)
            if hp and not any(p.get("node_id") == hid for p in matched_places):
                matched_places.append(hp)
        trace_steps.append({
            "step": "ticket_knowledge_retrieval",
            "icon": "🎫",
            "label": "Biểu giá Vé Di tích HMDC",
            "detail": f"Nạp {len(matched_places)} di tích trọng điểm để hiển thị biểu giá vé chính thức HMDC",
            "count": len(matched_places),
            "status": "found"
        })
    elif is_ticket_query and matched_places:
        trace_steps.append({
            "step": "ticket_knowledge_retrieval",
            "icon": "🎫",
            "label": "Biểu giá Vé Di tích HMDC",
            "detail": f"Tra cứu biểu giá chính thức của Trung tâm BTDTCĐ Huế cho {', '.join(p.get('name', '') for p in matched_places[:3])}",
            "count": len(matched_places),
            "status": "found"
        })

    # C. Nếu chưa có địa điểm nào, tìm kiếm theo từ khóa trong KG (chỉ khi không phải câu chào hỏi và không phải hỏi giá vé chung)
    if not matched_places and not is_greeting and not is_ticket_query:
        searched = graph_retriever.search_places(query, locality=locality, limit=4)
        matched_places.extend(searched)
        trace_steps.append({
            "step": "fuzzy_search",
            "icon": "🔎",
            "label": "Tìm kiếm mờ trong KG",
            "detail": f"Fuzzy search '{query}' → {len(searched)} kết quả",
            "count": len(searched),
            "status": "found" if searched else "empty"
        })
    elif is_greeting:
        trace_steps.append({
            "step": "greeting_detected",
            "icon": "👋",
            "label": "Nhận diện Lời chào Xã giao",
            "detail": "Du khách mở đầu cuộc trò chuyện → kích hoạt phản hồi chào đón Cố đô",
            "status": "found"
        })

    # C.0 Nếu là câu hỏi gợi ý lưu trú chung (chưa gắn địa danh cụ thể) -> truy xuất top khách sạn/homestay theo địa phương trong KG
    if not matched_places and not is_greeting and not is_ticket_query and is_lodging_query:
        target_loc = locality or "Thành phố Huế"
        hotels = graph_retriever.find_places_by_category(
            "hotel", locality=target_loc, keyword=lodging_kw, limit=5
        )
        matched_places.extend(hotels)
        if hotels:
            trace_steps.append({
                "step": "lodging_kg_retrieval",
                "icon": "🏨",
                "label": "Truy xuất KG Lưu trú (Hotel)",
                "detail": f"Lọc {len(hotels)} cơ sở lưu trú nổi bật tại {target_loc}",
                "count": len(hotels),
                "status": "found"
            })

    # C.1 Nếu là câu hỏi gợi ý mở rõ ràng (đi đâu / tham quan / ăn gì / thời tiết) mà chưa khớp địa danh cụ thể -> nạp ứng viên KG phù hợp thời tiết
    if (
        not matched_places
        and not is_greeting
        and not is_ticket_query
        and locality in ("", "Thành phố Huế")
        and is_explicit_weather_seed_query(query)
    ):
        weather_info = classify_weather(state.get("weather_context"))
        if weather_info is not None:
            target_loc = locality or "Thành phố Huế"
            seen_ids = set()
            for seed_name in get_weather_kg_seeds(state.get("weather_context"), query):
                is_dish_seed = is_warm_dish(seed_name) or "com hen" in strip_accents(seed_name.lower())
                found_items = (
                    graph_retriever.find_places_by_dish(seed_name, locality=target_loc, limit=1)
                    if is_dish_seed
                    else graph_retriever.search_places(seed_name, locality=target_loc, limit=1)
                )
                for item in found_items:
                    nid = item.get("node_id") or item.get("name")
                    if nid and nid not in seen_ids:
                        seen_ids.add(nid)
                        matched_places.append(item)
                if len(matched_places) >= 5:
                    break
            if matched_places:
                trace_steps.append({
                    "step": "weather_kg_retrieval",
                    "icon": "🌦️",
                    "label": "Truy xuất KG Thích ứng Thời tiết",
                    "detail": f"Lọc {len(matched_places)} điểm/quán phù hợp kịch bản '{weather_info['label_vi']}'",
                    "count": len(matched_places),
                    "status": "found"
                })

    # C.2 Hybrid Tier-2: Nếu lớp từ khóa cứng chưa định vị được điểm nào (trừ chào/vé/ảnh/thời tiết/tin tức/dự báo),
    # dùng LLM phân loại nhanh ý định & kiểm tra phạm vi du lịch Huế
    if (
        not matched_places
        and not is_greeting
        and not is_ticket_query
        and not image_base64
        and not is_weather_question(query)
        and not is_flight_or_future_weather(query)
    ):
        inferred_cat, in_scope = _classify_intent_with_llm(query)
        if in_scope is False:
            is_out_of_scope = True
            trace_steps.append({
                "step": "scope_guard",
                "icon": "🛡️",
                "label": "Kiểm tra Phạm vi Cố đô Huế (Hybrid LLM)",
                "detail": "Phân loại ngoài phạm vi du lịch/đi lại/ăn uống/lưu trú tại Huế → từ chối lịch sự",
                "status": "blocked"
            })
        elif inferred_cat:
            target_loc = locality or "Thành phố Huế"
            cat_places = graph_retriever.find_places_by_category(inferred_cat, locality=target_loc, limit=5)
            matched_places.extend(cat_places)
            if cat_places:
                trace_steps.append({
                    "step": "llm_intent_kg_retrieval",
                    "icon": "🧠",
                    "label": "Phân loại Ý định Ngữ nghĩa (Hybrid LLM)",
                    "detail": f"Nhận diện nhóm '{inferred_cat}' → truy xuất {len(cat_places)} điểm thực tế tại {target_loc}",
                    "count": len(cat_places),
                    "status": "found"
                })

    # 4. Nhận diện nhu cầu ăn chay hoặc danh mục đặc thù
    if not is_out_of_scope and any(k in norm_q for k in ["chay", "quan chay", "com chay", "an chay", "do chay"]):
        veg_places = graph_retriever.search_places("chay", locality=locality or "Thành phố Huế", limit=3)
        for vp in veg_places:
            if vp not in matched_places:
                matched_places.append(vp)

    # Lấy thêm thông tin món đặc sản và điểm lân cận cho các địa điểm tìm thấy
    for p in matched_places:
        pid = p.get("node_id")
        if pid:
            if pid not in dishes_map:
                dishes = graph_retriever.get_dishes_of_place(pid)
                if dishes:
                    dishes_map[pid] = dishes
            if pid not in nearby_map and len(matched_places) <= 2:
                near = graph_retriever.find_nearby_places(pid, limit=3)
                if near:
                    nearby_map[pid] = near

    # Chỉ chèn thực thể VLM lên vị trí đầu tiên khi CLIP chưa đạt ngưỡng chốt neo (>= 0.60)
    if image_detected_info and image_detected_info.get("name") and not (visual_matches and visual_confidence >= 0.60):
        det_name = image_detected_info["name"]
        norm_det = strip_accents(det_name)
        det_pid = alias_dict.get(norm_det)
        det_place = graph_retriever.get_place(det_pid) if det_pid else graph_retriever.get_place(det_name)
        if not det_place:
            vis_places = graph_retriever.search_places(det_name, locality=locality or "Thành phố Huế", limit=3)
            det_place = vis_places[0] if vis_places else None
        if det_place:
            det_id = det_place.get("node_id") or det_place.get("name")
            matched_places = [p for p in matched_places if (p.get("node_id") or p.get("name")) != det_id]
            matched_places.insert(0, det_place)

    # XAI: tổng kết bước KG retrieval
    trace_steps.append({
        "step": "kg_summary",
        "icon": "📊",
        "label": "Tổng kết Đồ thị Tri thức",
        "detail": f"{len(matched_places)} địa điểm, {sum(len(v) for v in nearby_map.values())} lân cận, {sum(len(v) for v in dishes_map.values())} món đặc sản",
        "status": "found" if matched_places else "empty"
    })

    return {
        "query": query,
        "resolved_query": resolved_query,
        "session_context": session_ctx,
        "anaphora": resolution.to_state(),
        "image_detected": image_detected_info,
        "visual_matches": visual_matches,
        "visual_confidence": visual_confidence,
        "locality": locality,
        "target_dish": target_dish,
        "target_place": target_place_id,
        "matched_places": matched_places,
        "nearby_map": nearby_map,
        "dishes_map": dishes_map,
        "is_greeting": is_greeting,
        "is_ticket_query": is_ticket_query,
        "is_out_of_scope": is_out_of_scope,
        "language": detected_lang,
        "graph_trace": trace_steps
    }


# =============================================================================
# 4. NODE 2: TRUY XUẤT VECTOR TỪ CHROMADB (VECTOR RETRIEVAL & CONFIDENCE)
# =============================================================================
def node_retrieve_vector_reviews(state: TourismAgentState) -> Dict[str, Any]:
    query = state["query"]
    trace_steps = list(state.get("graph_trace") or [])
    norm_q = strip_accents(query)

    if state.get("is_out_of_scope"):
        return {
            "reviews": [],
            "confidence_score": 0.0,
            "graph_trace": trace_steps,
        }

    # 0.2 Nhận diện câu chào hỏi xã giao (Greeting / Chitchat mở đầu)
    clean_norm_q = norm_q.strip(" ?!,.:;~-_")
    GREETING_WORDS = {
        "xin chao", "chao ban", "chao em", "chao tro ly", "chao", "chao nhe", "chao ban nhe",
        "hello", "hi", "hi ban", "hi em", "hey", "alo", "halo",
        "hello ban", "hello em", "good morning", "good afternoon", "good evening",
        "ban la ai", "em la ai", "ban ten gi", "em ten gi", "gioi thieu", "gioi thieu ban than",
        "tro ly la ai", "giup gi duoc", "giup duoc gi", "ban giup duoc gi", "em giup duoc gi",
        "who are you", "what can you do", "how can you help", "introduce yourself", "help me"
    }
    is_greeting = clean_norm_q in GREETING_WORDS or (len(clean_norm_q) <= 14 and any(clean_norm_q.startswith(g) for g in ["xin chao", "chao ban", "hello", "hi ", "hey "]))
    matched_places = state.get("matched_places", [])

    if is_greeting:
        trace_steps.append({
            "step": "vector_search",
            "icon": "👋",
            "label": "Bỏ qua Vector Search (Lời chào mở đầu)",
            "detail": "Lời chào mở đầu hội thoại → phản hồi trực tiếp không cần truy vấn reviews",
            "confidence": 85.0,
            "status": "high"
        })
        return {
            "reviews": [],
            "confidence_score": 0.85,
            "graph_trace": trace_steps
        }

    # 0.3 Nếu là câu hỏi về giá vé di tích -> Bỏ qua vector search reviews để tránh thông tin giá vé cũ từ bài đánh giá
    is_ticket_query = state.get("is_ticket_query") or any(k in norm_q for k in [
        "gia ve", "ve vao", "ve vao cong", "ve tham quan", "bang gia ve",
        "bao nhieu tien ve", "cap nhat gia ve", "cap nhat lai gia ve", "tien ve", "mua ve"
    ])
    if is_ticket_query:
        trace_steps.append({
            "step": "vector_search",
            "icon": "🎫",
            "label": "Ưu tiên Biểu giá Chuẩn hóa (HMDC)",
            "detail": "Bỏ qua trích xuất review tự do để đảm bảo giá vé tuyệt đối chính xác theo quy định HMDC",
            "confidence": 95.0,
            "status": "high"
        })
        return {
            "reviews": [],
            "confidence_score": 0.95,
            "graph_trace": trace_steps
        }

    # Nếu câu hỏi thuần về giờ mở cửa, giá vé, địa chỉ -> không cần inject review tránh loãng ngữ cảnh
    pure_fact_triggers = ["may gio", "mo cua", "dong cua", "bao nhieu tien", "o dau", "dia chi"]
    is_pure_fact = any(f in norm_q for f in pure_fact_triggers) and not any(k in norm_q for k in ["review", "danh gia", "ngon", "kinh nghiem", "khen", "che"])

    if is_pure_fact and matched_places:
        trace_steps.append({
            "step": "vector_search",
            "icon": "⚡",
            "label": "Bỏ qua Vector Search (Truy vấn thông tin thực thể)",
            "detail": "Câu hỏi trực tiếp về địa chỉ / giờ mở cửa → ưu tiên dữ liệu chuẩn xác từ Đồ thị Tri thức",
            "confidence": 90.0,
            "status": "high"
        })
        return {
            "reviews": [],
            "confidence_score": 0.9,
            "graph_trace": trace_steps
        }

    # Lọc theo place_urls nếu đã tìm được địa điểm cụ thể từ KG
    place_urls = [p.get("url") for p in matched_places if p.get("url")]

    reviews, raw_score = vector_retriever.query_reviews(
        query_text=query,
        n_results=3,
        place_urls=place_urls if place_urls else None
    )

    # Nếu câu hỏi dạng hội thoại tự nhiên làm điểm vector thấp, thử tìm theo từ khóa món ăn
    target_dish = state.get("target_dish")
    if (not reviews or raw_score < 0.40) and target_dish:
        dish_query = f"{target_dish} {state.get('locality', 'Huế')}"
        d_reviews, d_score = vector_retriever.query_reviews(
            query_text=dish_query,
            n_results=3,
            place_urls=place_urls if place_urls else None
        )
        if d_score > raw_score:
            reviews = d_reviews
            raw_score = d_score

    # Nếu ChromaDB chưa có vector cho địa điểm bản địa mới nhưng node KG đã có sẵn reviews thực tế:
    if not reviews and matched_places:
        for p in matched_places:
            if p.get("reviews"):
                for r in p["reviews"][:2]:
                    reviews.append({
                        "text": f"[{r.get('title', 'Đánh giá')}] {r.get('comment', '')}",
                        "rating": r.get("rating", 5.0),
                        "trip_type": r.get("trip_type", "Du khách"),
                        "source": p.get("name", "Đặc sản Cố Đô")
                    })
                raw_score = max(raw_score, 0.75)
                break

    # Tính toán Composite Confidence Score
    # Khi Knowledge Graph đã định vị được các địa điểm thực tế, hệ thống có độ tin cậy cơ sở cao (0.60)
    kg_base = 0.60 if matched_places else 0.0
    entity_bonus = 0.15 if len(matched_places) >= 2 else (0.10 if matched_places else 0.0)
    dish_bonus = 0.10 if target_dish else 0.0
    vector_contrib = min(0.15, raw_score * 0.2) if raw_score > 0 else 0.0
    total_confidence = min(0.98, kg_base + entity_bonus + dish_bonus + vector_contrib) if matched_places else min(1.0, raw_score + dish_bonus)

    # XAI trace: ghi lại bước vector retrieval và confidence scoring
    place_names = [p.get("name", "") for p in matched_places[:2] if p.get("name")]
    names_str = f" cho '{', '.join(place_names)}'" if place_names else ""
    trace_steps.append({
        "step": "vector_retrieval",
        "icon": "🧠",
        "label": "Truy xuất Review thực tế (Graph-Guided Vector)",
        "detail": f"{len(reviews)} reviews khớp{names_str} | Điểm tương đồng: {raw_score:.2f}",
        "count": len(reviews),
        "status": "found" if reviews else "empty"
    })
    trace_steps.append({
        "step": "confidence_scoring",
        "icon": "⚡",
        "label": "Tính Composite Confidence",
        "detail": f"KG Base={kg_base:.2f} + Entity={entity_bonus:.2f} + Dish={dish_bonus:.2f} + Vector={vector_contrib:.2f} → {total_confidence:.2f}",
        "score": total_confidence,
        "status": "high" if total_confidence >= 0.6 else "medium" if total_confidence >= 0.4 else "low"
    })

    return {
        "reviews": reviews,
        "confidence_score": round(total_confidence, 4),
        "graph_trace": trace_steps
    }


# =============================================================================
# 5. CONDITIONAL ROUTER: ĐÁNH GIÁ ĐIỂM TIN CẬY (CONFIDENCE ROUTING)
# =============================================================================
def grade_confidence(state: TourismAgentState) -> Literal["node_generate_response", "node_web_search_fallback"]:
    """
    Quyết định nhánh xử lý trong LangGraph:
    - Nếu câu hỏi về thông tin thời gian thực / vận hành (giờ mở cửa, giá vé, thời tiết): Kích hoạt Web Fallback
    - Nếu câu hỏi về món ăn / địa điểm đã có trong Knowledge Graph: Đi thẳng tới LLM
    - Nếu hoàn toàn không có thực thể: Kích hoạt Web Fallback
    """
    confidence = state.get("confidence_score", 0.0)
    has_places = len(state.get("matched_places", [])) > 0
    has_reviews = len(state.get("reviews", [])) > 0
    trace_steps = state.get("graph_trace", [])

    query_lower = state["query"].lower()
    norm_q = strip_accents(query_lower)

    # 0. Nếu câu hỏi ngoài phạm vi du lịch/ăn uống/lưu trú/di chuyển tại Huế -> từ chối lịch sự, KHÔNG tìm web
    if state.get("is_out_of_scope"):
        trace_steps.append({
            "step": "routing_decision",
            "icon": "🛡️",
            "label": "Router → Từ chối Ngoài phạm vi Cố đô Huế",
            "detail": "Câu hỏi ngoài chủ đề du lịch/đi lại/ăn uống/lưu trú Huế → không gọi Web Search hay LLM tự do",
            "decision": "out_of_scope",
            "status": "blocked"
        })
        return "node_generate_response"

    # 0.1 Nếu là câu hỏi có ảnh đính kèm và đã có thực thể nhận diện hoặc địa điểm trong KG:
    if state.get("image_base64") and (has_places or state.get("visual_matches") or state.get("image_detected")):
        trace_steps.append({
            "step": "routing_decision",
            "icon": "🎯",
            "label": "Router → Tri thức Thị giác & Di sản Nội bộ",
            "detail": "Nhận diện ảnh thành công → đối sánh và phản hồi từ CSDL tri thức Cố đô",
            "decision": "local_knowledge",
            "status": "confident"
        })
        return "node_generate_response"

    # 0.1 Nếu là câu chào hỏi mở đầu (Greeting / Chitchat) -> Đi thẳng tới LLM
    if state.get("is_greeting"):
        trace_steps.append({
            "step": "routing_decision",
            "icon": "👋",
            "label": "Router → Trợ lý Cố đô Phản hồi Lời chào",
            "detail": "Lời chào mở đầu hội thoại → phản hồi trực tiếp thân thiện",
            "decision": "local_knowledge",
            "status": "confident"
        })
        return "node_generate_response"

    # 0.2 Nếu là câu hỏi về giá vé di tích / bảng giá vé tham quan:
    # Tuyệt đối KHÔNG fallback sang DuckDuckGo vì tri thức nội bộ HMDC là chuẩn xác nhất!
    ticket_triggers = [
        "gia ve", "giá vé", "ve vao cong", "vé vào cổng", "ve tham quan", "vé tham quan",
        "bang gia ve", "bảng giá vé", "tien ve", "tiền vé", "cap nhat gia ve", "cập nhật giá vé",
        "cap nhat lai gia ve", "cập nhật lại giá vé", "mua ve", "mua vé", "bao nhieu tien ve",
        "ticket", "tickets", "admission", "entrance fee", "ticket price"
    ]
    is_ticket_query = state.get("is_ticket_query") or any(t in norm_q or t in query_lower for t in ticket_triggers)
    if is_ticket_query:
        trace_steps.append({
            "step": "routing_decision",
            "icon": "🎫",
            "label": "Router → Tri thức Nội bộ (Biểu giá Vé HMDC Chính thức)",
            "detail": "Truy vấn giá vé di tích Cố đô → sử dụng biểu giá chuẩn hóa của Trung tâm BTDTCĐ Huế (HMDC)",
            "decision": "local_knowledge",
            "status": "confident"
        })
        return "node_generate_response"

    # Các từ khóa hỏi về thông tin thời gian thực ngoài phạm vi dữ liệu tĩnh (thời tiết, vé máy bay)
    realtime_triggers = [
        "thoi tiet", "thời tiết", "ve may bay", "vé máy bay", 
        "nhiet do", "nhiệt độ", "bao nhieu do", "mưa khong", "mưa không", "dự báo thời tiết",
        "weather", "forecast", "temperature", "flight ticket"
    ]
    is_realtime_query = any(t in norm_q or t in query_lower for t in realtime_triggers)
    weather_info = classify_weather(state.get("weather_context"))
    if (is_realtime_query and not state.get("image_base64") and is_weather_question(state["query"])
            and weather_info is not None):
        trace_steps.append({
            "step": "routing_decision",
            "icon": "🌦️",
            "label": "Router → Thời tiết Thời gian thực (Open-Meteo)",
            "detail": "Câu hỏi thời tiết Huế hiện tại → dùng số liệu Open-Meteo từ thiết bị, không cần tìm kiếm web",
            "decision": "local_knowledge",
            "status": "confident"
        })
        return "node_generate_response"
    use_local_weather_for_travel = (
        weather_info is not None
        and is_travel_recommendation_query(state["query"])
        and not is_flight_or_future_weather(state["query"])
        and (has_places or (has_reviews and confidence >= 0.40))
    )
    if is_realtime_query and not use_local_weather_for_travel:
        trace_steps.append({
            "step": "routing_decision",
            "icon": "🌐",
            "label": "Router → Web Search Fallback",
            "detail": "Câu hỏi thời tiết / vé máy bay thời gian thực → chuyển sang DuckDuckGo",
            "decision": "web_fallback",
            "status": "redirect"
        })
        return "node_web_search_fallback"

    # Nếu Knowledge Graph đã định vị được các địa điểm thực tế
    if has_places:
        trace_steps.append({
            "step": "routing_decision",
            "icon": "✅",
            "label": "Router → Tri thức Nội bộ",
            "detail": f"KG đã định vị {len(state.get('matched_places', []))} địa điểm → phản hồi từ CSDL nội bộ",
            "decision": "local_knowledge",
            "status": "confident"
        })
        return "node_generate_response"

    # Nếu Vector Search tìm được review chất lượng cao
    if has_reviews and confidence >= 0.40:
        trace_steps.append({
            "step": "routing_decision",
            "icon": "✅",
            "label": "Router → Tri thức Nội bộ (Review)",
            "detail": f"ChromaDB review đủ tin cậy (confidence={confidence:.2f} ≥ 0.40)",
            "decision": "local_knowledge",
            "status": "confident"
        })
        return "node_generate_response"

    trace_steps.append({
        "step": "routing_decision",
        "icon": "🌐",
        "label": "Router → Web Search Fallback",
        "detail": f"Confidence thấp ({confidence:.2f} < 0.40, KG=0 địa điểm) → chuyển sang DuckDuckGo",
        "decision": "web_fallback",
        "status": "redirect"
    })
    return "node_web_search_fallback"


# =============================================================================
# 6. NODE 3: TÌM KIẾM WEB BỔ SUNG (WEB SEARCH FALLBACK)
# =============================================================================
def node_web_search_fallback(state: TourismAgentState) -> Dict[str, Any]:
    query = state["query"]
    trace_steps = state.get("graph_trace", [])
    web_results = web_search_tool.search(query, max_results=3)

    trace_steps.append({
        "step": "web_search",
        "icon": "🌐",
        "label": "Tìm kiếm Web (DuckDuckGo)",
        "detail": f"{len(web_results)} kết quả từ DuckDuckGo/Wikipedia",
        "count": len(web_results),
        "status": "found" if web_results else "empty"
    })

    return {
        "web_results": web_results,
        "route_taken": "web_fallback",
        "graph_trace": trace_steps
    }


# =============================================================================
# 7. NODE 4: SINH CÂU TRẢ LỜI TỔNG HỢP VỚI QWEN2.5-3B (GENERATION)
# =============================================================================
def _prepare_generation_inputs(state: TourismAgentState) -> Dict[str, Any]:
    """Chuẩn bị prompt, ngữ cảnh, chỉ đường và câu trả lời trực tiếp (dùng chung cho invoke và stream)."""
    query = state["query"]
    route_taken = state.get("route_taken", "local_knowledge")
    matched_places = state.get("matched_places", [])
    nearby_map = state.get("nearby_map", {})
    dishes_map = state.get("dishes_map", {})
    reviews = state.get("reviews", [])
    web_results = state.get("web_results", [])
    target_dish = state.get("target_dish")

    # Gom ngữ cảnh
    context_blocks = []

    # 0. Ngữ cảnh đối sánh thị giác từ Visual Image RAG (ChromaDB & CLIP ViT-B/32)
    visual_matches = state.get("visual_matches") or []
    visual_confidence = state.get("visual_confidence", 0.0)
    if visual_matches and visual_confidence >= 0.60:
        top_v = visual_matches[0]
        vis_context = f"""=== KẾT QUẢ ĐỐI SÁNH THỊ GIÁC VISUAL IMAGE RAG (CHROMADB & CLIP ViT-B/32) ===
- Địa danh khớp chính xác: {top_v['place_name']} ({top_v.get('sub_location', '')})
- Định danh đồ thị (Place ID): {top_v['place_id']}
- Điểm tương đồng Cosine: {top_v.get('confidence_pct', round(visual_confidence * 100, 1))}% (Độ tin cậy cao >= 60%)
- Căn cứ đối sánh: Vector thị giác 512 chiều được so khớp Cosine với kho ảnh mẫu di sản văn hóa Cố đô Huế trong ChromaDB."""
        context_blocks.append(vis_context)

    # Bổ sung thông tin nhận diện đối tượng từ Vision Model nếu có
    if state.get("image_detected"):
        det = state["image_detected"]
        img_context = f"""=== KẾT QUẢ NHẬN DIỆN THỊ GIÁC VISION MODEL ===
- Đối tượng di sản / ẩm thực nhận diện trong ảnh: {det.get('name')} ({det.get('category', 'DI_TICH')})
- Đặc điểm nhận dạng: {det.get('description', '')}"""
        context_blocks.append(img_context)

    # 1. Ngữ cảnh từ Knowledge Graph
    if matched_places:
        kg_context = graph_retriever.format_graph_context(
            retrieved_places=matched_places,
            nearby_info=nearby_map,
            dishes_info=dishes_map
        )
        context_blocks.append(kg_context)

    # 2. Ngữ cảnh từ ChromaDB Reviews
    if reviews:
        rev_context = vector_retriever.format_reviews_context(reviews)
        if rev_context:
            context_blocks.append(rev_context)

    # 3. Ngữ cảnh từ Web Search nếu có
    if web_results:
        web_context = web_search_tool.format_search_context(web_results)
        if web_context:
            context_blocks.append(web_context)

    # Định dạng Prompt chuyên gia du lịch Cố Đô Huế (Hỗ trợ đa ngôn ngữ Anh - Việt)
    lang = state.get("language") or detect_query_language(query)
    norm_q = query.lower()
    norm_q_no_accent = strip_accents(norm_q)

    # 4. Ngữ cảnh biểu giá vé di tích chính thức từ HMDC nếu là câu hỏi giá vé
    ticket_triggers = [
        "gia ve", "giá vé", "ve vao cong", "vé vào cổng", "ve tham quan", "vé tham quan",
        "bang gia ve", "bảng giá vé", "tien ve", "tiền vé", "cap nhat gia ve", "cập nhật giá vé",
        "cap nhat lai gia ve", "cập nhật lại giá vé", "mua ve", "mua vé", "bao nhieu tien ve",
        "ticket", "tickets", "admission", "entrance fee", "ticket price"
    ]
    is_ticket_query = state.get("is_ticket_query") or any(t in norm_q or t in norm_q_no_accent for t in ticket_triggers)

    if is_ticket_query:
        if lang == "en":
            official_ticket_table = """=== OFFICIAL TICKET PRICES FOR HUẾ MONUMENTS COMPLEX (HMDC 2024 REGULATION) ===
- Imperial Citadel Complex (Hoàng Thành & Tử Cấm Thành / Imperial City): 200,000 VNĐ/adult (~$8 USD, includes Huế Museum of Royal Antiquities); Children (7 - 12 years): 40,000 VNĐ.
- Royal Tombs (Khải Định Tomb, Tự Đức Tomb, Minh Mạng Tomb): 150,000 VNĐ/adult (~$6 USD); Children: 30,000 VNĐ.
- Đồng Khánh Tomb: 100,000 VNĐ/adult; Children: Free.
- Gia Long Tomb, An Định Palace, Hòn Chén Temple: 50,000 VNĐ/adult; Children: Free.
- FREE admission sites: Thiên Mụ Pagoda, Từ Hiếu Pagoda, Trường Tiền Bridge, Vọng Cảnh Hill, Thiên An Hill, Rú Chá Mangrove Forest, Tam Giang Lagoon, Thủy Xuân Incense Village.
- DISCOUNTED COMBO TICKETS:
  + 3-site Combo (Imperial Citadel + any 2 of Minh Mạng / Tự Đức / Khải Định Tombs): 420,000 VNĐ/adult; 80,000 VNĐ/child.
  + 4-site Combo (Citadel - Minh Mạng Tomb - Tự Đức Tomb - Khải Định Tomb): 530,000 VNĐ/adult; 100,000 VNĐ/child.
  + All-heritage sites Combo: 580,000 VNĐ/adult; 110,000 VNĐ/child.
- Exemption & Reduction Policies:
  + Children under 7 years (or under 1.3m tall): 100% Free.
  + Vietnamese senior citizens (60+ with ID): 50% discount.
  + University/College students: 50% discount with valid student ID."""
        else:
            official_ticket_table = """=== BIỂU GIÁ VÉ THAM QUAN DI TÍCH CỐ ĐÔ HUẾ CHÍNH THỨC (QUY ĐỊNH HMDC 2024) ===
- Quần thể Đại Nội (Hoàng Thành & Tử Cấm Thành): 200.000 VNĐ/người lớn (đã bao gồm Bảo tàng Cổ vật Cung đình Huế); Trẻ em (7 - 12 tuổi): 40.000 VNĐ.
- Các Lăng Vua (Lăng Khải Định, Lăng Tự Đức, Lăng Minh Mạng): 150.000 VNĐ/người lớn; Trẻ em: 30.000 VNĐ.
- Lăng vua Đồng Khánh: 100.000 VNĐ/người lớn; Trẻ em: Miễn phí.
- Lăng vua Gia Long, Cung An Định, Điện Hòn Chén: 50.000 VNĐ/người lớn; Trẻ em: Miễn phí.
- Điểm tham quan MIỄN PHÍ vé: Chùa Thiên Mụ, Chùa Từ Hiếu, Cầu Trường Tiền, Đồi Vọng Cảnh, Đồi Thiên An, Rú Chá, Phá Tam Giang, Làng hương Thủy Xuân.
- Vé tuyến COMBO ưu đãi:
  + Tuyến 03 điểm (Đại Nội + 2 trong 3 Lăng: Minh Mạng / Tự Đức / Khải Định): 420.000 VNĐ/người lớn; 80.000 VNĐ/trẻ em.
  + Tuyến 04 điểm (Đại Nội - Lăng Minh Mạng - Lăng Tự Đức - Lăng Khải Định): 530.000 VNĐ/người lớn; 100.000 VNĐ/trẻ em.
  + Tuyến gộp tất cả các điểm di tích: 580.000 VNĐ/người lớn; 110.000 VNĐ/trẻ em.
- Chính sách miễn/giảm:
  + Trẻ em dưới 7 tuổi (hoặc cao dưới 1.3m): Miễn phí 100%.
  + Người cao tuổi Việt Nam (từ 60 tuổi trở lên có CCCD): Giảm 50% giá vé.
  + Học sinh, sinh viên các trường đại học, cao đẳng: Giảm 50% khi có thẻ HSSV."""
        context_blocks.insert(0, official_ticket_table)

    full_context = "\n\n".join(context_blocks) if context_blocks else "Không tìm thấy dữ liệu liên quan."
    nav_keywords = [
        "chỉ đường", "chi duong", "đường đi", "duong di", "đi đến", "di den", 
        "làm sao để đi", "lam sao de di", "cách đi", "cach di", "dẫn đường", "dan duong",
        "hướng dẫn đường", "huong dan duong", "lộ trình", "lo trinh", "chỉ lối", "chi loi",
        "đi đường nào", "di duong nao", "đi như thế nào", "di nhu the nao", "đi thế nào", "di the nao",
        "khoảng bao xa", "khoang bao xa", "bao xa", "mất bao xa", "mat bao xa",
        "mấy cây số", "may cay so", "mấy km", "may km", "mấy cây", "may cay",
        "cách mấy", "cach may", "lối đi", "loi di", "hướng đi", "huong di",
        "đi ra", "di ra", "đi qua", "di qua", "đi sang", "di sang", "đi tới", "di toi",
        "how to get", "directions", "how far", "distance", "route to", "way to", "directions to"
    ]
    has_from = any(w in norm_q for w in ["từ ", "tu ", "xuất phát từ", "khoi hanh tu", "from "]) or any(w in norm_q_no_accent for w in ["tu ", "xuat phat tu", "from "])
    has_to = any(w in norm_q for w in ["đi ", "di ", "đến ", "den ", "tới ", "toi ", "sang ", "qua ", "to "]) or any(w in norm_q_no_accent for w in ["di ", "den ", "toi ", "sang ", "qua ", "to "])
    is_nav = any(k in norm_q for k in nav_keywords) or any(k in norm_q_no_accent for k in nav_keywords) or (has_from and has_to)

    dish_rule = ""
    if target_dish:
        if lang == "en":
            dish_rule = f"""
4. SPECIAL REQUIREMENT FOR LOCAL DISH:
   - The visitor is specifically inquiring about: "{target_dish}".
   - You MUST ONLY recommend authentic eateries that serve {target_dish} from the provided context.
   - Strictly DO NOT mention other unrelated dishes or eateries (like cơm hến, bánh bèo, chè...) unless directly related to {target_dish}."""
        else:
            dish_rule = f"""
4. YÊU CẦU ĐẶC BIỆT VỀ MÓN ĂN:
   - Du khách đang hỏi về món: "{target_dish}".
   - Bạn CHỈ ĐƯỢC PHÉP giới thiệu các quán ăn phục vụ món {target_dish} từ danh sách ngữ cảnh.
   - Tuyệt đối KHÔNG ĐƯỢC nhắc đến các món ăn hay quán ăn khác (như cơm hến, bánh bèo, chè...) không liên quan đến {target_dish}."""

    greeting_rule = ""
    if state.get("is_greeting"):
        if lang == "en":
            greeting_rule = """
4. GUIDANCE FOR VISITOR GREETING & CHITCHAT:
   - The visitor is greeting or initiating a conversation (e.g., 'hello', 'hi', 'who are you', 'how can you help').
   - Warmly greet them with the gracious hospitality characteristic of Huế (e.g., 'Hello and welcome to Huế! It is my pleasure to accompany you...').
   - Briefly introduce what you can assist with: historical monuments and Nguyen Dynasty royal tombs, authentic local culinary spots, optimal navigation and routing, heritage photo identification, or personalized travel itineraries in the Ancient Capital.
   - Strictly DO NOT recommend unprompted restaurants or eateries when the visitor has only greeted you!"""
        else:
            greeting_rule = """
4. HƯỚNG DẪN KHI DU KHÁCH CHÀO HỎI (GREETING & CHITCHAT):
   - Du khách đang chào hỏi xã giao hoặc mở đầu cuộc trò chuyện (ví dụ: 'xin chào', 'chào bạn', 'hello', 'bạn là ai').
   - Hãy đáp lại lịch thiệp, thân thiện bằng phong cách hiếu khách của người dân Cố đô Huế (ví dụ: 'Dạ chào bạn! Rất vui được đồng hành cùng bạn...').
   - Giới thiệu ngắn gọn các khả năng bạn có thể hỗ trợ du khách: tra cứu thông tin di tích lịch sử và lăng tẩm triều Nguyễn, gợi ý quán ẩm thực đặc sản chuẩn vị Huế, hướng dẫn chỉ đường tối ưu, nhận diện hình ảnh di sản, hoặc thiết kế lịch trình du lịch cá nhân hóa tại Cố đô.
   - Tuyệt đối KHÔNG tự ý gợi ý các quán ăn hay nhà hàng ngoài lề khi du khách chưa yêu cầu!"""

    ticket_rule = ""
    if is_ticket_query:
        if lang == "en":
            ticket_rule = """
4. MANDATORY REQUIREMENTS FOR TICKET PRICES:
   - The visitor is asking about ticket prices for heritage monuments in Huế.
   - You MUST use EXACT figures from [OFFICIAL TICKET PRICES FOR HUẾ MONUMENTS COMPLEX (HMDC 2024 REGULATION)].
   - Imperial Citadel is 200,000 VNĐ (~$8 USD)/adult; Royal Tombs (Khải Định / Tự Đức / Minh Mạng) are 150,000 VNĐ (~$6 USD)/adult.
   - NEVER quote outdated prices (such as 100,000 VNĐ or 120,000 VNĐ).
   - Clearly explain combo ticket packages and free-entry landmarks (Thiên Mụ Pagoda, Vọng Cảnh Hill, Trường Tiền Bridge)."""
        else:
            ticket_rule = """
4. YÊU CẦU BẮT BUỘC VỀ GIÁ VÉ DI TÍCH:
   - Du khách đang hỏi về giá vé tham quan di tích / danh thắng Cố đô Huế.
   - BẮT BUỘC sử dụng CHÍNH XÁC số liệu từ [BIỂU GIÁ VÉ THAM QUAN DI TÍCH CỐ ĐÔ HUẾ CHÍNH THỨC (QUY ĐỊNH HMDC 2024)].
   - Đại Nội Huế là 200.000 VNĐ/người lớn, các Lăng Tự Đức / Khải Định / Minh Mạng là 150.000 VNĐ/người lớn.
   - TUYỆT ĐỐI KHÔNG dùng các mức giá cũ lỗi thời từ internet (như 100.000 VNĐ hay 120.000 VNĐ).
   - Nêu rõ các chính sách vé combo ưu đãi và miễn giảm (trẻ em, người cao tuổi) để hỗ trợ du khách tối ưu chi phí."""

    # Tính toán chính xác cự ly đường bộ khi có yêu cầu Chỉ đường (Ground Truth Navigation)
    nav_rule = ""
    nav_route_info = None
    if is_nav and matched_places:
        origin_p = None
        dest_p = None
        has_origin_context = any(w in norm_q for w in [
            "từ ", "tu ", "ở ", "o ", "tại ", "tai ", "sau khi ", "xem xong ", 
            "tham quan xong ", "ngắm ", "ngam ", "tren duong ve", "trên đường về", "gần ", "gan ",
            "from ", "at ", "after ", "near "
        ]) or any(w in norm_q_no_accent for w in ["tu ", "o ", "tai ", "sau khi ", "ngam ", "tren duong ve", "gan ", "from ", "at ", "near "])
        
        if len(matched_places) >= 2 and has_origin_context:
            p0 = matched_places[0]
            p1 = matched_places[1]
            pos0 = p0.get("query_pos", 0)
            pos1 = p1.get("query_pos", 1)

            # Tìm vị trí của từ "từ " hoặc "tu " hoặc "from " trong câu hỏi
            tu_idx = norm_q_no_accent.find("tu ")
            if tu_idx == -1:
                tu_idx = norm_q_no_accent.find("from ")
            if tu_idx != -1:
                d0 = (pos0 - tu_idx) if pos0 >= tu_idx else 9999
                d1 = (pos1 - tu_idx) if pos1 >= tu_idx else 9999
                # Nếu p1 đứng ngay sau "từ " (ví dụ: 'chỉ đường từ Cầu Tràng Tiền đến Quán Bà Đỏ')
                if d1 < d0 and d1 < 25:
                    origin_p = p1
                    dest_p = p0
                else:
                    origin_p = p0
                    dest_p = p1
            else:
                origin_p = p0
                dest_p = p1
        elif matched_places:
            dest_p = matched_places[0]
            user_lat = state.get("user_lat")
            user_lng = state.get("user_lng")
            if user_lat and user_lng:
                origin_p = {"name": "Your Location" if lang == "en" else "Vị trí của bạn", "latitude": user_lat, "longitude": user_lng}
            else:
                origin_p = {"name": "Huế City Center (Trường Tiền Bridge)" if lang == "en" else "Trung tâm TP Huế (Cầu Tràng Tiền)", "latitude": 16.4674, "longitude": 107.5905}

        if origin_p and dest_p and origin_p.get("latitude") and dest_p.get("latitude"):
            lat1, lng1 = float(origin_p["latitude"]), float(origin_p["longitude"])
            lat2, lng2 = float(dest_p["latitude"]), float(dest_p["longitude"])
            h_dist = haversine_distance(lat1, lng1, lat2, lng2)

            # 1. Truy vấn nhanh OSRM để lấy cự ly mặt đường thực tế theo mạng lưới giao thông Cố đô
            road_dist = None
            dur_drive = None
            try:
                import urllib.request
                import json
                osrm_url = f"https://router.project-osrm.org/route/v1/driving/{lng1},{lat1};{lng2},{lat2}?overview=false"
                req_osrm = urllib.request.Request(osrm_url, headers={"User-Agent": "HueSpatialRAG/1.0"})
                with urllib.request.urlopen(req_osrm, timeout=1.2) as resp:
                    if resp.status == 200:
                        data_osrm = json.loads(resp.read().decode("utf-8"))
                        if data_osrm.get("code") == "Ok" and data_osrm.get("routes"):
                            r0 = data_osrm["routes"][0]
                            road_dist = round(r0["distance"] / 1000.0, 1)
                            dur_drive = max(2, round(r0["duration"] / 60.0))
            except Exception:
                pass

            # 2. Fallback: Hệ số mạng lưới giao thông đường bộ nội đô Huế uốn lượn qua sông & tường thành (~1.6x)
            if road_dist is None:
                road_dist = max(0.8, round(h_dist * 1.6, 1))
                dur_drive = max(2, round(road_dist * 2.5))

            dur_walk = max(8, round(road_dist * 12))

            nav_route_info = {
                "distance_km": road_dist,
                "duration_min": dur_drive,
                "duration_walk": dur_walk,
                "origin_name": origin_p.get("name"),
                "dest_name": dest_p.get("name"),
                "origin": {
                    "node_id": origin_p.get("node_id"),
                    "name": origin_p.get("name"),
                    "latitude": float(lat1),
                    "longitude": float(lng1),
                    "address": origin_p.get("street_address", origin_p.get("address", "Thành phố Huế")),
                    "category": origin_p.get("category", "Attraction")
                },
                "destination": {
                    "node_id": dest_p.get("node_id"),
                    "name": dest_p.get("name"),
                    "latitude": float(lat2),
                    "longitude": float(lng2),
                    "address": dest_p.get("street_address", dest_p.get("address", "Thành phố Huế")),
                    "category": dest_p.get("category", "Attraction")
                }
            }

            if lang == "en":
                nav_rule = f"""
5. MANDATORY GROUND TRUTH ROUTING DATA:
   - Route: From **{origin_p.get('name')}** to **{dest_p.get('name')}**.
   - Actual road distance: ~{road_dist} km.
   - Travel time: ~{dur_drive} mins (car / motorbike) or ~{dur_walk} mins (walking).
   - MANDATORY PRINCIPLE: When stating travel distance or time, you MUST use the exact figure ~{road_dist} km and estimated time above. DO NOT fabricate other numbers! Remind the visitor to view the route plotted on the interactive map beside and tap 'Open Google Maps' for turn-by-turn navigation."""
            else:
                nav_rule = f"""
5. DỮ LIỆU ĐỊNH VỊ KHÔNG GIAN BẮT BUỘC (GROUND TRUTH ROUTING):
   - Tuyến đường: Từ **{origin_p.get('name')}** đến **{dest_p.get('name')}**.
   - Khoảng cách đường bộ thực tế: ~{road_dist} km.
   - Thời gian di chuyển: khoảng {dur_drive} phút (xe máy / ô tô) hoặc {dur_walk} phút (đi bộ).
   - NGUYÊN TẮC BẮT BUỘC: Khi trả lời về khoảng cách hay thời gian di chuyển, BẮT BUỘC dùng đúng con số ~{road_dist} km và thời gian trên. TUYỆT ĐỐI KHÔNG tự bịa đặt hay ước lượng con số khác! Hãy nhắc du khách xem lộ trình chi tiết đã được vẽ trên bản đồ bên cạnh và bấm 'Mở Google Maps' để nghe dẫn đường trực tiếp."""

    # Cá nhân hóa theo Hồ sơ Gu Du Lịch của Người dùng (sanitize chống Prompt Injection & TypeError)
    def _clean_pref_text(val: Any, max_len: int = 40) -> str:
        if not isinstance(val, str):
            return ""
        cleaned = re.sub(r"[\r\n\t<>`\[\]{}]", " ", val)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned[:max_len]

    preferences = state.get("preferences") if isinstance(state.get("preferences"), dict) else {}
    pref_rules = []
    if preferences:
        raw_styles = preferences.get("styles")
        styles = [_clean_pref_text(s) for s in (raw_styles if isinstance(raw_styles, list) else []) if isinstance(s, str)]
        styles = [s for s in styles if s][:5]
        if styles:
            style_str = ", ".join(styles)
            pref_rules.append(f"- Preferred style: {style_str}. Prioritize destinations matching this taste." if lang == "en" else f"- Phong cách ưa thích: {style_str}. Ưu tiên các điểm đến và trải nghiệm đúng gu này.")
        raw_dietary = preferences.get("dietary")
        dietary = [d for d in (raw_dietary if isinstance(raw_dietary, list) else []) if isinstance(d, str)]
        if "Ăn chay" in dietary or "Vegetarian" in dietary:
            pref_rules.append("- Dietary: Visitor is VEGETARIAN. Prioritize vegetarian eateries, vegetarian Huế specialties, and peaceful pagodas." if lang == "en" else "- Khẩu vị: Du khách ĂN CHAY. Tuyệt đối ưu tiên các quán chay, món chay, danh lam chùa chiền thanh tịnh ở Cố đô.")
        if "Không ăn cay / Ít ớt" in dietary or "Non-spicy" in dietary:
            pref_rules.append("- Dietary: Visitor PREFERS MILD / NON-SPICY FOOD. Advise reminding restaurants to use less chili." if lang == "en" else "- Khẩu vị: Du khách KHÔNG ĂN CAY / ÍT ỚT. Nhắc nhở dặn quán làm ít cay, không bỏ ớt chưng sa tế đậm.")
        if "Ăn cay chuẩn Huế" in dietary or "Spicy" in dietary:
            pref_rules.append("- Dietary: Visitor ENJOYS AUTHENTIC SPICY HUẾ FOOD." if lang == "en" else "- Khẩu vị: Du khách thích ĂN CAY ĐẬM ĐÀ, chuẩn phong vị cay xé lưỡi đặc trưng của xứ Huế.")
        if "Dị ứng hải sản" in dietary or "Seafood allergy" in dietary:
            pref_rules.append("- Allergy: Visitor has SEAFOOD ALLERGY. Warn about avoiding shrimp, crab, or traditional fermented shrimp paste." if lang == "en" else "- Dị ứng: Du khách DỊ ỨNG HẢI SẢN. Cảnh báo tránh các món tôm cá, mắm ruốc truyền thống nếu có thể.")
        party = _clean_pref_text(preferences.get("party"), max_len=50)
        if party:
            pref_rules.append(f"- Traveling group: {party}." if lang == "en" else f"- Nhóm đồng hành: {party}. Điều chỉnh nhịp độ di chuyển và không gian phù hợp với nhóm này.")
        transport = _clean_pref_text(preferences.get("transport"), max_len=50)
        if transport:
            pref_rules.append(f"- Transportation: {transport}." if lang == "en" else f"- Phương tiện di chuyển: {transport}.")

    pref_section = ""
    if pref_rules:
        pref_header = "\n\n6. PERSONALIZED VISITOR PREFERENCES:\n" if lang == "en" else "\n\n6. CÁ NHÂN HÓA THEO GU DU LỊCH CỦA DU KHÁCH:\n"
        pref_section = pref_header + "\n".join(pref_rules)

    if lang == "en":
        system_prompt = f"""You are a smart, warm, and highly knowledgeable local AI Heritage & Tourism Guide for the Ancient Imperial Capital of Huế, Vietnam.

Mandatory Response Principles:
1. NATURAL, HOSPITABLE, WELCOMING TONE:
   - Address the visitor warmly as "you" or "dear traveler". Refer to yourself as "your Huế Heritage Guide" or "I".
   - Open warmly and courteously ("Welcome to Huế!", "Hello! It is my pleasure to guide you...", "Great question!").
   - NEVER use robotic phrases like: "Based on Knowledge Graph data...", "The system has successfully identified...".
   - Respond 100% in fluent, natural, engaging English like a passionate local guide.
   - PRESERVE VIETNAMESE CULTURAL PROPER NAMES: Always retain authentic Vietnamese diacritics for proper names of places, kings, and dishes with English translation in parentheses on first mention, e.g., **Đại Nội** (Imperial Citadel), **Chùa Thiên Mụ** (Thiên Mụ Pagoda), **Bún bò Huế** (Huế Spicy Beef Noodle Soup), **Lăng Khải Định** (Khải Định Tomb).
   - STRICT CONTEXT GROUNDING: Every venue, landmark, restaurant, hotel, address, and concrete price MUST come from [SYSTEM CONTEXT] and be BOLDED as **Place Name**. NEVER fabricate place names or room/ticket prices absent from context (if unavailable, state so honestly).
   - NO CHINESE CHARACTERS: Strictly forbid inserting any Chinese characters or punctuation.

2. WHEN VISITOR ASKS ABOUT NEARBY PLACES AROUND A LANDMARK (E.G. "NEAR THIEN MU PAGODA", "AROUND THE CITADEL"):
   - Do NOT recommend the anchor landmark itself as a nearby attraction (never suggest Thiên Mụ Pagoda when asked what is around Thiên Mụ Pagoda).
   - The Perfume River (Sông Hương) is a scenic waterway flowing through the city, NOT a standalone attraction with ticket fees. Instead, recommend specific riverview spots nearby: Bến Xuân Garden House, Thiên Mụ boat station, Hà Khê Hill, Temple of Literature (Văn Miếu), or riverside cafes/restaurants.

3. BEACHES AND SEAFOOD IN THỪA THIÊN HUẾ:
   - Thừa Thiên Huế features world-class beaches: Thuận An Beach (~15 km from city center, famous for fresh seafood and swimming), Lăng Cô Bay / Lập An Lagoon (at the foot of Hải Vân Pass, one of the world's most beautiful bays, famous for oysters and lobsters), Cảnh Dương Beach (camping, gentle sandbars), and Hải Dương Beach (scenic rocky breakwater).
   - Sông Hương (Perfume River) is a FRESHWATER RIVER in the city center; THERE IS NO BEACH ALONG THE PERFUME RIVER. Never claim there is a beach on the Perfume River.

4. DIRECTIONS / NAVIGATION:
   - Answer concisely (1-2 sentences), quoting the exact road distance and travel time from the MANDATORY GROUND TRUTH ROUTING DATA.
   - Inform the visitor that the route has been highlighted on the map alongside and suggest clicking 'Open Google Maps' for live navigation.

5. BOLD ALL PLACE NAMES:
   - BOLD all landmark, restaurant, and attraction names using **Place Name** syntax (e.g. **Đại Nội**, **Chùa Thiên Mụ**, **Bún bò Mụ Rơi**) so the interactive map can automatically pin and highlight them.{dish_rule}{greeting_rule}{ticket_rule}{nav_rule}{pref_section}"""
    else:
        system_prompt = f"""Bạn là Hướng dẫn viên & Trợ lý Du lịch Cố đô Huế thông minh, thân thiện, mang phong cách mến khách và nhã nhặn đặc trưng của người dân xứ Huế.

Nguyên tắc trả lời bắt buộc:
1. VĂN PHONG TỰ NHIÊN, LỊCH SỰ, ĐÚNG MỰC:
   - Xưng hô chuẩn mực: Xưng "em" hoặc "Trợ lý Cố đô", gọi người dùng là "bạn" hoặc "quý khách".
   - Tuyệt đối KHÔNG tự tiện dùng các đại từ xưng hô gia đình kỳ quặc như "chị/mẹ", "cô/bác", "ông/bà".
   - Mở đầu nhẹ nhàng, lịch thiệp ("Dạ chào bạn...", "Dạ, em xin gợi ý với bạn...", "Chào bạn...").
   - Tuyệt đối KHÔNG dùng các câu cứng nhắc, máy móc như: "Dựa trên dữ liệu Đồ thị Tri thức...", "Hệ thống đã xác định thành công...".
   - Diễn đạt 100% bằng tiếng Việt trong sáng, gần gũi như một người bạn đồng hành bản địa tại Huế.
   - TRUNG THỰC TUYỆT ĐỐI THEO NGỮ CẢNH: MỌI tên địa điểm, quán ăn, khách sạn, homestay, địa chỉ và giá cả cụ thể PHẢI lấy từ [NGỮ CẢNH HỆ THỐNG] và IN ĐẬM **Tên Cơ Sở**. Tuyệt đối KHÔNG tự bịa thêm tên cơ sở hay tự đoán giá phòng/giá vé khi ngữ cảnh không ghi rõ (thiếu thông tin nào thì nói rõ chưa có dữ liệu phần đó).
   - TUYỆT ĐỐI KHÔNG DÙNG TIẾNG TRUNG: Nghiêm cấm chèn bất kỳ chữ Hán, chữ Trung Quốc (giản thể hoặc phồn thể như 例如, 顺化, 等等, 以及...), từ ngữ tiếng Trung hoặc dấu câu tiếng Trung (như ，、。). Mọi tên di tích lịch sử và triều Nguyễn PHẢI viết bằng chữ Quốc ngữ tiếng Việt thuần túy (ví dụ: viết "Ngọ Môn", "Điện Thái Hòa", "Vua Tự Đức", KHÔNG viết chữ Hán).

2. NẾU DU KHÁCH HỎI CÁC ĐIỂM QUANH / GẦN MỘT ĐỊA DANH (VÍ DỤ "QUANH CHÙA THIÊN MỤ", "GẦN ĐẠI NỘI"):
   - Tuyệt đối KHÔNG giới thiệu lại chính địa danh mốc đó làm điểm tham quan lân cận (không gợi ý Chùa Thiên Mụ khi người ta đang hỏi quanh Chùa Thiên Mụ).
   - Sông Hương là dòng sông cảnh quan chung, KHÔNG giới thiệu "Perfume River / Sông Hương" như một điểm đến có "Giá: Bình dân" độc lập. Thay vào đó, hãy gợi ý các điểm ngắm sông cụ thể xung quanh như: Nhà vườn Bến Xuân, Bến thuyền chùa Thiên Mụ, Đồi Hà Khê, Văn Miếu Huế, các quán cafe/nhà hàng ngắm cảnh bờ sông trong ngữ cảnh.

3. VỀ BÃI BIỂN VÀ HẢI SẢN TẠI THỪA THIÊN HUẾ:
   - Thừa Thiên Huế có các bãi biển đẹp nổi tiếng gồm: Bãi biển Thuận An (cách TP Huế ~15km, nổi tiếng tắm biển và hải sản tươi rói), Vịnh & Bãi biển Lăng Cô / Đầm Lập An (dưới chân đèo Hải Vân, vịnh biển đẹp bậc nhất thế giới, nức tiếng hải sản tôm hùm, hàu đầm), Bãi biển Cảnh Dương (cắm trại, bãi cát thoai thoải), Bãi biển Hải Dương (bờ kè bãi đá sống ảo cực đẹp).
   - Sông Hương là SÔNG NƯỚC NGỌT CHẢY TRONG LÒNG THÀNH PHỐ HUẾ, TUYỆT ĐỐI KHÔNG CÓ BÃI BIỂN NÀO BÊN BỜ SÔNG HƯƠNG. Cấm tuyệt đối không được bịa đặt hay nói "bãi biển bên bờ sông Hương".
   - Khi du khách hỏi về tắm biển hoặc ăn hải sản ở Huế, hãy giới thiệu các bãi biển Thuận An, Lăng Cô, Cảnh Dương, Hải Dương và các món hải sản tươi sống đặc trưng.

4. NẾU DU KHÁCH HỎI ĐƯỜNG ĐI / LỘ TRÌNH:
   - Trả lời ngắn gọn (1-2 câu), nêu rõ khoảng cách đường bộ và thời gian di chuyển chính xác từ mục DỮ LIỆU ĐỊNH VỊ KHÔNG GIAN BẮT BUỘC.
   - Thông báo tuyến đường đã được định vị và vẽ trực tiếp trên bản đồ bên cạnh, gợi ý du khách xem cự ly và bấm nút Google Maps bên dưới để nghe dẫn đường khi di chuyển.

5. ĐỊNH DẠNG TÊN ĐỊA DANH BẰNG CHỮ IN ĐẬM:
   - Khi nhắc đến tên các địa điểm, quán ăn, danh lam thắng cảnh, hãy IN ĐẬM tên địa danh bằng cú pháp **Tên Địa Danh** (ví dụ: **Bãi biển Thuận An**, **Nhà vườn Bến Xuân**, **Quán Bún bò Mụ Rơi**...) để hệ thống tự động ghim vị trí lên bản đồ cho du khách.{dish_rule}{greeting_rule}{ticket_rule}{nav_rule}{pref_section}"""

    # Thích ứng thời tiết thời gian thực (chỉ khi client gửi weather_context hợp lệ; ngược lại giữ nguyên prompt cũ)
    weather_info = classify_weather(state.get("weather_context"))
    direct_weather_answer = None
    direct_refusal_answer = (_OUT_OF_SCOPE_MSG_EN if lang == "en" else _OUT_OF_SCOPE_MSG_VI) if state.get("is_out_of_scope") else None
    if weather_info is not None and not direct_refusal_answer:
        system_prompt += build_weather_prompt_section(state.get("weather_context"), lang)
        if is_weather_question(query) and not state.get("image_base64"):
            direct_weather_answer = build_weather_answer(state.get("weather_context"), lang)

    image_base64 = state.get("image_base64")
    if image_base64:
        if lang == "en":
            system_prompt += """\n
6. REAL-TIME IMAGE ANALYSIS & COMMENTARY:
   - The visitor has uploaded a photo. Directly observe and confirm the identity of the heritage site, monument, or local specialty in the image.
   - Provide thoughtful, vivid observations about its visual angle, royal architecture, colors, or how to best enjoy the dish.
   - Seamlessly integrate with KNOWLEDGE GRAPH DATA (GPS coordinates, cultural history, ticket prices/opening hours, or nearby spots).
   - BOLD all place and eatery names using **Place Name** syntax for automatic map pinning.
"""
        else:
            system_prompt += """\n
6. PHÂN TÍCH VÀ BÌNH LUẬN HÌNH ẢNH THỰC TẾ:
   - Du khách đã tải lên một bức ảnh thực tế. Hãy trực tiếp quan sát và xác nhận hình ảnh đối tượng du khách đã chụp (tên di tích / danh thắng / món ăn đặc sản).
   - Đưa ra những nhận xét tinh tế, sinh động về góc chụp, kiến trúc, màu sắc hoặc hương vị/cách thưởng thức món ăn trong ảnh.
   - Kết hợp mượt mà với DỮ LIỆU ĐỒ THỊ TRI THỨC (tọa độ GPS, lịch sử văn hóa, giá vé/giờ mở cửa hoặc quán ăn lân cận) để cung cấp câu trả lời trọn vẹn nhất.
   - Nhắc đến các địa danh/quán ăn bằng chữ IN ĐẬM **Tên Địa Danh** để hệ thống tự động ghim vị trí lên bản đồ cho du khách.
"""

    # Trí nhớ hội thoại: 2 lượt gần nhất (đã cắt gọn ở session_memory) giúp câu trả lời liền mạch
    history_text = format_history_for_prompt(state.get("history"))
    history_section = ""
    if history_text:
        if lang == "en":
            system_prompt += """\n
7. MULTI-TURN CONVERSATION:
   - Use [RECENT CONVERSATION HISTORY] only to understand context (which place/dish is being discussed). Specific factual details MUST come from [SYSTEM CONTEXT].
   - This is a follow-up query: DO NOT repeat pleasantries, DO NOT re-explain previous answers; address the user's specific question directly.
"""
            history_section = f"""[RECENT CONVERSATION HISTORY]:
{history_text}

"""
        else:
            system_prompt += """\n
7. HỘI THOẠI NHIỀU LƯỢT:
   - Mục [LỊCH SỬ HỘI THOẠI GẦN ĐÂY] chỉ để hiểu mạch trò chuyện (du khách đang nói tới địa điểm / món nào). Thông tin thực tế (địa chỉ, giờ mở cửa, giá vé, khoảng cách) PHẢI lấy từ [NGỮ CẢNH HỆ THỐNG].
   - Đây là câu hỏi nối tiếp: KHÔNG chào hỏi lại từ đầu, KHÔNG lặp lại nội dung đã trả lời ở lượt trước, đi thẳng vào ý du khách cần.
"""
            history_section = f"""[LỊCH SỬ HỘI THOẠI GẦN ĐÂY]:
{history_text}

"""

    if lang == "en":
        user_prompt = f"""[SYSTEM CONTEXT]:
{full_context}

{history_section}[VISITOR'S QUESTION]:
{query}

[YOUR ANSWER]:"""
    else:
        user_prompt = f"""[NGỮ CẢNH HỆ THỐNG]:
{full_context}

{history_section}[CÂU HỎI CỦA DU KHÁCH]:
{query}

[CÂU TRẢ LỜI CỦA BẠN]:"""

    if image_base64:
        clean_b64 = image_base64.split(",")[-1] if "," in image_base64 else image_base64
        human_msg = HumanMessage(content=[
            {"type": "text", "text": user_prompt},
            {"type": "image_url", "image_url": f"data:image/jpeg;base64,{clean_b64}"}
        ])
    else:
        human_msg = HumanMessage(content=user_prompt)

    return {
        "lang": lang,
        "norm_q": norm_q,
        "route_taken": route_taken,
        "matched_places": matched_places,
        "target_dish": target_dish,
        "visual_matches": visual_matches,
        "visual_confidence": visual_confidence,
        "web_results": web_results,
        "image_base64": image_base64,
        "context_blocks": context_blocks,
        "full_context": full_context,
        "is_nav": is_nav,
        "nav_route_info": nav_route_info,
        "pref_rules": pref_rules,
        "weather_info": None if direct_refusal_answer else weather_info,
        "direct_weather_answer": direct_weather_answer,
        "direct_refusal_answer": direct_refusal_answer,
        "history_text": history_text,
        "system_prompt": system_prompt,
        "human_msg": human_msg,
    }


def _build_generation_fallback(prep: Dict[str, Any]) -> str:
    """Fallback thân thiện, tự nhiên khi LLM cục bộ chưa khởi động."""
    lang = prep["lang"]
    norm_q = prep["norm_q"]
    matched_places = prep["matched_places"]
    target_dish = prep["target_dish"]
    visual_matches = prep["visual_matches"]
    visual_confidence = prep["visual_confidence"]
    web_results = prep["web_results"]
    image_base64 = prep["image_base64"]
    is_nav = prep["is_nav"]

    if lang == "en":
        if is_nav and matched_places:
            if len(matched_places) >= 2 and ("from " in norm_q or "tu " in norm_q):
                origin_name = matched_places[0].get("name", "starting point")
                dest_p = matched_places[1]
            else:
                origin_name = "your location"
                dest_p = matched_places[0]
            dest_name = dest_p.get("name", "destination")
            dest_addr = dest_p.get("address", "")
            addr_str = f" ({dest_addr})" if dest_addr else ""
            return (
                f"I have mapped out the optimal route from {origin_name} to **{dest_name}**{addr_str} on the interactive map beside! "
                f"You can review the distance, estimated travel time, and tap 'Open Google Maps' for live navigation."
            )
        if is_nav:
            return "I have noted your destination and plotted the optimal navigation route on the interactive map beside!"
        if target_dish and matched_places:
            bullets = []
            for p in matched_places[:4]:
                p_name = p.get('name')
                p_addr = p.get('address') or p.get('street_address') or 'Huế City'
                p_desc = p.get('description') or p.get('desc') or ''
                desc_snippet = f" — {p_desc[:80]}..." if p_desc and len(p_desc) > 10 else ""
                bullets.append(f"• **{p_name}** ({p_addr}){desc_snippet}")
            places_bullets = "\n".join(bullets)
            return (
                f"If you'd like to savor authentic **{target_dish}**, here are top-rated local spots recommended by locals and travelers:\n\n"
                f"{places_bullets}\n\n"
                f"You can click on the cards below to locate them on the interactive map!"
            )
        if image_base64 and visual_matches and visual_confidence >= 0.60:
            top_v = visual_matches[0]
            matched_p = matched_places[0] if matched_places else {}
            desc = matched_p.get("description") or matched_p.get("desc") or top_v.get("caption", "")
            addr = matched_p.get("address") or matched_p.get("street_address") or "Huế City"
            sim_pct = top_v.get("confidence_pct", round(visual_confidence * 100, 1))
            nearby_names = [f"**{p_sub.get('name')}**" for p_sub in matched_places[1:4] if p_sub.get("name")]
            nearby_text = f"\n\n📍 **Nearby suggestions:** {', '.join(nearby_names)}." if nearby_names else ""
            return (
                f"Hello! Based on visual recognition (Visual Image RAG with Cosine similarity **{sim_pct}%**), "
                f"I can confirm your photo was taken at **{top_v['place_name']}** in Ancient Huế!\n\n"
                f"🏛️ **Heritage Information:** {desc}\n"
                f"📍 **Address:** {addr}{nearby_text}\n\n"
                f"I have pinned this location on the map beside for your convenience!"
            )
        if image_base64 and matched_places:
            places_str = ", ".join([f"**{p.get('name', '')}**" for p in matched_places[:3]])
            return (
                f"From your photo, I identified and matched with Huế heritage data: {places_str}. "
                f"I have located these sites on the interactive map for your exploration!"
            )
        if matched_places:
            places_str = ", ".join([p.get("name", "") for p in matched_places[:3]])
            return (
                f"Here is helpful tourism information regarding **{places_str}**. "
                f"You can view locations, local specialties, and real traveler reviews directly on the interactive map beside!"
            )
        if web_results:
            bullets = [f"• **{w.get('title', '')}**: {(w.get('snippet') or '')[:140]}..." for w in web_results[:3] if w.get("title")]
            wb_str = "\n".join(bullets)
            return f"According to travel information about Huế:\n\n{wb_str}\n\nYou can explore more on the interactive map!"
        if image_base64:
            return "I have received your photo and cross-referenced it with the Huế heritage database. Please explore the map for nearby highlights!"
        return "I have retrieved the relevant heritage and tourism information for your query about Huế. Please see the interactive map for details!"

    if is_nav and matched_places:
        if len(matched_places) >= 2 and ("từ " in norm_q or "tu " in norm_q):
            origin_name = matched_places[0].get("name", "điểm xuất phát")
            dest_p = matched_places[1]
        else:
            origin_name = "vị trí của bạn"
            dest_p = matched_places[0]
        dest_name = dest_p.get("name", "điểm đến")
        dest_addr = dest_p.get("address", "")
        addr_str = f" ({dest_addr})" if dest_addr else ""
        return (
            f"Dạ, em đã định vị và vẽ tuyến đường nhanh nhất từ {origin_name} đến **{dest_name}**{addr_str} trên bản đồ bên cạnh rồi nhé! "
            f"Bạn có thể xem cự ly, thời gian ước tính và bấm mở Google Maps bên dưới để nghe dẫn đường trực tiếp khi di chuyển."
        )
    if is_nav:
        return "Dạ, em đã ghi nhận điểm đến và định vị lộ trình di chuyển tối ưu trên bản đồ bên cạnh cho bạn rồi nhé!"
    if target_dish and matched_places:
        bullets = []
        for p in matched_places[:4]:
            p_name = p.get('name')
            p_addr = p.get('address') or p.get('street_address') or 'TP. Huế'
            p_desc = p.get('description') or p.get('desc') or ''
            desc_snippet = f" — {p_desc[:80]}..." if p_desc and len(p_desc) > 10 else ""
            bullets.append(f"• **{p_name}** ({p_addr}){desc_snippet}")
        places_bullets = "\n".join(bullets)
        return (
            f"Dạ, nếu bạn muốn thưởng thức món **{target_dish}** chuẩn vị xứ Huế, em xin gợi ý những quán nổi tiếng được người dân địa phương và du khách đánh giá cao nhất:\n\n"
            f"{places_bullets}\n\n"
            f"Bạn có thể nhấp vào các nút bên dưới để ghim vị trí và mở hồ sơ chi tiết trên bản đồ nhé!"
        )
    if image_base64 and visual_matches and visual_confidence >= 0.60:
        top_v = visual_matches[0]
        matched_p = matched_places[0] if matched_places else {}
        desc = matched_p.get("description") or matched_p.get("desc") or top_v.get("caption", "")
        addr = matched_p.get("address") or matched_p.get("street_address") or "Thành phố Huế"
        sim_pct = top_v.get("confidence_pct", round(visual_confidence * 100, 1))
        nearby_names = [f"**{p_sub.get('name')}**" for p_sub in matched_places[1:4] if p_sub.get("name")]
        nearby_text = f"\n\n📍 **Gợi ý điểm đến lân cận thuận đường:** {', '.join(nearby_names)}." if nearby_names else ""
        return (
            f"Dạ chào bạn! Qua phân tích đặc trưng thị giác (Visual Image RAG với độ tương đồng Cosine **{sim_pct}%**), "
            f"em xác nhận bức ảnh của bạn được chụp tại **{top_v['place_name']}** Cố đô Huế!\n\n"
            f"🏛️ **Thông tin di sản:** {desc}\n"
            f"📍 **Địa chỉ:** {addr}{nearby_text}\n\n"
            f"Em đã ghim vị trí chính xác lên bản đồ di sản bên cạnh để bạn dễ dàng định vị và lên kế hoạch tham quan nhé!"
        )
    if image_base64 and matched_places:
        places_str = ", ".join([f"**{p.get('name', '')}**" for p in matched_places[:3]])
        return (
            f"Dạ, qua hình ảnh bạn gửi, em nhận diện và đối chiếu với dữ liệu di sản Cố đô Huế: {places_str}. "
            f"Em đã định vị các địa điểm này trên bản đồ tương tác để bạn tiện theo dõi và khám phá nhé!"
        )
    if matched_places:
        places_str = ", ".join([p.get("name", "") for p in matched_places[:3]])
        return (
            f"Dạ, em xin gửi bạn thông tin về **{places_str}**. "
            f"Bạn có thể xem vị trí chi tiết, các món ăn đặc sắc và đánh giá thực tế của du khách ngay trên bản đồ bên cạnh nhé!"
        )
    if web_results:
        bullets = [
            f"• **{w.get('title')}**: {(w.get('snippet') or '')[:140]}..."
            for w in web_results[:3] if w.get("title")
        ]
        wb_str = "\n".join(bullets)
        return (
            f"Dạ, theo kết quả tra cứu tổng hợp về du lịch Cố đô Huế:\n\n{wb_str}\n\n"
            f"Bạn có thể xem chi tiết vị trí và gợi ý trên bản đồ tương tác nhé!"
        )
    if image_base64:
        return (
            "Dạ, em đã tiếp nhận hình ảnh của bạn và đối chiếu với bản đồ di sản Cố đô Huế. "
            "Bạn có thể xem các điểm tham quan và quán ăn lân cận ngay trên bản đồ tương tác nhé!"
        )
    return "Dạ, em đã tìm thấy các thông tin phù hợp cho câu hỏi của bạn tại Cố đô Huế. Bạn có thể xem chi tiết trên bản đồ tương tác nhé!"


def _finalize_generation_output(state: TourismAgentState, prep: Dict[str, Any], answer_text: str) -> Dict[str, Any]:
    """Chuẩn hóa câu trả lời và ghi bước trace cuối cùng."""
    trace_steps = list(state.get("graph_trace") or [])
    pref_rules = prep["pref_rules"]
    weather_info = prep["weather_info"]
    direct_weather_answer = prep["direct_weather_answer"]
    if pref_rules:
        trace_steps.append({
            "step": "user_personalization",
            "icon": "✨",
            "label": "Cá nhân hóa Gu du lịch",
            "detail": f"Đã áp dụng {len(pref_rules)} tiêu chí khẩu vị & phong cách du khách",
            "status": "applied"
        })
    if weather_info is not None:
        trace_steps.append({
            "step": "weather_adaptation",
            "icon": "🌦️",
            "label": "Thích ứng Thời tiết Thời gian thực (Open-Meteo)",
            "detail": f"{weather_info['label_vi']} (mức {weather_info['level']}/4)"
                      + (" → trả lời trực tiếp bằng số liệu thực" if direct_weather_answer else " → điều chỉnh gợi ý theo thời tiết"),
            "status": "applied"
        })
    history_turns = prep["history_text"].count("- Du khách:")
    if prep.get("direct_refusal_answer"):
        trace_steps.append({
            "step": "scope_refusal",
            "icon": "🛡️",
            "label": "Từ chối ngoài phạm vi Cố đô Huế",
            "detail": "Trả lời từ chối lịch sự (giữ trợ lý đúng phạm vi du lịch Huế)",
            "status": "blocked"
        })
    elif direct_weather_answer:
        trace_steps.append({
            "step": "weather_direct_response",
            "icon": "🌦️",
            "label": "Trả lời trực tiếp từ Open-Meteo",
            "detail": "Câu hỏi thời tiết hiện tại → phản hồi tức thì bằng số liệu thời gian thực (không cần gọi LLM)",
            "status": "done"
        })
    else:
        trace_steps.append({
            "step": "llm_generation",
            "icon": "🤖",
            "label": f"Sinh phản hồi ({OLLAMA_MODEL.upper()} GPU)",
            "detail": f"LLM tổng hợp từ {len(prep['context_blocks'])} khối ngữ cảnh"
                      + (f" + {history_turns} lượt hội thoại trước" if history_turns else "")
                      + " → câu trả lời tự nhiên",
            "model": OLLAMA_MODEL,
            "status": "done"
        })

    return {
        "formatted_context": prep["full_context"],
        "final_answer": sanitize_vietnamese_response(answer_text),
        "route_taken": prep["route_taken"],
        "graph_trace": trace_steps,
        "nav_route_info": prep["nav_route_info"],
    }


def node_generate_response(state: TourismAgentState) -> Dict[str, Any]:
    prep = _prepare_generation_inputs(state)
    try:
        if prep.get("direct_refusal_answer"):
            answer_text = prep["direct_refusal_answer"]
        elif prep["direct_weather_answer"]:
            answer_text = prep["direct_weather_answer"]
        else:
            response = llm.invoke([
                SystemMessage(content=prep["system_prompt"]),
                prep["human_msg"],
            ])
            answer_text = response.content.strip()
    except Exception:
        answer_text = _build_generation_fallback(prep)
    return _finalize_generation_output(state, prep, answer_text)


def stream_tourism_agent_response(initial_state: Dict[str, Any]):
    """Chạy Graph retrieval/routing rồi stream từng token từ LLM; trả ('token', text) và cuối cùng ('final', state)."""
    state: Dict[str, Any] = dict(initial_state)
    state.update(node_extract_and_retrieve_kg(state))
    state.update(node_retrieve_vector_reviews(state))
    if grade_confidence(state) == "node_web_search_fallback":
        state.update(node_web_search_fallback(state))

    prep = _prepare_generation_inputs(state)
    if prep.get("direct_refusal_answer"):
        answer_text = prep["direct_refusal_answer"]
        yield ("token", answer_text)
    elif prep["direct_weather_answer"]:
        answer_text = prep["direct_weather_answer"]
        yield ("token", answer_text)
    else:
        messages = [SystemMessage(content=prep["system_prompt"]), prep["human_msg"]]
        chunks: List[str] = []
        try:
            for chunk in llm.stream(messages):
                text = getattr(chunk, "content", "") or ""
                if isinstance(text, str) and text:
                    chunks.append(text)
                    yield ("token", text)
            answer_text = "".join(chunks).strip()
            if not answer_text:
                answer_text = _build_generation_fallback(prep)
                yield ("token", answer_text)
        except Exception as e_stream:
            print(f"⚠️ [AgentGraph] Lỗi giữa chừng khi stream LLM: {e_stream}")
            try:
                answer_text = llm.invoke(messages).content.strip()
            except Exception:
                answer_text = "".join(chunks).strip() or _build_generation_fallback(prep)
            if not chunks:
                yield ("token", answer_text)
            elif answer_text and answer_text.startswith("".join(chunks)):
                tail = answer_text[len("".join(chunks)):]
                if tail:
                    yield ("token", tail)
            elif answer_text:
                yield ("token", "\n\n" + answer_text)

    state.update(_finalize_generation_output(state, prep, answer_text))
    yield ("final", state)


# =============================================================================
# 8. XÂY DỰNG & BIÊN DỊCH LANGGRAPH (WORKFLOW BUILDER)
# =============================================================================
def build_tourism_agent_graph():
    workflow = StateGraph(TourismAgentState)

    # Thêm các đỉnh (Nodes)
    workflow.add_node("node_extract_and_retrieve_kg", node_extract_and_retrieve_kg)
    workflow.add_node("node_retrieve_vector_reviews", node_retrieve_vector_reviews)
    workflow.add_node("node_web_search_fallback", node_web_search_fallback)
    workflow.add_node("node_generate_response", node_generate_response)

    # Thiết lập luồng cạnh (Edges)
    workflow.add_edge(START, "node_extract_and_retrieve_kg")
    workflow.add_edge("node_extract_and_retrieve_kg", "node_retrieve_vector_reviews")

    # Cạnh có điều kiện: Router phân luồng
    workflow.add_conditional_edges(
        "node_retrieve_vector_reviews",
        grade_confidence,
        {
            "node_generate_response": "node_generate_response",
            "node_web_search_fallback": "node_web_search_fallback"
        }
    )

    workflow.add_edge("node_web_search_fallback", "node_generate_response")
    workflow.add_edge("node_generate_response", END)

    app = workflow.compile()
    return app


# Singleton Agent
_compiled_agent = None

def get_tourism_agent():
    global _compiled_agent
    if _compiled_agent is None:
        _compiled_agent = build_tourism_agent_graph()
    return _compiled_agent


# =============================================================================
# 9. HÀM THỰC THI CHÍNH (INTERACTIVE TEST)
# =============================================================================
def query_agent(question: str):
    agent = get_tourism_agent()
    initial_state: TourismAgentState = {
        "query": question,
        "locality": "",
        "target_dish": None,
        "target_place": None,
        "matched_places": [],
        "nearby_map": {},
        "dishes_map": {},
        "reviews": [],
        "web_results": [],
        "confidence_score": 0.0,
        "route_taken": "local_knowledge",
        "formatted_context": "",
        "final_answer": "",
        "graph_trace": []
    }

    result = agent.invoke(initial_state)
    return result


if __name__ == "__main__":
    print("=" * 80)
    print(f"🤖 KHỞI CHẠY LANGGRAPH SPATIAL GRAPHRAG AGENT ({OLLAMA_MODEL.upper()})")
    print("=" * 80)

    # Test Case 1: Câu hỏi trong CSDL du lịch (KG + ChromaDB)
    q1 = "Quán nào ở Huế bán Bún bò ngon và địa chỉ ở đâu?"
    print(f"\n👉 [TEST CASE 1 (Nội bộ)]: {q1}")
    res1 = query_agent(q1)
    print(f"• Luồng điều hướng: {res1['route_taken']} (Confidence: {res1['confidence_score']})")
    print(f"• Số địa điểm KG: {len(res1['matched_places'])} | Số reviews: {len(res1['reviews'])}")
    print(f"\n📝 Câu trả lời:\n{res1['final_answer']}")

    # Test Case 2: Câu hỏi về thông tin bên ngoài (Trigger Web Search Fallback)
    q2 = "Thời tiết Huế hôm nay thế nào, có mưa không?"
    print("\n" + "-" * 80)
    print(f"\n👉 [TEST CASE 2 (Web Fallback)]: {q2}")
    res2 = query_agent(q2)
    print(f"• Luồng điều hướng: {res2['route_taken']} (Confidence: {res2['confidence_score']})")
    print(f"• Số kết quả web: {len(res2['web_results'])}")
    print(f"\n📝 Câu trả lời:\n{res2['final_answer']}")
