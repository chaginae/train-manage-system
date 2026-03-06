import { useState, useEffect } from 'react'
import { useApi } from './useApi'

const ENTRY_OPTIONS = ['entry_north', 'entry_south']
const EXIT_OPTIONS = ['exit_north', 'exit_south']
const DEFAULT_ROW = () => ({
  time: 0,
  train_id: '',
  entry_node: 'entry_north',
  exit_node: 'exit_south',
  length_km: 0.3,
  train_type: 'passenger',
})

export default function App() {
  const { fetchJson, fetchBlob, loading, error, API_BASE } = useApi()
  const [apiInfo, setApiInfo] = useState(null)
  const [schedule, setSchedule] = useState([])
  const [runResult, setRunResult] = useState(null)
  const [plotUrl, setPlotUrl] = useState(null)
  const [graphImageKey, setGraphImageKey] = useState(0)
  const [runParams, setRunParams] = useState({
    simulation_duration_minutes: 480,
    random_emergencies: true,
    seed: null,
  })

  useEffect(() => {
    fetch(`${API_BASE}/schedule`)
      .then(r => r.json())
      .then(d => setSchedule(Array.isArray(d.schedule) ? d.schedule.map(r => ({ ...DEFAULT_ROW(), ...r })) : []))
      .catch(() => setSchedule([{ ...DEFAULT_ROW(), time: 0, train_id: 'T001' }, { ...DEFAULT_ROW(), time: 20, train_id: 'T002' }]))
    fetch(API_BASE)
      .then(r => r.json())
      .then(setApiInfo)
      .catch(() => {})
  }, [])

  const loadSchedule = async () => {
    const data = await fetchJson(`${API_BASE}/schedule`)
    if (data?.schedule) setSchedule(data.schedule.map(r => ({ ...DEFAULT_ROW(), ...r })))
  }

  const addTrain = () => {
    const maxTime = schedule.length ? Math.max(...schedule.map(r => Number(r.time) || 0)) : 0
    setSchedule([...schedule, { ...DEFAULT_ROW(), time: maxTime + 15, train_id: `T${String(schedule.length + 1).padStart(3, '0')}` }])
  }

  const removeTrain = (index) => {
    setSchedule(schedule.filter((_, i) => i !== index))
  }

  const updateRow = (index, field, value) => {
    setSchedule(schedule.map((row, i) => (i === index ? { ...row, [field]: value } : row)))
  }

  const buildBody = () => ({
    schedule: schedule.map(r => ({
      time: Number(r.time) || 0,
      train_id: r.train_id || `train_${r.time}`,
      entry_node: r.entry_node || 'entry_north',
      exit_node: r.exit_node || 'exit_south',
      length_km: Number(r.length_km) || 0.3,
      train_type: r.train_type || 'passenger',
    })),
    simulation_duration_minutes: runParams.simulation_duration_minutes,
    seed: runParams.random_emergencies ? undefined : (runParams.seed ?? undefined),
  })

  const runSimulation = async () => {
    const body = { ...buildBody(), use_assistant: true }
    const data = await fetchJson(`${API_BASE}/run`, { method: 'POST', body: JSON.stringify(body) })
    if (data) {
      setRunResult(data)
      setPlotUrl(null)
    }
  }

  const refreshGraph = () => setGraphImageKey(k => k + 1)

  const showGraphs = async () => {
    const body = runResult
      ? { schedule: runResult.schedule, simulation_duration_minutes: runParams.simulation_duration_minutes, seed: runResult.seed ?? runParams.seed, use_assistant: true }
      : { ...buildBody(), use_assistant: true }
    const blob = await fetchBlob(`${API_BASE}/plot`, { method: 'POST', body: JSON.stringify(body) })
    if (blob) setPlotUrl(URL.createObjectURL(blob))
  }

  return (
    <>
      <h1>Система помощи диспетчеру железнодорожной станции</h1>

      <section>
        <h2>API</h2>
        {apiInfo && <pre>{JSON.stringify(apiInfo, null, 2)}</pre>}
        <p className="loading">Бэкенд: <code>python app.py</code> (порт 5000).</p>
      </section>

      <section>
        <h2>Расписание (ГДП)</h2>
        <p>Редактируйте таблицу и добавляйте поезда. Это расписание используется при запуске симуляции.</p>
        <button onClick={loadSchedule} disabled={loading}>Загрузить пример</button>
        <button onClick={addTrain} style={{ marginLeft: '0.5rem' }}>+ Добавить поезд</button>
        {error && <p className="err">{error}</p>}
        {schedule.length > 0 ? (
          <table style={{ marginTop: '1rem' }}>
            <thead>
              <tr>
                <th>Время (мин)</th>
                <th>Поезд</th>
                <th>Вход</th>
                <th>Выход</th>
                <th>Длина (км)</th>
                <th>Тип</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {schedule.map((row, i) => (
                <tr key={i}>
                  <td>
                    <input
                      type="number"
                      value={row.time}
                      onChange={e => updateRow(i, 'time', e.target.value)}
                      style={inputStyle}
                    />
                  </td>
                  <td>
                    <input
                      value={row.train_id}
                      onChange={e => updateRow(i, 'train_id', e.target.value)}
                      placeholder="T001"
                      style={{ ...inputStyle, minWidth: 70 }}
                    />
                  </td>
                  <td>
                    <select value={row.entry_node} onChange={e => updateRow(i, 'entry_node', e.target.value)} style={inputStyle}>
                      {ENTRY_OPTIONS.map(n => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </td>
                  <td>
                    <select value={row.exit_node} onChange={e => updateRow(i, 'exit_node', e.target.value)} style={inputStyle}>
                      {EXIT_OPTIONS.map(n => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </td>
                  <td>
                    <input
                      type="number"
                      step={0.05}
                      value={row.length_km}
                      onChange={e => updateRow(i, 'length_km', e.target.value)}
                      style={{ ...inputStyle, width: 60 }}
                    />
                  </td>
                  <td>
                    <select value={row.train_type} onChange={e => updateRow(i, 'train_type', e.target.value)} style={inputStyle}>
                      <option value="passenger">passenger</option>
                      <option value="freight">freight</option>
                    </select>
                  </td>
                  <td>
                    <button type="button" onClick={() => removeTrain(i)} className="danger" style={{ padding: '0.25rem 0.5rem', fontSize: '0.85rem' }}>✕</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="loading">Нет поездов. Нажмите «Добавить поезд» или «Загрузить пример».</p>
        )}
      </section>

      <section>
        <h2>Граф станции</h2>
        <p>Инфраструктура: узлы — входы, выходы, стрелки и окончания путей; рёбра — участки с path_id. По этому графу диспетчер строит маршруты.</p>
        <button onClick={refreshGraph}>Обновить граф</button>
        <img key={graphImageKey} src={`${API_BASE}/graph-image?t=${graphImageKey}`} alt="Граф станции" style={{ maxWidth: '100%', marginTop: '0.5rem', display: 'block' }} />
      </section>

      <section>
        <h2>Запуск симуляции</h2>
        <p className="loading" style={{ marginBottom: '0.75rem', fontSize: '0.9rem' }}>
          <strong>Время по расписанию</strong> — планируемое прибытие из ГДП (колонка «Время (мин)»). <strong>Фактическое прибытие</strong> — после случайного разброса (0–4 мин) и нештатных задержек. <strong>Задержка</strong> = фактическое отправление − время по расписанию.
        </p>
        <label style={{ display: 'block', marginBottom: '0.5rem' }}>
          Длительность (мин):{' '}
          <input
            type="number"
            value={runParams.simulation_duration_minutes}
            onChange={e => setRunParams(p => ({ ...p, simulation_duration_minutes: +e.target.value || 480 }))}
            style={inputStyle}
          />
        </label>
        <label style={{ display: 'block', marginBottom: '0.5rem' }}>
          <input
            type="checkbox"
            checked={runParams.random_emergencies}
            onChange={e => setRunParams(p => ({ ...p, random_emergencies: e.target.checked }))}
          />
          {' '}Случайные нештатные (разная задержка при каждом запуске)
        </label>
        {!runParams.random_emergencies && (
          <label style={{ display: 'block', marginBottom: '0.5rem' }}>
            Seed (для воспроизводимости):{' '}
            <input
              type="number"
              value={runParams.seed ?? ''}
              onChange={e => setRunParams(p => ({ ...p, seed: e.target.value === '' ? null : +e.target.value }))}
              placeholder="не задан"
              style={inputStyle}
            />
          </label>
        )}
        <div style={{ marginTop: '0.75rem' }}>
          <button onClick={runSimulation} disabled={loading}>Запустить симуляцию</button>
        </div>
        {error && <p className="err">{error}</p>}

        {runResult && (
          <>
            <h3 style={{ marginTop: '1rem' }}>Результаты</h3>
            <p>Суммарная задержка: <strong>{runResult.total_delay_minutes?.toFixed(1) ?? 0}</strong> мин.</p>
            <p className="loading" style={{ fontSize: '0.85rem' }}>По расписанию = планируемое прибытие из ГДП (мин от начала суток).</p>
            {runResult.results?.length > 0 && (
              <table>
                <thead>
                  <tr>
                    <th>Поезд</th>
                    <th>По расписанию (прибытие)</th>
                    <th>Факт прибытие</th>
                    <th>Факт отправление</th>
                    <th>Задержка (мин)</th>
                  </tr>
                </thead>
                <tbody>
                  {runResult.results.map((r, i) => (
                    <tr key={i}>
                      <td>{r.train_id}</td>
                      <td>{r.schedule_time}</td>
                      <td>{r.actual_arrival != null ? r.actual_arrival.toFixed(1) : '—'}</td>
                      <td>{r.actual_departure != null ? r.actual_departure.toFixed(1) : '—'}</td>
                      <td>{r.delay_minutes != null ? r.delay_minutes.toFixed(1) : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {runResult.recommendations?.length > 0 && (
              <div className="recommendations">
                <h4>Рекомендации</h4>
                <ul>
                  {runResult.recommendations.map((rec, i) => (
                    <li key={i}>{rec.message}</li>
                  ))}
                </ul>
              </div>
            )}
            {runResult.logs?.length > 0 && (
              <details style={{ marginTop: '0.75rem' }}>
                <summary>Логи ({runResult.logs.length})</summary>
                <pre style={{ maxHeight: 200 }}>{JSON.stringify(runResult.logs, null, 2)}</pre>
              </details>
            )}
          </>
        )}
      </section>

      <section>
        <h2>Графики</h2>
        <p>Строятся по результатам последнего одиночного запуска (с ассистентом или без).</p>
        <button onClick={showGraphs} disabled={loading}>Показать графики</button>
        {plotUrl && (
          <div style={{ marginTop: '1rem' }}>
            <img src={plotUrl} alt="Графики симуляции" />
          </div>
        )}
      </section>
    </>
  )
}

const inputStyle = {
  width: '100%',
  maxWidth: 120,
  padding: '0.35rem',
  background: '#1a1d23',
  border: '1px solid #3a3d44',
  borderRadius: 4,
  color: '#e4e6eb',
}
