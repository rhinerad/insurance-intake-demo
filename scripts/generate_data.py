"""Step 1: make the SAMPLE DATA: certificates, declarations pages and applications with known answers.

Every agency, carrier, business, person, address, phone and policy number is invented by this script
(office facts follow SHARED_FACTS.md). Layouts are look-alikes written for this demo: they do not copy
ACORD forms or any carrier's real form.

120 source documents: 3 types x 4 layouts x 10. Each one is produced three ways:
  digital  a PDF with a text layer
  scan     an office scan: grey, slightly rotated, noisy, with a fax header or a RECEIVED stamp
  photo    a phone photo: perspective skew, uneven light, a handwritten note in the margin
= 360 documents. Layout 4 of each type appears only in the test set. Splits are by source document, so the
same content never sits in both training and test.

Output: data/docs/*.pdf|*.jpg, data/pages/*.png (digital pages for the review screen), data/all.jsonl and
data/train|val|test.jsonl.
"""
import argparse
import datetime as dt
import io
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fitz  # noqa: E402  (PyMuPDF)
import numpy as np  # noqa: E402
from fpdf import FPDF  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

from intake import config, schema  # noqa: E402

HELD_OUT_LAYOUT = 3
PER_LAYOUT = 10
QUALITIES = ["digital", "scan", "photo"]

AGENCY = "Marlow & Finch Insurance Agency"
AGENCY_ADDR = "210 Quarry Bend Road, Suite 300, Harlow Springs, TN 37999"
OTHER_AGENCIES = ["Thistledown Insurance Group", "Larkspur & Vey Agency", "Ninebark Risk Advisors",
                  "Oxbow Lane Insurance Services"]
# carrier -> policy number pattern (from SHARED_FACTS.md, plus two more invented carriers)
CARRIERS = {
    "Ironbridge Casualty Company": "IBC-GL-#######", "Cumberland Wren Mutual": "CWM########",
    "Bluewick Specialty Insurance": "BWS-XS-######", "Harrow Vale Indemnity": "HVI-WC-#######",
    "Laurel Summit Assurance": "LSA-PL-######", "Stonecrop Mutual Insurance": "SMI-BOP-#######",
    "Granite Hollow Casualty": "GHC ### ## ####", "Pennywhistle Mutual Insurance": "PMI-A-#######",
}
GL_CARRIERS = ["Ironbridge Casualty Company", "Stonecrop Mutual Insurance", "Granite Hollow Casualty",
               "Bluewick Specialty Insurance"]
AUTO_CARRIERS = ["Ironbridge Casualty Company", "Pennywhistle Mutual Insurance", "Granite Hollow Casualty"]
SUBCONTRACTORS = ["Redfern Plumbing LLC", "Gullwing Drywall Inc.", "Sparrowhawk Electric", "Bitterroot Concrete LLC",
                  "Tinker Hollow HVAC", "Ladderback Painting Co.", "Copperhead Excavating", "Fernbrook Landscaping",
                  "Hatchet Ridge Framing", "Silverbell Cleaning Services", "Quarrystone Masonry",
                  "Wrenfield Glass & Door", "Bluejay Pest Control", "Kettlebottom Paving", "Starling Roofing LLC",
                  "Mossy Creek Fencing"]
HOLDERS = ["Cedar Bend Apartments LLC", "Tallow Creek Builders", "Ashgrove Dental Group", "Foxglove Veterinary Clinic",
           "Brightkettle Coffee Co.", "Millrace Electric Inc.", "Riverstone Auto Body", "Oakmont Falls Diner"]
COMMERCIAL = ["Cedar Bend Apartments LLC", "Oakmont Falls Diner", "Riverstone Auto Body", "Ashgrove Dental Group",
              "Pine Hollow Landscaping", "Tallow Creek Builders", "Foxglove Veterinary Clinic",
              "Brightkettle Coffee Co.", "Millrace Electric Inc."]
HOUSEHOLDS = ["Ellen and Luis Garza", "Hannah and Wes Lowe", "Omar Jessup", "Beth Kerr", "Jorge and Nina Ortiz",
              "Carl Pruitt", "Dana Alder", "Priya and Sam Castillo"]
APPLICANTS = [("Juniper Row Florist", "Retail florist"), ("Hollowell Tax & Bookkeeping", "Tax preparation office"),
              ("Tanager Auto Glass", "Auto glass repair"), ("Bellwether Daycare LLC", "Child day care center"),
              ("Cinder Lane Welding", "Mobile welding contractor"), ("Peppergrass Catering", "Event catering"),
              ("Rook Hill Law Office", "Law office"), ("Sweetgum Bakery", "Retail bakery"),
              ("Blackgum Tree Service", "Tree trimming and removal"), ("Saddlebrook Storage LLC", "Self storage"),
              ("Ember & Oak Cabinetry", "Cabinet maker"), ("Little Pigeon Fitness", "Fitness studio"),
              ("Clearbrook Pool Service", "Pool cleaning and repair"), ("Wildrye Print Shop", "Commercial printing")]
PEOPLE = ["Dana Alder", "Marcus Brooks", "Priya Castillo", "Tom Dunn", "Keisha Ellery", "Luis Fenn", "Ellen Garza",
          "Sam Holt", "Grace Ibarra", "Omar Jessup", "Beth Kerr", "Wes Lowe", "Hannah Marsh", "Jorge Nolan",
          "Nina Ortiz", "Carl Pruitt", "Rosa Quinlan", "Derek Sutter", "Alma Trevino", "Felix Upton"]
