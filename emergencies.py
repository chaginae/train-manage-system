"""
Модуль генерации нештатных ситуаций на станции.

Реализует события: отказ стрелки, закрытие пути на заданное время,
задержка поезда. Используется симуляцией для внедрения сбоев в процесс.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional
import random


class EmergencyType(str, Enum):
    """Тип нештатной ситуации."""

    PATH_CLOSURE = "path_closure"  # Закрытие пути на N минут
    SWITCH_FAILURE = "switch_failure"  # Отказ стрелки (закрытие связанных путей)
    TRAIN_DELAY = "train_delay"  # Задержка поезда на N минут


@dataclass
class EmergencyEvent:
    """
    Описание одной нештатной ситуации.

    Attributes:
        emergency_type: Тип события (закрытие пути, отказ стрелки, задержка поезда).
        path_id: Идентификатор пути (для path_closure) или None.
        duration_minutes: Длительность в минутах (закрытие пути / задержка).
        train_id: Идентификатор поезда (для train_delay) или None.
        switch_id: Идентификатор стрелки (для switch_failure); закрываются пути через эту стрелку.
        trigger_time: Время срабатывания (минуты от начала симуляции); None = случайное.
    """

    emergency_type: EmergencyType
    path_id: Optional[str] = None
    duration_minutes: float = 60.0
    train_id: Optional[str] = None
    switch_id: Optional[str] = None
    trigger_time: Optional[float] = None


# Маппинг: стрелка -> path_id рёбер, которые проходят через эту стрелку
DEFAULT_SWITCH_TO_PATHS: dict[str, list[str]] = {
    "switch_1": ["track_1", "track_1_back", "approach_n", "exit_n"],
    "switch_2": ["track_2", "track_2_back", "approach_n2", "approach_s", "exit_n2", "exit_s"],
    "switch_3": ["track_3", "track_3_back", "approach_s2", "exit_s2"],
}


def generate_path_closure(
    path_id: str,
    duration_minutes: float = 60.0,
    trigger_time: Optional[float] = None,
) -> EmergencyEvent:
    """
    Генерирует событие «закрытие пути на N минут».

    Args:
        path_id: Идентификатор участка (path_id в графе).
        duration_minutes: На сколько минут закрывается путь.
        trigger_time: Время срабатывания (мин); если None — не задано.

    Returns:
        EmergencyEvent с типом PATH_CLOSURE.
    """
    return EmergencyEvent(
        emergency_type=EmergencyType.PATH_CLOSURE,
        path_id=path_id,
        duration_minutes=duration_minutes,
        trigger_time=trigger_time,
    )


def generate_switch_failure(
    switch_id: str,
    duration_minutes: float = 45.0,
    trigger_time: Optional[float] = None,
    switch_to_paths: Optional[dict[str, list[str]]] = None,
) -> list[EmergencyEvent]:
    """
    Генерирует отказ стрелки: закрываются все пути, проходящие через эту стрелку.

    Args:
        switch_id: Идентификатор узла-стрелки в графе.
        duration_minutes: Длительность закрытия в минутах.
        trigger_time: Время срабатывания; None — не задано.
        switch_to_paths: Словарь стрелка -> list path_id. По умолчанию DEFAULT_SWITCH_TO_PATHS.

    Returns:
        Список EmergencyEvent (PATH_CLOSURE) для каждого затронутого path_id.
    """
    mapping = switch_to_paths or DEFAULT_SWITCH_TO_PATHS
    path_ids = mapping.get(switch_id, [])
    return [
        EmergencyEvent(
            emergency_type=EmergencyType.PATH_CLOSURE,
            path_id=pid,
            duration_minutes=duration_minutes,
            trigger_time=trigger_time,
        )
        for pid in path_ids
    ]


def generate_train_delay(
    train_id: str,
    delay_minutes: float = 15.0,
    trigger_time: Optional[float] = None,
) -> EmergencyEvent:
    """
    Генерирует задержку конкретного поезда на N минут.

    Args:
        train_id: Идентификатор поезда.
        delay_minutes: Длительность задержки в минутах.
        trigger_time: Время срабатывания; None — не задано.

    Returns:
        EmergencyEvent с типом TRAIN_DELAY.
    """
    return EmergencyEvent(
        emergency_type=EmergencyType.TRAIN_DELAY,
        train_id=train_id,
        duration_minutes=delay_minutes,
        trigger_time=trigger_time,
    )


def schedule_random_emergencies(
    path_ids: list[str],
    switch_ids: list[str],
    simulation_duration_minutes: float,
    num_path_closures: int = 1,
    num_switch_failures: int = 0,
    num_train_delays: int = 0,
    train_ids: Optional[list[str]] = None,
    rng: Optional[random.Random] = None,
) -> list[EmergencyEvent]:
    """
    Планирует случайные нештатные ситуации в интервале [0, simulation_duration_minutes].

    Args:
        path_ids: Список path_id для возможного закрытия.
        switch_ids: Список узлов-стрелок для отказа.
        simulation_duration_minutes: Длительность симуляции в минутах.
        num_path_closures: Сколько событий «закрытие пути» сгенерировать.
        num_switch_failures: Сколько отказов стрелок.
        num_train_delays: Сколько задержек поездов.
        train_ids: Список train_id для задержек (если пусто, не генерируются train_delay).
        rng: Генератор случайных чисел для воспроизводимости.

    Returns:
        Список запланированных EmergencyEvent с заполненным trigger_time.
    """
    rng = rng or random.Random()
    events: list[EmergencyEvent] = []

    for _ in range(num_path_closures):
        if path_ids:
            path_id = rng.choice(path_ids)
            t = rng.uniform(5.0, max(10.0, simulation_duration_minutes * 0.3))
            ev = generate_path_closure(path_id, duration_minutes=60.0, trigger_time=t)
            events.append(ev)

    for _ in range(num_switch_failures):
        if switch_ids:
            switch_id = rng.choice(switch_ids)
            t = rng.uniform(10.0, max(15.0, simulation_duration_minutes * 0.4))
            evs = generate_switch_failure(switch_id, duration_minutes=45.0, trigger_time=t)
            events.extend(evs)

    train_ids = train_ids or []
    for _ in range(num_train_delays):
        if train_ids:
            tid = rng.choice(train_ids)
            t = rng.uniform(0.0, max(5.0, simulation_duration_minutes * 0.2))
            ev = generate_train_delay(tid, delay_minutes=15.0, trigger_time=t)
            events.append(ev)

    return events
