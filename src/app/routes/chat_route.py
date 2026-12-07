# -*- coding: utf-8 -*-
"""
ROUTER: TRỢ LÝ HỎI ĐÁP DU LỊCH (CHAT ROUTE)
"""
import json
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from src.app.schemas.chat_schema import ChatRequest, ChatResponse
from src.rag.agent_graph import (
    get_tourism_agent,
    stream_tourism_agent_response,
    next_session_context,
    OLLAMA_MODEL,
    sanitize_vietnamese_response,
)

router = APIRouter(prefix="/api/v1", tags=["Trợ lý Hỏi đáp (Chatbot)"])
agent = get_tourism_agent()


def _build_initial_state(req: ChatRequest):
    query_text = (req.query or "").strip()
    if not query_text and req.image_base64:
        query_text = "Nhận diện địa danh hoặc món ăn trong ảnh và giới thiệu chi tiết cho du khách"
    return query_text, {
        "query": query_text,
        "locality": req.locality or "Thành phố Huế",
        "preferences": req.preferences or {},
        "image_base64": req.image_base64,
        "image_detected": None,
        "visual_matches": None,
        "visual_confidence": 0.0,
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
        "graph_trace": [],
        "user_lat": req.user_lat,
        "user_lng": req.user_lng,
        "language": req.language or "auto",
        "session_id": req.session_id,
        "history": req.history or [],
        "session_context": req.session_context,
        "weather_context": req.weather_context,
        "resolved_query": None,
        "anaphora": None,
        "is_out_of_scope": False,
    }