STREETS = ["Maple Ridge Dr", "Old Mill Rd", "Cedar Hollow Ln", "Lakeview Ct", "Pine Bluff Ave", "Hickory St",
           "Foundry St", "Ashgrove Pkwy", "Tanyard Rd", "Sinking Creek Rd", "Furnace Hill Ln", "Kettle Pond Way"]
TOWNS = [("Harlow Springs", "TN", "37999"), ("Cedar Bend", "TN", "37998"), ("Stonebridge", "TN", "37997"),
         ("Millbrook", "TN", "37996"), ("Oakmont Falls", "TN", "37995")]
DATE_STYLES = ["%m/%d/%Y", "%B %d, %Y", "%Y-%m-%d", "%b %d, %Y", "%m/%d/%y"]
NOTES = ["rec'd by fax - file", "called 11/24 - MT", "pls scan to AMS", "check AI wording", "renewal in process?",
         "copy to Lena", "orig. in drawer 2", "follow up w/ insured", "need signed copy", "looks ok - JP"]


def pnum(rng, carrier):
    return "".join(str(rng.randint(0, 9)) if c == "#" else c for c in CARRIERS[carrier])


def address(rng):
    town, st, z = rng.choice(TOWNS)
    return f"{rng.randint(100, 9899)} {rng.choice(STREETS)}, {town}, {st} {z}"


def phone(rng):
    return f"({rng.choice(['865', '423', '615'])}) 555-01{rng.randint(0, 99):02d}"


def money(x, cents=False):
    return f"${x:,.2f}" if cents else f"${x:,.0f}"


# ------------------------------------------------------------------ content

def certificate(rng):
    gl_carrier = rng.choice(GL_CARRIERS)
    # Effective dates spread so that some expire soon after AS_OF, some already lapsed, most are fine.
    r = rng.random()
    if r < 0.25:
        gl_exp = config.AS_OF + dt.timedelta(days=rng.randint(1, 29))
    elif r < 0.33:
        gl_exp = config.AS_OF - dt.timedelta(days=rng.randint(3, 40))
    else:
        gl_exp = config.AS_OF + dt.timedelta(days=rng.randint(31, 330))
    gl_eff = gl_exp.replace(year=gl_exp.year - 1)
    bad_dates = rng.random() < 0.06                 # a certificate typed wrong: expiry before effective
    if bad_dates:
        gl_eff = gl_exp + dt.timedelta(days=rng.randint(5, 60))
    occ = rng.choice([1_000_000] * 6 + [500_000, 300_000, 2_000_000])
    agg = occ * 2 if rng.random() < 0.85 else occ
    has_auto = rng.random() < 0.7
    auto_carrier = rng.choice(AUTO_CARRIERS) if has_auto else ""
    auto_exp = (gl_exp + dt.timedelta(days=rng.choice([0, 0, 0, 45, 120, -60]))) if has_auto else None
    csl = rng.choice([1_000_000] * 5 + [500_000, 300_000]) if has_auto else None
    producer = rng.choice(OTHER_AGENCIES + [AGENCY])
    holder = rng.choice(HOLDERS)
    insured = rng.choice(SUBCONTRACTORS)
    gold = {"insured": insured, "certificate_holder": holder, "producer": producer, "gl_carrier": gl_carrier,
            "gl_policy_number": pnum(rng, gl_carrier), "gl_effective_date": gl_eff.isoformat(),
            "gl_expiration_date": gl_exp.isoformat(), "gl_each_occurrence": f"{occ}", "gl_aggregate": f"{agg}",
            "auto_carrier": auto_carrier, "auto_policy_number": pnum(rng, auto_carrier) if has_auto else "",
            "auto_expiration_date": auto_exp.isoformat() if has_auto else "",
            "auto_combined_single_limit": f"{csl}" if has_auto else "",
            "additional_insured": "yes" if rng.random() < 0.78 else "no"}
    extra = {"has_umbrella": rng.random() < 0.35, "umb_limit": rng.choice([2_000_000, 5_000_000]),
             "umb_carrier": "Bluewick Specialty Insurance", "umb_pol": pnum(rng, "Bluewick Specialty Insurance"),
             "has_wc": rng.random() < 0.45, "wc_pol": pnum(rng, "Harrow Vale Indemnity"),
             "insured_addr": address(rng), "holder_addr": address(rng), "producer_phone": phone(rng),
             "issued": config.AS_OF - dt.timedelta(days=rng.randint(1, 20)),
             "auto_eff": (auto_exp.replace(year=auto_exp.year - 1) if has_auto else None),
             "contact": rng.choice(PEOPLE), "bad_dates": bad_dates}
    return gold, extra


