"""Скрипт для быстрой проверки симуляции без Flask."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from infrastructure import create_station_graph, get_path_ids
from agents import TrainAgent, DispatcherAgent
from emergencies import generate_path_closure
import pandas as pd
from simulation import run_simulation

def main():
    G = create_station_graph()
    print("Граф: узлов =", G.number_of_nodes(), ", рёбер =", G.number_of_edges())
    print("Path IDs:", get_path_ids(G))

    schedule = pd.DataFrame([
        {"time": 0, "train_id": "T001", "entry_node": "entry_north", "exit_node": "exit_south"},
        {"time": 20, "train_id": "T002", "entry_node": "entry_south", "exit_node": "exit_north"},
    ])
    # Без нештатных ситуаций
    logs, results_df, model = run_simulation(schedule_df=schedule, simulation_duration_minutes=120)
    print("Логов:", len(logs))
    print("Результаты:")
    print(results_df)
    print("OK")

if __name__ == "__main__":
    main()
