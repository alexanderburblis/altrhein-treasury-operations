"""Generate the Power BI project (PBIP: TMDL model + PBIR report) from the CSV files.

Run after desk_data.py:  python powerbi/build_pbip.py [data folder]
Open powerbi/Altrhein_Desk.pbip in Power BI Desktop and refresh. The data folder defaults to
this repository's data/ folder; change the DataFolder parameter in Desktop if you move it.
"""
from __future__ import annotations

import json
import shutil
import sys
import uuid
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "powerbi"
NAME = "Altrhein_Desk"
NS = uuid.UUID("6b1f3c2e-8a1d-4f7e-9c5b-2d4e6f8a0b1c")
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric"
NAVY, RED, BLUE, LIGHT = "#17365D", "#C0392B", "#2E75B6", "#9DC3E6"

TABLES = {  # table: csv path relative to the data folder
    "DimCSA": "desk/DimCSA.csv", "FactMarginToday": "desk/FactMarginToday.csv", "FactCollateral": "desk/FactCollateral.csv",
    "FactDisputes": "desk/FactDisputes.csv", "FactRecTrades": "desk/FactRecTrades.csv", "FactRecBreaks": "desk/FactRecBreaks.csv",
    "FactRecFrequency": "desk/FactRecFrequency.csv", "FactLifecycle": "desk/FactLifecycle.csv", "FactCash": "desk/FactCash.csv",
    "FactControlStatus": "desk/FactControlStatus.csv", "FactExceptions": "desk/FactExceptions.csv",
    "FactConfirmations": "FactConfirmations.csv", "FactSettlements": "FactSettlements.csv", "FactMarginCalls": "FactMarginCalls.csv",
}
DATE_COLS = {"date", "opened", "value_date", "trade_date", "matched_date", "settle_date", "call_date"}
RELATED = ["FactMarginToday", "FactCollateral", "FactDisputes", "FactRecTrades", "FactRecBreaks", "FactRecFrequency",
           "FactLifecycle", "FactConfirmations", "FactMarginCalls"]

