"""
Базовый Flask-сервер для запуска симуляции и получения результатов в JSON.

Эндпоинты: расписание, запуск симуляции, результаты (задержки, рекомендации),
визуализация графиков движения и задержек (Matplotlib).
"""

from __future__ import annotations

import io
import base64
from typing import Any, Optional

import pandas as pd
from flask import Flask, jsonify, request, send_file
from flask_cors import CORS

from simulation import run_simulation
from infrastructure import create_station_graph, get_path_ids
from emergencies import EmergencyEvent, EmergencyType, generate_path_closure

# Пример расписания (ГДП): время в минутах от начала суток, train_id, вход, выход
DEFAULT_SCHEDULE_DATA = [
    {"time": 0, "train_id": "T001", "entry_node": "entry_north", "exit_node": "exit_south", "length_km": 0.3, "train_type": "passenger"},
    {"time": 15, "train_id": "T002", "entry_node": "entry_south", "exit_node": "exit_north", "length_km": 0.35, "train_type": "passenger"},
    {"time": 45, "train_id": "T003", "entry_node": "entry_north", "exit_node": "exit_south", "length_km": 0.3, "train_type": "freight"},
    {"time": 90, "train_id": "T004", "entry_node": "entry_south", "exit_node": "exit_north", "length_km": 0.3, "train_type": "passenger"},
    {"time": 120, "train_id": "T005", "entry_node": "entry_north", "exit_node": "exit_south", "length_km": 0.35, "train_type": "passenger"},
]

app = Flask(__name__)
CORS(app)


def _schedule_from_request() -> pd.DataFrame:
    """Формирует DataFrame расписания из тела запроса или возвращает расписание по умолчанию."""
    data = request.get_json(silent=True)
    if data is None:
        return pd.DataFrame(DEFAULT_SCHEDULE_DATA)
    schedule = data.get("schedule")
    if not schedule:
        return pd.DataFrame(DEFAULT_SCHEDULE_DATA)
    return pd.DataFrame(schedule)


def _emergencies_from_request() -> Optional[list[EmergencyEvent]]:
    """Читает из тела запроса список нештатных ситуаций (опционально)."""
    data = request.get_json(silent=True) or {}
    raw = data.get("emergencies")
    if not raw:
        return None
    events: list[EmergencyEvent] = []
    for item in raw:
        t = item.get("type")
        if t == "path_closure":
            events.append(EmergencyEvent(
                emergency_type=EmergencyType.PATH_CLOSURE,
                path_id=item.get("path_id"),
                duration_minutes=float(item.get("duration_minutes", 60)),
                trigger_time=item.get("trigger_time"),
            ))
        elif t == "train_delay":
            events.append(EmergencyEvent(
                emergency_type=EmergencyType.TRAIN_DELAY,
                train_id=item.get("train_id"),
                duration_minutes=float(item.get("delay_minutes", 15)),
                trigger_time=item.get("trigger_time"),
            ))
    return events if events else None


@app.route("/")
def index() -> dict[str, str]:
    """Корневой маршрут: описание API."""
    return jsonify(_api_info())


def _api_info() -> dict[str, Any]:
    """Описание API для фронтенда и документации."""
    return {
        "name": "Интеллектуальная система помощи диспетчеру железнодорожной станции",
        "endpoints": {
            "GET /api/schedule": "Получить расписание по умолчанию (ГДП)",
            "GET /api/graph-image": "Граф инфраструктуры станции (узлы и пути) в виде PNG",
            "POST /api/run": "Запустить симуляцию (тело: schedule, duration_minutes, seed, emergencies, use_assistant)",
            "GET /api/run": "Запустить симуляцию с параметрами по умолчанию",
            "POST /api/plot": "Построить график задержек и вернуть изображение (тело как в /api/run)",
        },
    }


@app.route("/api", methods=["GET"])
def api_root() -> Any:
    """Описание API (для фронтенда при прокси по /api)."""
    return jsonify(_api_info())


@app.route("/api/schedule", methods=["GET"])
def api_schedule() -> Any:
    """Возвращает расписание по умолчанию в JSON."""
    return jsonify({"schedule": DEFAULT_SCHEDULE_DATA})


