import json
import math
from pathlib import Path

import networkx as nx

from .map_config import DEFAULT_MAP, create_map_parser, get_map_config
from .map_identity import configured_map_identity, require_map_identity
from .occupancy import DEFAULT_OCCUPANCY_TTL, load_occupancy, occupancy_states


PARKING_PREFERENCES = ("exit", "entrance", "building_a", "building_b")
PARKING_TYPES = ("normal", "accessible")
PARKING_RANK_SCOPES = ("free", "all")
PARKING_CONDITION_FIELDS = ("parking_type", "preferences", "excluded_space_ids", "rank", "rank_scope")


def validate_parking_condition(condition, space_ids):
    """API와 경로 계산에서 같은 주차 조건 계약을 검증한다."""
    if not isinstance(condition, dict):
        raise ValueError("유효한 주차 조건이 필요합니다.")
    if set(condition) == {"preference", "parking_type"}:
        # 단일 시설 기준을 보내는 기존 API 요청을 지원한다.
        preference = condition["preference"]
        condition = {"parking_type": condition["parking_type"],
                     "preferences": [] if preference == "any" else [preference],
                     "excluded_space_ids": [], "rank": 1, "rank_scope": "free"}
    if set(condition) != set(PARKING_CONDITION_FIELDS):
        raise ValueError("주차 유형, 선호 기준, 제외 목록, 후보 순위와 범위가 필요합니다.")
    parking_type, preferences, excluded, rank, scope = (condition[field] for field in PARKING_CONDITION_FIELDS)
    if parking_type not in PARKING_TYPES:
        raise ValueError("현재 지원하는 주차 유형을 지정하세요.")
    if (not isinstance(preferences, list) or len(preferences) > len(PARKING_PREFERENCES)
            or any(item not in PARKING_PREFERENCES for item in preferences)
            or len(set(preferences)) != len(preferences)):
        raise ValueError("선호 시설은 A/B 건물·입구·출구 중 중복 없이 지정하세요.")
    if (not isinstance(excluded, list) or len(excluded) > len(space_ids)
            or any(not isinstance(item, str) or item not in space_ids for item in excluded)
            or len(set(excluded)) != len(excluded)):
        raise ValueError("제외할 주차칸은 현재 지도의 칸 ID를 중복 없이 지정하세요.")
    if type(rank) is not int or rank < 1 or scope not in PARKING_RANK_SCOPES:
        raise ValueError("후보 순위는 양의 정수이며 범위는 빈칸 또는 전체 칸이어야 합니다.")
    return condition


def load_parking_map(map_path=DEFAULT_MAP.semantic_path, *, config=None):
    # 의미 정보가 포함된 지도 불러오기
    with open(map_path, "r", encoding="utf-8") as f:
        map_data = json.load(f)
    if config is None and Path(map_path).resolve() == DEFAULT_MAP.semantic_path:
        config = DEFAULT_MAP
    if config is not None:
        require_map_identity(configured_map_identity(config), map_data, "의미 지도")

    # NetworkX 그래프 생성
    graph = nx.MultiGraph()

    for node in map_data["nodes"]:
        graph.add_node(node["id"], **node)

    for edge in map_data["edges"]:
        graph.add_edge(
            edge["from"],
            edge["to"],
            weight=edge["weight"],
            path=edge["path"]
        )

    return map_data, graph


def get_node_by_role(map_data, role):
    # 지정한 역할을 가진 노드 찾기
    for node in map_data["nodes"]:
        if node.get("role") == role:
            return node

    raise ValueError(f"Node not found: {role}")


def get_region_by_id(map_data, region_id):
    # 건물 등 특정 영역 찾기
    for region in map_data["regions"]:
        if region["id"] == region_id:
            return region

    raise ValueError(f"Region not found: {region_id}")


def distance_to_building(node, building):
    # 주차칸 노드에서 건물 사각형까지의 직선거리
    x, y = node["x"], node["y"]

    bx, by, bw, bh = building["bbox"]

    dx = max(bx - x, 0, x - (bx + bw))
    dy = max(by - y, 0, y - (by + bh))

    return math.hypot(dx, dy)


def select_parking(preference, *, map_path=DEFAULT_MAP.semantic_path, parking_type="normal",
                   occupancy=None, max_age_seconds=DEFAULT_OCCUPANCY_TTL, now=None):
    map_data, graph = load_parking_map(map_path)
    return select_parking_from_map(
        map_data, graph, preference, parking_type=parking_type,
        occupancy=occupancy, max_age_seconds=max_age_seconds, now=now,
    )