MEASURES = {
    "FactMarginToday": [
        ("Calls Issued", "CALCULATE ( COUNTROWS ( FactMarginToday ), FactMarginToday[call_amount] > 0 )", "0"),
        ("Calls Received", "CALCULATE ( COUNTROWS ( FactMarginToday ), FactMarginToday[call_amount] < 0 )", "0"),
        ("Called Amount", "CALCULATE ( SUM ( FactMarginToday[call_amount] ), FactMarginToday[call_amount] > 0 )", "#,0"),
        ("Calls Before Cutoff %", "DIVIDE ( CALCULATE ( COUNTROWS ( FactMarginToday ), FactMarginToday[call_amount] > 0, FactMarginToday[issued_by_cutoff] = TRUE () ), [Calls Issued] )", "0%"),
    ],
    "FactCollateral": [("Collateral Held", "CALCULATE ( SUM ( FactCollateral[collateral_value] ), FactCollateral[collateral_value] > 0 )", "#,0"),
                       ("Collateral Posted", "- CALCULATE ( SUM ( FactCollateral[collateral_value] ), FactCollateral[collateral_value] < 0 )", "#,0")],
    "FactDisputes": [
        ("Open Disputes", "COUNTROWS ( FactDisputes )", "0"),
        ("Open Dispute Value", "SUM ( FactDisputes[amount] )", "#,0"),
        ("Disputes 5bd Plus", "CALCULATE ( COUNTROWS ( FactDisputes ), FactDisputes[age_bd] >= 5 )", "0"),
        ("Disputes 5bd Plus Value", "CALCULATE ( SUM ( FactDisputes[amount] ), FactDisputes[age_bd] >= 5 )", "#,0"),
        ("Title Collateral", '[Disputes 5bd Plus] & " disputes open 5+ business days, CHF " & FORMAT ( [Disputes 5bd Plus Value] / 1e6, "0.00" ) & "m, escalated (FinfraV Art. 97) · Dealer D call CHF 580k: CHF 300k received, CHF 280k disputed (as of 11:00)"', None),
    ],
    "FactRecTrades": [
        ("Trades Reconciled", "COUNTROWS ( FactRecTrades )", "#,0"),
        ("Matched %", "DIVIDE ( CALCULATE ( COUNTROWS ( FactRecTrades ), FactRecTrades[status] = \"Matched\" ), COUNTROWS ( FactRecTrades ) )", "0.0%"),
    ],
    "FactRecBreaks": [
        ("Open Breaks", "COUNTROWS ( FactRecBreaks )", "0"),
        ("Breaks Over 5bd", "CALCULATE ( COUNTROWS ( FactRecBreaks ), FactRecBreaks[age_bd] > 5 )", "0"),
        ("Title Reconciliation", '[Open Breaks] & " breaks across " & DISTINCTCOUNT ( FactRecBreaks[cpty] ) & " dealers, " & [Breaks Over 5bd] & " older than 5 business days · D-IRS-07 explains Dealer D\'s dispute · Dealer A at 512 trades: compression check due"', None),
    ],
    "FactLifecycle": [
        ("Events Not Ready", "CALCULATE ( COUNTROWS ( FactLifecycle ), FactLifecycle[status] <> \"Ready\" )", "0"),
        ("Title Morning", '"USD 40.0m CCS final exchange tomorrow is not funded · " & [Events Not Ready] & " of " & COUNTROWS ( FactLifecycle ) & " lifecycle events need action · " & [Statements Received] & " of " & COUNTROWS ( FactCash ) & " statements in at 07:30"', None),
    ],
    "FactCash": [
        ("Statements Received", "CALCULATE ( COUNTROWS ( FactCash ), FactCash[received] = TRUE () )", "0"),
        ("Forecast EOD m FX", "CALCULATE ( SUM ( FactCash[forecast_eod_m] ), KEEPFILTERS ( FactCash[ccy] <> \"CHF\" ) )", "#,0.0"),
        ("Actual EOD m FX", "CALCULATE ( SUM ( FactCash[actual_eod_m] ), KEEPFILTERS ( FactCash[ccy] <> \"CHF\" ) )", "#,0.0"),
        ("CHF at SNB EOD m", "\"CHF \" & FORMAT ( CALCULATE ( SUM ( FactCash[actual_eod_m] ), FactCash[ccy] = \"CHF\" ), \"#,0.0\" ) & \"m\"", None),
    ],
    "FactControlStatus": [
        ("Controls On Track", "CALCULATE ( COUNTROWS ( FactControlStatus ), FactControlStatus[status] = \"On track\" )", "0"),
        ("Title Head", 'COUNTROWS ( FactControlStatus ) - [Controls On Track] & " of " & COUNTROWS ( FactControlStatus ) & " FinfraG risk-mitigation controls need action today · Dealer F confirmations and aged disputes are the recurring items"', None),
    ],
    "FactConfirmations": [
        ("Confirmed Within Deadline %", "DIVIDE ( CALCULATE ( COUNTROWS ( FactConfirmations ), FactConfirmations[days_to_match] <= 2, NOT ISBLANK ( FactConfirmations[matched_date] ) ), CALCULATE ( COUNTROWS ( FactConfirmations ), NOT ISBLANK ( FactConfirmations[matched_date] ) ) )", "0%"),
        ("Confirmed Within T+1 %", "DIVIDE ( CALCULATE ( COUNTROWS ( FactConfirmations ), FactConfirmations[days_to_match] <= 1, NOT ISBLANK ( FactConfirmations[matched_date] ) ), CALCULATE ( COUNTROWS ( FactConfirmations ), NOT ISBLANK ( FactConfirmations[matched_date] ) ) )", "0%"),
    ],
    "FactSettlements": [
        ("Settlement Fail %", "DIVIDE ( CALCULATE ( COUNTROWS ( FactSettlements ), FactSettlements[failed] = TRUE () ) + 0, COUNTROWS ( FactSettlements ) )", "0.0%"),
    ],
    "FactMarginCalls": [
        ("Margin Calls On Time %", "DIVIDE ( CALCULATE ( COUNTROWS ( FactMarginCalls ), FactMarginCalls[on_time] = TRUE () ), COUNTROWS ( FactMarginCalls ) )", "0.0%"),
    ],
}


