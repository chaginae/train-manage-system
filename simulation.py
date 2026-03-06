"""
Ядро дискретно-событийной симуляции станции на базе SimPy с интеграцией Mesa.

Загружает граф путей и расписание (DataFrame), запускает генератор поездов по расписанию,
управляет ресурсами путей (SimPy Resource), обрабатывает нештатные ситуации
и собирает логи (нормативное/фактическое время, задержки).
"""

from __future__ import annotations

import simpy
import pandas as pd
import networkx as nx
from typing import Any, Optional
from mesa.model import Model

from infrastructure import (
    create_station_graph,
    get_path_ids,
    get_station_track_path_ids,
    get_entry_nodes,
    get_exit_nodes,
)
from agents import TrainAgent, DispatcherAgent
from emergencies import (
    EmergencyEvent,
    EmergencyType,
    schedule_random_emergencies,
    DEFAULT_SWITCH_TO_PATHS,
    generate_switch_failure,
)


# Скорость движения по станции (км/ч) для расчёта времени прохождения участка
DEFAULT_STATION_SPEED_KMH = 30.0


class StationModel(Model):
    """
    Модель станции для интеграции Mesa-агентов с SimPy.

    Хранит граф инфраструктуры, среду SimPy, множество закрытых путей
    и ресурсы по каждому path_id (SimPy Resource с capacity=1).
    use_assistant: при True диспетчер обходит закрытые пути; при False — маршрут может
    идти через закрытый путь, поезд ждёт открытия (path_reopen_events).
    """

    def __init__(
        self,
        graph: nx.DiGraph,
        env: simpy.Environment,
        use_assistant: bool = True,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.graph: nx.DiGraph = graph
        self.env: simpy.Environment = env
        self.use_assistant: bool = use_assistant
        self.closed_paths: set[str] = set()
        # События открытия пути: path_id -> Event (succeed при открытии)
        self.path_reopen_events: dict[str, simpy.Event] = {}
        self.path_resources: dict[str, simpy.Resource] = {}
        for pid in get_path_ids(graph):
            self.path_resources[pid] = simpy.Resource(env, capacity=1)
        self._dispatcher: Optional[DispatcherAgent] = None

    @property
    def dispatcher(self) -> Optional[DispatcherAgent]:
        return self._dispatcher

    def set_dispatcher(self, d: DispatcherAgent) -> None:
        self._dispatcher = d


def _travel_time_minutes(length_km: float, speed_kmh: float = DEFAULT_STATION_SPEED_KMH) -> float:
    """Время прохождения участка в минутах."""
    if speed_kmh <= 0:
        return 0.0
    return (length_km / speed_kmh) * 60.0


def _run_train_process(
    env: simpy.Environment,
    model: StationModel,
    train: TrainAgent,
    speed_kmh: float,
    train_delays: dict[str, float],
    logs: list[dict[str, Any]],
) -> simpy.events.Process:
    """
    Процесс движения одного поезда: по расписанию, запрос маршрута у диспетчера
    (с учётом use_assistant: с ассистентом — обход закрытых, без — маршрут через них, ожидание открытия),
    захват ресурсов участков, движение, освобождение ресурсов.

    Время по расписанию (schedule_time): планируемое прибытие на станцию из ГДП (поле time в расписании).
    Фактическое прибытие (actual_arrival_time): момент, когда поезд готов запрашивать маршрут —
    после ожидания schedule_time и любой задержки поезда (нештатная ситуация). Задержка поезда
    = actual_departure_time − schedule_time (относительно планового прибытия).
    """
    def _process() -> None:
        # Время по расписанию (ГДП) — планируемое прибытие на станцию (поле time в расписании)
        yield env.timeout(train.schedule_time)
        # Небольшая случайная задержка прибытия (0–4 мин) у каждого поезда — имитация реального разброса
        rng = getattr(model, "random", None)
        jitter = rng.uniform(0.0, 4.0) if rng is not None else 2.0
        yield env.timeout(jitter)
        # Задержка перед станцией (нештатная ситуация «задержка поезда»)
        extra_delay = train_delays.get(train.train_id, 0.0)
        if extra_delay > 0:
            yield env.timeout(extra_delay)
        # Фактическое прибытие = момент, когда поезд готов запрашивать маршрут
        train.actual_arrival_time = env.now

        dispatcher = model.dispatcher
        if not dispatcher:
            logs.append({"train_id": train.train_id, "event": "no_dispatcher", "time": env.now})
            return

        entry = train.entry_node or (get_entry_nodes(model.graph)[0] if get_entry_nodes(model.graph) else None)
        exit_node = train.exit_node or (get_exit_nodes(model.graph)[0] if get_exit_nodes(model.graph) else None)
        if not entry or not exit_node:
            logs.append({"train_id": train.train_id, "event": "no_route_nodes", "time": env.now})
            return

        # С ассистентом — обходим закрытые пути; без — маршрут по полному графу (поезд будет ждать открытия)
        ignore_closed = not model.use_assistant
        route = dispatcher.find_route(entry, exit_node, ignore_closed=ignore_closed)
        if not route:
            logs.append({"train_id": train.train_id, "event": "no_route", "time": env.now})
            return

        train.set_route(route)
        path_ids = train.get_route_edge_path_ids()
        if not path_ids:
            return

        # Без ассистента: если маршрут проходит через закрытый путь — добавляем штраф
        # «время на принятие решения диспетчером без системы» (заведомо худший результат)
        if not model.use_assistant and model.closed_paths.intersection(path_ids):
            yield env.timeout(15.0)

        acquire_list: list[tuple[simpy.Resource, simpy.events.Request]] = []
        for pid in path_ids:
            if pid not in model.path_resources:
                continue
            # Без ассистента: если путь закрыт — ждём события открытия
            if pid in model.closed_paths and pid in model.path_reopen_events:
                yield model.path_reopen_events[pid]
            res = model.path_resources[pid]
            req = res.request()
            acquire_list.append((res, req))

        for _res, req in acquire_list:
            yield req

        total_length = 0.0
        for i in range(len(route) - 1):
            u, v = route[i], route[i + 1]
            if model.graph.has_edge(u, v):
                total_length += model.graph.edges[u, v].get("length_km", 0.0)
        yield env.timeout(_travel_time_minutes(total_length, speed_kmh))

        departure_time = env.now
        train.actual_departure_time = departure_time

        for res, req in reversed(acquire_list):
            res.release(req)

        delay = train.get_delay(departure_time)
        logs.append({
            "train_id": train.train_id,
            "event": "departed",
            "schedule_time": train.schedule_time,
            "actual_arrival": train.actual_arrival_time,
            "actual_departure": departure_time,
            "delay_minutes": delay,
        })

    return env.process(_process())


def _run_emergency_process(
    env: simpy.Environment,
    model: StationModel,
    event: EmergencyEvent,
    logs: list[dict[str, Any]],
) -> simpy.events.Process:
    """Процесс нештатной ситуации: в trigger_time закрываем путь на duration_minutes; создаём Event для ожидания поездами."""
    def _process() -> None:
        t = event.trigger_time or 0.0
        yield env.timeout(t)
        if event.emergency_type == EmergencyType.PATH_CLOSURE and event.path_id:
            pid = event.path_id
            model.closed_paths.add(pid)
            model.path_reopen_events[pid] = env.event()
            logs.append({
                "event": "path_closed",
                "path_id": pid,
                "time": env.now,
                "duration_minutes": event.duration_minutes,
            })
            yield env.timeout(event.duration_minutes)
            # Один path_id может быть закрыт несколькими событиями — только наш процесс создал событие;
            # при повторном закрытии другой процесс перезаписывает path_reopen_events[pid], поэтому
            # проверяем наличие ключа, чтобы не получить KeyError при reopen.
            if pid in model.path_reopen_events:
                model.path_reopen_events[pid].succeed()
                del model.path_reopen_events[pid]
            model.closed_paths.discard(pid)
            logs.append({"event": "path_reopened", "path_id": pid, "time": env.now})

    return env.process(_process())


def run_simulation(
    schedule_df: pd.DataFrame,
    simulation_duration_minutes: float = 480.0,
    emergency_events: Optional[list[EmergencyEvent]] = None,
    speed_kmh: float = DEFAULT_STATION_SPEED_KMH,
    seed: Optional[int] = None,
    use_assistant: bool = True,
) -> tuple[list[dict[str, Any]], pd.DataFrame, StationModel]:
    """
    Запуск симуляции: граф, модель, поезда по расписанию, нештатные ситуации, логи.

    use_assistant: при True диспетчер пересчитывает маршруты в обход закрытых путей;
    при False выдаёт маршрут по полному графу, поезда ждут открытия закрытых участков.

    Returns:
        (логи, DataFrame с результатами по поездам, модель станции).
    """
    import random as rand_mod
    graph = create_station_graph()
    env = simpy.Environment()
    model = StationModel(graph=graph, env=env, use_assistant=use_assistant)

    dispatcher = DispatcherAgent(model)
    model.set_dispatcher(dispatcher)

    train_delays: dict[str, float] = {}
    if emergency_events:
        for ev in emergency_events:
            if ev.emergency_type == EmergencyType.TRAIN_DELAY and ev.train_id:
                train_delays[ev.train_id] = train_delays.get(ev.train_id, 0) + ev.duration_minutes

    logs: list[dict[str, Any]] = []

    events_to_run = emergency_events
    if events_to_run is None:
        path_ids = get_station_track_path_ids()
        switch_ids = list(DEFAULT_SWITCH_TO_PATHS.keys())
        train_ids = schedule_df.get("train_id", pd.Series(dtype=object)).dropna().astype(str).tolist()
        events_to_run = schedule_random_emergencies(
            path_ids=path_ids,
            switch_ids=switch_ids,
            simulation_duration_minutes=simulation_duration_minutes,
            num_path_closures=2,
            num_switch_failures=0,
            num_train_delays=1 if train_ids else 0,
            train_ids=train_ids if train_ids else None,
            rng=rand_mod.Random(seed) if seed is not None else None,
        )

    for ev in events_to_run:
        if ev.emergency_type == EmergencyType.SWITCH_FAILURE and ev.switch_id:
            for e in generate_switch_failure(ev.switch_id, ev.duration_minutes, ev.trigger_time):
                _run_emergency_process(env, model, e, logs)
        elif ev.emergency_type == EmergencyType.PATH_CLOSURE and ev.path_id:
            _run_emergency_process(env, model, ev, logs)

    entry_nodes = get_entry_nodes(graph)
    exit_nodes = get_exit_nodes(graph)
    default_entry = entry_nodes[0] if entry_nodes else "entry_north"
    default_exit = exit_nodes[0] if exit_nodes else "exit_south"

    for _, row in schedule_df.iterrows():
        time_min = float(row.get("time", 0))
        train_id = str(row.get("train_id", ""))
        entry = str(row.get("entry_node", default_entry))
        exit_node = str(row.get("exit_node", default_exit))
        length_km = float(row.get("length_km", 0.3))
        train_type = str(row.get("train_type", "passenger"))
        train = TrainAgent(
            model=model,
            route=[],
            length_km=length_km,
            train_type=train_type,
            schedule_time=time_min,
            train_id=train_id or None,
            entry_node=entry,
            exit_node=exit_node,
        )
        _run_train_process(env, model, train, speed_kmh, train_delays, logs)

    env.run(until=simulation_duration_minutes)

    results_rows: list[dict[str, Any]] = []
    for agent in model.agents:
        if isinstance(agent, TrainAgent):
            dep = agent.actual_departure_time
            delay = agent.get_delay(dep) if dep is not None else None
            results_rows.append({
                "train_id": agent.train_id,
                "schedule_time": agent.schedule_time,
                "actual_arrival": agent.actual_arrival_time,
                "actual_departure": agent.actual_departure_time,
                "delay_minutes": delay,
            })
    results_df = pd.DataFrame(results_rows) if results_rows else pd.DataFrame()

    return logs, results_df, model