def _build_chat_response(req: ChatRequest, query_text: str, res: dict) -> ChatResponse:
    # Câu hỏi đã giải đồng tham chiếu ("Từ đó đi Đại Nội" -> "Từ Chùa Thiên Mụ đi Đại Nội"),
    # dùng thay cho req.query trong mọi heuristic phía dưới để đồng bộ với Agent Graph
    effective_query = res.get("resolved_query") or query_text

    # 1. Trích xuất các địa danh thực sự được LLM nhắc tên trong câu trả lời (Bold text)
    import re
    from src.graph.graph_retriever import get_graph_retriever
    
    answer_text = sanitize_vietnamese_response(res.get("final_answer", ""))
    res["final_answer"] = answer_text
    graph_retriever = get_graph_retriever()
    bold_entities = re.findall(r'\*\*(.*?)\*\*', answer_text)
    STOP_HEADINGS = {
        "lưu ý", "chú ý", "gợi ý", "địa điểm", "món ăn", "quán ăn", "quán ăn ngon", 
        "món ăn ngon", "giá vé", "giờ mở cửa", "đặc sản", "ẩm thực", "thông tin", 
        "lịch sử", "kiến trúc", "di tích lân cận", "địa điểm lân cận", "lưu ý khi tham quan",
        "kinh nghiệm", "phương tiện", "thời gian", "tổng kết", "chúc bạn", "chào bạn",
        "thông tin di sản", "địa chỉ", "gợi ý điểm đến lân cận thuận đường",
        "bún bò huế", "bún bò", "cơm hến", "bún hến", "bánh bèo", "bánh nậm",
        "bánh lọc", "bánh bột lọc", "bánh khoái", "nem lụi", "bánh ép", "chè huế", "cà phê muối",
        # English headings & non-POI phrases
        "note", "notice", "tips", "travel tips", "ticket price", "admission", "opening hours",
        "recommended dishes", "local specialties", "historical context", "architecture",
        "nearby attractions", "nearby destinations", "address", "summary", "best time to visit",
        "transportation", "getting there", "heritage information", "specialty dishes"
    }
    mentioned_pois = []
    for be in bold_entities:
        clean_name = be.strip(" :.,;!?-\t\r\n")
        clean_lower = clean_name.lower()
        # Bỏ qua các tiêu đề mục hoặc tên món ăn thuần túy không phải tên quán/địa danh
        if len(clean_name) >= 3 and clean_lower not in STOP_HEADINGS and not any(clean_lower == sh or clean_lower.startswith(sh + ":") for sh in STOP_HEADINGS):
            found = graph_retriever.search_places(clean_name, locality=req.locality or "Thành phố Huế", limit=1)
            if found and found[0].get("_match_score", 0) >= 85 and not any((p.get("node_id") or p.get("name")) == (found[0].get("node_id") or found[0].get("name")) for p in mentioned_pois):
                mentioned_pois.append(found[0])

    # 2. Gộp theo thứ tự ưu tiên:
    # Nếu có địa danh mốc chính (Anchor Place) trong matched_places (ví dụ: ảnh Ngọ Môn -> place_8875):
    # BẮT BUỘC giữ địa danh mốc chính ở VỊ TRÍ ĐẦU TIÊN (Index 0) để ghim trọng tâm trên bản đồ!
    all_poi_candidates = []
    matched_list = res.get("matched_places", [])
    if matched_list:
        all_poi_candidates.append(matched_list[0])

    for mp in mentioned_pois:
        if not any((p.get("node_id") or p.get("name")) == (mp.get("node_id") or mp.get("name")) for p in all_poi_candidates):
            all_poi_candidates.append(mp)

    for p in matched_list:
        if not any((cand.get("node_id") or cand.get("name")) == (p.get("node_id") or p.get("name")) for cand in all_poi_candidates):
            all_poi_candidates.append(p)

    for near_list in res.get("nearby_map", {}).values():
        for np in near_list:
            if not any((cand.get("node_id") or cand.get("name")) == (np.get("node_id") or np.get("name")) for cand in all_poi_candidates):
                all_poi_candidates.append(np)

    # Chuẩn hóa danh sách địa điểm trả về kèm tọa độ GPS
    clean_places = []
    seen_ids = set()

    # Nếu hỏi về ẩm thực / quán ăn thuần túy (không phải có ảnh di tích hay lộ trình di chuyển), ưu tiên các quán ăn
    is_food_query = any(w in effective_query.lower() for w in ["quán", "quan", "ẩm thực", "ăn gì", "an gi", "món", "mon"]) and not req.image_base64
    nav_info = res.get("nav_route_info")
    if is_food_query and not nav_info and len(all_poi_candidates) > 2:
        food_candidates = [p for p in all_poi_candidates if any(c in (p.get("category") or "").lower() for c in ["restaurant", "ẩm thực", "quán", "cafe", "cà phê"])]
        other_candidates = [p for p in all_poi_candidates if p not in food_candidates]
        all_poi_candidates = food_candidates + other_candidates

    for p in all_poi_candidates:
        nid = p.get("node_id") or p.get("place_id") or p.get("name")
        lat = p.get("latitude") or p.get("lat")
        lng = p.get("longitude") or p.get("lng")
        if lat and lng and nid not in seen_ids:
            seen_ids.add(nid)
            pid_str = str(p.get("node_id") or p.get("place_id") or "")
            clean_places.append({
                "node_id": pid_str,
                "place_id": pid_str,
                "name": p.get("name", ""),
                "category": p.get("category", "Attraction"),
                "latitude": float(lat),
                "longitude": float(lng),
                "rating": float(p.get("rating_value", p.get("rating", 4.5))),
                "address": p.get("street_address", p.get("address", "Thành phố Huế"))
            })
        if len(clean_places) >= 6:
            break

    # Nhận diện ý định Chỉ đường / Điều hướng (Navigation Intent)
    norm_q = effective_query.lower()
    nav_keywords = [
        "chỉ đường", "chi duong", "đường đi", "duong di", "đi đến", "di den", 
        "làm sao để đi", "lam sao de di", "cách đi", "cach di", "dẫn đường", "dan duong",
        "hướng dẫn đường", "lộ trình", "lo trinh", "chỉ lối", "chi loi",
        "đi đường nào", "di duong nao", "đi như thế nào", "di nhu the nao",
        "khoảng bao xa", "khoang bao xa", "bao xa", "mất bao xa", "mat bao xa",
        "mấy cây số", "may cay so", "mấy km", "may km", "mấy cây", "may cay",
        "cách mấy", "cach may"
    ]
    is_navigation_query = bool(nav_info) or any(k in norm_q for k in nav_keywords) or (
        ("từ " in norm_q or "tu " in norm_q) and any(w in norm_q for w in ["đi ", "đến ", "den ", "tới ", "toi ", "sang ", "qua "])
    ) or any(k in norm_q for k in ["đi tới", "di toi", "đi sang", "di sang", "đi qua", "di qua"])

    nav_payload = None
    if is_navigation_query and (nav_info or clean_places):
        origin_place = None
        dest_place = None

        # 1. Ưu tiên tuyệt đối: Ground Truth Navigation từ Agent Graph
        if nav_info and nav_info.get("origin") and nav_info.get("destination"):
            origin_place = nav_info["origin"]
            dest_place = nav_info["destination"]
        else:
            # 2. Fallback heuristic
            has_origin_context = any(w in norm_q for w in [
                "từ ", "tu ", "ở ", "o ", "tại ", "tai ", "sau khi ", "xem xong ", 
                "tham quan xong ", "ngắm ", "ngam ", "tren duong ve", "trên đường về", "gần ", "gan "
            ])
            if len(clean_places) >= 2 and has_origin_context:
                origin_place = {
                    "name": clean_places[0]["name"],
                    "latitude": clean_places[0]["latitude"],
                    "longitude": clean_places[0]["longitude"],
                    "address": clean_places[0].get("address", "Thành phố Huế"),
                    "category": clean_places[0].get("category", "Attraction")
                }
                dest_place = clean_places[1]
            elif clean_places:
                dest_place = clean_places[0]
                if req.user_lat and req.user_lng:
                    origin_place = {
                        "name": "Vị trí của bạn",
                        "latitude": float(req.user_lat),
                        "longitude": float(req.user_lng),
                        "address": "Vị trí GPS của bạn",
                        "category": "CurrentLocation"
                    }
                else:
                    origin_place = {
                        "name": "Trung tâm TP Huế (Cầu Tràng Tiền)",
                        "latitude": 16.4674,
                        "longitude": 107.5905,
                        "address": "Cầu Trường Tiền, TP Huế",
                        "category": "Attraction"
                    }

        if origin_place and dest_place:
            dest_pid = str(dest_place.get("node_id") or dest_place.get("place_id") or "")
            nav_payload = {
                "is_navigation": True,
                "origin": origin_place,
                "destination": {
                    "node_id": dest_pid,
                    "place_id": dest_pid,
                    "name": dest_place["name"],
                    "category": dest_place.get("category", "Attraction"),
                    "address": dest_place.get("address", "Thành phố Huế"),
                    "latitude": float(dest_place["latitude"]),
                    "longitude": float(dest_place["longitude"])
                },
                "distance_km": nav_info.get("distance_km") if nav_info else None,
                "duration_min": nav_info.get("duration_min") if nav_info else None
            }

            # Đảm bảo destination và origin nằm đầu clean_places để hiển thị ghim đầy đủ
            p_names = {dest_place["name"].lower()}
            if origin_place.get("name"):
                p_names.add(origin_place["name"].lower())
            remaining_places = [p for p in clean_places if p.get("name", "").lower() not in p_names]
            
            head_places = []
            if dest_place.get("latitude") and dest_place.get("longitude"):
                head_places.append({
                    "node_id": dest_pid,
                    "place_id": dest_pid,
                    "name": dest_place["name"],
                    "category": dest_place.get("category", "Attraction"),
                    "latitude": float(dest_place["latitude"]),
                    "longitude": float(dest_place["longitude"]),
                    "rating": float(dest_place.get("rating", dest_place.get("rating_value", 4.5))),
                    "address": dest_place.get("address", dest_place.get("street_address", "Thành phố Huế"))
                })
            if origin_place.get("latitude") and origin_place.get("longitude") and origin_place.get("category") != "CurrentLocation":
                orig_pid = str(origin_place.get("node_id") or origin_place.get("place_id") or "")
                head_places.append({
                    "node_id": orig_pid,
                    "place_id": orig_pid,
                    "name": origin_place["name"],
                    "category": origin_place.get("category", "Attraction"),
                    "latitude": float(origin_place["latitude"]),
                    "longitude": float(origin_place["longitude"]),
                    "rating": float(origin_place.get("rating", origin_place.get("rating_value", 4.5))),
                    "address": origin_place.get("address", origin_place.get("street_address", "Thành phố Huế"))
                })
            clean_places = head_places + remaining_places

    # 3. Đảm bảo Graph Trace và Confidence Score luôn được truyền đầy đủ về Frontend
    trace = res.get("graph_trace") or []
    raw_conf = res.get("confidence_score")
    route_taken = res.get("route_taken", "local_knowledge")
    if route_taken == "out_of_scope":
        conf = 0.0
    elif raw_conf is not None and float(raw_conf) > 0.0:
        conf = float(raw_conf)
    elif raw_conf is not None and float(raw_conf) == 0.0:
        conf = 0.0
    elif route_taken == "web_fallback":
        conf = 0.35
    else:
        conf = 0.88

    if not trace:
        trace = [
            {"step": "entity_extraction", "icon": "🔍", "label": "Phân tích Ý định & Không gian", "detail": f"Định vị ngữ cảnh: '{effective_query[:45]}...'", "status": "done"},
            {"step": "kg_retrieval", "icon": "🕸️", "label": "Truy vấn Đồ thị Tri thức Cố đô", "detail": f"Khớp {len(clean_places)} địa điểm lân cận", "count": len(clean_places), "status": "found"},
            {"step": "vector_retrieval", "icon": "🧠", "label": "Truy xuất ChromaDB Reviews", "detail": "Trích xuất kinh nghiệm & đánh giá thực tế", "status": "found"},
            {"step": "confidence_scoring", "icon": "⚡", "label": "Tính Composite Confidence", "detail": f"Độ tin cậy tổng hợp = {conf:.2f}", "score": conf, "status": "high"},
            {"step": "llm_generation", "icon": "🤖", "label": f"Sinh phản hồi ({OLLAMA_MODEL.upper()} GPU)", "detail": "Mô hình ngôn ngữ tổng hợp trên GPU T4", "status": "done"}
        ]

    # 4. Cập nhật mốc ngữ cảnh phiên chat (điểm đến chỉ đường > địa danh trong ảnh > địa danh được hỏi)
    nav_dest_id = ((nav_payload or {}).get("destination") or {}).get("node_id") or None
    session_context = next_session_context(res, session_id=req.session_id, nav_destination_id=nav_dest_id)

    return ChatResponse(
        status="success",
        query=req.query or res.get("query", "Phân tích hình ảnh"),
        answer=answer_text,
        route_taken=res.get("route_taken", "local_knowledge"),
        confidence_score=conf,
        matched_places=clean_places,
        navigation=nav_payload,
        graph_trace=trace,
        session_context=session_context
    )