def tag(*parts) -> str:
    return str(uuid.uuid5(NS, "/".join(parts)))


def col_type(name: str, s: pd.Series) -> tuple[str, str]:
    if name in DATE_COLS:
        return "dateTime", "type date"
    if s.dtype == bool or set(s.dropna().astype(str)) <= {"True", "False"} and s.notna().any():
        return "boolean", "type logical"
    if pd.api.types.is_integer_dtype(s):
        return "int64", "Int64.Type"
    if pd.api.types.is_float_dtype(s):
        return "double", "type number"
    return "string", "type text"


def table_tmdl(name: str, csv: str, data: Path) -> str:
    df = pd.read_csv(data / csv)
    lines = [f"table {name}", f"\tlineageTag: {tag(name)}", ""]
    types = []
    for c in df.columns:
        dt, mt = col_type(c, df[c])
        types.append(f'{{"{c}", {mt}}}')
        lines += [f"\tcolumn {c}", f"\t\tdataType: {dt}"]
        if dt == "dateTime":
            lines.append("\t\tformatString: dd mmm yyyy")
        elif dt in ("double", "int64"):
            fmt = "0.0%" if c == "haircut" else "0" if c in ("age_bd", "order", "outstanding", "days_to_match") else "#,0.0" if c.endswith("_m") else "#,0"
            lines.append(f"\t\tformatString: {fmt}")
        if c in ("duty", "exception") and "order" in df.columns:
            lines.append("\t\tsortByColumn: order")
        lines += [f"\t\tlineageTag: {tag(name, c)}", f"\t\tsummarizeBy: {'sum' if dt in ('int64', 'double') else 'none'}",
                  f"\t\tsourceColumn: {c}", "", "\t\tannotation SummarizationSetBy = Automatic", ""]
    extra = ""
    if name == "FactSettlements":
        lines += ["\tcolumn month", "\t\tdataType: dateTime", "\t\tformatString: mmm yyyy", f"\t\tlineageTag: {tag(name, 'month')}",
                  "\t\tsummarizeBy: none", "\t\tsourceColumn: month", "", "\t\tannotation SummarizationSetBy = Automatic", ""]
        extra = ',\n\t\t\t\t    #"Added Month" = Table.AddColumn(#"Changed Type", "month", each Date.StartOfMonth([settle_date]), type date)'
    for mname, expr, fmt in MEASURES.get(name, []):
        lines += [f"\tmeasure '{mname}' = {expr}"]
        if fmt:
            lines.append(f"\t\tformatString: {fmt}")
        lines += [f"\t\tlineageTag: {tag(name, 'm', mname)}", ""]
    last = '#"Added Month"' if extra else '#"Changed Type"'
    path = csv.replace("/", "\\\\")
    lines += [f"\tpartition {name} = m", "\t\tmode: import", "\t\tsource =", "\t\t\t\tlet",
              f'\t\t\t\t    Source = Csv.Document(File.Contents(DataFolder & "\\\\{path}"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
              '\t\t\t\t    #"Promoted Headers" = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),',
              f'\t\t\t\t    #"Changed Type" = Table.TransformColumnTypes(#"Promoted Headers", {{{", ".join(types)}}}, "en-US"){extra}',
              "\t\t\t\tin", f"\t\t\t\t    {last}", "", "\tannotation PBI_ResultType = Table", ""]
    return "\n".join(lines).replace("\\\\", "\\")


