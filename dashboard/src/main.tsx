import { useEffect, useState } from "react"
import { createRoot } from "react-dom/client"
import { Activity, BriefcaseBusiness, CalendarDays, ChevronDown, ContactRound, FlaskConical,
  LayoutGrid, Radio, RefreshCw, Send } from "lucide-react"
import "@fontsource-variable/dm-sans/index.css"
import "./styles.css"
import { Badge } from "./components/badge"
import { get, useRecords } from "./api"
import { Demo, useActions } from "./actions"
import { View } from "./views"

const pages = { Overview: LayoutGrid, Clients: BriefcaseBusiness, Leads: ContactRound,
  Campaigns: Send, Executions: Activity }
const current = () => Object.hasOwn(pages, location.hash.slice(1)) ? location.hash.slice(1) : "Overview"
const weeks = ["02", "09", "16", "23"]
type Directory = { mode: string; clients: { id: string; name: string }[] }

function App() {
  const [page, navigate] = useState(current)
  const [selected, select] = useState("")
  const [week, change] = useState("")
  const [version, update] = useState(0)
  const refresh = () => update(n => n + 1)
  const { data, error } = useRecords<Directory>(String(version), signal => get("", signal))
  const actions = useActions((id?: string) => {
    if (id) select(id)
    refresh()
  })
  const client = data?.clients.find(c => c.id === selected) ?? data?.clients[0]
  const query = week ? "?from=" + week + "&to=2026-11-" + String(Number(week.slice(-2)) + 6).padStart(2, "0") : ""
  useEffect(() => {
    const route = () => navigate(current())
    window.addEventListener("hashchange", route)
    return () => window.removeEventListener("hashchange", route)
  }, [])
  return <>
    <header>
      <div className="wrap bar">
        <a className="brand" href="#Overview">
          <svg viewBox="0 0 36 36" width="34" aria-hidden="true">
            <rect width="36" height="36" fill="#087b61" rx="10"/>
            <path d="M6 27 16 9h5L11 27Zm9 0 8-14 3 5-5 9Zm9 0 4-7 4 7Z" fill="#fff"/>
          </svg>AgencyFlow
        </a>
        <nav>{Object.entries(pages).map(([name, Icon]) =>
          <a key={name} href={"#" + name} aria-current={name === page ? "page" : undefined}>
            <Icon/>{name}</a>)}</nav>
        {data && (data.mode === "demo"
          ? <Badge variant="warning"><FlaskConical/>Simulation</Badge>
          : <Badge><Radio/>Connected</Badge>)}
      </div>
    </header>
    <div className="wrap">
      <div className="toolbar">
        <h1>{page}</h1>
        {client && <div className="filters">
          <label><BriefcaseBusiness/><select aria-label="Select client" value={client.id}
            onChange={e => select(e.target.value)}>
            {data.clients.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select><ChevronDown/></label>
          <label><CalendarDays/><select aria-label="Date range" value={week}
            onChange={e => change(e.target.value)}>
            <option value="">All dates</option>
            {weeks.map(d => <option key={d} value={"2026-11-" + d}>{Number(d)}–{Number(d)+6} Nov 2026</option>)}
          </select><ChevronDown/></label>
          <button aria-label="Refresh" title="Refresh" onClick={refresh}><RefreshCw/></button>
        </div>}
      </div>
      <main>
        <div hidden={data?.mode !== "demo" || page !== "Overview"}>
          {data?.mode === "demo" || (!data && version > 0) ? <Demo {...actions}/> : null}
        </div>
        {actions.pending && <p role="status">Running workflow…</p>}
        {actions.message && <p role="alert">{actions.message}</p>}
        {error ? <button onClick={refresh}>Client list unavailable. Try again</button>
          : !data ? <p role="status">Loading clients…</p>
          : !client ? <section className="empty">No clients yet. <button onClick={refresh}>Refresh</button></section>
          : <View actions={actions} key={client.id + page + query + version} {...{ client, page, query, refresh }}/>}
      </main>
    </div>
  </>
}

createRoot(document.getElementById("root")!).render(<App/>)