def declarations(rng):
    ptype = rng.choice(schema.POLICY_TYPES)
    if ptype == "homeowners":
        carrier, insured = "Cumberland Wren Mutual", rng.choice(HOUSEHOLDS)
        prop = rng.randrange(180_000, 650_000, 5_000)
        liab = rng.choice([100_000, 300_000, 500_000])
        ded = rng.choice([500, 1000, 1000, 2500])
        prem = round(prop * rng.uniform(0.0042, 0.0068) + liab * 0.0004, 2)
    else:
        carrier = "Stonecrop Mutual Insurance" if ptype == "businessowners" else "Ironbridge Casualty Company"
        insured = rng.choice(COMMERCIAL)
        prop = rng.randrange(250_000, 2_500_000 if ptype == "businessowners" else 4_000_000, 10_000)
        liab = rng.choice([1_000_000, 1_000_000, 2_000_000])
        ded = rng.choice([1000, 2500, 5000])
        prem = round(prop * rng.uniform(0.0035, 0.0061) + liab * rng.uniform(0.0008, 0.0016), 2)
    eff = config.AS_OF + dt.timedelta(days=rng.randint(-200, 90))
    pol = pnum(rng, carrier) if ptype != "commercial package" else pnum(rng, carrier).replace("-GL-", "-CPP-")
    gold = {"named_insured": insured, "mailing_address": address(rng), "carrier": carrier, "policy_number": pol,
            "policy_type": ptype, "effective_date": eff.isoformat(),
            "expiration_date": eff.replace(year=eff.year + 1).isoformat(), "total_premium": f"{prem:.2f}",
            "property_limit": f"{prop}", "liability_limit": f"{liab}", "deductible": f"{ded}"}
    extra = {"prior_pol": pnum(rng, carrier).replace("-GL-", "-CPP-") if rng.random() < 0.6 else "",
             "location": address(rng) if rng.random() < 0.6 else "", "fee": rng.choice([0, 25, 35, 50]),
             "surcharge": round(prem * rng.choice([0, 0, 0.0125]), 2), "issued": eff - dt.timedelta(days=rng.randint(5, 30)),
             "contents": round(prop * rng.choice([0.5, 0.7]) / 1000) * 1000, "other": round(prop * 0.1 / 1000) * 1000,
             "med": rng.choice([1000, 5000]), "wind_ded": rng.choice([0, 0, 1, 2])}
    return gold, extra


def application(rng):
    name, btype = rng.choice(APPLICANTS)
    started = rng.randint(1996, 2025)
    covs = [c for c in schema.COVERAGES if rng.random() < {"general liability": 0.95, "commercial auto": 0.45,
                                                            "workers compensation": 0.5, "commercial property": 0.5,
                                                            "umbrella": 0.25, "professional liability": 0.15,
                                                            "cyber": 0.15}[c]] or ["general liability"]
    signed = config.AS_OF - dt.timedelta(days=rng.randint(1, 25))
    req = signed + dt.timedelta(days=rng.randint(10, 75))
    prior = rng.choice(["Granite Hollow Casualty", "Pennywhistle Mutual Insurance", "Stonecrop Mutual Insurance", ""])
    losses = rng.random() < 0.35
    gold = {"applicant_name": name, "business_type": btype, "mailing_address": address(rng),
            "years_in_business": f"{2026 - started}", "number_of_employees": f"{rng.choice([1, 2, 3, 4, 6, 8, 12, 18, 25, 40])}",
            "annual_revenue": f"{rng.randrange(80_000, 4_000_000, 5_000)}", "requested_effective_date": req.isoformat(),
            "requested_coverages": "; ".join(covs), "prior_carrier": prior or "none",
            "prior_losses": "yes" if losses else "no", "contact_name": rng.choice(PEOPLE), "contact_phone": phone(rng)}
    extra = {"started": started, "signed": signed, "loss_rows": [(f"{rng.randint(2022, 2026)}",
                                                                  rng.choice(["Slip and fall", "Vehicle damage",
                                                                              "Water damage", "Theft of tools"]),
                                                                  rng.randrange(800, 40_000, 50))
                                                                 for _ in range(rng.randint(1, 2))] if losses else [],
             "fein_last4": rng.randint(1000, 9999), "website": name.split()[0].lower() + ".example.com",
             "prior_premium": rng.randrange(1200, 30_000, 50) if prior else 0}
    return gold, extra


MAKERS = {"certificate": certificate, "declarations": declarations, "application": application}


# ------------------------------------------------------------------ page drawing

class Page(FPDF):
    def __init__(self):
        super().__init__(format="Letter")
        self.set_auto_page_break(False)
        self.add_page()
        self.set_margins(14, 12)
        self.set_xy(14, 12)

    def t(self, s, size=9.5, style="", h=5, w=0, align="L", ln=True, border=0):
        self.set_font("Helvetica", style, size)
        self.cell(w, h, s, border=border, align=align, new_x="LMARGIN" if ln else "RIGHT", new_y="NEXT" if ln else "TOP")

    def multi_cell(self, w, h, text, **kw):
        kw.setdefault("new_x", "LMARGIN")
        kw.setdefault("new_y", "NEXT")
        return super().multi_cell(w, h, text, **kw)

    def box(self, x, y, w, h, label, value, size=9.5):
        self.rect(x, y, w, h)
        self.set_xy(x + 1, y + 0.6)
        self.set_font("Helvetica", "", 6.5)
        self.cell(w - 2, 3, label.upper())
        self.set_xy(x + 1, y + 3.8)
        self.set_font("Helvetica", "", size)
        self.multi_cell(w - 2, 4.2, value)

    def table(self, cols, rows, widths, size=8.5, head_fill=True):
        self.set_font("Helvetica", "B", size)
        if head_fill:
            self.set_fill_color(225, 225, 225)
        for c, w in zip(cols, widths):
            self.cell(w, 6, c, border=1, fill=head_fill)
        self.ln()
        self.set_font("Helvetica", "", size)
        for r in rows:
            for c, w in zip(r, widths):
                self.cell(w, 6, str(c), border=1)
            self.ln()

    def rule(self):
        y = self.get_y() + 1.5
        self.line(14, y, 202, y)
        self.set_y(y + 2)


def fmt_date(iso_or_date, style):
    if not iso_or_date:
        return ""
    d = dt.date.fromisoformat(iso_or_date) if isinstance(iso_or_date, str) else iso_or_date
    return d.strftime(style)


