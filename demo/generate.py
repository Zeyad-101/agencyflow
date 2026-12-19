"""Rebuild the fictional replay fixtures with python -m demo.generate."""
import json
from datetime import UTC, datetime, timedelta
from itertools import islice, zip_longest
from pathlib import Path
from random import Random
from uuid import NAMESPACE_URL, uuid5

START = datetime(2026, 11, 2, 5, tzinfo=UTC)
PROFILES = [
    ("Saffron Kite Studio", "hospitality", "Marketing Lead", "UAE", "Oman", "Hotel launch campaigns"),
    ("Lumen Orchard Creative", "software", "Founder", "UK", "Ireland", "Product explainer films"),
    ("Tideglass Works", "retail", "Brand Manager", "Saudi Arabia", "Bahrain", "Storefront design"),
]
# Contacts, replies, interested, bounces by client and week.
SCHEDULE = [
    [(30,3,1,1), (38,5,1,0), (42,5,1,1), (40,5,1,1)],
    [(25,3,0,0), (32,4,1,1), (38,5,1,1), (35,5,1,0)],
    [(20,2,0,1), (25,4,1,0), (30,5,1,1), (25,4,1,1)],
]
INTERESTED = "I'm interested. Can we schedule a call?"
OTHER = (
    ["Not now. Please check back next quarter."] * 12
    + ["Thanks, we're not interested."] * 14
    + ["I'm out of office until 2026-12-01."] * 8
    + ["Please unsubscribe me."] * 4
    + ["Please speak to my colleague Mira instead."] * 2
)


def uid(key):
    return str(uuid5(NAMESPACE_URL, f"https://agencyflow.example/{key}"))


def generate(seed: int) -> dict:
    rng = Random(seed)
    data = dict(clients=[], rows=[], approvals=[], activities=[], replies=[], sites={}, dns={})
    contacts = []
    names = [f"{a} {b}" for a in "Mira Jude Lina Noor Eli Kai Rima Sana Ravi Hana Omar".split()
             for b in "Arden Valen Kesri Soren Hale Zeri Morin Bell Daran Wei".split()]
    for index, profile in enumerate(PROFILES):
        company, industry, role, country, nearby, offer = profile
        domain = company.lower().replace(" ", "") + ".example"
        client_id = uid(domain)
        client = dict(id=client_id, campaign_id=uid(domain+"/campaign"), company=company,
                      domain=domain, contact_email="team@"+domain, offer=offer,
                      icp=f"{role} in {industry}", industry=industry, target_role=role,
                      target_countries=[country])
        data["clients"].append(client)
        data["sites"][domain] = f"{company} offers {offer.lower()}."
        data["dns"][domain] = {"mx": ["mail."+domain]}
        sent = sum(slot[0] for slot in SCHEDULE[index])
        pending, misses, duplicates, invalid = [(12,24,9,5), (9,20,7,4), (9,14,4,3)][index]
        rows = []
        for n in range(sent + pending + misses):
            brand = ["Cedar", "Juniper", "Marble"][index] + f" Grove {n+1:03}"
            site = brand.lower().replace(" ", "") + ".example"
            name = rng.choice(names)
            data["sites"][site] = f"{brand} runs a {industry} business in {country}."
            data["dns"][site] = {"mx": ["mail."+site]}
            mismatch = n >= sent + pending
            rows.append(dict(client_id=client_id, source="seed", source_row_id=uid(site),
                             name=name, email=name.lower().replace(" ", ".")+"@"+site,
                             company=brand, domain=site,
                             role="Accountant" if mismatch and n % 2 else role,
                             country=nearby if mismatch and not n % 2 else country))
        contacts.append(iter(rows[:sent]))
        for n in range(duplicates):
            rows.append(dict(rows[n], source_row_id=uid(f"{domain}/dup/{n}"),
                             email=" "+rows[n]["email"].upper()+" "))
        for n in range(invalid):
            rows.append(dict(rows[n], source_row_id=uid(f"{domain}/bad/{n}"),
                             **{"email" if n % 2 else "company": ""}))
        data["rows"].extend(rows)

    def emit(contact, kind, minutes, **extra):
        target, when = contact
        event = dict(target, kind=kind, occurred_at=(when+timedelta(minutes=minutes)).isoformat(),
                     provider_event_id=uid(target["recipient"]+"/"+kind), **extra)
        data["replies" if kind == "reply" else "activities"].append(event)

    responses = OTHER.copy()
    rng.shuffle(responses)
    for week, opens in enumerate([29, 41, 46, 42]):
        delivered = []
        for client, slots, pool in zip(data["clients"], SCHEDULE, contacts):
            count, replies, interested, bounced = slots[week]
            cohort = []
            for n in range(count):
                row = next(pool)
                target = dict(client_id=client["id"], campaign_id=client["campaign_id"],
                              recipient=row["email"])
                when = START + timedelta(weeks=week, days=n % 5, minutes=n*3)
                data["approvals"].append(dict(target, version=1, actor="Demo reviewer",
                                              source="synthetic", approved_at=(when-timedelta(minutes=5)).isoformat()))
                contact = target, when
                emit(contact, "sent", 0)
                if n >= count-bounced:
                    emit(contact, "bounced", 1)
                    continue
                cohort.append(contact)
                if n < replies:
                    emit(contact, "reply", 60, text=INTERESTED if n < interested else responses.pop())
            delivered.append(cohort)
        round_robin = (c for group in zip_longest(*delivered) for c in group if c)
        for contact in islice(round_robin, opens):
            emit(contact, "opened", 15)
    for key in ("activities", "replies"):
        data[key].sort(key=lambda e: e["occurred_at"])
    return data


def recorded_drafts(data, sites):
    decisions = {a["recipient"]: a for a in data["approvals"]}
    records = []
    for client in data["clients"]:
        for row in data["rows"]:
            if (row["client_id"] != client["id"] or not row["company"] or not row["email"]
                    or row["email"] != row["email"].strip() or row["role"] != client["target_role"]
                    or row["country"] not in client["target_countries"]):
                continue
            records.append(dict(lead_id=row["source_row_id"], client_id=client["id"],
                                campaign_id=client["campaign_id"], recipient=row["email"],
                                profile={k: row[k] for k in ("name", "company", "domain", "country", "role")},
                                content="I noticed that " + sites[row["domain"]],
                                decision=decisions.get(row["email"])))
    return records


if __name__ == "__main__":
    fixtures = Path(__file__).parent / "fixtures"
    fixtures.mkdir(exist_ok=True)
    payload = generate(4217)
    files = {key: payload.pop(key) for key in ("sites", "dns")}
    files["approvals"] = recorded_drafts(payload, files["sites"])
    files["baseline"] = payload
    for name, body in files.items():
        (fixtures / f"{name}.json").write_text(json.dumps(body, separators=(",", ":"))+"\n", encoding="utf-8")
