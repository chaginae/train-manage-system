"""
Модуль инфраструктуры железнодорожной станции.

Создаёт графовое представление станции с использованием NetworkX.
Узлы — стрелки/сигналы, рёбра — блок-участки и станционные пути
с атрибутами (длина, электрификация, пропускная способность).
"""

from typing import Any, Optional
import networkx as nx


def create_station_graph() -> nx.DiGraph:
    """
    Создаёт граф инфраструктуры железнодорожной станции.

    Узлы представляют точки управления (стрелки, сигналы входа/выхода).
    Рёбра — участки пути между узлами с атрибутами.

    Returns:
        nx.DiGraph: Направленный граф станции с атрибутами на рёбрах и узлах.
    """
    G: nx.DiGraph = nx.DiGraph()

    # --- Узлы (стрелки/сигналы) ---
    nodes_data: list[tuple[str, dict[str, Any]]] = [
        ("entry_north", {"type": "signal", "name": "Вход Север"}),
        ("entry_south", {"type": "signal", "name": "Вход Юг"}),
        ("exit_north", {"type": "signal", "name": "Выход Север"}),
        ("exit_south", {"type": "signal", "name": "Выход Юг"}),
        ("switch_1", {"type": "switch", "name": "Стрелка 1"}),
        ("switch_2", {"type": "switch", "name": "Стрелка 2"}),
        ("switch_3", {"type": "switch", "name": "Стрелка 3"}),
        ("path_1_end", {"type": "platform", "name": "Путь 1"}),
        ("path_2_end", {"type": "platform", "name": "Путь 2"}),
        ("path_3_end", {"type": "platform", "name": "Путь 3"}),
    ]
    G.add_nodes_from(nodes_data)

    # --- Рёбра (блок-участки и станционные пути) ---
    edges_data: list[tuple[str, str, dict[str, Any]]] = [
        ("entry_north", "switch_1", {"length_km": 0.5, "electrified": True, "capacity": 10, "path_id": "approach_n"}),
        ("entry_north", "switch_2", {"length_km": 0.6, "electrified": True, "capacity": 10, "path_id": "approach_n2"}),
        ("entry_south", "switch_2", {"length_km": 0.5, "electrified": True, "capacity": 10, "path_id": "approach_s"}),
        ("entry_south", "switch_3", {"length_km": 0.55, "electrified": True, "capacity": 10, "path_id": "approach_s2"}),
        ("switch_1", "path_1_end", {"length_km": 0.3, "electrified": True, "capacity": 6, "path_id": "track_1"}),
        ("switch_2", "path_2_end", {"length_km": 0.35, "electrified": True, "capacity": 6, "path_id": "track_2"}),
        ("switch_3", "path_3_end", {"length_km": 0.32, "electrified": True, "capacity": 6, "path_id": "track_3"}),
        ("path_1_end", "switch_1", {"length_km": 0.3, "electrified": True, "capacity": 6, "path_id": "track_1_back"}),
        ("path_2_end", "switch_2", {"length_km": 0.35, "electrified": True, "capacity": 6, "path_id": "track_2_back"}),
        ("path_3_end", "switch_3", {"length_km": 0.32, "electrified": True, "capacity": 6, "path_id": "track_3_back"}),
        ("switch_1", "exit_north", {"length_km": 0.5, "electrified": True, "capacity": 10, "path_id": "exit_n"}),
        ("switch_2", "exit_north", {"length_km": 0.6, "electrified": True, "capacity": 10, "path_id": "exit_n2"}),
        ("switch_2", "exit_south", {"length_km": 0.5, "electrified": True, "capacity": 10, "path_id": "exit_s"}),
        ("switch_3", "exit_south", {"length_km": 0.55, "electrified": True, "capacity": 10, "path_id": "exit_s2"}),
    ]
    G.add_edges_from(edges_data)

    return G


def get_edge_attributes(G: nx.DiGraph, u: str, v: str) -> dict[str, Any]:
    """
    Возвращает атрибуты ребра между узлами u и v.

    Args:
        G: Граф станции.
        u: Начальный узел.
        v: Конечный узел.

    Returns:
        Словарь атрибутов ребра или пустой словарь, если ребра нет.
    """
    if not G.has_edge(u, v):
        return {}
    return dict(G.edges[u, v])


def get_path_ids(G: nx.DiGraph) -> list[str]:
    """
    Возвращает список уникальных идентификаторов путей (path_id) в графе.

    Args:
        G: Граф станции.

    Returns:
        Список строк path_id.
    """
    path_ids: set[str] = set()
    for _u, _v, data in G.edges(data=True):
        pid = data.get("path_id")
        if pid:
            path_ids.add(pid)
    return sorted(path_ids)


def get_station_track_path_ids() -> list[str]:
    """
    Возвращает path_id только станционных путей (приёмо-отправочных).

    Returns:
        Список path_id: track_1, track_2, track_3 и их обратных направлений.
    """
    return [
        "track_1", "track_1_back",
        "track_2", "track_2_back",
        "track_3", "track_3_back",
    ]


def get_entry_nodes(G: nx.DiGraph) -> list[str]:
    """Возвращает узлы-входы на станцию (сигналы входа)."""
    return [n for n in G.nodes() if "entry" in n]


def get_exit_nodes(G: nx.DiGraph) -> list[str]:
    """Возвращает узлы-выходы со станции."""
    return [n for n in G.nodes() if "exit" in n]