def lim(v):
    return money(float(v)) if v else ""


def render_certificate(g, x, layout, style, rng):
    p = Page()
    D = lambda v: fmt_date(v, style)  # noqa: E731
    title = ["CERTIFICATE OF COVERAGE", "EVIDENCE OF LIABILITY INSURANCE", "PROOF OF INSURANCE SUMMARY",
             "Certificate of Insurance"][layout]
    note = ("This document is a summary for information only. It does not change, add to or take away from "
            "the coverage of the policies listed. Read the policies for full terms.")
    lines = [("GENERAL LIABILITY", g["gl_carrier"], g["gl_policy_number"], D(g["gl_effective_date"]),
              D(g["gl_expiration_date"]), f"Each occurrence {lim(g['gl_each_occurrence'])}; "
              f"General aggregate {lim(g['gl_aggregate'])}")]
    if g["auto_carrier"]:
        lines.append(("AUTOMOBILE LIABILITY", g["auto_carrier"], g["auto_policy_number"], D(x["auto_eff"]),
                      D(g["auto_expiration_date"]), f"Combined single limit {lim(g['auto_combined_single_limit'])}"))
    if x["has_umbrella"]:
        lines.append(("UMBRELLA / EXCESS", x["umb_carrier"], x["umb_pol"], D(g["gl_effective_date"]),
                      D(g["gl_expiration_date"]), f"Each occurrence {lim(x['umb_limit'])}; Aggregate {lim(x['umb_limit'])}"))
    if x["has_wc"]:
        lines.append(("WORKERS COMPENSATION", "Harrow Vale Indemnity", x["wc_pol"], D(g["gl_effective_date"]),
                      D(g["gl_expiration_date"]), "Statutory limits; E.L. each accident $500,000"))
    ai = ("The certificate holder is included as additional insured on the general liability policy where "
          "required by written contract." if g["additional_insured"] == "yes"
          else "Additional insured status: NOT PROVIDED.")
    if layout == 0:      # boxed grid
        p.t(title, 15, "B", 8, align="C")
        p.t(f"Date issued: {D(x['issued'])}", 8.5, align="R")
        y = p.get_y() + 1
        p.box(14, y, 94, 18, "Producer", f"{g['producer']}\nPhone {x['producer_phone']}")
        p.box(108, y, 94, 18, "Insured", f"{g['insured']}\n{x['insured_addr']}")
        p.set_y(y + 21)
        p.t("COVERAGES", 10, "B")
        widths = [38, 46, 30, 22, 22, 30]
        p.table(["Type", "Insurer", "Policy number", "Effective", "Expires", "Limits"],
                [(a, b, c, d, e, "") for a, b, c, d, e, f in lines], widths, size=7.5)
        for a, *_, f in lines:
            p.t(f"  {a.title()}: {f}", 8)
        p.ln(2)
        p.box(14, p.get_y(), 188, 14, "Remarks / additional insured", ai, 8.5)
        p.set_y(p.get_y() + 17)
        p.box(14, p.get_y(), 94, 20, "Certificate holder", f"{g['certificate_holder']}\n{x['holder_addr']}")
        p.box(108, p.get_y(), 94, 20, "Notice", note, 7)
    elif layout == 1:    # stacked label: value
        p.t(g["producer"], 13, "B", 7)
        p.t(f"Phone {x['producer_phone']}", 8.5)
        p.rule()
        p.t(title, 13, "B", 7)
        p.t(f"Issued {D(x['issued'])}", 8.5)
        p.ln(2)
        p.t(f"Named insured: {g['insured']}", 10)
        p.t(f"Address: {x['insured_addr']}", 9)
        p.t(f"Issued to: {g['certificate_holder']}, {x['holder_addr']}", 9)
        p.ln(2)
        for a, b, c, d, e, f in lines:
            p.t(a, 9.5, "B")
            p.t(f"   Company: {b}    Policy No.: {c}", 9)
            p.t(f"   Policy period: {d} to {e}", 9)
            p.t(f"   Limits: {f}", 9)
        p.ln(2)
        p.t("Additional insured: " + ("Yes - holder is an additional insured (GL)" if g["additional_insured"] == "yes"
                                      else "No"), 9.5, "B")
        p.ln(2)
        p.set_font("Helvetica", "", 7.5)
        p.multi_cell(0, 3.8, note)
    elif layout == 2:    # wide table with limits column
        p.t(title, 14, "B", 8)
        p.t(f"Agency: {g['producer']}  |  {x['producer_phone']}  |  Date: {D(x['issued'])}", 8.5)
        p.rule()
        p.t(f"INSURED  {g['insured']}  -  {x['insured_addr']}", 9)
        p.t(f"HOLDER   {g['certificate_holder']}  -  {x['holder_addr']}", 9)
        p.ln(3)
        rows = []
        for a, b, c, d, e, f in lines:
            parts = f.split("; ")
            rows.append((a.title(), b, c, d, e, parts[0]))
            for extra_part in parts[1:]:
                rows.append(("", "", "", "", "", extra_part))
        p.table(["Coverage", "Insurer", "Policy #", "From", "To", "Limits"], rows, [32, 44, 30, 20, 20, 42], size=7.2)
        p.ln(3)
        p.t("ADDL INSD: " + ("Y" if g["additional_insured"] == "yes" else "N") + "    Waiver of subrogation: "
            + rng.choice(["Y", "N"]), 9, "B")
        p.ln(2)
        p.set_font("Helvetica", "", 7.5)
        p.multi_cell(0, 3.8, note)
    else:                # held out: letter style
        p.t(g["producer"], 12, "B", 7)
        p.t(f"{x['producer_phone']}", 8.5)
        p.ln(4)
        p.t(D(x["issued"]), 9.5)
        p.ln(2)
        p.t(f"To: {g['certificate_holder']}", 9.5)
        p.t(f"    {x['holder_addr']}", 9.5)
        p.ln(3)
        p.t(f"Re: insurance in force for {g['insured']}", 10, "B")
        p.ln(2)
        p.set_font("Helvetica", "", 9.5)
        body = (f"We confirm that the following policies are in force for {g['insured']} ({x['insured_addr']}) "
                f"as of the date of this letter.")
        p.multi_cell(0, 4.8, body)
        p.ln(2)
        for a, b, c, d, e, f in lines:
            p.multi_cell(0, 4.8, f"- {a.capitalize()} with {b}, policy {c}, in force {d} through {e}. {f}.")
        p.ln(2)
        p.multi_cell(0, 4.8, ("You are an additional insured under the general liability policy, as your contract "
                              "requires." if g["additional_insured"] == "yes" else
                              "This letter does not add you as an additional insured."))
        p.ln(2)
        p.set_font("Helvetica", "", 7.5)
        p.multi_cell(0, 3.8, note)
        p.ln(4)
        p.t(f"Sincerely,  {x['contact']}, account manager", 9.5)
    return p