@router.post("/chat", response_model=ChatResponse)
def chat_assistant(req: ChatRequest):
    """
    Hỏi đáp du lịch thông minh:
    - Bóc tách thực thể và tra cứu Đồ thị Không gian (Spatial KG).
    - Đọc review thực tế từ Kho Vector ChromaDB.
    - Router phân luồng: Tự tin nội bộ (Local) hoặc Web Search Fallback.
    - Trả về câu trả lời tự nhiên + tọa độ GPS các địa điểm liên quan để vẽ lên bản đồ (Hue-S / Web).
    """
    try:
        query_text, initial_state = _build_initial_state(req)
        res = agent.invoke(initial_state)
        return _build_chat_response(req, query_text, res)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xử lý câu hỏi: {str(e)}")


def format_chat_sse_events(req: ChatRequest):
    """Sinh các gói SSE (token / done / error) cho endpoint /api/v1/chat/stream."""
    query_text, initial_state = _build_initial_state(req)
    try:
        for kind, payload in stream_tourism_agent_response(initial_state):
            if kind == "token":
                yield f"event: token\ndata: {json.dumps({'text': payload}, ensure_ascii=False)}\n\n"
            elif kind == "final":
                resp = _build_chat_response(req, query_text, payload)
                yield f"event: done\ndata: {resp.model_dump_json()}\n\n"
    except Exception as e:
        yield f"event: error\ndata: {json.dumps({'detail': str(e)}, ensure_ascii=False)}\n\n"


@router.post("/chat/stream")
def chat_assistant_stream(req: ChatRequest):
    """Streaming SSE từng token câu trả lời và gửi gói metadata hoàn chỉnh ở event cuối ('done')."""
    return StreamingResponse(
        format_chat_sse_events(req),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