def select_parking_from_map(map_data, graph, preference, *, parking_type="normal",
                            occupancy=None, max_age_seconds=DEFAULT_OCCUPANCY_TTL, now=None,
                            secondary_preferences=(), excluded_space_ids=(), rank=1, rank_scope="free"):
    # 입구 노드 확인
    entrance = get_node_by_role(map_data, "entrance")
    start_id = entrance["id"]

    if parking_type not in PARKING_TYPES:
        raise ValueError(f"Unknown parking type: {parking_type}")

    if (preference not in (*PARKING_PREFERENCES, "any")
            or any(item not in PARKING_PREFERENCES for item in secondary_preferences)):
        raise ValueError(f"Unknown preference: {preference}")
    if type(rank) is not int or rank < 1 or rank_scope not in PARKING_RANK_SCOPES:
        raise ValueError("유효한 후보 순위와 범위를 지정하세요.")

    parking_role = f"parking_{parking_type}"
    parking_nodes = [
        node for node in map_data["nodes"]
        if node.get("role") == parking_role and node.get("region_id") not in excluded_space_ids
    ]

    states = (occupancy_states(map_data, occupancy, max_age_seconds=max_age_seconds, now=now)
              if occupancy is not None else None)
    if states is not None and rank_scope == "free":
        parking_nodes = [node for node in parking_nodes if states[node["region_id"]] == "free"]
    if not parking_nodes and rank == 1:
        if states is not None and rank_scope == "free":
            raise ValueError(f"최신 free 상태의 {parking_type} 주차칸이 없습니다.")
        raise ValueError(f"No {parking_type} parking spaces found")
    if rank > len(parking_nodes):
        raise ValueError(f"조건에 맞는 후보가 {len(parking_nodes)}개라 {rank}번째 후보가 없습니다.")

    def score(parking, criterion):
        if criterion in ("exit", "entrance"):
            target = get_node_by_role(map_data, criterion)
            return nx.dijkstra_path_length(graph, parking["id"], target["id"], weight="weight")
        if criterion != "any":
            return distance_to_building(parking, get_region_by_id(map_data, criterion))
        return 0.0

    # 뒤의 선호 기준은 앞선 거리 값이 같은 후보를 정렬한다.
    candidates = sorted(
        (tuple(score(parking, criterion) for criterion in (preference, *secondary_preferences)),
         parking.get("region_id", parking["id"]) if preference == "any" else parking["id"], parking["id"])
        for parking in parking_nodes
    )
    scores, _, best_parking = candidates[rank - 1]
    if states is not None and states[graph.nodes[best_parking]["region_id"]] != "free":
        raise ValueError(f"전체 순위 {rank}번째 주차칸의 빈칸이 확인되지 않았습니다.")

    # 입구에서 선택된 주차칸까지 최단 경로 계산
    route_distance, route = nx.single_source_dijkstra(
        graph, start_id, target=best_parking, weight="weight"
    )

    result = {
        "preference": preference,
        "selected": best_parking,
        "score": round(scores[0], 2),
        "route": route,
        "route_distance": round(route_distance, 2),
        "unit": map_data["unit"]
    }
    if occupancy is not None:
        result.update(
            parking_space_id=graph.nodes[best_parking]["region_id"],
            occupancy_status="free", occupancy_observed_at=occupancy["observed_at"],
        )
    return result


if __name__ == "__main__":
    parser = create_map_parser("조건별 주차칸과 최단 경로를 계산합니다.")
    parser.add_argument(
        "--parking-type", choices=PARKING_TYPES, default="normal",
        help="선택할 주차칸 유형 (기본값 normal)",
    )
    parser.add_argument("--occupancy", help="주차칸 ID 기반 점유 JSON 경로")
    parser.add_argument("--occupancy-ttl", type=float, default=DEFAULT_OCCUPANCY_TTL, help="점유 유효 시간(초)")
    args = parser.parse_args()
    config = get_map_config(args.map_id, output_root=args.output_dir)
    map_data, graph = load_parking_map(config.semantic_path, config=config)
    occupancy = load_occupancy(args.occupancy) if args.occupancy else None
    if occupancy is None:
        print("정적 지도 시뮬레이션: 실제 빈자리 여부는 확인하지 않습니다.")

    for preference in PARKING_PREFERENCES:
        result = select_parking_from_map(
            map_data, graph, preference, parking_type=args.parking_type,
            occupancy=occupancy, max_age_seconds=args.occupancy_ttl,
        )

        print()
        print("Preference:", result["preference"])
        print("Selected:", result["selected"])
        if occupancy is not None:
            print("Parking space:", result["parking_space_id"], result["occupancy_status"])
        print("Score:", result["score"])
        print("Route:", " -> ".join(result["route"]))
        print("Route distance:", result["route_distance"])