def render_declarations(g, x, layout, style, rng):
    p = Page()
    D = lambda v: fmt_date(v, style)  # noqa: E731
    ptype = g["policy_type"]
    title = {"homeowners": "HOMEOWNERS POLICY DECLARATIONS", "businessowners": "BUSINESSOWNERS POLICY DECLARATIONS",
             "commercial package": "COMMERCIAL PACKAGE POLICY - COMMON DECLARATIONS"}[ptype]
    if ptype == "homeowners":
        cov = [("A - Dwelling", lim(g["property_limit"])), ("B - Other structures", lim(x["other"])),
               ("C - Personal property", lim(x["contents"])), ("D - Loss of use", lim(x["other"] * 2)),
               ("E - Personal liability (each occurrence)", lim(g["liability_limit"])),
               ("F - Medical payments", lim(x["med"]))]
    else:
        cov = [("Building", lim(g["property_limit"])), ("Business personal property", lim(x["contents"])),
               ("Liability - each occurrence", lim(g["liability_limit"])),
               ("Liability - general aggregate", lim(int(g["liability_limit"]) * 2)), ("Medical expense", lim(x["med"]))]
    fees = []
    if x["fee"]:
        fees.append(("Policy fee", money(x["fee"], True)))
    if x["surcharge"]:
        fees.append(("TN surplus lines / municipal tax", money(x["surcharge"], True)))
    due = float(g["total_premium"]) + x["fee"] + x["surcharge"]
    ded_text = f"All other perils deductible: {money(float(g['deductible']))}"
    if x["wind_ded"]:
        ded_text += f";  Wind/hail deductible: {x['wind_ded']}% of Coverage A"
    hdr_lines = [g["carrier"], "Home office: Stonebridge, TN  -  sample document"]
    if layout == 0:
        p.t(hdr_lines[0], 13, "B", 7)
        p.t(hdr_lines[1], 7.5)
        p.t(title, 12, "B", 7, align="C")
        y = p.get_y() + 1
        p.box(14, y, 94, 20, "Named insured and mailing address", f"{g['named_insured']}\n{g['mailing_address']}")
        p.box(108, y, 94, 20, "Policy number / period",
              f"{g['policy_number']}\n{D(g['effective_date'])} to {D(g['expiration_date'])} 12:01 AM standard time")
        p.set_y(y + 22)
        p.box(14, p.get_y(), 94, 12, "Agent", f"{AGENCY}  (865) 555-0100")
        p.box(108, p.get_y(), 94, 12, "Replaces policy", x["prior_pol"] or "New policy")
        p.set_y(p.get_y() + 15)
        if x["location"]:
            p.t(f"Insured location: {x['location']}", 9)
        p.t("COVERAGES AND LIMITS", 10, "B")
        p.table(["Coverage", "Limit"], cov, [120, 68], 8.5)
        p.ln(2)
        p.t(ded_text, 9)
        p.ln(2)
        p.table(["Premium summary", "Amount"], [("Total policy premium", money(float(g["total_premium"]), True))]
                + fees + [("Total amount due", money(due, True))], [120, 68], 8.5)
    elif layout == 1:
        p.t(title, 13, "B", 7)
        p.t(f"{g['carrier']}   |   Your agent: {AGENCY}", 8.5)
        p.rule()
        p.t(f"Policy number: {g['policy_number']}", 10, "B")
        if x["prior_pol"]:
            p.t(f"Prior policy number: {x['prior_pol']}", 9)
        p.t(f"Policy period: from {D(g['effective_date'])} to {D(g['expiration_date'])}", 9.5)
        p.t(f"Date issued: {D(x['issued'])}", 9)
        p.ln(2)
        p.t("Named insured:", 9.5, "B")
        p.t(g["named_insured"], 9.5)
        p.t(g["mailing_address"], 9.5)
        if x["location"]:
            p.t(f"Location of insured property: {x['location']}", 9)
        p.ln(2)
        for a, b in cov:
            p.t(f"{a} ................ {b}", 9.5)
        p.ln(1)
        p.t(ded_text, 9.5)
        p.ln(2)
        p.t(f"Annual premium: {money(float(g['total_premium']), True)}", 10, "B")
        for a, b in fees:
            p.t(f"{a}: {b}", 9)
        p.t(f"Amount due: {money(due, True)}", 9)
    elif layout == 2:
        p.t(g["carrier"].upper(), 11, "B", 6)
        p.t(title, 11, "B", 6)
        p.ln(1)
        p.table(["Policy No.", "Effective", "Expiration", "Issued"],
                [(g["policy_number"], D(g["effective_date"]), D(g["expiration_date"]), D(x["issued"]))],
                [56, 44, 44, 44], 8.5)
        p.ln(2)
        p.t(f"NAMED INSURED: {g['named_insured']}", 9.5, "B")
        p.t(f"MAILING ADDRESS: {g['mailing_address']}", 9)
        p.t(f"PRODUCER: {AGENCY}, {AGENCY_ADDR}", 8)
        if x["location"]:
            p.t(f"PREMISES: {x['location']}", 9)
        p.ln(2)
        rows = [(a, b, "") for a, b in cov]
        rows[0] = (cov[0][0], cov[0][1], money(float(g["deductible"])))
        p.table(["Coverage", "Limit of insurance", "Deductible"], rows, [90, 50, 48], 8.5)
        if x["wind_ded"]:
            p.t(f"Wind/hail: {x['wind_ded']}% deductible applies", 8.5)
        p.ln(2)
        p.table(["", "Amount"], [("PREMIUM", money(float(g["total_premium"]), True))] + fees +
                [("TOTAL DUE", money(due, True))], [120, 68], 8.5)
        if x["prior_pol"]:
            p.t(f"This policy replaces {x['prior_pol']}.", 8.5)
    else:  # held out: dense two-column prose
        p.t(g["carrier"], 12, "B", 7)
        p.t("Declarations - please keep with your policy", 9)
        p.rule()
        p.set_font("Helvetica", "", 9.5)
        p.multi_cell(0, 4.8, f"These declarations are part of policy {g['policy_number']} ({ptype} form) issued to "
                     f"{g['named_insured']}, whose mailing address is {g['mailing_address']}. Coverage applies from "
                     f"{D(g['effective_date'])} until {D(g['expiration_date'])}"
                     + (f", and renews policy {x['prior_pol']}." if x["prior_pol"] else "."))
        p.ln(2)
        if x["location"]:
            p.multi_cell(0, 4.8, f"Described location: {x['location']}.")
        p.ln(1)
        p.multi_cell(0, 4.8, "Limits: " + "; ".join(f"{a} {b}" for a, b in cov) + ".")
        p.ln(1)
        p.multi_cell(0, 4.8, ded_text + ".")
        p.ln(1)
        p.multi_cell(0, 4.8, f"The premium for this policy is {money(float(g['total_premium']), True)}."
                     + "".join(f" {a} {b}." for a, b in fees) + f" Please pay {money(due, True)}.")
        p.ln(3)
        p.t(f"Countersigned by {AGENCY}, {D(x['issued'])}", 9)
    return p