@app.route("/api/graph-image", methods=["GET"])
def api_graph_image() -> Any:
    """Возвращает граф инфраструктуры станции (узлы — стрелки/сигналы, рёбра — пути) в виде PNG."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import networkx as nx
    except ImportError:
        return jsonify({"error": "matplotlib or networkx not installed"}), 500
    G = create_station_graph()
    fig, ax = plt.subplots(figsize=(10, 7))
    pos = nx.spring_layout(G, k=1.5, seed=42)
    node_colors = []
    for n in G.nodes():
        if "entry" in n:
            node_colors.append("#6bcf7c")
        elif "exit" in n:
            node_colors.append("#e87474")
        elif "switch" in n:
            node_colors.append("#7ba3d4")
        else:
            node_colors.append("#c9a86c")
    nx.draw_networkx_nodes(G, pos, node_color=node_colors, node_size=800, ax=ax)
    nx.draw_networkx_edges(G, pos, ax=ax, edge_color="#555", arrows=True, arrowsize=15)
    nx.draw_networkx_labels(G, pos, font_size=8, ax=ax)
    edge_labels = {(u, v): d.get("path_id", "") for u, v, d in G.edges(data=True)}
    nx.draw_networkx_edge_labels(G, pos, edge_labels, font_size=6, ax=ax)
    ax.set_title("Граф станции: узлы — входы/выходы/стрелки/пути, рёбра — участки (path_id)")
    ax.axis("off")
    buf = io.BytesIO()
    plt.tight_layout()
    plt.savefig(buf, format="png", dpi=100)
    plt.close()
    buf.seek(0)
    return send_file(buf, mimetype="image/png", as_attachment=False)


@app.route("/api/run", methods=["GET", "POST"])
def api_run() -> Any:
    """
    Запускает симуляцию и возвращает логи, результаты (нормативное/фактическое время,
    задержки) и рекомендации в JSON.
    """
    if request.method == "GET":
        schedule_df = pd.DataFrame(DEFAULT_SCHEDULE_DATA)
        duration = 480.0
        seed = None
        emergencies = None
        use_assistant = True
    else:
        schedule_df = _schedule_from_request()
        data = request.get_json(silent=True) or {}
        duration = float(data.get("simulation_duration_minutes", 480))
        seed = data.get("seed")
        emergencies = _emergencies_from_request()
        use_assistant = data.get("use_assistant", True)

    logs, results_df, model = run_simulation(
        schedule_df=schedule_df,
        simulation_duration_minutes=duration,
        emergency_events=emergencies,
        seed=seed,
        use_assistant=use_assistant,
    )

    # Рекомендации: на основе логов (например, при no_route предложить альтернативу)
    recommendations: list[dict[str, Any]] = []
    for log in logs:
        if log.get("event") == "no_route":
            recommendations.append({
                "type": "alternative_route",
                "train_id": log.get("train_id"),
                "message": "Маршрут недоступен из-за закрытых участков. Рекомендуется пересчитать маршрут после открытия путей или направить поезд по резервному пути.",
            })
    total_delay = results_df["delay_minutes"].sum() if not results_df.empty and "delay_minutes" in results_df.columns else 0
    if total_delay > 0:
        recommendations.append({
            "type": "summary",
            "message": f"Суммарная задержка поездов: {total_delay:.1f} мин.",
        })

    return jsonify({
        "schedule": schedule_df.to_dict(orient="records"),
        "results": results_df.to_dict(orient="records") if not results_df.empty else [],
        "logs": logs,
        "recommendations": recommendations,
        "total_delay_minutes": float(total_delay) if not results_df.empty else 0.0,
        "use_assistant": use_assistant,
    })


@app.route("/api/run-compare", methods=["POST"])
def api_run_compare() -> Any:
    """
    Запускает симуляцию дважды с одинаковыми параметрами: с ассистентом и без.
    Возвращает оба результата для сравнения задержек.
    """
    schedule_df = _schedule_from_request()
    data = request.get_json(silent=True) or {}
    duration = float(data.get("simulation_duration_minutes", 480))
    seed = data.get("seed")
    emergencies = _emergencies_from_request()

    logs_a, results_df_a, _ = run_simulation(
        schedule_df=schedule_df,
        simulation_duration_minutes=duration,
        emergency_events=emergencies,
        seed=seed,
        use_assistant=True,
    )
    logs_b, results_df_b, _ = run_simulation(
        schedule_df=schedule_df,
        simulation_duration_minutes=duration,
        emergency_events=emergencies,
        seed=seed,
        use_assistant=False,
    )

    total_a = results_df_a["delay_minutes"].sum() if not results_df_a.empty and "delay_minutes" in results_df_a.columns else 0
    total_b = results_df_b["delay_minutes"].sum() if not results_df_b.empty and "delay_minutes" in results_df_b.columns else 0

    return jsonify({
        "schedule": schedule_df.to_dict(orient="records"),
        "with_assistant": {
            "results": results_df_a.to_dict(orient="records") if not results_df_a.empty else [],
            "total_delay_minutes": float(total_a),
            "logs_count": len(logs_a),
        },
        "without_assistant": {
            "results": results_df_b.to_dict(orient="records") if not results_df_b.empty else [],
            "total_delay_minutes": float(total_b),
            "logs_count": len(logs_b),
        },
        "difference_minutes": float(total_b - total_a),
    })


@app.route("/api/plot", methods=["POST"])
def api_plot() -> Any:
    """
    Строит график движения и задержек (Matplotlib) и возвращает PNG.
    Параметры симуляции — как в /api/run (тело запроса).
    """
    schedule_df = _schedule_from_request()
    data = request.get_json(silent=True) or {}
    duration = float(data.get("simulation_duration_minutes", 480))
    seed = data.get("seed")
    emergencies = _emergencies_from_request()
    use_assistant = data.get("use_assistant", True)

    _, results_df, _ = run_simulation(
        schedule_df=schedule_df,
        simulation_duration_minutes=duration,
        emergency_events=emergencies,
        seed=seed,
        use_assistant=use_assistant,
    )

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return jsonify({"error": "matplotlib not installed"}), 500

    fig, axes = plt.subplots(2, 1, figsize=(10, 6))
    fig.suptitle("Результаты симуляции станции")

    if not results_df.empty and "schedule_time" in results_df.columns:
        ax1 = axes[0]
        x_labels = results_df["train_id"].tolist() if "train_id" in results_df.columns else list(range(len(results_df)))
        x_pos = range(len(x_labels))
        ax1.bar(
            [p - 0.2 for p in x_pos],
            results_df["schedule_time"],
            width=0.35,
            label="По расписанию (прибытие)",
            alpha=0.7,
        )
        if "actual_arrival" in results_df.columns:
            ax1.bar(
                [p + 0.2 for p in x_pos],
                results_df["actual_arrival"],
                width=0.35,
                label="Фактическое прибытие",
                alpha=0.5,
            )
        ax1.set_xticks(x_pos)
        ax1.set_xticklabels(x_labels)
        ax1.set_ylabel("Время (мин)")
        ax1.set_title("Время прибытия: нормативное и фактическое")
        ax1.legend()

        ax2 = axes[1]
        if "delay_minutes" in results_df.columns:
            ax2.bar(
                x_pos,
                results_df["delay_minutes"],
                color="coral",
                label="Задержка (мин)",
            )
        ax2.set_xticks(x_pos)
        ax2.set_xticklabels(x_labels)
        ax2.set_ylabel("Задержка (мин)")
        ax2.set_xlabel("Поезд")
        ax2.set_title("Задержки поездов")
        ax2.legend()
    else:
        axes[0].text(0.5, 0.5, "Нет данных для построения графика", ha="center", va="center")
        axes[1].set_visible(False)

    buf = io.BytesIO()
    plt.tight_layout()
    plt.savefig(buf, format="png", dpi=100)
    plt.close()
    buf.seek(0)
    return send_file(buf, mimetype="image/png", as_attachment=False)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
