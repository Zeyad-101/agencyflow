import { useState, type ReactNode } from "react"
import { ArrowRight, CheckCircle2, Circle, MailCheck, MailOpen, MessagesSquare, Send } from "lucide-react"
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { get, useRecords } from "./api"
import { Evidence } from "./actions"
import { Badge } from "./components/badge"

const date = (s: string, time = false) => new Date(s).toLocaleString("en-GB", {
  timeZone: "Asia/Dubai", month: "short", day: "numeric",
  ...(time && { year: "numeric", hour: "2-digit", minute: "2-digit" }),
})
const rate = (n: number | null) => n == null ? "—" : n.toFixed(2) + "%"
const palette = ["#078267", "#6761c7", "#eea051"]
const empty = <p className="empty">No activity for this range.</p>

function Table({ headers, rows }: { headers: string[], rows: ReactNode[][] }) {
  const [page, set] = useState(0)
  if (!rows.length) return empty
  return <>
    <table>
      <thead><tr>{headers.map(h => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>{rows.slice(page, page + 15).map((cells, i) => <tr key={i}>
        {cells.map((cell, n) => <td data-label={headers[n]} key={n}>{cell}</td>)}
      </tr>)}</tbody>
    </table>
    {rows.length > 15 && <div className="flex items-center justify-end gap-3 p-4">
      {page+1}–{Math.min(rows.length, page+15)} of {rows.length}
      <button disabled={!page} onClick={() => set(page-15)}>Previous</button>
      <button disabled={page+15>=rows.length} onClick={() => set(page+15)}>Next</button>
    </div>}
  </>
}

function Runs({ rows, recent = false, actions = null }) {
  return <section>
    <div className="section-title"><h2>{recent ? "Recent executions" : "Workflow history"}</h2>
      {recent && <a href="#Executions">View all <ArrowRight/></a>}</div>
    <Table headers={["Workflow", "Status", "Started · Dubai", "Attempt", "Details"]}
      rows={rows.map(r => [
        <span className="capitalize">{r.workflow.replace(/[._-]/g, " ")}</span>,
        <Badge className="capitalize" variant={r.outcome === "success" ? "default" :
          r.outcome === "running" ? "secondary" : "warning"}>{r.outcome}</Badge>,
        date(r.started_at, true), r.attempt, <>{r.failure_reason || "—"}
          {actions && r.outcome === "review" && r.failure_reason &&
            !rows.some(other => other.operation_id === r.operation_id && other.attempt > r.attempt) &&
            <button disabled={actions.pending} onClick={() => actions.retry(r)}>Retry</button>}</>,
      ])}/>
  </section>
}

function Trend({ weekly }) {
  const lines = [["sent", "Contacted"], ["opened", "Opened"], ["replies", "Replies"]]
  return <section>
    <div className="section-title"><h2>Weekly outreach</h2></div>
    <div className="legend">{lines.map(([k, label], i) =>
      <span key={k}><i style={{ background: palette[i] }}/>{label}</span>)}</div>
    {!weekly.length ? empty :
      <div className="chart">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={weekly} margin={{ top: 8, right: 24, bottom: 2, left: 0 }}>
            <defs>{palette.map((c, i) => <linearGradient key={i} id={"fade"+i} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={c} stopOpacity=".15"/>
              <stop offset="100%" stopColor={c} stopOpacity="0"/>
            </linearGradient>)}</defs>
            <CartesianGrid vertical={false} stroke="#e3e8e6" strokeDasharray="4 4"/>
            <XAxis dataKey="week" tickFormatter={v => date(v)} axisLine={false} tickLine={false}
              padding={{ left: 18, right: 12 }} tickMargin={10}/>
            <YAxis width={38} allowDecimals={false} tickLine={false} axisLine={false}/>
            <Tooltip labelFormatter={v => "Week of "+date(String(v))}/>
            {lines.map(([k, label], i) => <Area key={k} dataKey={k} name={label} type="monotone"
              strokeWidth={2.5} stroke={palette[i]} fill={"url(#fade"+i+")"}
              dot={{ fill: "white", r: 4 }} isAnimationActive={false}/>)}
          </AreaChart>
        </ResponsiveContainer>
      </div>}
  </section>
}

function Replies({ totals: t }) {
  const parts = [t.interested, t.automated, t.replies - t.interested - t.automated]
  const arc = n => 100 * n / t.replies + "%"
  return <section>
    <div className="section-title"><h2>Reply breakdown</h2><a href="#Campaigns">Campaigns <ArrowRight/></a></div>
    {!t.replies ? empty : <>
      <div className="donut" style={{ background: `conic-gradient(${palette[0]} ${arc(parts[0])},
        ${palette[1]} 0 ${arc(parts[0]+parts[1])}, #dce4e3 0)` }}>
        <div><strong>{t.replies}</strong>Replies</div>
      </div>
      <div className="breakdown">{["Interested", "Automated", "Other replies"].map((name, i) =>
        <div key={name}><i style={{ background: i === 2 ? "#dce4e3" : palette[i] }}/>{name}
          <b>{parts[i]}</b><small>{Math.round(100 * parts[i] / t.replies)}%</small>
        </div>)}</div>
    </>}
  </section>
}

function Overview({ data }) {
  const t = data.totals
  const metrics = [
    { label: "Contacted", value: t.sent, Icon: Send, caption: "Unique sends" },
    { label: "Delivered", value: t.delivered, Icon: MailCheck, caption: t.bounced + " bounced" },
    { label: "Unique opens", value: t.opened, Icon: MailOpen, caption: rate(t.open_rate) + " open rate" },
    { label: "Replies", value: t.replies, Icon: MessagesSquare, caption: rate(t.reply_rate) + " reply rate" },
  ]
  return <>
    <section className="metrics">
      {metrics.map(({ label, value, Icon, caption }) => <div key={label}>
        <span><Icon/>{label}</span><strong aria-label={label}>{value}</strong><small>{caption}</small>
      </div>)}
    </section>
    <div className="panels"><Trend weekly={data.weekly}/><Replies totals={t}/></div>
    <Runs rows={data.recent} recent/>
  </>
}

function Onboarding({ data, client }) {
  const { steps, offer, domain, icp } = data.onboarding
  return <div className="panels">
    <section className="p-6"><h2>{client.name}</h2>
      <dl>{Object.entries({ Domain: domain, Offer: offer, "Ideal client": icp }).map(([k, v]) =>
        <div key={k}><dt>{k}</dt><dd>{v || "Unavailable"}</dd></div>)}</dl>
    </section>
    <section className="p-6"><h2>Onboarding · {steps.length}/5</h2>
      {["folder", "sheet", "campaign", "tracker", "welcome"].map((s, i) =>
        <div className="flex gap-2 mt-4 items-center" key={s}>
          {steps.includes(s) ? <CheckCircle2 className="text-emerald-700" aria-label="Complete"/> :
            <Circle className="text-stone-400" aria-label="Pending"/>}
          {["Client folder", "Lead sheet", "Campaign", "Tracker entry", "Welcome checklist"][i]}
        </div>)}
    </section>
  </div>
}

function Leads({ data, actions, client }) {
  const [leads, drafts] = data
  const pending = new Map(drafts.filter(d => d.requires_approval).map(d => [d.lead_id, d]))
  return <section>
    <div className="section-title"><h2>Prospects · {leads.length}</h2></div>
    <p className="px-6 pb-5 text-stone-600">Includes unsent leads in every date range.</p>
    <Table headers={["Contact", "Company", "Score", "Review", "Reason"]} rows={leads.map(l => [
      <>{l.name}<small className="block">{l.email}</small></>, l.company || "—", l.score ?? "—",
      l.review ? "Needs review" : pending.has(l.id) ? <details><summary>Pending approval</summary>
        <Evidence draft={pending.get(l.id)}/>
        <button disabled={actions.pending} onClick={() => actions.review(client.id, pending.get(l.id))}>Approve</button>
      </details> :
        l.fit == null ? "Unscored" : l.fit ? "Qualified" : "No match", l.reason || "—",
    ])}/>
  </section>
}

function Campaigns({ data }) {
  return <section>
    <div className="section-title"><h2>Campaign responses</h2></div>
    <Table headers={["Campaign", "Status", "Contacted", "Replies", "Reply rate", "Interested", "Automated"]}
      rows={data.map(c => [c.provider_id || c.id, c.paused ? "Paused" : "Active",
        c.sent, c.replies, rate(c.reply_rate), c.interested, c.automated])}/>
  </section>
}

export function View({ client, page, query, refresh, actions }) {
  const path = "/" + client.id + "/"
  const endpoint = { Leads: "leads", Campaigns: "campaigns", Executions: "runs" }[page] || "overview"
  const { data, error } = useRecords(path + endpoint + query, signal => {
    const records = get(path + endpoint + query, signal)
    return page === "Leads" ? Promise.all([records, get(path + "drafts", signal)]) : records
  })
  if (error) return <button onClick={refresh}>Records unavailable. Try again</button>
  if (!data) return <p role="status">Loading records…</p>
  return <>
    {page === "Overview" && <Overview data={data}/>}
    {page === "Clients" && <Onboarding data={data} client={client}/>}
    {page === "Leads" && <Leads data={data} actions={actions} client={client}/>}
    {page === "Campaigns" && <Campaigns data={data}/>}
    {page === "Executions" && <Runs rows={data} actions={actions}/>}
    <footer>Dubai time · Dates filter initial sends and execution starts. Onboarding shows current status.</footer>
  </>
}