def render_application(g, x, layout, style, rng):
    p = Page()
    D = lambda v: fmt_date(v, style)  # noqa: E731
    covs = g["requested_coverages"].split("; ")
    yes = g["prior_losses"] == "yes"
    title = ["COMMERCIAL INSURANCE APPLICATION", "NEW BUSINESS QUESTIONNAIRE", "SMALL BUSINESS APPLICATION",
             "Application for business insurance"][layout]
    started_txt = (f"Years in business: {g['years_in_business']}" if layout in (0, 2)
                   else f"Business started: {x['started']}")
    if layout == 0:
        p.t(AGENCY, 12, "B", 7)
        p.t(AGENCY_ADDR + "   (865) 555-0100", 8)
        p.t(title, 13, "B", 8, align="C")
        y = p.get_y() + 1
        p.box(14, y, 120, 12, "Applicant (legal name)", g["applicant_name"])
        p.box(134, y, 68, 12, "Requested effective date", D(g["requested_effective_date"]))
        p.box(14, y + 12, 120, 12, "Mailing address", g["mailing_address"])
        p.box(134, y + 12, 68, 12, "Website", x["website"])
        p.box(14, y + 24, 70, 12, "Nature of business", g["business_type"])
        p.box(84, y + 24, 50, 12, "Years in business", g["years_in_business"])
        p.box(134, y + 24, 68, 12, "Full-time employees", g["number_of_employees"])
        p.box(14, y + 36, 70, 12, "Annual gross sales", money(float(g["annual_revenue"])))
        p.box(84, y + 36, 118, 12, "Contact / phone", f"{g['contact_name']}   {g['contact_phone']}")
        p.set_y(y + 51)
        p.t("Coverages requested (check all that apply)", 9.5, "B")
        for c in schema.COVERAGES:
            p.t(f"  [{'X' if c in covs else ' '}] {c.title()}", 9)
        p.ln(2)
        p.t(f"Current / prior carrier: {g['prior_carrier'] if g['prior_carrier'] != 'none' else 'None - new venture'}", 9)
        p.t(f"Any losses or claims in the last 5 years?  [{'X' if yes else ' '}] Yes   [{' ' if yes else 'X'}] No", 9.5)
    elif layout == 1:
        p.t(title, 13, "B", 7)
        p.t(f"Submitted through {AGENCY}", 8.5)
        p.rule()
        for a, b in [("Business name", g["applicant_name"]), ("Mailing address", g["mailing_address"]),
                     ("What does the business do?", g["business_type"]), (started_txt.split(":")[0], str(x["started"])),
                     ("Number of employees", g["number_of_employees"]),
                     ("Estimated annual revenue", money(float(g["annual_revenue"]))),
                     ("Coverage wanted", ", ".join(covs)),
                     ("Coverage start date", D(g["requested_effective_date"])),
                     ("Who insures you now?", g["prior_carrier"] if g["prior_carrier"] != "none" else "No current coverage"),
                     ("Premium now", money(x["prior_premium"]) if x["prior_premium"] else "-"),
                     ("Best contact", g["contact_name"]), ("Phone", g["contact_phone"])]:
            p.t(f"{a}: {b}", 9.5)
        p.ln(2)
        p.t("Loss history (5 years):", 9.5, "B")
        if yes:
            p.table(["Year", "What happened", "Amount paid"], [(a, b, money(c)) for a, b, c in x["loss_rows"]],
                    [25, 80, 40], 8.5)
        else:
            p.t("No losses reported.", 9.5)
    elif layout == 2:
        p.t(title, 13, "B", 7)
        p.table(["Applicant", "Phone", "Contact"], [(g["applicant_name"], g["contact_phone"], g["contact_name"])],
                [90, 45, 53], 8.5)
        p.ln(2)
        p.table(["Mailing address", "Operations"], [(g["mailing_address"], g["business_type"])], [110, 78], 8.5)
        p.ln(2)
        p.table(["Years in business", "Employees", "Annual revenue", "Proposed eff. date"],
                [(g["years_in_business"], g["number_of_employees"], money(float(g["annual_revenue"])),
                  D(g["requested_effective_date"]))], [47, 47, 47, 47], 8.5)
        p.ln(2)
        p.t("LINES OF BUSINESS REQUESTED: " + "; ".join(c.upper() for c in covs), 8.5, "B")
        p.ln(1)
        p.t(f"PRIOR CARRIER: {g['prior_carrier'].upper() if g['prior_carrier'] != 'none' else 'NONE'}", 8.5)
        p.t("PRIOR LOSSES (5 YRS): " + ("YES - SEE LOSS RUNS" if yes else "NO"), 8.5, "B")
    else:  # held out: free-form cover letter style application
        p.t(title, 13, "B", 7)
        p.ln(2)
        p.set_font("Helvetica", "", 9.5)
        p.multi_cell(0, 4.8, (f"{g['applicant_name']} ({g['business_type'].lower()}) is asking for a quote on "
                              f"{', '.join(covs)}, to begin {D(g['requested_effective_date'])}. The business has been "
                              f"open since {x['started']} and has {g['number_of_employees']} employees, with about "
                              f"{money(float(g['annual_revenue']))} in yearly revenue. Mail goes to "
                              f"{g['mailing_address']}."))
        p.ln(2)
        p.multi_cell(0, 4.8, ("Current insurer: " + (g["prior_carrier"] if g["prior_carrier"] != "none"
                                                      else "none (first policy)") + ". "
                              + ("Claims in the last five years: " + "; ".join(f"{b} ({a}, {money(c)})"
                                                                               for a, b, c in x["loss_rows"])
                                 if yes else "No claims in the last five years.")))
        p.ln(2)
        p.multi_cell(0, 4.8, f"Questions: {g['contact_name']}, {g['contact_phone']}.")
    p.ln(5)
    p.t(f"Signed: ______________________   Date: {D(x['signed'])}", 9.5)
    p.t(f"FEIN (last 4): {x['fein_last4']}   Agency use only: rec'd {AGENCY}", 7.5)
    return p