# Report ------------------------------------------------------------------------
def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def proj(entity, prop, measure=False, display=None):
    kind = "Measure" if measure else "Column"
    p = {"field": {kind: {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}},
         "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p


def title(text):
    return {"title": [{"properties": {"show": lit("true"), "text": lit(f"'{text}'")}}],
            "subTitle": [{"properties": {"show": lit("false")}}]}


class Page:
    def __init__(self, name, display):
        self.name, self.display, self.visuals, self.z = name, display, [], 1000

    def add(self, visual_type, x, y, w, h, query, objects=None, container=None, sort=None):
        vid = uuid.uuid5(NS, f"{self.name}/{len(self.visuals)}").hex[:20]
        v = {"$schema": f"{SCHEMA}/item/report/definition/visualContainer/2.14.0/schema.json", "name": vid,
             "position": {"x": x, "y": y, "z": self.z, "height": h, "width": w, "tabOrder": self.z},
             "visual": {"visualType": visual_type, "drillFilterOtherVisuals": True}}
        if query:
            v["visual"]["query"] = {"queryState": query}
            if sort:
                ent, prop, is_measure, direction = sort
                kind = "Measure" if is_measure else "Column"
                v["visual"]["query"]["sortDefinition"] = {"sort": [{"field": {kind: {"Expression": {"SourceRef": {"Entity": ent}}, "Property": prop}},
                                                                      "direction": direction}], "isDefaultSort": True}
        if objects:
            v["visual"]["objects"] = objects
        if container:
            v["visual"]["visualContainerObjects"] = container
        self.visuals.append(v); self.z += 1000

    def header(self, heading, title_measure_table, title_measure):
        self.add("textbox", 16, 8, 1248, 44, None, objects={"general": [{"properties": {"paragraphs": [
            {"textRuns": [{"value": heading, "textStyle": {"fontWeight": "bold", "fontSize": "20pt", "color": NAVY}}]}]}}]})
        self.add("card", 16, 50, 1248, 50, {"Values": {"projections": [proj(title_measure_table, title_measure, True)]}},
                 objects={"labels": [{"properties": {"color": {"solid": {"color": lit(f"'{RED}'")}}, "fontSize": lit("12D"),
                                                     "wordWrap": lit("true")}}],
                          "categoryLabels": [{"properties": {"show": lit("false")}}]})

    def cards(self, items, y=106, h=66):
        w = (1248 - 12 * (len(items) - 1)) / len(items)
        for i, (t, m, label) in enumerate(items):
            self.add("cardVisual", int(16 + i * (w + 12)), y, int(w), h, {"Data": {"projections": [proj(t, m, True, label)]}})

    def chart(self, kind, x, y, w, h, cat, ys, heading, series=None, color=None, sort=None):
        q = {"Category": {"projections": [dict(proj(*cat), active=True)]},
             "Y": {"projections": [proj(*yy) for yy in ys]}}
        if series:
            q["Series"] = {"projections": [proj(*series)]}
        obj = {"labels": [{"properties": {"show": lit("true")}}]}
        if color:
            obj["dataPoint"] = [{"properties": {"fill": {"solid": {"color": lit(f"'{color}'")}}}}]
        self.add(kind, x, y, w, h, q, objects=obj, container=title(heading), sort=sort)

    def table(self, x, y, w, h, cols, heading, sort=None, font=9):
        q = {"Values": {"projections": [proj(c[0], c[1], False, c[2] if len(c) > 2 else None) for c in cols]}}
        fs = {"properties": {"fontSize": lit(f"{font}D")}}
        self.add("tableEx", x, y, w, h, q, objects={"columnHeaders": [fs], "values": [fs]}, container=title(heading), sort=sort)


def pages() -> list[Page]:
    Y0 = 184  # top of the content area, below title, signal and cards
    p1 = Page("p1morning00000000001", "1 Morning desk overview")
    p1.header("Morning desk overview · Tue 1 Dec 2026", "FactLifecycle", "Title Morning")
    p1.cards([("FactCash", "Statements Received", "Statements in by 07:30"), ("FactLifecycle", "Events Not Ready", "Events not ready"),
              ("FactMarginToday", "Calls Issued", "Margin calls issued"), ("FactMarginToday", "Calls Received", "Margin calls received"),
              ("FactCash", "CHF at SNB EOD m", "CHF at SNB, end of day")])
    p1.chart("clusteredColumnChart", 16, Y0, 420, 258, ("FactCash", "ccy"), [("FactCash", "Forecast EOD m FX", True), ("FactCash", "Actual EOD m FX", True)],
             "Foreign-currency nostros: end of day vs forecast, m")
    p1.chart("clusteredColumnChart", 16, Y0 + 270, 420, 258, ("FactSettlements", "cpty"), [("FactSettlements", "Settlement Fail %", True)],
             "Repo / SLB settlement fail rate by counterparty, Jul–Nov", color=BLUE, sort=("FactSettlements", "Settlement Fail %", True, "Descending"))
    p1.table(448, Y0, 816, 528, [("FactLifecycle", "value_date", "Value date"), ("FactLifecycle", "trade_id", "Trade"), ("FactLifecycle", "cpty", "Counterparty"),
                                 ("FactLifecycle", "event", "Event"), ("FactLifecycle", "ccy", "Ccy"), ("FactLifecycle", "amount_ccy", "Amount"),
                                 ("FactLifecycle", "status", "Status")],
             "Lifecycle events today and tomorrow: confirmed and funded?", sort=("FactLifecycle", "value_date", False, "Ascending"))

    p4 = Page("p4collateral0000001", "4 Collateral and margin")
    p4.header("Collateral and margin", "FactDisputes", "Title Collateral")
    p4.cards([("FactMarginToday", "Calls Issued", "Calls issued"), ("FactMarginToday", "Calls Before Cutoff %", "Issued before CSA cut-off"),
              ("FactDisputes", "Open Disputes", "Open disputes"), ("FactDisputes", "Disputes 5bd Plus", "Disputes 5+ business days"),
              ("FactMarginCalls", "Margin Calls On Time %", "Calls on time Jul–Nov")])
    p4.table(16, Y0, 1248, 320, [("FactMarginToday", "cpty", "Counterparty"), ("FactMarginToday", "mtm_altrhein", "MTM Altrhein"),
                                 ("FactMarginToday", "mtm_dealer", "MTM dealer"), ("FactMarginToday", "collateral_held", "Collateral held"),
                                 ("FactMarginToday", "shortfall", "Shortfall"), ("FactMarginToday", "threshold", "Threshold"),
                                 ("FactMarginToday", "mta", "MTA"), ("FactMarginToday", "rounding", "Rounding"), ("FactMarginToday", "action", "Action"),
                                 ("FactMarginToday", "call_amount", "Call"), ("FactMarginToday", "undisputed", "Undisputed"),
                                 ("FactMarginToday", "disputed", "Disputed")],
             "Margin run as of 11:00, CHF (+ = collateral to Altrhein · deliveries rounded up, returns down · Dealer B call on its own MTM)",
             sort=("FactMarginToday", "cpty", False, "Ascending"))
    p4.chart("clusteredColumnChart", 16, Y0 + 332, 620, 196, ("FactDisputes", "cpty"), [("FactDisputes", "Open Dispute Value", True)],
             "Open disputes as of 11:00, CHF (escalated from 5 business days)", color=RED, sort=("FactDisputes", "Open Dispute Value", True, "Descending"))
    p4.chart("clusteredColumnChart", 648, Y0 + 332, 616, 196, ("FactCollateral", "asset"), [("FactCollateral", "Collateral Held", True), ("FactCollateral", "Collateral Posted", True)],
             "Collateral held and posted after haircut, CHF")

    p5 = Page("p5reconciliation001", "5 Portfolio reconciliation")
    p5.header("Portfolio reconciliation", "FactRecBreaks", "Title Reconciliation")
    p5.cards([("FactRecTrades", "Trades Reconciled", "Trades reconciled"), ("FactRecTrades", "Matched %", "Matched"),
              ("FactRecBreaks", "Open Breaks", "Open breaks"), ("FactRecBreaks", "Breaks Over 5bd", "Breaks over 5 business days")])
    p5.table(16, Y0, 600, 320, [("FactRecFrequency", "cpty", "Dealer"), ("FactRecFrequency", "outstanding", "Outstanding"),
                                ("FactRecFrequency", "finfrag_minimum", "FinfraV Art. 96 minimum"), ("FactRecFrequency", "altrhein_policy", "Altrhein policy"),
                                ("FactRecFrequency", "compression", "Compression")],
             "Reconciliation frequency: legal minimum vs policy", sort=("FactRecFrequency", "cpty", False, "Ascending"))
    p5.chart("columnChart", 16, Y0 + 332, 600, 196, ("FactRecBreaks", "cpty"), [("FactRecBreaks", "Open Breaks", True)],
             "Breaks by dealer and type", series=("FactRecBreaks", "status"), sort=("FactRecBreaks", "Open Breaks", True, "Descending"))
    p5.table(628, Y0, 636, 528, [("FactRecBreaks", "trade_id", "Trade"), ("FactRecBreaks", "cpty", "Dealer"), ("FactRecBreaks", "status", "Status"),
                                 ("FactRecBreaks", "field", "Field"), ("FactRecBreaks", "mtm_diff", "MTM difference"), ("FactRecBreaks", "age_bd", "Age (bd)")],
             "Open breaks, oldest first", sort=("FactRecBreaks", "age_bd", False, "Descending"))

    p8 = Page("p8departmenthead001", "8 Department Head pack")
    p8.header("Department Head pack", "FactControlStatus", "Title Head")
    p8.cards([("FactControlStatus", "Controls On Track", "Controls on track (of 8)"), ("FactDisputes", "Open Disputes", "Open disputes"),
              ("FactRecBreaks", "Open Breaks", "Open rec breaks"), ("FactLifecycle", "Events Not Ready", "Lifecycle events not ready")])
    p8.table(16, Y0, 800, 304, [("FactControlStatus", "duty", "Duty"), ("FactControlStatus", "source", "Source"),
                                ("FactControlStatus", "today", "Today"), ("FactControlStatus", "status", "Status")],
             "FinfraG risk-mitigation duties: control status", sort=("FactControlStatus", "duty", False, "Ascending"))
    p8.table(16, Y0 + 314, 800, 214, [("FactExceptions", "exception", "Exception"), ("FactExceptions", "owner", "Owner"), ("FactExceptions", "due", "By")],
             "Exceptions needing a decision today", sort=("FactExceptions", "exception", False, "Ascending"))
    p8.chart("clusteredColumnChart", 828, Y0, 436, 316, ("FactConfirmations", "cpty"),
             [("FactConfirmations", "Confirmed Within Deadline %", True, "FinfraV Art. 95 deadline (2 bd)"), ("FactConfirmations", "Confirmed Within T+1 %", True, "Internal target (T+1)")],
             "Confirmations matched in time, Jul–Nov", sort=("FactConfirmations", "Confirmed Within Deadline %", True, "Ascending"))
    p8.chart("clusteredColumnChart", 828, Y0 + 328, 436, 200, ("FactSettlements", "month"), [("FactSettlements", "Settlement Fail %", True)],
             "Repo / SLB settlement fail rate by month", color=NAVY, sort=("FactSettlements", "month", False, "Ascending"))
    return [p1, p4, p5, p8]


def write(path: Path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content, indent=2), encoding="utf-8")


