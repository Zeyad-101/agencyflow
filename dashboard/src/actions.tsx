import { useRef, useState } from "react"

async function post(path: string, body = {}, key = "") {
  const response = await fetch("/v1/" + path, {
    method: "POST", headers: { "Content-Type": "application/json", ...(key && {"Idempotency-Key": key}) },
    body: JSON.stringify(body),
  })
  if (response.status === 409) throw new Error("Record changed or busy. Refresh and review before continuing.")
  if (!response.ok) throw new Error("Action failed. Check Executions before retrying.")
  return response.json()
}

function approve(cid, draft) {
  const { version, recipient, campaign_id } = draft
  return post("clients/" + cid + "/drafts/" + draft.id + "/approve",
    { version, recipient, campaign_id, actor: "Dashboard operator" })
}

export function Evidence({ draft: d }) {
  return <div className="space-y-2 break-words">
    <strong>{d.recipient}</strong><p>Campaign {d.campaign_id} · Version {d.version}</p>
    <blockquote>{d.content}</blockquote><p className="text-stone-600">Evidence · {d.evidence}</p>
  </div>
}

export function Demo({ perform, pending }) {
  const [step, set] = useState("")
  const [data, save] = useState<any>({})
  const [offer, edit] = useState("")
  const replay = (step: string, mode = "walkthrough") => post("demo/replay", { mode, step, offer })
  function advance(action: string, next: string) {
    perform(async () => {
      if (action === "enroll") {
        try {
          await approve(data.client_id, data.draft)
        } catch (error) {
          save(await replay("import"))
          throw error
        }
      }
      const result = await replay(action)
      save(result)
      set(next)
      if (action === "start") edit(result.offer)
      return result.client_id
    })
  }
  return <section className="demo">
    <div className="flex flex-wrap items-center gap-2">
      <button disabled={pending || step === "complete"} onClick={() => advance("start", "correct")}>Walkthrough</button>
      <button disabled={pending || !!step && step !== "complete"} onClick={() => perform(async () => {
        save(await replay("prepare", "full"))
        set("complete")
      })}>Full replay</button>
      <button disabled={pending} className="ml-auto" onClick={() => {
        if (confirm("Clear all demo clients, simulator records and sample files?")) perform(async () => {
          await post("demo/reset")
          set("")
          save({})
        })
      }}>Reset demo</button>
    </div>
    {step === "correct" && <form onSubmit={e => { e.preventDefault(); advance("correct", "import") }}>
      <h2>{data.company}</h2><p>{data.correction}</p>
      <input aria-label="Corrected offer" required value={offer} onChange={e => edit(e.target.value)}/>
      <button disabled={pending}>Correct intake</button>
    </form>}
    {step === "import" && <form onSubmit={e => { e.preventDefault(); advance("import", "approve") }}>
      <h2>Workspace ready</h2><p>Import the same list twice to check for duplicates.</p>
      <select aria-label="Lead list"><option>Sample list · 2 rows</option></select>
      <button disabled={pending}>Import twice</button>
    </form>}
    {step === "approve" && <div>
      <p>Row {data.rejections[0].row} rejected · Missing {data.rejections[0].fields.join(", ")}.
        Second import added {data.repeat_added} leads.</p>
      <Evidence draft={data.draft}/>
      <button disabled={pending} onClick={() => advance("enroll", "reply")}>Approve and enroll</button>
    </div>}
    {step === "reply" && <div><p>Operator approval · 1 enrollment</p>
      <button disabled={pending} onClick={() => advance("finish", "report")}>Replay reply and opt-out</button></div>}
    {step === "report" && <div><h2>Interested reply · Re-enrollment blocked after unsubscribe</h2>
      <p>Weekly report · {data.report.observations.join(" ")}</p></div>}
    {step === "complete" && <p>Recorded synthetic decisions · {data.enrollments} enrolled · {data.pending} pending · {data.new_deliveries} new reports</p>}
  </section>
}

export function useActions(refresh) {
  const busy = useRef(false)
  const [pending, set] = useState(false)
  const [message, notify] = useState("")
  async function perform(action) {
    if (busy.current) return
    busy.current = true
    set(true)
    notify("")
    try {
      refresh(await action())
    } catch (e) {
      notify(e instanceof Error ? e.message : "Refresh to continue.")
      refresh()
    } finally {
      busy.current = false
      set(false)
    }
  }
  return { perform, pending, message,
    review: (cid, draft) => perform(async () => { await approve(cid, draft) }),
    retry: run => perform(async () => {
      await post("runs/" + run.id + "/retry?client_id=" + run.client_id, {}, "retry-" + run.id)
    }),
  }
}