RENDER = {"certificate": render_certificate, "declarations": render_declarations, "application": render_application}


# ------------------------------------------------------------------ scans and photos

def font(size, hand=False):
    names = (["Inkfree.ttf", "segoesc.ttf", "comic.ttf"] if hand else ["cour.ttf", "arial.ttf", "DejaVuSans.ttf"])
    for n in names:
        for d in [Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu")]:
            if (d / n).exists():
                return ImageFont.truetype(str(d / n), size)
    return ImageFont.load_default()


def page_image(pdf_bytes, dpi, gray):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    pix = doc[0].get_pixmap(dpi=dpi, colorspace=fitz.csGRAY if gray else fitz.csRGB)
    img = Image.frombytes("L" if gray else "RGB", (pix.width, pix.height), pix.samples)
    doc.close()
    return img


def make_scan(pdf_bytes, rng, issued):
    img = page_image(pdf_bytes, 150, gray=True)
    w, h = img.size
    d = ImageDraw.Draw(img)
    if rng.random() < 0.5:
        d.rectangle([0, 0, w, 34], fill=255)
        d.text((40, 8), f"{issued.strftime('%b %d %Y')} {rng.randint(8, 16):02d}:{rng.randint(0, 59):02d}  FROM: "
               f"{phone(rng)}  TO: (865) 555-0199   P.00{rng.randint(1, 3)}/00{rng.randint(3, 4)}",
               fill=40, font=font(20))
    else:
        stamp = Image.new("L", (420, 120), 0)
        sd = ImageDraw.Draw(stamp)
        sd.rectangle([3, 3, 416, 116], outline=255, width=5)
        sd.text((24, 14), "RECEIVED", fill=255, font=font(44))
        sd.text((24, 68), f"{config.AS_OF.strftime('%b %d %Y').upper()}  M&F", fill=255, font=font(30))
        stamp = stamp.rotate(rng.uniform(-14, 14), expand=True)
        pos = (rng.randint(w // 2, w - stamp.width - 30), rng.randint(40, h // 3))
        img.paste(Image.new("L", stamp.size, 110), pos, stamp)
    img = img.rotate(rng.uniform(-1.6, 1.6), resample=Image.BICUBIC, expand=False, fillcolor=245)
    a = np.asarray(img).astype(np.float32)
    a += np.random.default_rng(rng.randint(0, 10**9)).normal(0, 14, a.shape)
    speck = np.random.default_rng(rng.randint(0, 10**9)).random(a.shape)
    a[speck < 0.0015] = 30
    a = np.clip(a * rng.uniform(0.9, 1.0) + rng.uniform(0, 12), 0, 255).astype(np.uint8)
    img = Image.fromarray(a).filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 0.75)))
    return img


