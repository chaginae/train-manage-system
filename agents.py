"""
Модуль агентов системы помощи диспетчеру.

Реализация агентов на базе Mesa:
- TrainAgent: поезд с маршрутом, длиной, типом; запрашивает ресурсы пути у диспетчера.
- DispatcherAgent: контролирует доступность путей, выдаёт разрешения,
  ищет альтернативные маршруты при сбоях (через алгоритмы NetworkX).
"""

from typing import Any, Optional
from mesa.agent import Agent
import networkx as nx


# Тип модели — любой объект с полями graph, closed_paths и методами диспетчера
# (конкретный класс модели определён в simulation.py для избежания циклического импорта)
ModelType = Any


class TrainAgent(Agent):
    """
    Агент поезда.

    Имеет маршрут (последовательность узлов графа или path_id), длину состава,
    тип (пассажирский/грузовой). Запрашивает у DispatcherAgent разрешение на занятие
    участков пути и движется по маршруту при получении разрешения.
    """

    def __init__(
        self,
        model: ModelType,
        route: Optional[list[str]] = None,
        length_km: float = 0.3,
        train_type: str = "passenger",
        schedule_time: float = 0.0,
        train_id: Optional[str] = None,
        entry_node: Optional[str] = None,
        exit_node: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """
        Args:
            model: Ссылка на модель (контекст симуляции с графом и диспетчером).
            route: Маршрут — список узлов графа от входа до выхода. Может быть задан позже.
            length_km: Длина состава в км (влияет на время занятия пути).
            train_type: Тип поезда — 'passenger' или 'freight'.
            schedule_time: Нормативное время по расписанию (для расчёта задержек).
            train_id: Внешний идентификатор поезда (например из ГДП).
            entry_node: Узел входа на станцию.
            exit_node: Узел выхода со станции.
            **kwargs: Дополнительные аргументы для базового Agent.
        """
        super().__init__(model, **kwargs)
        self.route: list[str] = list(route) if route else []
        self.length_km: float = length_km
        self.train_type: str = train_type
        self.schedule_time: float = schedule_time
        self.train_id: str = train_id or f"train_{self.unique_id}"
        self.entry_node: Optional[str] = entry_node
        self.exit_node: Optional[str] = exit_node
        # Фактическое время прибытия/отправления (заполняется в симуляции)
        self.actual_arrival_time: Optional[float] = None
        self.actual_departure_time: Optional[float] = None
        # Текущий пересчитанный маршрут при сбоях
        self.current_route: list[str] = list(self.route)

    def get_delay(self, current_time: float) -> float:
        """
        Вычисляет задержку поезда относительно расписания.

        Args:
            current_time: Текущее время симуляции.

        Returns:
            Задержка в единицах времени (>= 0).
        """
        if self.schedule_time is None or self.schedule_time <= 0:
            return 0.0
        return max(0.0, current_time - self.schedule_time)

    def set_route(self, route: list[str]) -> None:
        """Устанавливает (в т.ч. пересчитанный) маршрут."""
        self.current_route = list(route)

    def get_route_edge_path_ids(self) -> list[str]:
        """
        Возвращает список path_id рёбер текущего маршрута по графу модели.

        Returns:
            Список path_id в порядке прохождения маршрута.
        """
        G = getattr(self.model, "graph", None)
        if G is None or not self.current_route:
            return []
        path_ids: list[str] = []
        for i in range(len(self.current_route) - 1):
            u, v = self.current_route[i], self.current_route[i + 1]
            if G.has_edge(u, v):
                data = G.edges[u, v]
                pid = data.get("path_id")
                if pid:
                    path_ids.append(pid)
        return path_ids

    def step(self) -> None:
        """
        Шаг агента в терминах Mesa.

        В нашей архитектуре движение поезда управляется процессами SimPy,
        поэтому здесь можно оставить пустую реализацию или обновление состояния.
        """
        pass


class DispatcherAgent(Agent):
    """
    Агент диспетчера.

    Контролирует доступность путей (через ресурсы SimPy в модели),
    выдаёт разрешения на занятие маршрута, при сбоях (закрытые пути)
    пересчитывает маршруты с помощью NetworkX (shortest_path с исключением
    закрытых рёбер) и перенаправляет поезда.
    """

    def __init__(self, model: ModelType, **kwargs: Any) -> None:
        """
        Args:
            model: Модель с графом (model.graph), закрытыми путями (model.closed_paths)
                   и ресурсами (model.path_resources).
            **kwargs: Аргументы для базового Agent.
        """
        super().__init__(model, **kwargs)

    def get_closed_paths(self) -> set[str]:
        """Возвращает множество path_id закрытых в данный момент участков."""
        return getattr(self.model, "closed_paths", set())

    def get_graph_without_closed_edges(self) -> nx.DiGraph:
        """
        Возвращает копию графа без рёбер, соответствующих закрытым path_id.

        Используется для расчёта альтернативного маршрута (shortest_path).
        """
        G: nx.DiGraph = getattr(self.model, "graph", None)
        if G is None:
            return nx.DiGraph()
        closed = self.get_closed_paths()
        H = G.copy()
        to_remove = [
            (u, v) for u, v, d in H.edges(data=True) if d.get("path_id") in closed
        ]
        H.remove_edges_from(to_remove)
        return H

    def find_route(
        self,
        source: str,
        target: str,
        weight: str = "length_km",
        ignore_closed: bool = False,
    ) -> Optional[list[str]]:
        """
        Ищет маршрут от source до target.

        При ignore_closed=False (режим «с ассистентом»): обходит закрытые участки.
        При ignore_closed=True (режим «без ассистента»): выдаёт кратчайший маршрут
        по полному графу, возможно через закрытые пути (поезд будет ждать их открытия).

        Args:
            source: Узел начала.
            target: Узел конца.
            weight: Атрибут ребра для веса (по умолчанию длина в км).
            ignore_closed: Если True, не исключать закрытые пути из графа.

        Returns:
            Список узлов маршрута или None, если путь не найден.
        """
        G = getattr(self.model, "graph", None)
        if G is None:
            return None
        if ignore_closed:
            H = G.copy()
        else:
            H = self.get_graph_without_closed_edges()
        if source not in H or target not in H:
            return None
        try:
            path = nx.shortest_path(H, source, target, weight=weight)
            return path
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return None

    def find_route_with_blocked(
        self,
        source: str,
        target: str,
        blocked_path_ids: Optional[set[str]] = None,
        weight: str = "length_km",
    ) -> Optional[list[str]]:
        """
        Ищет маршрут с учётом дополнительно переданного множества закрытых path_id.

        Удобно для проверки «можно ли вообще проехать», если закрыть ещё один путь.

        Args:
            source: Узел начала.
            target: Узел конца.
            blocked_path_ids: Дополнительные path_id считать закрытыми.
            weight: Атрибут веса рёбер.

        Returns:
            Список узлов маршрута или None.
        """
        closed = self.get_closed_paths().copy()
        if blocked_path_ids:
            closed |= blocked_path_ids
        G = getattr(self.model, "graph", None)
        if G is None:
            return None
        H = G.copy()
        to_remove = [
            (u, v) for u, v, d in H.edges(data=True) if d.get("path_id") in closed
        ]
        H.remove_edges_from(to_remove)
        if source not in H or target not in H:
            return None
        try:
            return nx.shortest_path(H, source, target, weight=weight)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return None

    def step(self) -> None:
        """
        Шаг диспетчера в терминах Mesa.

        Логика выдачи разрешений и перенаправления выполняется в процессах SimPy
        при обращении поездов к диспетчеру (через модель).
        """
        pass