def main(data_folder: str):
    data = ROOT / "data"
    sm, rp = OUT / f"{NAME}.SemanticModel", OUT / f"{NAME}.Report"
    for d in (sm, rp):
        shutil.rmtree(d, ignore_errors=True)
    write(OUT / f"{NAME}.pbip", {"version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}], "settings": {"enableAutoRecovery": True}})
    for d, kind in ((sm, "SemanticModel"), (rp, "Report")):
        write(d / ".platform", {"$schema": f"{SCHEMA}/gitIntegration/platformProperties/2.0.0/schema.json",
                                "metadata": {"type": kind, "displayName": NAME}, "config": {"version": "2.0", "logicalId": tag(kind)}})
    write(sm / "definition.pbism", {"version": "4.2", "settings": {}})
    write(sm / "definition" / "database.tmdl", "database\n\tcompatibilityLevel: 1606\n")
    refs = "\n".join(f"ref table {t}" for t in TABLES)
    write(sm / "definition" / "model.tmdl", "model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\tdiscourageImplicitMeasures\n"
          "\tsourceQueryCulture: en-US\n\tdataAccessOptions\n\t\tlegacyRedirects\n\t\treturnErrorValuesAsNull\n\n"
          'annotation PBI_ProTooling = ["TMDLView_Desktop","DevMode"]\n\n' + refs + "\n\nref cultureInfo en-US\n")
    write(sm / "definition" / "expressions.tmdl",
          f'/// Folder holding the CSV files (data/ in this repository).\nexpression DataFolder = "{data_folder}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
          f"\tlineageTag: {tag('DataFolder')}\n\n\tannotation PBI_ResultType = Text\n")
    write(sm / "definition" / "cultures" / "en-US.tmdl", "cultureInfo en-US\n")
    for t, csv in TABLES.items():
        write(sm / "definition" / "tables" / f"{t}.tmdl", table_tmdl(t, csv, data))
    rel = "".join(f"relationship {tag('rel', t)}\n\tfromColumn: {t}.cpty\n\ttoColumn: DimCSA.cpty\n\n" for t in RELATED)
    write(sm / "definition" / "relationships.tmdl", rel)
    # report
    write(rp / "definition.pbir", {"version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}})
    write(rp / "definition" / "version.json", {"$schema": f"{SCHEMA}/item/report/definition/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    theme = "Fluent2-CY26SU10"
    write(rp / "definition" / "report.json", {
        "$schema": f"{SCHEMA}/item/report/definition/report/3.3.0/schema.json",
        "themeCollection": {"baseTheme": {"name": theme, "reportVersionAtImport": {"visual": "2.14.0", "report": "3.4.0", "page": "2.3.1"}, "type": "SharedResources"}},
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources", "items": [{"name": theme, "path": f"BaseThemes/{theme}.json", "type": "BaseTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "exportDataMode": "AllowSummarized", "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True, "useDefaultAggregateDisplayName": True}})
    base = ROOT / "powerbi" / "theme" / f"{theme}.json"
    write(rp / "StaticResources" / "SharedResources" / "BaseThemes" / f"{theme}.json", base.read_text(encoding="utf-8"))
    ps = pages()
    write(rp / "definition" / "pages" / "pages.json", {"$schema": f"{SCHEMA}/item/report/definition/pagesMetadata/1.1.0/schema.json",
                                                       "pageOrder": [p.name for p in ps], "activePageName": ps[0].name})
    for p in ps:
        write(rp / "definition" / "pages" / p.name / "page.json", {"$schema": f"{SCHEMA}/item/report/definition/page/2.1.0/schema.json",
                                                                   "name": p.name, "displayName": p.display, "displayOption": "FitToPage",
                                                                   "height": 720, "width": 1280})
        for v in p.visuals:
            write(rp / "definition" / "pages" / p.name / "visuals" / v["name"] / "visual.json", v)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "data"))