def make_photo(pdf_bytes, rng):
    import cv2

    page = page_image(pdf_bytes, 130, gray=False)
    d = ImageDraw.Draw(page)
    w, h = page.size
    note = rng.choice(NOTES)
    f = font(rng.randint(30, 38), hand=True)
    tx, ty = rng.choice([(w - 420, h - 170), (60, h - 140), (w - 430, 30)])
    d.text((tx, ty), note, fill=(20, 40, 140), font=f)
    if rng.random() < 0.5:
        d.line([(tx - 10, ty + 48), (tx + 300, ty + 52)], fill=(20, 40, 140), width=3)
    # put the page on a desk and tilt it
    W, H = int(w * 1.18), int(h * 1.12)
    desk = np.full((H, W, 3), (rng.randint(70, 120), rng.randint(60, 95), rng.randint(40, 70)), np.uint8)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    j = lambda s: rng.uniform(-s, s)  # noqa: E731
    ox, oy = (W - w) / 2, (H - h) / 2
    dst = np.float32([[ox + j(60) + 30, oy + j(40)], [ox + w + j(60) - 20, oy + j(40) + 25],
                      [ox + w + j(40), oy + h + j(40)], [ox + j(40) - 10, oy + h + j(30) - 15]])
    M = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(np.asarray(page), M, (W, H), borderMode=cv2.BORDER_TRANSPARENT, dst=desk.copy())
    # uneven light: a soft gradient plus a shadow band
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    ang = rng.uniform(0, 2 * math.pi)
    grad = 0.78 + 0.27 * ((np.cos(ang) * xx / W + np.sin(ang) * yy / H) + 1) / 2
    if rng.random() < 0.6:
        cx = rng.uniform(0.2, 0.8) * W
        grad *= 1 - 0.22 * np.exp(-((xx - cx) / (0.12 * W)) ** 2)
    out = np.clip(warped.astype(np.float32) * grad[..., None] * np.array([1.0, 0.98, 0.92]), 0, 255).astype(np.uint8)
    img = Image.fromarray(out).filter(ImageFilter.GaussianBlur(rng.uniform(0.5, 1.0)))
    return img


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=config.SEED)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    for d in (config.DOCS, config.PAGES):
        d.mkdir(parents=True, exist_ok=True)
    records = []
    for doc_type in schema.DOC_TYPES:
        sources = [(doc_type, layout) for layout in range(4) for _ in range(PER_LAYOUT)]
        tuneable = [i for i, s in enumerate(sources) if s[1] != HELD_OUT_LAYOUT]
        rng.shuffle(tuneable)
        split_of = {i: ("train" if k < 14 else "val" if k < 22 else "test") for k, i in enumerate(tuneable)}
        for i, (_, layout) in enumerate(sources):
            src = f"{doc_type[:4]}{i:02d}"
            gold, extra = MAKERS[doc_type](rng)
            style = rng.choice(DATE_STYLES)
            pdf_bytes = bytes(RENDER[doc_type](gold, extra, layout, style, rng).output())
            split = split_of.get(i, "test")
            for q in QUALITIES:
                did = f"{src}-{q}"
                if q == "digital":
                    (config.DOCS / f"{did}.pdf").write_bytes(pdf_bytes)
                    page_image(pdf_bytes, 110, gray=False).save(config.PAGES / f"{did}.png", optimize=True)
                    file = f"docs/{did}.pdf"
                elif q == "scan":
                    make_scan(pdf_bytes, rng, extra.get("issued", config.AS_OF)).save(
                        config.DOCS / f"{did}.jpg", quality=72, optimize=True)
                    file = f"docs/{did}.jpg"
                else:
                    make_photo(pdf_bytes, rng).save(config.DOCS / f"{did}.jpg", quality=78, optimize=True)
                    file = f"docs/{did}.jpg"
                records.append({"id": did, "source": src, "doc_type": doc_type, "layout": layout, "quality": q,
                                "split": split, "unseen_layout": layout == HELD_OUT_LAYOUT, "file": file,
                                "date_style": style, "gold": gold,
                                "bad_dates": bool(extra.get("bad_dates"))})
            print(f"{src} layout {layout} {split}", flush=True)
    note = {"_note": "SAMPLE DATA: every name, company, address, phone and policy number here was invented by "
                     "scripts/generate_data.py."}
    for name, rows in [("all", records)] + [(s, [r for r in records if r["split"] == s]) for s in ("train", "val", "test")]:
        with open(config.DATA / f"{name}.jsonl", "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(note) + "\n")
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    counts = {s: sum(r["split"] == s for r in records) for s in ("train", "val", "test")}
    print(f"wrote {len(records)} documents: {counts}")


if __name__ == "__main__":
    main()
